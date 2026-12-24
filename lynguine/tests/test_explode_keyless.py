"""CIP-0035: explode lists of keyless mappings (source, position, composite key)."""

from __future__ import annotations

import importlib.util

import pandas as pd
import pytest
import yaml

from lynguine.access.io import explode_from_spec, explode_list_field
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

requires_pyarrow = pytest.mark.skipif(
    importlib.util.find_spec("pyarrow") is None,
    reason="parquet tests need lynguine[parquet] (pyarrow)",
)

SPEC = {
    "field": ["author", "editor"],
    "source": "role",
    "position": "position",
    "key": ["id", "role", "position"],
    "inherit": ["id", "volume"],
}


def _papers():
    """Citeproc-like paper records whose people carry no key of their own."""
    return [
        {
            "id": "aha95a",
            "volume": "v1",
            "title": "First",
            "author": [
                {"given": "Ada", "family": "Lovelace"},
                {"given": "Alan", "family": "Turing"},
            ],
            "editor": [{"given": "Grace", "family": "Hopper"}],
        },
        {
            "id": "bob96b",
            "volume": "v1",
            "title": "Second",
            "author": [{"given": "Ada", "family": "Lovelace"}],
            "editor": [],
        },
    ]


def _frame():
    return pd.DataFrame(_papers()).set_index("id", drop=False)


def test_multi_field_source_position_and_key():
    tall = explode_from_spec(_frame(), SPEC, index="appearance")
    assert list(tall.index) == [
        "aha95a:author:1",
        "aha95a:author:2",
        "aha95a:editor:1",
        "bob96b:author:1",
    ]
    assert tall.index.name == "appearance"
    row = tall.loc["aha95a:author:2"]
    assert (row["family"], row["role"], row["position"]) == ("Turing", "author", 2)
    assert tall.loc["aha95a:editor:1", "position"] == 1
    assert tall.loc["bob96b:author:1", "volume"] == "v1"
    assert "author" not in tall.columns and "editor" not in tall.columns
    assert "title" not in tall.columns


def test_single_field_position_only_and_custom_separator():
    tall = explode_list_field(
        _frame(),
        field="author",
        inherit=["id"],
        index="appearance",
        position="n",
        key=["id", "n"],
        key_separator="/",
    )
    assert list(tall.index) == ["aha95a/1", "aha95a/2", "bob96b/1"]
    assert "role" not in tall.columns


def test_key_given_as_string_and_plain_explode_unchanged():
    tall = explode_list_field(
        _frame().iloc[:1], field="author", position="n", key="n", index="k"
    )
    assert list(tall.index) == ["1", "2"]
    plain = explode_list_field(_frame(), field="author", inherit=["id"])
    assert list(plain.columns) == ["id", "given", "family"]
    assert len(plain) == 3


def test_all_fields_missing_skips_and_some_missing_raises(caplog):
    tall_store = pd.DataFrame({"id": ["x"], "family": ["Lovelace"]})
    with caplog.at_level("WARNING"):
        out = explode_from_spec(tall_store, SPEC, index="appearance")
    assert "skipping explode on read" in caplog.text
    assert list(out.columns) == ["id", "family"]

    partial = _frame().drop(columns=["editor"])
    with pytest.raises(ValueError, match=r"\['editor'\] are not columns"):
        explode_from_spec(partial, SPEC, index="appearance")


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"source": None}, 'needs "source"'),
        ({"field": []}, "non-empty list of distinct"),
        ({"field": ["author", "author"]}, "non-empty list of distinct"),
        ({"key": []}, "non-empty list of columns"),
        ({"position": "role"}, "must differ"),
        ({"source": "volume"}, "also listed in inherit"),
        ({"position": "family"}, "already keys of items"),
        ({"key": ["id", "role", "missing"]}, 'key column "missing"'),
    ],
)
def test_invalid_specs_raise(overrides, message):
    spec = dict(SPEC, **overrides)
    with pytest.raises(ValueError, match=message):
        explode_from_spec(_frame(), spec, index="appearance")


def test_key_needs_index_and_null_component_raises():
    with pytest.raises(ValueError, match="needs an index name"):
        explode_from_spec(_frame(), SPEC, index=None)
    df = _frame()
    df["volume"] = [None, "v1"]
    spec = dict(SPEC, key=["volume", "role", "position"])
    with pytest.raises(ValueError, match='key column "volume" is missing'):
        explode_from_spec(df, spec, index="appearance")


