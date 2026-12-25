#!/usr/bin/env python
"""Benchmark ``from_flow`` at the end of a three-hop inherit chain (CIP-0033).

Builds a chain A -> B -> C in a temporary directory, with deterministic
synthetic data:

* A (``00_embed.yml``) reads a wide parquet store: ``--rows`` rows, each with
  an ``embedding`` of ``--dim`` floats, plus narrow ``title`` and ``score``
  columns. Its output adds ``cluster``.
* B (``01_label.yml``) inherits A and adds a ``label`` output.
* C (``02_review.yml``) inherits B and adds a ``note`` output.

It times ``CustomDataFrame.from_flow`` on C for three variants of C's
``inherit`` block:

* ``full``: no projection (the baseline);
* ``select``: ``select_columns: [title, score, label]``;
* ``ignore``: ``ignore_columns: [embedding]``.

Until CIP-0033's push-down lands, ``select`` and ``ignore`` read everything,
so all three variants show the baseline. Frame width and memory are reported
alongside time.

Run from the repository root so the checked-out ``lynguine`` is imported::

    python scripts/benchmark_inherit_chain.py              # default sizes
    python scripts/benchmark_inherit_chain.py --repeat 5 --json out.json

Fixtures live in a temporary directory and are deleted afterwards. Report
machine load alongside results; other CPU-heavy jobs distort the numbers.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile

import numpy as np
import yaml

# Measure the checkout this script lives in, not an installed copy.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from benchmark_store_loading import machine_info, time_call  # noqa: E402

from lynguine.assess.data import CustomDataFrame  # noqa: E402
from lynguine.config.interface import Interface  # noqa: E402

VARIANTS = {
    "full": {},
    "select": {"select_columns": ["title", "score", "label"]},
    "ignore": {"ignore_columns": ["embedding"]},
}


def _dump(path: str, payload) -> None:
    with open(path, "w", encoding="utf-8") as stream:
        yaml.safe_dump(payload, stream, sort_keys=False)


def make_chain(directory: str, n_rows: int, dim: int, seed: int) -> int:
    """Write stages A and B and their stores; return the parquet size in bytes."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    rng = np.random.default_rng(seed)
    names = [f"n{i:06d}" for i in range(n_rows)]
    emb = rng.standard_normal((n_rows, dim))
    table = pa.table(
        {
            "Name": names,
            "title": [f"title {i}" for i in range(n_rows)],
            "score": rng.random(n_rows),
            "embedding": pa.FixedSizeListArray.from_arrays(
                pa.array(emb.ravel()), dim
            ).cast(pa.list_(pa.float64())),
        }
    )
    path = os.path.join(directory, "embed.parquet")
    pq.write_table(table, path)

    _dump(
        os.path.join(directory, "cluster.yml"),
        [{"Name": n, "cluster": int(i % 7)} for i, n in enumerate(names)],
    )
    _dump(
        os.path.join(directory, "label.yml"),
        [{"Name": n, "label": f"l{i % 3}"} for i, n in enumerate(names)],
    )
    _dump(
        os.path.join(directory, "00_embed.yml"),
        {
            "input": {
                "type": "parquet",
                "directory": ".",
                "filename": "embed.parquet",
                "index": "Name",
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "cluster.yml",
                "index": "Name",
            },
        },
    )
    _dump(
        os.path.join(directory, "01_label.yml"),
        {
            "inherit": {"directory": ".", "filename": "00_embed.yml"},
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": "label.yml",
                "index": "Name",
            },
        },
    )
    return os.path.getsize(path)


def write_child(directory: str, variant: str) -> str:
    filename = f"02_review_{variant}.yml"
    _dump(
        os.path.join(directory, filename),
        {
            "inherit": {
                "directory": ".",
                "filename": "01_label.yml",
                **VARIANTS[variant],
            },
            "output": {
                "type": "yaml",
                "directory": ".",
                "filename": f"review_{variant}.yml",
                "index": "Name",
                "columns": ["note"],
            },
        },
    )
    return filename


def load(directory: str, filename: str) -> CustomDataFrame:
    interface = Interface.from_file(
        user_file=filename, directory=directory, allowed_roots=[directory]
    )
    return CustomDataFrame.from_flow(interface)


def frame_stats(cdf: CustomDataFrame) -> dict:
    frames = [frame for frame in cdf._d.values() if hasattr(frame, "memory_usage")]
    return {
        "rows": len(cdf.index),
        "columns": sorted(str(c) for c in cdf.columns),
        "width": len(cdf.columns),
        "bytes": int(sum(f.memory_usage(deep=True).sum() for f in frames)),
    }


def run(args) -> dict:
    results = {"machine": machine_info(), "args": vars(args), "cases": []}
    with tempfile.TemporaryDirectory(prefix="lynguine-inherit-bench-") as tmp:
        directory = os.path.realpath(tmp)
        size = make_chain(directory, args.rows, args.dim, args.seed)
        for variant in VARIANTS:
            filename = write_child(directory, variant)
            case = {
                "name": variant,
                "inherit": VARIANTS[variant],
                "parquet_bytes": size,
                "stats": frame_stats(load(directory, filename)),
                "timing": time_call(lambda: load(directory, filename), args.repeat),
            }
            results["cases"].append(case)
    return results


def print_report(results: dict) -> None:
    m = results["machine"]
    a = results["args"]
    print(f"platform : {m['platform']}  python {m['python']}  cpus {m['cpu_count']}")
    print(f"loadavg  : {m['loadavg']}")
    print(f"chain    : rows {a['rows']}  dim {a['dim']}  repeat {a['repeat']}")
    print(f"parquet  : {results['cases'][0]['parquet_bytes'] / 1e6:.1f} MB\n")
    for case in results["cases"]:
        t, s = case["timing"], case["stats"]
        print(
            f"  {case['name']:7s} min {t['min']:7.2f}s  median {t['median']:7.2f}s  "
            f"width {s['width']:2d}  memory {s['bytes'] / 1e6:8.1f} MB  "
            f"columns {s['columns']}"
        )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--rows", type=int, default=10000)
    p.add_argument("--dim", type=int, default=1536)
    p.add_argument("--json", help="write full results to this file")
    args = p.parse_args(argv)
    logging.disable(logging.WARNING)
    results = run(args)
    print_report(results)
    if args.json:
        with open(args.json, "w") as stream:
            json.dump(results, stream, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
