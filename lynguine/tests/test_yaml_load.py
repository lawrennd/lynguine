"""CIP-001D: ``safe_load`` prefers CSafeLoader and matches SafeLoader."""

import math
from pathlib import Path

import pytest
import yaml

import lynguine.access.io as io
from lynguine.access import yaml_load

REPO_ROOT = Path(__file__).resolve().parents[2]

needs_libyaml = pytest.mark.skipif(
    getattr(yaml, "CSafeLoader", None) is None, reason="PyYAML built without libyaml"
)


def _repo_yaml_files():
    files = []
    for pattern in ("*.yml", "*.yaml"):
        for path in REPO_ROOT.rglob(pattern):
            parts = set(path.relative_to(REPO_ROOT).parts)
            if parts & {".venv", "worktrees", "node_modules", ".git", "site-packages"}:
                continue
            files.append(path)
    return sorted(files)


def _same(a, b):
    """Deep equality that treats NaN as equal to NaN."""
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


TRICKY_DOCUMENTS = {
    "scalars": "a: 1\nb: 1.5\nc: 'text'\nd: null\ne: ~\nf: true\ng: yes\nh: 0o17\ni: 012\nj: 1_000\nk: .inf\nl: -.inf\n",
    "dates": "d: 2026-11-29\nt: 2026-11-29T07:43:00Z\n",
    "multiline": "a: |\n  line one\n  line two\nb: >\n  folded\n  text\n",
    "anchors": "base: &b {x: 1, y: [1, 2]}\nuse: *b\nmerge:\n  <<: *b\n  z: 3\n",
    "unicode": "name: 'caf\u00e9 \u2013 \u65e5\u672c\u8a9e'\nlist: [a, b, 'c d']\n",
    "sequence_of_maps": "- id: 1\n  words: [a, b]\n- id: 2\n  words: []\n",
    "empty": "",
    "nan": "x: .nan\n",
    "keys": "1: a\n2.5: b\ntrue: c\n",
}


@needs_libyaml
@pytest.mark.parametrize("name", sorted(TRICKY_DOCUMENTS))
def test_tricky_documents_match_safeloader(name):
    text = TRICKY_DOCUMENTS[name]
    expected = yaml.load(text, Loader=yaml.SafeLoader)
    got = yaml_load.safe_load(text)
    assert _same(expected, got)


@needs_libyaml
def test_every_repo_yaml_file_parses_the_same_with_both_loaders():
    files = _repo_yaml_files()
    assert files, "expected YAML files in the repository"
    checked = 0
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            expected = yaml.load(text, Loader=yaml.SafeLoader)
        except yaml.YAMLError:
            with pytest.raises(yaml.YAMLError):
                yaml_load.safe_load(text)
            continue
        assert _same(expected, yaml_load.safe_load(text)), str(path)
        checked += 1
    assert checked > 0


@needs_libyaml
def test_default_loader_is_c_loader_when_available():
    assert yaml_load.SAFE_LOADER is yaml.CSafeLoader


def test_fallback_to_pure_python_loader(monkeypatch):
    monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    assert yaml_load.resolve_safe_loader() is yaml.SafeLoader
    assert yaml_load.safe_load("a: [1, 2]", loader=yaml.SafeLoader) == {"a": [1, 2]}


def test_explicit_loader_override():
    assert yaml_load.safe_load("a: 1", loader=yaml.SafeLoader) == {"a": 1}


def test_malformed_yaml_raises_yaml_error():
    with pytest.raises(yaml.YAMLError):
        yaml_load.safe_load("a: [unclosed")


def test_unsafe_tags_are_rejected():
    with pytest.raises(yaml.YAMLError):
        yaml_load.safe_load("x: !!python/object/apply:os.system ['echo hi']")


def test_read_yaml_file_uses_the_helper(tmp_path, monkeypatch):
    path = tmp_path / "store.yml"
    path.write_text("- id: 1\n  v: a\n- id: 2\n  v: b\n")
    calls = []
    real = yaml_load.safe_load

    def spy(stream, loader=None):
        calls.append(True)
        return real(stream, loader)

    monkeypatch.setattr(io, "safe_load_yaml", spy)
    assert io.read_yaml_file(str(path)) == [{"id": 1, "v": "a"}, {"id": 2, "v": "b"}]
    assert calls


def test_read_yaml_file_malformed_returns_empty_mapping(tmp_path):
    path = tmp_path / "bad.yml"
    path.write_text("a: [unclosed")
    assert io.read_yaml_file(str(path)) == {}
