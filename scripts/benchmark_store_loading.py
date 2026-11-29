#!/usr/bin/env python
"""Benchmark store loading through lynguine versus the raw libraries.

Part of CIP-001D (faster store loading). Generates deterministic synthetic
fixtures, so no private data is needed, and times:

* ``read_yaml`` on large sequence-of-mappings YAML files, against
  ``yaml.load`` with the pure-Python ``SafeLoader`` and with ``CSafeLoader``;
* ``read_parquet`` on a one-row table with a wide nested float column
  (the shape of an embeddings pack), against ``pyarrow`` directly;
* the parquet read with a small ``select_columns`` subset, which should be
  cheap once projection is honoured (CIP-001D, parquet task).

Run from the repository root so the checked-out ``lynguine`` is imported::

    python scripts/benchmark_store_loading.py            # default sizes
    python scripts/benchmark_store_loading.py --repeat 5 --json out.json

Fixtures live in a temporary directory and are deleted afterwards. Report
machine load alongside results; other CPU-heavy jobs distort the numbers.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time

import numpy as np
import yaml

# Measure the checkout this script lives in, not an installed copy.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lynguine.access.io as io  # noqa: E402

try:
    from yaml import CSafeLoader
except ImportError:  # pragma: no cover - libyaml not installed
    CSafeLoader = None


def make_yaml_rows(path: str, n_rows: int, words_per_row: int, seed: int) -> int:
    """Write a YAML sequence of mappings; return the file size in bytes."""
    rng = np.random.default_rng(seed)
    vocab = [f"word{i}" for i in range(2000)]
    rows = []
    for i in range(n_rows):
        words = rng.choice(vocab, size=words_per_row)
        rows.append(
            {
                "phrase_id": f"p{i:07d}",
                "unit_id": f"u{i // 5:06d}",
                "format": "chatbot" if i % 2 else "workshop",
                "round": int(i % 4),
                "doc_id": f"d{i // 50:04d}",
                "phrase": " ".join(words),
                "points": [" ".join(rng.choice(vocab, size=6)) for _ in range(3)],
            }
        )
    with open(path, "w") as stream:
        yaml.safe_dump(rows, stream, sort_keys=False)
    return os.path.getsize(path)


def make_parquet_pack(path: str, n_phrases: int, dim: int, seed: int) -> int:
    """Write a one-row packed table with a nested float embeddings column."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    rng = np.random.default_rng(seed)
    emb = rng.standard_normal((n_phrases, dim)).astype("float64")
    table = pa.table(
        {
            "Name": ["corpus"],
            "phrases": [[f"phrase {i}" for i in range(n_phrases)]],
            "embeddings": [emb.tolist()],
            "doc_ids": [[f"d{i // 50:04d}" for i in range(n_phrases)]],
            "groups": [["a" if i % 2 else "b" for i in range(n_phrases)]],
        }
    )
    pq.write_table(table, path)
    return os.path.getsize(path)


def time_call(fn, repeat: int) -> dict:
    """Time ``fn`` ``repeat`` times; return min / median / all in seconds."""
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        times.append(time.perf_counter() - start)
    return {
        "min": min(times),
        "median": statistics.median(times),
        "runs": times,
    }


def machine_info() -> dict:
    info = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "pyyaml": yaml.__version__,
        "libyaml": CSafeLoader is not None,
    }
    try:
        info["loadavg"] = os.getloadavg()
    except (AttributeError, OSError):
        info["loadavg"] = None
    return info


def run(args) -> dict:
    results = {"machine": machine_info(), "args": vars(args), "cases": []}
    with tempfile.TemporaryDirectory(prefix="lynguine-bench-") as tmp:
        yaml_cases = [
            ("yaml_small", args.yaml_small_rows),
            ("yaml_large", args.yaml_large_rows),
        ]
        for name, n_rows in yaml_cases:
            filename = f"{name}.yml"
            path = os.path.join(tmp, filename)
            size = make_yaml_rows(path, n_rows, args.words_per_row, args.seed)
            details = {"directory": tmp, "filename": filename, "index": "phrase_id"}
            case = {"name": name, "bytes": size, "rows": n_rows, "timings": {}}
            case["timings"]["lynguine.read_yaml"] = time_call(
                lambda: io.read_yaml(details), args.repeat
            )
            case["timings"]["yaml SafeLoader"] = time_call(
                lambda: yaml.load(open(path), Loader=yaml.SafeLoader), args.repeat
            )
            if CSafeLoader is not None:
                case["timings"]["yaml CSafeLoader"] = time_call(
                    lambda: yaml.load(open(path), Loader=CSafeLoader), args.repeat
                )
            results["cases"].append(case)

        import pyarrow.parquet as pq

        filename = "pack.parquet"
        path = os.path.join(tmp, filename)
        size = make_parquet_pack(path, args.parquet_phrases, args.parquet_dim, args.seed)
        details = {"directory": tmp, "filename": filename, "index": "Name"}
        subset = ["Name", "doc_ids", "groups"]

        def read_subset():
            # Today select_columns runs after a full read; once projection is
            # honoured the same call reads only these columns.
            df = io.read_parquet({**details, "select_columns": subset})
            return df.loc[:, subset]

        case = {"name": "parquet_pack", "bytes": size, "timings": {}}
        case["timings"]["lynguine.read_parquet (all columns)"] = time_call(
            lambda: io.read_parquet(details), args.repeat
        )
        case["timings"]["lynguine.read_parquet + select_columns subset"] = time_call(
            read_subset, args.repeat
        )
        case["timings"]["pyarrow read_table (all columns)"] = time_call(
            lambda: pq.read_table(path).to_pandas(), args.repeat
        )
        case["timings"]["pyarrow read_table (subset columns)"] = time_call(
            lambda: pq.read_table(path, columns=subset).to_pandas(), args.repeat
        )
        results["cases"].append(case)
    return results


def print_report(results: dict) -> None:
    m = results["machine"]
    print(f"platform : {m['platform']}  python {m['python']}  cpus {m['cpu_count']}")
    print(f"pyyaml   : {m['pyyaml']}  libyaml available: {m['libyaml']}")
    print(f"loadavg  : {m['loadavg']}")
    print(f"repeat   : {results['args']['repeat']}\n")
    for case in results["cases"]:
        print(f"{case['name']}  ({case['bytes'] / 1e6:.1f} MB)")
        for label, t in case["timings"].items():
            print(f"  {label:52s} min {t['min']:8.2f}s  median {t['median']:8.2f}s")
        print()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--yaml-small-rows", type=int, default=6000)
    p.add_argument("--yaml-large-rows", type=int, default=24000)
    p.add_argument("--words-per-row", type=int, default=25)
    p.add_argument("--parquet-phrases", type=int, default=10000)
    p.add_argument("--parquet-dim", type=int, default=1536)
    p.add_argument("--json", help="write full results to this file")
    args = p.parse_args(argv)
    results = run(args)
    print_report(results)
    if args.json:
        with open(args.json, "w") as stream:
            json.dump(results, stream, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
