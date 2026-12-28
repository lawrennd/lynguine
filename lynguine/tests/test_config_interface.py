import os
from io import StringIO

import pytest
import yaml

from lynguine.config.interface import (  # Adjust the import as per your project structure
    Interface,
    _HConfig,
)

# Mocked content of YAML files


user_yaml_content = """
logging:
  level: DEBUG
  filename: user_log.log
"""

user_yaml_content_inherit = """
inherit:
  directory: .
  filename: parent_settings.yml
  append:
    - list_to_append
    - dict_to_append
  ignore:
    - some_ignored_parent_setting
logging:
  level: DEBUG
  filename: user_log.log
list_to_append:
- item3
dict_to_append:
    key2: new_value2
    key3: value3
"""

user_yaml_content_inherit_append = """
inherit:
  directory: .
  filename: parent_settings.yml
  append:
    - logging
logging:
  level: DEBUG
  filename: user_log.log
"""

parent_yaml_content = """
logging:
  level: INFO
  filename: default_log.log
some_parent_setting: value_from_parent
some_ignored_parent_setting: ignored_value_from_parent
list_to_append:
- item1
- item2
dict_to_append:
    key1: value1
    key2: value2
"""

parent2_yaml = """
key1: value1
key2: value2
"""
child2_yaml = """
key2: new_value2
"""

def mock_yaml_open(monkeypatch, file_content_map):
    def _lookup(filename):
        if filename in file_content_map:
            return filename
        requested = os.path.realpath(filename)
        for key in file_content_map:
            if os.path.realpath(key) == requested:
                return key
            if os.path.basename(filename) == os.path.basename(key):
                return key
        return None

    def mock_open(filename, mode='r', *args, **kwargs):
        key = _lookup(filename)
        if key is not None:
            return StringIO(file_content_map[key])
        raise FileNotFoundError(f"No mock data for file \"{filename}\"")

    monkeypatch.setattr("builtins.open", mock_open)

    def mock_exists(path):
        return _lookup(path) is not None

    monkeypatch.setattr("os.path.exists", mock_exists)
    
def test_basic_interface(monkeypatch):
    mock_yaml_open(monkeypatch, {"./user_settings.yml": user_yaml_content})
    interface = Interface.from_file(user_file="user_settings.yml", directory=".")
    assert interface["logging"]["level"] == "DEBUG"
    assert interface["logging"]["filename"] == "user_log.log"

def test_inherited_interface(monkeypatch):
    file_content_map = {
        "./user_settings.yml": user_yaml_content_inherit,
        "parent_settings.yml": parent_yaml_content,
        "././parent_settings.yml": parent_yaml_content
    }
    mock_yaml_open(monkeypatch, file_content_map)
    interface = Interface.from_file(user_file="user_settings.yml", directory=".")
    # Assuming inheritance is correctly implemented in your Interface class
    assert interface["logging"]["level"] == "DEBUG"  # Overridden in user settings
    assert "some_parent_setting" in interface.keys()
    assert interface["some_parent_setting"] == "value_from_parent"  # Inherited
    assert "some_ignored_parent_setting" not in interface.keys()
    assert len(interface["list_to_append"]) == 3
    assert interface["list_to_append"] == ["item1", "item2", "item3"]
    assert interface["dict_to_append"]["key1"] == "value1"    
    assert interface["dict_to_append"]["key2"] == "new_value2"
        
def test_env_variable_expansion(monkeypatch):
    env_yaml_content = """
    path: $HOME/test
    """
    monkeypatch.setenv("HOME", "/home/user")
    mock_yaml_open(monkeypatch, {"./env_settings.yml": env_yaml_content})
    interface = Interface.from_file(user_file="env_settings.yml", directory=".")
    assert interface["path"] == "/home/user/test"


class MockConfig(_HConfig):
    def __init__(self, data=None, parent=None):
        self._data = data or {}
        self._parent = parent

@pytest.fixture
def mock_config():
    return MockConfig(data={'key1': 'value1'})

@pytest.fixture
def mock_interface(mocker):
    return Interface(data={'key3': 'value3'}, user_file="test.yml", directory=".")

@pytest.fixture
def mock_interface2(monkeypatch):
    yaml_content = """
    key: value
    """
    mock_yaml_open(monkeypatch, {"./test.yml": yaml_content})
    return Interface.from_file(user_file="test.yml", directory=".")
    
