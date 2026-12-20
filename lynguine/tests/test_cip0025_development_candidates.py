"""CIP-0025: compose vongole staged candidates under compute_profile='development'."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from lynguine.assess import select
from lynguine.assess.compute import Compute
from lynguine.assess.data import CustomDataFrame


@pytest.fixture(autouse=True)
def _clean_candidates():
    try:
        from vongole.candidates import clear_candidates
    except ImportError:
        yield
        return
    clear_candidates()
    yield
    clear_candidates()


def test_interface_cannot_escalate_to_development_or_set_candidate_paths():
    with pytest.raises(ValueError, match="compute_profile='development' cannot be enabled"):
        select.profile_from_interface({"compute_profile": "development"})

    with pytest.raises(ValueError, match="candidate_paths cannot be set in interface"):
        select.profile_from_interface(
            {"candidate_paths": ["_compute"]},
            compute_profile=select.PROFILE_DEVELOPMENT,
        )

    with pytest.raises(ValueError, match="only valid when compute_profile='development'"):
        Compute({}, compute_profile=select.PROFILE_RESTRICTED, candidate_paths=["_compute"])


def test_from_flow_development_runs_candidate_coerces_types_and_tracks_usage(
    tmp_path: Path,
):
    pytest.importorskip("vongole.candidates")

    data_dir = tmp_path / "_data"
    data_dir.mkdir()
    (data_dir / "items.yml").write_text(
        yaml.safe_dump([{"Name": "row1", "raw_n": "7"}]),
        encoding="utf-8",
    )

    cand_dir = tmp_path / "_compute"
    cand_dir.mkdir()
    (cand_dir / "ops.py").write_text(
        "from vongole.candidates import candidate, Spec\n"
        "@candidate(\n"
        "    'triple_plus',\n"
        "    Spec(inputs={'n': 'int', 'bias': 'int'}, outputs={'score': 'int'}, effect='pure'),\n"
        ")\n"
        "def triple_plus(n: int, bias: int = 2) -> dict[str, int]:\n"
        "    return {'score': n * 3 + bias}\n",
        encoding="utf-8",
    )

    iface = {
        "base_directory": str(tmp_path),
        "input": {
            "type": "yaml",
            "directory": "_data",
            "filename": "items.yml",
            "index": "Name",
        },
        "output": {
            "type": "yaml",
            "directory": "_data",
            "filename": "out.yml",
            "index": "Name",
            "columns": ["score"],
        },
    }

    cdf = CustomDataFrame.from_flow(
        iface,
        compute_profile="development",
        candidate_paths=["_compute"],
        project_root=tmp_path,
    )
    assert cdf._compute.compute_profile == select.PROFILE_DEVELOPMENT
    assert cdf._compute.candidates_used() == []

    cdf.set_index("row1")
    cdf._compute.run(
        cdf,
        {
            "compute": [
                {
                    "function": "triple_plus",
                    "field": ["score"],
                    "refresh": True,
                    "row_args": {"n": "raw_n"},
                }
            ]
        },
    )
    cdf.set_column("score")
    assert cdf.get_value() == 23
    assert cdf._compute.candidates_used() == ["triple_plus"]

    # On a restricted engine, the same loaded candidate fails closed with the candidate error.
    restricted = Compute({"compute_profile": "restricted"})
    with pytest.raises(
        ValueError,
        match=r"'triple_plus' is a candidate \(origin '_compute/ops\.py'\), not admitted",
    ):
        restricted.gcf_("triple_plus", data=None)