def test_unknown_explode_key_and_non_mapping_raise():
    with pytest.raises(ValueError, match="Unknown keys in explode: postion"):
        explode_from_spec(_frame(), dict(SPEC, postion="p"), index="appearance")
    with pytest.raises(ValueError, match='mapping with "field"'):
        explode_from_spec(_frame(), "author", index="appearance")


def test_duplicate_built_key_raises():
    spec = dict(SPEC, key=["volume", "position"])
    with pytest.raises(ValueError, match="is not unique"):
        explode_from_spec(_frame(), spec, index="appearance")


def _interface(directory, user_file, data):
    (directory / user_file).write_text(
        yaml.safe_dump(data, sort_keys=False), encoding="utf-8"
    )
    return Interface.from_file(
        user_file=user_file,
        directory=str(directory),
        allowed_roots=[str(directory)],
    )


def test_input_explode_reads_keyless_people(tmp_path):
    (tmp_path / "papers.yml").write_text(
        yaml.safe_dump(_papers(), sort_keys=False), encoding="utf-8"
    )
    iface = _interface(
        tmp_path,
        "_read.yml",
        {
            "input": {
                "type": "yaml",
                "filename": "papers.yml",
                "directory": ".",
                "index": "id",
                "explode": dict(SPEC, index="appearance"),
            }
        },
    )
    cdf = CustomDataFrame.from_flow(iface)
    assert list(cdf.index) == [
        "aha95a:author:1",
        "aha95a:author:2",
        "aha95a:editor:1",
        "bob96b:author:1",
    ]
    assert cdf.at["aha95a:editor:1", "family"] == "Hopper"


def _write_stage(tmp_path, out_type, filename):
    (tmp_path / "papers.yml").write_text(
        yaml.safe_dump(_papers(), sort_keys=False), encoding="utf-8"
    )
    iface = _interface(
        tmp_path,
        "_stage.yml",
        {
            "input": {"type": "yaml", "filename": "papers.yml", "directory": ".", "index": "id"},
            "output": {
                "type": out_type,
                "filename": filename,
                "directory": ".",
                "index": "appearance",
                "explode": SPEC,
            },
        },
    )
    CustomDataFrame.from_flow(iface).save_flows()
    return _interface(
        tmp_path,
        "_next.yml",
        {"input": {"type": out_type, "filename": filename, "directory": ".", "index": "appearance"}},
    )


def test_output_explode_writes_tall_authorships_yaml(tmp_path):
    next_iface = _write_stage(tmp_path, "yaml", "authorships.yml")
    written = yaml.safe_load((tmp_path / "authorships.yml").read_text("utf-8"))
    assert [r["appearance"] for r in written] == [
        "aha95a:author:1",
        "aha95a:author:2",
        "aha95a:editor:1",
        "bob96b:author:1",
    ]
    assert all("author" not in r and "editor" not in r for r in written)
    loaded = CustomDataFrame.from_flow(next_iface)
    assert loaded.at["aha95a:author:2", "role"] == "author"
    assert loaded.at["aha95a:author:2", "position"] == 2


@requires_pyarrow
def test_output_explode_parquet_round_trip(tmp_path):
    next_iface = _write_stage(tmp_path, "parquet", "authorships.parquet")
    loaded = CustomDataFrame.from_flow(next_iface)
    assert list(loaded.index) == [
        "aha95a:author:1",
        "aha95a:author:2",
        "aha95a:editor:1",
        "bob96b:author:1",
    ]
    assert loaded.at["aha95a:editor:1", "family"] == "Hopper"
    assert int(loaded.at["bob96b:author:1", "position"]) == 1


@requires_pyarrow
def test_parquet_list_of_struct_reads_back_and_explodes(tmp_path):
    """Lists of people stored as parquet list<struct> still explode on read."""
    from lynguine.access import io

    details = {
        "type": "parquet",
        "filename": "papers.parquet",
        "directory": str(tmp_path),
        "index": "id",
    }
    io.write_data(_frame(), details)
    back = io.read_data(details)
    back = back[0] if isinstance(back, tuple) else back
    tall = explode_from_spec(back, SPEC, index="appearance")
    assert len(tall) == 4
    assert tall.loc["aha95a:author:1", "given"] == "Ada"