def test_hconfig_initialization(mock_config):
    with pytest.raises(NotImplementedError):
        _HConfig()

def test_hconfig_getitem(mock_config):
    assert mock_config['key1'] == 'value1'
    with pytest.raises(KeyError):
        _ = mock_config['nonexistent_key']

def test_hconfig_setitem(mock_config):
    mock_config['key2'] = 'value2'
    assert mock_config._data['key2'] == 'value2'

def test_hconfig_delitem(mock_config):
    del mock_config['key1']
    assert 'key1' not in mock_config._data
    with pytest.raises(KeyError):
        del mock_config['nonexistent_key']

def test_hconfig_iter(mock_config):
    mock_config._data = {'key1': 'value1', 'key2': 'value2'}
    keys = list(mock_config)
    assert set(keys) == {'key1', 'key2'}

def test_hconfig_len(mock_config):
    mock_config._data = {'key1': 'value1', 'key2': 'value2'}
    assert len(mock_config) == 2

def test_hconfig_contains(mock_config):
    assert 'key1' in mock_config
    assert 'nonexistent_key' not in mock_config

def test_interface_initialization(mock_interface):
    assert 'key3' in mock_interface._data
    assert mock_interface._data['key3'] == 'value3'
    assert 'base_directory' in mock_interface._data
    assert 'user_file' in mock_interface._data

def test_interface_inheritance(monkeypatch):
    mock_yaml_open(monkeypatch,
                   {
                       "./parent.yml": parent2_yaml,
                       "./child.yml": child2_yaml
                   }
                   )
    parent_config = Interface.from_file(user_file="parent.yml")
    child_config = Interface.from_file(user_file="child.yml")
    child_config._parent = parent_config
    child_config._data["inherit"] = {"ignore" : [], "append" : []}
    assert child_config['key1'] == 'value1'
    assert child_config['key2'] == 'new_value2'

def test_interface_get_with_default(mock_interface, mock_interface2):
    assert mock_interface.get('key3', default='default') == 'value3'
    assert mock_interface.get('nonexistent_key', default='default') == 'default'

    assert mock_interface2.get('key', default='default') == 'value'
    assert mock_interface2.get('nonexistent_key', default='default') == 'default'

def test_interface_keys(mock_interface):
    assert 'key3' in mock_interface.keys()
    assert 'base_directory' in mock_interface.keys()
    assert 'user_file' in mock_interface.keys()

def test_interface_values(mock_interface):
    values = list(mock_interface.values())
    assert 'value3' in values
    assert '.' in values  # base_directory
    assert 'test.yml' in values  # user_file

def test_interface_items(mock_interface):
    items = dict(mock_interface.items())
    assert items['key3'] == 'value3'
    assert items['base_directory'] == '.'
    assert items['user_file'] == 'test.yml'

def test_interface_update(mock_interface):
    mock_interface.update({'new_key': 'new_value'})
    assert mock_interface['new_key'] == 'new_value'

@pytest.fixture
def local_name_inputs():
    input_yaml_text="""input:
  type: local
  index: fullName
  data:
  - familyName: Xing
    givenName: Pei
  - familyName: Venkatasubramanian
    givenName: Siva
  - familyName: Paz Luiz
    givenName: Miguel
"""
    # Read into dictionary via yaml and write out to string
    # This should mean it should match whatever is dumped by interface
    dict_version = yaml.safe_load(input_yaml_text)
    input_yaml_text = yaml.dump(dict_version)
    return input_yaml_text

# Test the from_yaml method
def test_from_yaml_capability(local_name_inputs):
    interface = Interface.from_yaml(local_name_inputs)
    assert interface['input']['type'] == 'local'
    assert interface['input']['index'] == 'fullName'
    assert interface['input']['data'] == [
        {'familyName': 'Xing', 'givenName': 'Pei'},
        {'familyName': 'Venkatasubramanian', 'givenName': 'Siva'},
        {'familyName': 'Paz Luiz', 'givenName': 'Miguel'}
    ]

# Test the to_yaml method
def test_to_yaml_capability(local_name_inputs):
    interface = Interface.from_yaml(local_name_inputs)
    # Create a version without the base_directory and user_file for comparison
    yaml_output = interface.to_yaml()
    # Check that the input section is correctly preserved
    assert 'input:' in yaml_output
    assert 'type: local' in yaml_output
    assert 'index: fullName' in yaml_output
    assert 'familyName: Xing' in yaml_output
    assert 'givenName: Pei' in yaml_output

# Fixture for the class instance
@pytest.fixture
def instance():
    # Initialize with an empty dict to avoid None data
    interf = Interface(data={}, directory=".", user_file="test.yml")
    return interf

def test_get_output_columns_with_output(instance):
    instance._data = {"output": {"columns": ["col1", "col2"]}}
    assert instance.get_output_columns() == ["col1", "col2"]

def test_get_output_columns_with_compute(instance):
    instance._data = {
        "compute": [
            {"field": "col1"},
            {"field": "_col2"},
            {"field": "col3"},
        ],
        "review": [
            {"field": "rev1"},
            {"field": "rev2"},
            {"field": "rev3"},
        ]
    }
    assert instance.get_output_columns() == ["col1", "col3", "rev1", "rev2", "rev3"]

def test_get_output_columns_no_data(instance, mocker):
    mock_log = mocker.patch('lynguine.interface.log')
    assert instance.get_output_columns() == []
    mock_log.warning.assert_called_once()

def test_get_cache_columns_with_cache(instance):
    instance._data = {"cache": {"columns": ["col1", "col2"]}}
    assert instance.get_cache_columns() == ["col1", "col2"]

def test_get_cache_columns_with_compute(instance):
    instance._data = {
        "compute": [
            {"field": "col1"},
            {"field": "_col2"},
            {"field": "col3"},
            {"cache": "col4"},
        ]
    }
    assert instance.get_cache_columns() == ["_col2", "col4"]

def test_get_cache_columns_no_data(instance, mocker):
    mock_log = mocker.patch('lynguine.interface.log')
    assert instance.get_cache_columns() == []
    mock_log.warning.assert_called_once()


def test_from_file_rejects_parent_escape(tmp_path):
    from lynguine.access.paths import PathEscapeError

    jail = tmp_path / "jail"
    jail.mkdir()
    (tmp_path / "secret.yml").write_text("leaked: true\n")
    with pytest.raises(PathEscapeError):
        Interface.from_file(user_file="../secret.yml", directory=str(jail))


def test_from_file_loads_inside_jail(tmp_path):
    cfg = tmp_path / "user_settings.yml"
    cfg.write_text("logging:\n  level: INFO\n")
    interface = Interface.from_file(user_file="user_settings.yml", directory=str(tmp_path))
    assert interface["logging"]["level"] == "INFO"
    assert os.path.realpath(str(tmp_path)) in {
        os.path.realpath(root) for root in interface.allowed_roots
    }


def test_from_file_markdown_frontmatter(tmp_path):
    """Markdown configs are YAML frontmatter; the body is not parsed as YAML."""
    cfg = tmp_path / "_lynguine.md"
    cfg.write_text(
        "---\nlogging:\n  level: INFO\n---\n\n"
        "**Access.** Data: sibling `_referia.md` files.\n"
    )
    interface = Interface.from_file(user_file="_lynguine.md", directory=str(tmp_path))
    assert interface["logging"]["level"] == "INFO"
    assert "contents" not in interface


def test_load_yaml_mapping_frontmatter_edges(tmp_path):
    from lynguine.config.interface import _frontmatter_yaml_block, load_yaml_mapping

    assert _frontmatter_yaml_block("no fence\n") == "no fence\n"
    assert _frontmatter_yaml_block("---\nonly-open\n") == "only-open\n"
    assert (
        _frontmatter_yaml_block("---\r\nlogging:\r\n  level: DEBUG\r\n---\r\nbody\n")
        == "logging:\r\n  level: DEBUG"
    )

    empty = tmp_path / "empty.md"
    empty.write_text("", encoding="utf-8")
    assert load_yaml_mapping(empty) == {}

    scalar = tmp_path / "scalar.yml"
    scalar.write_text("just-a-string\n", encoding="utf-8")
    assert load_yaml_mapping(scalar) == {}

    crlf = tmp_path / "crlf.md"
    crlf.write_text("---\r\nkey: value\r\n---\r\nbody\n", encoding="utf-8")
    assert load_yaml_mapping(crlf) == {"key": "value"}


def test_from_file_inherit_extends_jail(tmp_path):
    """Explicit inherit.directory may extend allowed_roots (CIP-000A / CIP-000D).

    YAML cannot enlarge the jail via allowed_roots. Non-inherit escapes and
    cwd-sandbox inherit outside CWD still PathEscape; see
    test_from_file_rejects_parent_escape,
    test_from_file_yaml_allowed_roots_cannot_enlarge_jail, and
    test_from_cwd_file_inherit_cannot_leave_cwd.
    """
    jail = tmp_path / "jail"
    jail.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "parent.yml").write_text("parent_only: true\n")
    (jail / "child.yml").write_text(
        "inherit:\n  directory: ../outside\n  filename: parent.yml\nchild: 1\n"
    )
    interface = Interface.from_file(user_file="child.yml", directory=str(jail))
    assert interface["child"] == 1
    assert interface["parent_only"] is True
    roots = [os.path.realpath(r) for r in interface.allowed_roots]
    assert os.path.realpath(str(jail)) in roots
    assert os.path.realpath(str(outside)) in roots


def test_from_file_yaml_allowed_roots_cannot_enlarge_jail(tmp_path):
    """A YAML allowed_roots list must not become Interface.allowed_roots."""
    jail = tmp_path / "jail"
    jail.mkdir()
    (jail / "cfg.yml").write_text(
        "allowed_roots:\n  - /\nlogging:\n  level: INFO\n"
    )
    interface = Interface.from_file(user_file="cfg.yml", directory=str(jail))
    roots = {os.path.realpath(r) for r in interface.allowed_roots}
    assert os.path.realpath("/") not in roots
    assert os.path.realpath(str(jail)) in roots
    assert interface["logging"]["level"] == "INFO"


def test_from_file_unbounded_opt_out(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "cfg.yml").write_text("ok: true\n")
    jail = tmp_path / "jail"
    jail.mkdir()
    interface = Interface.from_file(
        user_file="../outside/cfg.yml",
        directory=str(jail),
        unbounded_paths=True,
    )
    assert interface["ok"] is True
    assert interface.unbounded_paths is True
    


_constants_spec = """constants:
  type: hstack
  index: criterion
  specifications:
  - type: local
    index: criterion
    data:
    - criterion: a
"""

_constants_flat_spec = """constants:
  type: local
  index: criterion
  data:
  - criterion: b
"""


def _load_child_with_parent(monkeypatch, parent_body, child_body):
    child = "inherit:\n  directory: .\n  filename: parent.yml\n" + child_body
    mock_yaml_open(monkeypatch, {
        "./child.yml": child,
        "./parent.yml": parent_body,
    })
    return Interface.from_file(user_file="child.yml", directory=".")


def test_inherited_constants_carry_parent_index(monkeypatch):
    """Child and parent both declaring constants must keep the index."""
    interface = _load_child_with_parent(
        monkeypatch, _constants_spec, _constants_spec
    )
    merged = interface["constants"]
    assert merged["type"] == "hstack"
    assert merged["index"] == "criterion"
    assert len(merged["specifications"]) == 2


@pytest.mark.parametrize(
    "parent_body,child_body,expected_specs",
    [
        (_constants_flat_spec, _constants_flat_spec, 2),
        (_constants_spec, _constants_flat_spec, 2),
        (_constants_flat_spec, _constants_spec, 2),
    ],
)
def test_inherited_constants_index_hstack_and_flat(
    monkeypatch, parent_body, child_body, expected_specs
):
    interface = _load_child_with_parent(monkeypatch, parent_body, child_body)
    merged = interface["constants"]
    assert merged["type"] == "hstack"
    assert merged["index"] == "criterion"
    assert len(merged["specifications"]) == expected_specs


def test_inherited_constants_without_index_adds_none(monkeypatch):
    """No index anywhere: the merge must not invent one."""
    body = "constants:\n  type: local\n  data:\n  - x: 1\n"
    interface = _load_child_with_parent(monkeypatch, body, body)
    assert "index" not in interface["constants"]


def test_interface_iter_chains_parent_keys():
    """Iterating an Interface with _parent yields child keys then unseen parent keys."""
    from lynguine.config.interface import Interface

    parent = Interface({"a": 1, "b": 2}, directory=".", user_file="parent.yml")
    child = Interface({"b": 20, "c": 3}, directory=".", user_file="child.yml")
    child._parent = parent
    keys = list(iter(child))
    assert keys.index("b") < keys.index("a")
    assert keys.index("c") < keys.index("a")
    assert keys.count("b") == 1


