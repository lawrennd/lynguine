import os
import subprocess
import sys

import pandas as pd
import numpy as np
import tempfile
import pytest
import yaml
from pytest_mock import mocker
from unittest.mock import patch, mock_open, MagicMock
from datetime import datetime
from pandas.testing import assert_frame_equal

import lynguine
from lynguine.util.fake import Generate
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface
from lynguine.access.io import (
    read_json, write_json, read_json_file, write_json_file,
    write_csv, read_csv, write_excel, read_excel, read_local, read_fake, read_bibtex, write_yaml,
    read_yaml, write_json_directory, read_json_directory,
    write_yaml_directory, read_yaml_directory, write_markdown_directory, write_bibtex, write_bibtex_file,
    read_markdown_directory,
    bibtex_column_order, bibtex_sort_by
)
from lynguine.util.misc import (
    extract_full_filename,
    extract_root_directory,
    sub_path_environment,
)
from lynguine.util.dataframe import reorder_dataframe, to_store_dtypes
import lynguine.access.io as io_module
import lynguine.config.context as context
import lynguine.util.fake

import bibtexparser as bp

GSPREAD_AVAILABLE = True
try:
    import gspread_pandas as gspd
except ImportError:
    GSPREAD_AVAILABLE = False


# Sample data setup
sample_dict = {
    'date': [datetime(2022, 1, 1), datetime(2022, 1, 2)],
    'integer': [1, 2],
    'string': ['test1', 'test2']
}
sample_df = pd.DataFrame(sample_dict)

directory_name = '.'
details = {
    "directory": directory_name,
    "header": 0,
}

json_file_name = 'test.json'
json_details = details.copy()
json_details["filename"] = json_file_name

yaml_file_name = 'test.yaml'
yaml_details = details.copy()
yaml_details["filename"] = yaml_file_name

@pytest.fixture
def mock_read_json_file():
    with patch('lynguine.access.io.read_json_file') as mock:
        yield mock

@pytest.fixture
def mock_write_json_file():
    with patch('lynguine.access.io.write_json_file') as mock:
        yield mock

@pytest.fixture
def mock_open():
    with patch('builtins.open', new_callable=mock_open) as mock:
        yield mock

@pytest.fixture
def mock_json_load():
    with patch('json.load') as mock:
        yield mock

@pytest.fixture
def mock_json_dump():
    with patch('json.dump') as mock:
        yield mock

@pytest.fixture
def sample_context():
    return context.Context(
        data={
            "google_oauth" : {"key": "DAFAFD"},
            "gspread_pandas" : {"key": "DAFAFD"},
            "logging" : {
                "level" : "DEBUG",
                "filename" : "test_access_io.log"
            },
        }
    )

# Example test for read_json
def test_read_json(mocker):
    # Mock dependencies
    mocker.patch('lynguine.access.io.extract_full_filename', return_value="path/to/file.json")
    mocker.patch('lynguine.access.io.read_json_file', return_value=[{'a': 1, 'b': 2}])

    # Test details
    details = {'path': 'path/to/file.json'}

    # Execute the function
    result = io_module.read_json(details)

    # Assertions
    assert isinstance(result, pd.DataFrame)
    assert result.to_dict('records') == [{'a': 1, 'b': 2}]

# Example test for write_json
def test_write_json(mocker):
    mock_write_json_file = mocker.patch('lynguine.access.io.write_json_file')
    mocker.patch('lynguine.access.io.extract_full_filename', return_value="path/to/file.json")

    # Test data and details
    df = pd.DataFrame([{'a': 1, 'b': 2}])
    details = {'path': 'path/to/file.json'}

    # Execute the function
    io_module.write_json(df, details)

    # Assertions
    mock_write_json_file.assert_called_once_with(df.to_dict('records'), "path/to/file.json")


# Test for read_yaml
def test_read_yaml(mocker):
    # Mock dependencies
    mocker.patch('lynguine.access.io.extract_full_filename', return_value="path/to/file.yaml")
    mocker.patch('lynguine.access.io.read_yaml_file', return_value=[{'c': 3, 'd': 4}])

    # Test details
    details = {'path': 'path/to/file.yaml'}

    # Execute the function
    result = io_module.read_yaml(details)

    # Assertions
    assert isinstance(result, pd.DataFrame)
    assert result.to_dict('records') == [{'c': 3, 'd': 4}]


def test_read_yaml_scalar_mapping_single_row(tmp_path):
    """All-scalar YAML maps keep the indexed single-row constants behaviour."""
    path = tmp_path / "scalars.yml"
    path.write_text("github_username: lawrennd\nsite: talks\n", encoding="utf-8")
    details = {"filename": str(path.name), "directory": str(tmp_path), "index": "value"}

    result = read_yaml(details)

    assert list(result.index) == ["value"]
    assert result.loc["value", "github_username"] == "lawrennd"
    assert result.loc["value", "site"] == "talks"


def test_read_yaml_nested_mapping_single_row(tmp_path):
    """Nested Jekyll-like config maps load as one row with cell objects."""
    path = tmp_path / "_config.yml"
    path.write_text(
        "\n".join(
            [
                "title: Talks",
                "github_username: lawrennd",
                "ghub:",
                "  repository: talks",
                "  branch: gh-pages",
                "plugins:",
                "  - jekyll-feed",
                "  - jekyll-seo-tag",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    details = {"filename": path.name, "directory": str(tmp_path)}

    result = read_yaml(details)

    assert len(result) == 1
    row = result.iloc[0]
    assert row["title"] == "Talks"
    assert row["github_username"] == "lawrennd"
    assert row["ghub"] == {"repository": "talks", "branch": "gh-pages"}
    assert row["plugins"] == ["jekyll-feed", "jekyll-seo-tag"]


def test_read_yaml_fields_path_and_liquid_projection(tmp_path):
    """Optional fields can flatten nested paths (path or liquid) into columns."""
    path = tmp_path / "_config.yml"
    path.write_text(
        "\n".join(
            [
                "github_username: lawrennd",
                "ghub:",
                "  repository: talks",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    details = {
        "filename": path.name,
        "directory": str(tmp_path),
        "fields": [
            "github_username",
            {"field": "github_repository", "path": "ghub.repository"},
            {
                "field": "edit_base",
                "liquid": "https://github.com/{{github_username}}/{{ghub.repository}}",
            },
        ],
    }

    result = read_yaml(details)

    assert list(result.index) == ["value"]
    assert result.loc["value", "github_username"] == "lawrennd"
    assert result.loc["value", "github_repository"] == "talks"
    assert (
        result.loc["value", "edit_base"]
        == "https://github.com/lawrennd/talks"
    )
    assert "ghub" not in result.columns


def test_read_yaml_list_of_mappings_unchanged(tmp_path):
    """YAML sequences of mappings remain multi-row tables."""
    path = tmp_path / "table.yml"
    path.write_text(
        "- name: a\n  value: 1\n- name: b\n  value: 2\n",
        encoding="utf-8",
    )
    details = {"filename": path.name, "directory": str(tmp_path)}

    result = read_yaml(details)

    assert len(result) == 2
    assert result.to_dict("records") == [
        {"name": "a", "value": 1},
        {"name": "b", "value": 2},
    ]


def test_read_yaml_rejects_non_tabular_document(tmp_path):
    """Scalar / non-mapping documents raise a clear error."""
    path = tmp_path / "scalar.yml"
    path.write_text("just-a-string\n", encoding="utf-8")
    details = {"filename": path.name, "directory": str(tmp_path)}

    with pytest.raises(ValueError, match="mapping or a sequence"):
        read_yaml(details)


def test_read_yaml_markdown_frontmatter_as_content(tmp_path):
    """A .md YAML store is frontmatter plus body in ``content``."""
    path = tmp_path / "session.md"
    path.write_text(
        "---\nName: workshop_spring-2026_breakout-1_f01\nformat: workshop\n---\n"
        "Speaker 1: The bins overflow every Tuesday.\n",
        encoding="utf-8",
    )
    result = read_yaml({"filename": path.name, "directory": str(tmp_path)})
    row = result.iloc[0]
    assert row["Name"] == "workshop_spring-2026_breakout-1_f01"
    assert row["format"] == "workshop"
    assert "overflow every Tuesday" in row["content"]
    assert "---" not in row["content"]
    assert "contents" not in result.columns


def test_write_yaml_markdown_round_trip_content(tmp_path):
    """Writing type: yaml to .md keeps the body out of the frontmatter."""
    path = tmp_path / "note.md"
    details = {"filename": path.name, "directory": str(tmp_path)}
    frame = pd.DataFrame(
        [
            {
                "Name": "note-1",
                "format": "workshop",
                "content": "Speaker 1: Hello from the body.\n",
            }
        ]
    )
    from lynguine.access.io import write_yaml

    write_yaml(frame, details)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---")
    assert "format: workshop" in text
    assert "Speaker 1: Hello from the body." in text
    loaded = read_yaml(details)
    assert loaded.iloc[0]["content"].strip() == "Speaker 1: Hello from the body."
    assert "content:" not in text.split("---", 2)[1]
    assert "contents:" not in text.split("---", 2)[1]


def test_pop_markdown_body_legacy_contents_and_na():
    from lynguine.access.io import _pop_markdown_body

    meta, body = _pop_markdown_body({"title": "t", "contents": "legacy body"})
    assert meta == {"title": "t"}
    assert body == "legacy body"

    meta, body = _pop_markdown_body({"content": pd.NA, "contents": "ignored"})
    assert "content" not in meta and "contents" not in meta
    assert body == ""


def test_read_yaml_markdown_yaml_error_returns_empty(tmp_path, mocker):
    from lynguine.access.io import _read_yaml_markdown
    import yaml as _yaml

    path = tmp_path / "bad.md"
    path.write_text("---\nbroken: [\n---\n", encoding="utf-8")
    mocker.patch(
        "lynguine.access.io.frontmatter.load",
        side_effect=_yaml.YAMLError("boom"),
    )
    assert _read_yaml_markdown(str(path)) == {}


def test_read_yaml_markdown_preserves_existing_content_key(tmp_path, mocker):
    """If metadata already has ``content``, do not overwrite from the body."""
    from lynguine.access.io import _read_yaml_markdown

    path = tmp_path / "note.md"
    path.write_text("---\ntitle: t\n---\nbody\n", encoding="utf-8")

    class _Post:
        metadata = {"title": "t", "content": "already-in-meta", "contents": "drop"}
        content = "body ignored"

    mocker.patch("lynguine.access.io.frontmatter.load", return_value=_Post())
    data = _read_yaml_markdown(str(path))
    assert data["content"] == "already-in-meta"
    assert "contents" not in data
    assert data["title"] == "t"


def test_read_yaml_markdown_non_dict_metadata(tmp_path, mocker):
    from lynguine.access.io import _read_yaml_markdown

    path = tmp_path / "note.md"
    path.write_text("---\n[]\n---\n", encoding="utf-8")

    class _Post:
        metadata = ["not", "mapping"]
        content = "body"

    mocker.patch("lynguine.access.io.frontmatter.load", return_value=_Post())
    assert _read_yaml_markdown(str(path)) == ["not", "mapping"]


def test_write_yaml_markdown_accepts_legacy_contents(tmp_path):
    from lynguine.access.io import write_yaml_file, read_yaml_file

    path = tmp_path / "legacy.md"
    write_yaml_file({"Name": "n1", "contents": "old field body"}, str(path))
    text = path.read_text(encoding="utf-8")
    assert "contents:" not in text.split("---", 2)[1]
    assert "old field body" in text
    loaded = read_yaml_file(str(path))
    assert loaded["content"].strip() == "old field body"

# Test for write_yaml
def test_write_yaml(mocker):
    mock_write_yaml_file = mocker.patch('lynguine.access.io.write_yaml_file')
    mocker.patch('lynguine.access.io.extract_full_filename', return_value="path/to/file.yaml")

    # Test data and details
    df = pd.DataFrame([{'c': 3, 'd': 4}])
    details = {'path': 'path/to/file.yaml'}

    # Execute the function
    io_module.write_yaml(df, details)

    # Assertions
    mock_write_yaml_file.assert_called_once_with(df.to_dict('records'), "path/to/file.yaml")

# Test for read_markdown
def test_read_markdown(mocker):
    mock_extract_full_filename = mocker.patch('lynguine.access.io.extract_full_filename', return_value='test.md')
    mock_read_markdown_file = mocker.patch('lynguine.access.io.read_markdown_file', return_value={'key': 'value'})

    details = {'filename': 'test.md'}
    result = lynguine.access.io.read_markdown(details)

    assert isinstance(result, pd.DataFrame)
    assert result.to_dict('records')[0] == {'key': 'value'}
    mock_extract_full_filename.assert_called_once_with(details)
    mock_read_markdown_file.assert_called_once_with('test.md')

    
# Test for read_bibtex
def test_read_bibtex(mocker):
    # Mock dependencies
    mocker.patch('lynguine.access.io.extract_full_filename', return_value="path/to/file.bib")
    mock_read_bibtex_file = mocker.patch('lynguine.access.io.read_bibtex_file', return_value=[{'author': 'Doe', 'year': 2020, 'title': 'Sample'}])

    # Test details
    details = {
        'directory': 'path/to/',
        'filename' : 'file.bib',
    }

    # Execute the function
    result, details = io_module.read_bibtex(details)

    assert isinstance(result, pd.DataFrame)
    assert result.to_dict('records') == [{'author': 'Doe', 'year': 2020, 'title': 'Sample'}]
    mock_read_bibtex_file.assert_called_once_with('path/to/file.bib')

# Test for write_bibtex
def test_write_bibtex(mocker):
    mock_write_bibtex_file = mocker.patch('lynguine.access.io.write_bibtex_file')
    mocker.patch('lynguine.access.io.extract_full_filename', return_value="path/to/file.bib")

    # Test data and details
    df = pd.DataFrame([{'author': 'Doe', 'year': 2020, 'title': 'Sample'}])
    details = {'path': 'path/to/file.bib'}

    # Execute the function
    io_module.write_bibtex(df, details)

    # Assertions
    mock_write_bibtex_file.assert_called_once_with(df.to_dict('records'), "path/to/file.bib")

# Test for read_directory
def test_read_directory(mocker):
    # Mock dependencies
    mocker.patch('os.path.expandvars', side_effect=lambda x: x)
    mocker.patch('glob.glob', return_value=['file1.txt', 'file2.txt'])
    mocker.patch('re.match', return_value=True)
    mocker.patch('lynguine.access.io.read_files', return_value=pd.DataFrame([{'data': 'content'}]))

    details = {'source': [{'directory': 'test_dir', 'glob': '*.txt'}],
               'store_fields' : {'sourceRoot': 'sourceRoot', 'sourceDirectory': 'sourceDirectory', 'sourceFilename': 'sourceFilename'},
               }
    filereader = lambda x: {'file': x}

    result = io_module.read_directory(details, filereader)

    # Assertions
    assert isinstance(result, pd.DataFrame)
    assert not result.empty

# Test for read_list
def test_read_list(mocker):
    # Mock read_files function
    mocker.patch('lynguine.access.io.read_files', return_value=pd.DataFrame([{'data': 'content'}]))

    filelist = ['file1.txt', 'file2.txt']

    result = io_module.read_list(filelist)

    # Assertions
    assert isinstance(result, pd.DataFrame)
    assert not result.empty

# Test for read_data with type="list"
def test_read_data_with_list_type(mocker):
    # Mock read_files function
    mock_read_files = mocker.patch('lynguine.access.io.read_files', return_value=pd.DataFrame([{'data': 'content'}]))

    # Test without base_directory
    details = {
        'type': 'list',
        'filename': ['file1.md', 'file2.md']
    }

    result = io_module.read_data(details)

    # Assertions
    assert isinstance(result, tuple)
    df, returned_details = result
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    mock_read_files.assert_called_once_with(['file1.md', 'file2.md'])

# Test for read_data with type="list" and base_directory
def test_read_data_with_list_type_and_base_directory(mocker):
    # Mock read_files function
    mock_read_files = mocker.patch('lynguine.access.io.read_files', return_value=pd.DataFrame([{'data': 'content'}]))

    # Test with base_directory
    details = {
        'type': 'list',
        'filename': ['file1.md', 'file2.md'],
        'base_directory': '/tmp/data'
    }

    result = io_module.read_data(details)

    # Assertions
    assert isinstance(result, tuple)
    df, returned_details = result
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    # Verify that filelist was constructed with full paths
    mock_read_files.assert_called_once_with(['/tmp/data/file1.md', '/tmp/data/file2.md'])

# Test for read_files
def test_read_files(mocker):
    # Mock dependencies
    mocker.patch('os.path.exists', return_value=True)
    mocker.patch('lynguine.access.io.default_file_reader', return_value=lambda x: {'file': x})

    filelist = ['file1.txt', 'file2.txt']

    result = io_module.read_files(filelist)

    # Assertions
    assert isinstance(result, pd.DataFrame)
    assert len(result) == len(filelist)
    assert all(f in result['sourceFile'].values for f in filelist)


def test_read_files_extracts_file_type(mocker):
    """
    Test that read_files properly extracts file type from filename
    and passes it to default_file_reader (not the full filename).
    
    This test ensures the bug where full filename was passed to
    default_file_reader is caught.
    """
    # Mock dependencies
    mocker.patch('os.path.exists', return_value=True)
    
    # Mock extract_file_type to return 'markdown' for .md files
    mock_extract_type = mocker.patch('lynguine.access.io.extract_file_type', return_value='markdown')
    
    # Mock the default_file_reader to verify it receives the type, not filename
    mock_default_reader = mocker.patch('lynguine.access.io.default_file_reader')
    # Use side_effect to return a NEW dict each time (avoid reusing same dict object)
    mock_reader_func = mocker.MagicMock(side_effect=lambda x: {'content': 'test'})
    mock_default_reader.return_value = mock_reader_func
    
    filelist = ['/path/to/file1.md', '/path/to/file2.md']
    
    result = io_module.read_files(filelist)
    
    # Verify extract_file_type was called with filenames
    assert mock_extract_type.call_count == 2
    mock_extract_type.assert_any_call('/path/to/file1.md')
    mock_extract_type.assert_any_call('/path/to/file2.md')
    
    # Verify default_file_reader was called with the type 'markdown', not the filename
    assert mock_default_reader.call_count == 2
    mock_default_reader.assert_called_with('markdown')
    # Should NOT be called with full filename like '/path/to/file1.md'
    
    # Verify the reader function was called with the actual filenames
    assert mock_reader_func.call_count == 2
    mock_reader_func.assert_any_call('/path/to/file1.md')
    mock_reader_func.assert_any_call('/path/to/file2.md')
    
    # Verify result is a DataFrame
    assert isinstance(result, pd.DataFrame)
    assert len(result) == len(filelist)


# Test for write_directory
def test_write_directory(mocker):
    # Mock dependencies
    mocker.patch('os.path.expandvars', side_effect=lambda x: x)
    mocker.patch('os.path.exists', return_value=False)
    mocker.patch('os.makedirs')
    mock_filewriter = mocker.patch('lynguine.access.io.write_json_file', side_effect=lambda data, filename, **args: None)

    df = pd.DataFrame([{'filename': 'file1.json', 'root': '/path', 'directory': '/to', 'data': 'content1'},
                       {'filename': 'file2.json', 'root': '/path', 'directory': '/to', 'data': 'content2'}])
    details = {'store_fields': {'filename': 'filename', 'directory': 'directory', 'root': 'root'}}

    io_module.write_directory(df, details)

    # Assertions
    assert mock_filewriter.call_count == len(df)

# Test for read_json_file
def test_read_json_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open(read_data='{"key": "value"}'))
    mocker.patch('json.load', return_value={'key': 'value'})

    result = io_module.read_json_file("test.json")

    assert result == {'key': 'value'}
    mock_open.assert_called_once_with("test.json", "r")

# Test for write_json_file
def test_write_json_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())
    mocker.patch('json.dump')

    io_module.write_json_file({'key': 'value'}, "test.json")

    mock_open.assert_called_once_with("test.json", "w")

# Test for default_file_reader
def test_default_file_reader():
    assert io_module.default_file_reader("markdown") == io_module.read_markdown_file
    assert io_module.default_file_reader("yaml") == io_module.read_yaml_file
    assert io_module.default_file_reader("json") == io_module.read_json_file
    assert io_module.default_file_reader("bibtex") == io_module.read_bibtex_file
    assert io_module.default_file_reader("docx") == io_module.read_docx_file
    with pytest.raises(ValueError):
        io_module.default_file_reader("unknown")

# Test for default_file_writer
def test_default_file_writer():
    assert io_module.default_file_writer("markdown") == io_module.write_markdown_file
    assert io_module.default_file_writer("yaml") == io_module.write_yaml_file
    assert io_module.default_file_writer("json") == io_module.write_json_file
    assert io_module.default_file_writer("bibtex") == io_module.write_bibtex_file
    assert io_module.default_file_writer("docx") == io_module.write_docx_file
    with pytest.raises(ValueError):
        io_module.default_file_writer("unknown")
        
# test for read_file
def test_read_file(mocker):
    mocker.patch('lynguine.access.io.extract_file_type', return_value='yaml')
    mocker.patch('lynguine.access.io.read_yaml_file', return_value={'key': 'value'})

    result = io_module.read_file("test.yaml")

    assert result == {'key': 'value'}

# test for read_yaml_file
def test_read_yaml_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open(read_data='key: value'))
    mocker.patch('yaml.safe_load', return_value={'key': 'value'})

    result = io_module.read_yaml_file("test.yaml")

    assert result == {'key': 'value'}
    mock_open.assert_called_once_with("test.yaml", "r")


# test for write_yaml_file
def test_write_yaml_file_opens_and_dumps_once(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())
    yaml_dump = mocker.patch('yaml.dump')

    io_module.write_yaml_file({'key': 'value'}, "test.yaml")

    mock_open.assert_called_once_with("test.yaml", "w")
    yaml_dump.assert_called_once()

# test for read_bibtex_file
def test_read_bibtex_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open(read_data='@article{key, title={Title}}'))
    bibdata = bp.bibdatabase.BibDatabase()
    bibdata.entries = {'entries': [{'ID': 'key', 'ENTRYTYPE' : 'article', 'title': 'Title'}]}
    moker_bibtexparser_load = mocker.patch('bibtexparser.load', return_value=bibdata)

    result = io_module.read_bibtex_file("test.bib")

    assert result == {'entries': [{'ID': 'key', 'ENTRYTYPE' : 'article', 'title': 'Title'}]}
    mock_open.assert_called_once_with("test.bib", "r")

# test for write_bibtex_file
def test_write_bibtex_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())
    mock_bibtexparser_dump = mocker.patch('bibtexparser.dump')

    io_module.write_bibtex_file([{'ID': 'key', 'ENTRYTYPE' : 'article', 'title': 'Title'}], "test.bib")

    mock_open.assert_called_once_with("test.bib", "w")
    mock_bibtexparser_dump.assert_called_once()

# test for write_yaml_file
def test_write_yaml_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())
    mock_yaml_dump = mocker.patch('yaml.dump')

    data = {'key': 'value'}
    filename = "test.yaml"
    io_module.write_yaml_file(data, filename)

    mock_open.assert_called_once_with(filename, "w")
    mock_yaml_dump.assert_called_once()
    # Verify LynguineSafeDumper (custom dumper) is used
    call_kwargs = mock_yaml_dump.call_args[1]
    dumper_class = call_kwargs['Dumper']
    # Check it's our custom dumper (subclass of SafeDumper)
    assert issubclass(dumper_class, yaml.SafeDumper)
    assert dumper_class.__name__ == 'LynguineSafeDumper'

# test for write_yaml_file with multiline strings
def test_write_yaml_file_multiline_strings(tmp_path):
    """Test that multiline strings use block scalar format."""
    test_file = tmp_path / "test_multiline.yaml"
    
    data = {
        'simple': 'Hello',
        'multiline': 'Line 1\nLine 2\nLine 3',
        'unicode': 'Hello 世界 🌍',
        'unicode_multiline': 'Unicode text:\n世界\n🌍',
    }
    
    io_module.write_yaml_file(data, str(test_file))
    
    # Read back the file content as text to check formatting
    with open(test_file, 'r') as f:
        content = f.read()
    
    # Multiline strings should use block scalar (|- or |)
    assert 'multiline: |-' in content or 'multiline: |' in content
    # Single line strings should not use block scalar
    assert 'simple: Hello' in content or 'simple: |-' not in content
    # Unicode should be preserved
    assert '世界' in content
    assert '🌍' in content

def test_yaml_prep_leading_zero_hex_string_survives():
    """Strings such as sha256 digests starting with "08" must not be parsed as dtypes.

    Under pandas 3, ``is_datetime64_dtype("08f3…")`` raises SyntaxError.
    """
    sha = "08f3a9" + "0" * 58
    when = pd.Timestamp("2026-12-21 09:30:00")
    out = io_module.yaml_prep({"sha256": sha, "code": "08", "when": when})
    assert out["sha256"] == sha
    assert out["code"] == "08"
    assert out["when"] == "2026-12-21 09:30:00.000000"


def test_write_yaml_file_leading_zero_hex_string(tmp_path):
    """write_yaml_file round-trips a sha256 that starts with "08"."""
    test_file = tmp_path / "sha.yaml"
    sha = "08f3a9" + "0" * 58
    io_module.write_yaml_file({"sha256": sha}, str(test_file))
    with open(test_file) as f:
        assert yaml.safe_load(f)["sha256"] == sha

@pytest.mark.parametrize(
    "control",
    [
        "\x08",  # BS
        "\x7f",  # DEL
        "\x00",  # NUL
        "\r",    # CR
        "\x80",  # C1
        "\x85",  # NEL, a C1 line break
        "\x9f",  # last C1
    ],
)
def test_write_yaml_file_multiline_control_characters_round_trip(tmp_path, control):
    """Multiline strings with YAML-illegal controls must dump loadably.

    Forcing ``|`` writes the control raw. Reload then fails, and
    ``read_yaml_file`` currently swallows that error as ``{}``.
    """
    test_file = tmp_path / "control.yaml"
    original = f"Question: hi\nAnswer: hello{control}world"
    io_module.write_yaml_file({"t": original}, str(test_file))

    raw = test_file.read_bytes()
    assert control.encode("utf-8") not in raw

    loaded_direct = yaml.safe_load(test_file.read_text(encoding="utf-8"))
    assert loaded_direct["t"] == original

    loaded = io_module.read_yaml_file(str(test_file))
    assert loaded["t"] == original


def test_write_yaml_file_clean_multiline_keeps_block_style(tmp_path):
    test_file = tmp_path / "clean.yaml"
    io_module.write_yaml_file({"t": "Line 1\nLine 2\nLine 3"}, str(test_file))
    content = test_file.read_text(encoding="utf-8")
    assert "t: |-" in content or content.startswith("t: |\n")
    assert io_module.read_yaml_file(str(test_file))["t"] == "Line 1\nLine 2\nLine 3"


def test_write_yaml_file_multiline_legal_specials_keep_block_style(tmp_path):
    """Tabs, trailing spaces, NBSP, and U+2028 still dump as block scalars."""
    cases = {
        "tabs": ("a\n\tb\nc", "t: |-\n  a\n  \tb\n  c\n"),
        "trailing": ("a \nb", "t: |-\n  a \n  b\n"),
        "nbsp": ("a\n\u00a0b", "t: |-\n  a\n  \u00a0b\n"),
        "ls": ("a\n\u2028b", "t: |-\n  a\n\u2028  b\n"),
    }
    for name, (original, expected_dump) in cases.items():
        test_file = tmp_path / f"{name}.yaml"
        io_module.write_yaml_file({"t": original}, str(test_file))
        content = test_file.read_text(encoding="utf-8")
        assert content == expected_dump
        assert io_module.read_yaml_file(str(test_file))["t"] == original


def test_write_yaml_file_single_line_backspace_quoted(tmp_path):
    """A single-line U+0008 still round-trips through the quoted escaped form."""
    test_file = tmp_path / "single_bs.yaml"
    original = "hello\bworld"
    io_module.write_yaml_file({"t": original}, str(test_file))
    content = test_file.read_text(encoding="utf-8")
    assert content == 't: "hello\\bworld"\n'
    assert io_module.read_yaml_file(str(test_file))["t"] == original


# test for write_yaml_file with special characters
def test_write_yaml_file_special_characters(tmp_path):
    """Test that special characters are handled correctly."""
    test_file = tmp_path / "test_special.yaml"
    
    data = {
        'tabs': 'Col1\tCol2\tCol3',
        'quotes': 'He said "Hello"',
        'backslash': 'Path\\to\\file',
        'mixed': 'Text:\n- Item 1\n- Item 2',
    }
    
    io_module.write_yaml_file(data, str(test_file))
    
    # Read back and parse to verify round-trip
    result = io_module.read_yaml_file(str(test_file))
    
    # Verify data integrity
    assert result['tabs'] == 'Col1\tCol2\tCol3'
    assert result['quotes'] == 'He said "Hello"'
    assert result['backslash'] == 'Path\\to\\file'
    assert result['mixed'] == 'Text:\n- Item 1\n- Item 2'

# test for write_yaml_file unicode preservation
def test_write_yaml_file_unicode_preservation(tmp_path):
    """Test that unicode characters are preserved correctly."""
    test_file = tmp_path / "test_unicode.yaml"
    
    data = {
        'chinese': '你好世界',
        'emoji': '🎉🌟💖',
        'mixed': 'Hello 世界! 🌍',
        'multiline_unicode': '第一行\n第二行\n第三行',
    }
    
    io_module.write_yaml_file(data, str(test_file))
    
    # Read back and verify
    result = io_module.read_yaml_file(str(test_file))
    
    assert result['chinese'] == '你好世界'
    assert result['emoji'] == '🎉🌟💖'
    assert result['mixed'] == 'Hello 世界! 🌍'
    assert result['multiline_unicode'] == '第一行\n第二行\n第三行'

# test for read_yaml_file
def test_read_yaml_meta_file(mocker):
    mocker.patch('os.path.exists', return_value=True)
    mock_read_yaml = mocker.patch('lynguine.access.io.read_yaml_file', return_value={'meta': 'data'})

    filename = "test"
    result = io_module.read_yaml_meta_file(filename)

    assert result == {'meta': 'data'}
    mock_read_yaml.assert_called_once_with("test.yml")

# test for write_yaml_meata_file
def test_write_yaml_meta_file(mocker):
    mock_write_yaml = mocker.patch('lynguine.access.io.write_yaml_file')

    data = {'meta': 'data'}
    filename = "test"
    io_module.write_yaml_meta_file(data, filename)

    mock_write_yaml.assert_called_once_with(data, "test.yml")

# test for read_markdown_file
def test_read_markdown_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open(read_data='---\nkey: value\n---\ncontent'))
    mock_frontmatter_load = mocker.patch('frontmatter.load', return_value=type('Post', (object,), {'metadata': {'key': 'value'}, 'content': 'content'}))

    filename = "test.md"
    result = io_module.read_markdown_file(filename)

    assert result["key"] == "value"
    assert result["content"] == "content"
    assert "contents" not in result
    mock_open.assert_called_once_with(filename, "r")
    mock_frontmatter_load.assert_called_once()

# test for read_docx_file
def test_read_docx_file(tmpdir,mocker):
    mocker.patch('tempfile.gettempdir', return_value=tmpdir)
    mocker.patch('pypandoc.convert_file')
    mock_read_markdown = mocker.patch('lynguine.access.io.read_markdown_file', return_value={'key': 'value'})

    filename = "test.docx"
    result = io_module.read_docx_file(filename)

    assert result == {'key': 'value'}
    mock_read_markdown.assert_called_once_with(os.path.join(tmpdir, 'tmp.md'), True)

# test for read_talk_file
def test_read_talk_file(mocker):
    mock_read_markdown = mocker.patch('lynguine.access.io.read_markdown_file', return_value={'key': 'value'})
    mock_remove_nan = mocker.patch('lynguine.access.io.remove_nan', return_value={'key': 'value'})

    filename = "talk.md"
    result = io_module.read_talk_file(filename)

    assert result == {'key': 'value'}
    mock_read_markdown.assert_called_once_with(filename, True)
    mock_remove_nan.assert_called_once_with({'key': 'value'})

# test for read_talk_include_file
def test_read_talk_include_file(mocker):
    mock_read_markdown = mocker.patch('lynguine.access.io.read_markdown_file', return_value={'key': 'value', 'nan_field': np.nan})
    mock_remove_nan = mocker.patch('lynguine.access.io.remove_nan', return_value={'key': 'value'})

    filename = "talk_include.md"
    result = io_module.read_talk_include_file(filename)

    assert result == {'key': 'value'}
    mock_read_markdown.assert_called_once_with(filename, True)
    mock_remove_nan.assert_called_once_with({'key': 'value', 'nan_field': np.nan})

# test for test_write_url_file
def test_write_url_file():
    data = {}
    filename = "url.txt"
    content = "http://example.com"

    with pytest.raises(NotImplementedError):
        io_module.write_url_file(data, filename, content)
    
# test for write_markdown_file
def test_write_markdown_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())

    data = {'key': 'value', 'content': '# Markdown Content'}
    filename = "test.md"
    io_module.write_markdown_file(data, filename)

    # Version-safe path: dumps → utf-8 bytes → binary write
    mock_open.assert_called_once_with(filename, "wb")
    handle = mock_open()
    handle.write.assert_called_with(b'---\nkey: value\n---\n\n# Markdown Content')

# test for create_document_content
def test_create_document_content():

    # Test Case 1: All parameters provided
    kwargs_1 = {
        'filename': 'document.md',
        'directory': '/path/to',
        'content': 'Sample content',
        'additional': 'extra data'
    }
    result_1 = io_module.create_document_content(**kwargs_1)
    assert result_1 == ({'additional': 'extra data'}, '/path/to/document.md', 'Sample content')

    # Test Case 2: Missing 'content'
    kwargs_2 = {
        'filename': 'document.md',
        'directory': '/path/to',
        'additional': 'extra data'
    }
    result_2 = io_module.create_document_content(**kwargs_2)
    assert result_2 == ({'additional': 'extra data'}, '/path/to/document.md', '')

    # Test Case 3: Only 'content' provided
    kwargs_3 = {'content': 'Sample content'}
    with pytest.raises(ValueError):
        result_3 = io_module.create_document_content(**kwargs_3)

    
# test for create_letter 
def test_create_letter(mocker):
    mock_create_document_content = mocker.patch('lynguine.access.io.create_document_content', return_value=('data', 'filename.md', 'content'))
    mock_write_letter_file = mocker.patch('lynguine.access.io.write_letter_file')

    io_module.create_letter()

    mock_create_document_content.assert_called_once()
    mock_write_letter_file.assert_called_once_with(data='data', filename='filename.md', content='content')

# test for write_letter_file
def test_write_letter_file(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())
    mock_frontmatter_dumps = mocker.patch(
        'frontmatter.dumps', return_value='---\nkey: value\n---\n\nLetter content'
    )

    data = {'key': 'value', 'content': 'Letter content'}
    filename = "letter.md"
    io_module.write_letter_file(data, filename, 'content')

    mock_open.assert_called_once_with(filename, "wb")
    mock_frontmatter_dumps.assert_called_once()
    handle = mock_open()
    handle.write.assert_called_with(b'---\nkey: value\n---\n\nLetter content')

# test for write_formlink 
def test_write_formlink(mocker):
    mock_write_url_file = mocker.patch('lynguine.access.io.write_url_file')

    data = {'key': 'value'}
    filename = "formlink.txt"
    content = "http://example.com/form"
    io_module.write_formlink(data, filename, content)

    mock_write_url_file.assert_called_once_with(data, filename, content, True)

# test for write_docx_file
def test_write_docx_file(tmpdir, mocker):
    mocker.patch('tempfile.gettempdir', return_value=tmpdir)
    mock_write_markdown_file = mocker.patch('lynguine.access.io.write_markdown_file')
    mocker.patch('pypandoc.convert_file')

    data = {'key': 'value'}
    filename = "document.docx"
    content = "Content"
    io_module.write_docx_file(data, filename, content)

    tmpfile = os.path.join(tmpdir, 'tmp.md')
    mock_write_markdown_file.assert_called_once_with(data, tmpfile, content, True)

# test for write_tex_file
def test_write_tex_file(tmpdir, mocker):
    mocker.patch('tempfile.gettempdir', return_value=tmpdir)
    mock_write_markdown_file = mocker.patch('lynguine.access.io.write_markdown_file')
    mocker.patch('pypandoc.convert_file')

    data = {'key': 'value'}
    filename = "document.tex"
    content = "Content"
    io_module.write_tex_file(data, filename, content)

    tmpfile = os.path.join(tmpdir, 'tmp.md')
    mock_write_markdown_file.assert_called_once_with(data, tmpfile, content, True)

# test for read_csv
def test_read_csv(mocker):
    mock_read_csv = mocker.patch('pandas.read_csv', return_value=pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]}))
    mocker.patch('lynguine.access.io.extract_dtypes', return_value={'col1': 'int'})
    mocker.patch('lynguine.access.io.extract_full_filename', return_value='test.csv')

    details = {'header': 0, 'delimiter': ',', 'quotechar': '"'}
    result = io_module.read_csv(details)

    assert isinstance(result, pd.DataFrame)
    mock_read_csv.assert_called_once_with('test.csv', dtype={'col1': 'int'}, header=0, delimiter=',', quotechar='"')

# test for read_excel
def test_read_excel(mocker):
    mock_read_excel = mocker.patch('pandas.read_excel', return_value=pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]}))
    mocker.patch('lynguine.access.io.extract_dtypes', return_value={'col1': 'int'})
    mocker.patch('lynguine.access.io.extract_full_filename', return_value='test.xlsx')

    details = {'header': 0, 'sheet': 'Sheet1'}
    result = io_module.read_excel(details)

    assert isinstance(result, pd.DataFrame)
    mock_read_excel.assert_called_once_with('test.xlsx', sheet_name='Sheet1', dtype={'col1': 'int'}, header=0)

# Tests for read_local
def test_read_local_valid_dict():
    details = {'data': [{'a': 1, 'b': 2}], 'index': [0]}
    df = read_local(details)
    assert isinstance(df, pd.DataFrame)
    assert df.index.name == 'index'
    assert list(df.columns) == ['a', 'b']

def test_read_local_invalid_input(mocker):
    log_mock = mocker.patch('lynguine.access.io.log')
    with pytest.raises(ValueError):
        read_local(['not', 'a', 'dict'])
    log_mock.error.assert_called_once()

def test_read_local_missing_keys(mocker):
    log_mock = mocker.patch('lynguine.access.io.log')
    with pytest.raises(ValueError):
        read_local({'values': [{'a': 1, 'b': 2}]})  # 'data' key is missing
    log_mock.error.assert_called_once()

def test_read_local_default_index_name():
    details = {'data': [{'a': 1, 'b': 2}], 'index': [0]}
    df = read_local(details)
    assert df.index.name == 'index'

def test_read_local_error_logging(mocker):
    log_mock = mocker.patch('lynguine.access.io.log')
    with pytest.raises(ValueError):
        read_local({'wrong_key': 'value'})
    log_mock.error.assert_called_once()


# Mock read_data function for testing
def mock_read_data_hstack(specs):
    # This function should return different DataFrames based on specs
    # For testing purposes, let's return simple DataFrames
    if specs.get('type') == 'source1':
        return pd.DataFrame({'A': [1, 2], 'B': [3, 4]}), {}
    elif specs.get('type') == 'source2':
        return pd.DataFrame({'B': [5, 6], 'C': [7, 8]}), {}
    # Add more conditions as needed for testing
    return pd.DataFrame()

@pytest.fixture
def mock_read_data_fixture(mocker):
    mocker.patch('lynguine.access.io.read_data', side_effect=mock_read_data_hstack)

def test_read_hstack_basic_join(mock_read_data_fixture):
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1'},
            {'type': 'source2', 'how': 'inner'}
        ]
    }
    result = lynguine.access.io.read_hstack(details)
    expected_columns = ['A', 'B', 'C']
    assert all(column in result.columns for column in expected_columns)
    assert len(result) == 2  # Check the number of rows

def test_read_hstack_basic_merge_b(mock_read_data_fixture):
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1'},
            {'type': 'source2', 'on' : "B", 'how': 'inner'}
        ]
    }
    result = lynguine.access.io.read_hstack(details)
    expected_columns = ['A', 'B', 'C']
    assert all(column in result.columns for column in expected_columns)
    assert len(result) == 0  # Check the number of rows (join on B leads to nothing with inner)
    
def test_read_hstack_with_defaults(mock_read_data_fixture):
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1'},
            {'type': 'source2'}  # Rely on default join parameters
        ]
    }
    result = lynguine.access.io.read_hstack(details)
    expected_columns = ['A', 'B', 'B_right', 'C']
    assert all(column in result.columns for column in expected_columns)

def test_read_hstack_with_default_suffixes(mock_read_data_fixture):
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1'},
            {'type': 'source2'}
        ]
    }
    result = lynguine.access.io.read_hstack(details)
    expected_columns = ['A', 'B', 'B_right', 'C']
    assert all(column in result.columns for column in expected_columns)

def test_read_hstack_with_suffixes(mock_read_data_fixture):
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1'},
            {'type': 'source2', 'lsuffix': '_lefty', 'rsuffix': '_righty'}
        ]
    }
    result = lynguine.access.io.read_hstack(details)
    expected_columns = ['A', 'B_lefty', 'B_righty', 'C']
    assert all(column in result.columns for column in expected_columns)


def test_read_hstack_drops_repeated_rsuffix_collisions(mocker):
    """Third join must not recreate an existing col_right (pandas MergeError)."""
    frames = {
        'source1': pd.DataFrame({'crsid': ['a', 'b'], 'A': [1, 2]}),
        'source2': pd.DataFrame({'crsid': ['a', 'b'], 'B': [3, 4]}),
        'source3': pd.DataFrame({'crsid': ['a', 'b'], 'C': [5, 6]}),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1'},
            {'type': 'source2'},
            {'type': 'source3'},
        ],
    }
    result = lynguine.access.io.read_hstack(details)
    assert 'crsid' in result.columns
    assert 'crsid_right' in result.columns
    assert 'A' in result.columns
    assert 'B' in result.columns
    assert 'C' in result.columns
    # Third crsid dropped rather than creating a duplicate crsid_right.
    assert list(result.columns).count('crsid_right') == 1


def test_read_hstack_merge_drops_repeated_rsuffix_collisions(mocker):
    """Three-way merge on a key: later overlapping non-key columns are dropped."""
    frames = {
        'source1': pd.DataFrame({'crsid': ['a', 'b'], 'name': ['Ada', 'Bob']}),
        'source2': pd.DataFrame({'crsid': ['a', 'b'], 'name': ['A', 'B']}),
        'source3': pd.DataFrame({'crsid': ['a', 'b'], 'name': ['X', 'Y']}),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'source1', 'on': 'crsid'},
            {'type': 'source2', 'on': 'crsid'},
            {'type': 'source3', 'on': 'crsid'},
        ],
    }
    result = lynguine.access.io.read_hstack(details)
    assert list(result.columns) == ['crsid', 'name', 'name_right']
    assert list(result['name']) == ['Ada', 'Bob']
    assert list(result['name_right']) == ['A', 'B']


def test_read_hstack_case_sensitive_default_no_match(mocker):
    """Without normalize, mixed-case join keys do not match (pandas default)."""
    frames = {
        'roster': pd.DataFrame({'crsid': ['abc123', 'xyz99'], 'name': ['L', 'B']}),
        'subs': pd.DataFrame({'crsid': ['ABC123', 'XYZ99'], 'score': [1, 2]}),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'roster', 'on': 'crsid'},
            {'type': 'subs', 'on': 'crsid', 'how': 'left'},
        ],
    }
    result = lynguine.access.io.read_hstack(details)
    assert list(result['crsid']) == ['abc123', 'xyz99']
    assert result['score'].isna().all()


def test_read_hstack_normalize_casefold_merge_matches(mocker):
    """normalize: casefold matches mixed-case keys and keeps left orthography."""
    frames = {
        'roster': pd.DataFrame({'crsid': ['abc123', 'xyz99'], 'name': ['L', 'B']}),
        'subs': pd.DataFrame({'crsid': ['ABC123', 'XYZ99'], 'score': [1, 2]}),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'roster', 'on': 'crsid'},
            {
                'type': 'subs',
                'on': 'crsid',
                'how': 'left',
                'normalize': 'casefold',
            },
        ],
    }
    result = lynguine.access.io.read_hstack(details)
    assert list(result['crsid']) == ['abc123', 'xyz99']
    assert list(result['score']) == [1, 2]


def test_read_hstack_normalize_casefold_index_join(mocker):
    """Index-join path: casefold match with left index orthography preserved."""
    frames = {
        'roster': pd.DataFrame(
            {'crsid': ['abc123', 'xyz99'], 'name': ['L', 'B']}
        ),
        'subs': pd.DataFrame(
            {'crsid': ['ABC123', 'XYZ99'], 'score': [1, 2]}
        ),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'index': 'crsid',
        'specifications': [
            {'type': 'roster'},
            {
                'type': 'subs',
                'index': 'crsid',
                'how': 'left',
                'normalize': 'casefold',
            },
        ],
    }
    result = lynguine.access.io.read_hstack(details)
    assert list(result['crsid']) == ['abc123', 'xyz99']
    assert list(result['score']) == [1, 2]


def test_read_hstack_normalize_casefold_collision_raises(mocker):
    """Distinct left keys that casefold together raise (no silent first-wins)."""
    frames = {
        'roster': pd.DataFrame({'crsid': ['Ab', 'aB'], 'name': ['1', '2']}),
        'subs': pd.DataFrame({'crsid': ['ab'], 'score': [9]}),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'roster', 'on': 'crsid'},
            {
                'type': 'subs',
                'on': 'crsid',
                'how': 'left',
                'normalize': 'casefold',
            },
        ],
    }
    with pytest.raises(ValueError, match="casefold collision"):
        lynguine.access.io.read_hstack(details)


def test_read_hstack_normalize_unknown_raises(mocker):
    frames = {
        'roster': pd.DataFrame({'crsid': ['a'], 'name': ['L']}),
        'subs': pd.DataFrame({'crsid': ['a'], 'score': [1]}),
    }

    def read_data_side_effect(specs):
        return frames[specs['type']].copy(), {}

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)
    details = {
        'type': 'hstack',
        'specifications': [
            {'type': 'roster', 'on': 'crsid'},
            {'type': 'subs', 'on': 'crsid', 'normalize': 'lower'},
        ],
    }
    with pytest.raises(ValueError, match="Unknown normalize"):
        lynguine.access.io.read_hstack(details)


def test_read_hstack_no_specifications():
    details = {
        'type': 'hstack',
        'specifications': []
    }
    with pytest.raises(ValueError):
        lynguine.access.io.read_hstack(details)

def test_read_hstack_wrong_type():
    details = {
        'type': 'vstack',  # Incorrect type for testing
        'specifications': [{'type': 'source1'}]
    }
    with pytest.raises(ValueError):
        lynguine.access.io.read_hstack(details)


@pytest.fixture
def mock_read_data_vstack(mocker):
    def read_data_side_effect(specs):
        if specs.get('type') == 'source1':
            return pd.DataFrame({'A': [1, 2]}), {}
        elif specs.get('type') == 'source2':
            return pd.DataFrame({'A': [3, 4]}), {}
        return pd.DataFrame()

    mocker.patch('lynguine.access.io.read_data', side_effect=read_data_side_effect)

def test_read_vstack_basic(mock_read_data_vstack):
    details = {
        'type': 'vstack',
        'specifications': [{'type': 'source1'}, {'type': 'source2'}]
    }
    result = lynguine.access.io.read_vstack(details)
    assert len(result) == 4
    assert list(result['A']) == [1, 2, 3, 4]

def test_read_vstack_with_index_reset(mock_read_data_vstack):
    details = {
        'type': 'vstack',
        'specifications': [{'type': 'source1'}, {'type': 'source2'}],
        'reset_index': True
    }
    result = lynguine.access.io.read_vstack(details)
    assert result.index.equals(pd.Index([0, 1, 2, 3]))

def test_read_vstack_no_specifications():
    details = {'type': 'vstack', 'specifications': []}
    with pytest.raises(ValueError):
        lynguine.access.io.read_vstack(details)

def test_read_vstack_wrong_type():
    details = {'type': 'hstack', 'specifications': [{'type': 'source1'}]}
    with pytest.raises(ValueError):
        lynguine.access.io.read_vstack(details)


@pytest.fixture
def valid_details():
    return {
        'nrows': 5,
        'cols': {
            'col1': 'familyName',
            'col2': 'givenName',
            'col3': 'address',
        }
    }

@pytest.fixture
def valid_details_list():
    # Return the cols as a list instead of a dict
    return {
        'nrows': 5,
        'cols' : ['familyName', 'givenName', 'address']
    }

@pytest.fixture
def mock_generate(mocker):
    mocker.patch.object(lynguine.util.fake.Generate, 'familyName', return_value='Ogedegbe')
    mocker.patch.object(lynguine.util.fake.Generate, 'givenName', return_value='Henrietta')
    mocker.patch.object(lynguine.util.fake.Generate, 'address', return_value='123 Main St')

# test for read_fake with cols input as list
def test_read_fake_with_valid_list_input(mock_generate, valid_details_list):
    df = read_fake(valid_details_list)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (5, 3)  # 5 rows and 3 columns
    assert all(col in df.columns for col in valid_details_list['cols'])

def test_read_fake_invalid_list(mock_generate):
    with pytest.raises(ValueError):
        read_fake({'nrows': 10, 'cols': ["not_a_valid_generate_attribute"]})

# test for read_fake with cols input as dict
def test_read_fake_with_valid_input(mock_generate, valid_details):
    df = read_fake(valid_details)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (5, 3)  # 5 rows and 3 columns
    assert all(col in df.columns for col in valid_details['cols'])
    
def test_read_fake_with_non_dict_input(mock_generate):
    with pytest.raises(ValueError):
        read_fake(['not', 'a', 'dict'])

def test_read_fake_missing_required_keys(mock_generate):
    with pytest.raises(ValueError):
        read_fake({'nrows': 5})

def test_read_fake_invalid_nrows(mock_generate):
    with pytest.raises(ValueError):
        read_fake({'nrows': -1, 'cols': {'col1': 'givenName'}})

def test_read_fake_invalid_cols(mock_generate):
    with pytest.raises(ValueError):
        read_fake({'nrows': 5, 'cols': 'not-a-dict'})

def test_read_fake_non_callable_generator(valid_details, mock_generate):
    valid_details['cols']['col1'] = 'non_callable'
    with pytest.raises(ValueError):
        read_fake(valid_details)

def test_read_fake_nonexistent_generator(valid_details, mock_generate):
    valid_details['cols']['col1'] = 'nonexistent_gen'
    with pytest.raises(ValueError):
        read_fake(valid_details)


def test_read_fake_uniquifies_declared_index_column(mocker):
    mocker.patch.object(Generate, 'name', return_value='Ada Lovelace')
    mocker.patch.object(Generate, 'email', return_value='ada@example.com')
    df = read_fake({
        'nrows': 3,
        'cols': ['name', 'email'],
        'index': 'name',
    })
    assert list(df['name']) == [
        'Ada Lovelace',
        'Ada Lovelace (2)',
        'Ada Lovelace (3)',
    ]
    assert df['name'].is_unique


def test_read_fake_keeps_duplicate_names_without_index(mocker):
    mocker.patch.object(Generate, 'name', return_value='Ada Lovelace')
    df = read_fake({
        'nrows': 3,
        'cols': {'name': 'name'},
    })
    assert list(df['name']) == ['Ada Lovelace', 'Ada Lovelace', 'Ada Lovelace']


def test_from_flow_fake_index_keeps_nrows_when_names_collide(mocker):
    mocker.patch.object(Generate, 'name', return_value='Ada Lovelace')
    mocker.patch.object(Generate, 'email', return_value='ada@example.com')
    interface = Interface.from_yaml("""
input:
  type: fake
  nrows: 10
  cols:
    - name
    - email
  index: name
""")
    cdf = CustomDataFrame.from_flow(interface)
    assert len(cdf.index) == 10
    assert cdf.index.is_unique


# test for new age and phone columns
@pytest.fixture
def valid_details_with_age_phone():
    return {
        'nrows': 5,
        'cols': {
            'name': 'name',
            'age': 'age',
            'phone': 'phone',
        }
    }

@pytest.fixture
def valid_details_list_with_age_phone():
    return {
        'nrows': 5,
        'cols': ['name', 'age', 'phone']
    }

@pytest.fixture
def mock_generate_age_phone(mocker):
    mocker.patch.object(lynguine.util.fake.Generate, 'name', return_value='John Doe')
    mocker.patch.object(lynguine.util.fake.Generate, 'age', return_value=35)
    mocker.patch.object(lynguine.util.fake.Generate, 'phone', return_value='+1-555-123-4567')

def test_read_fake_with_age_column(mock_generate_age_phone, valid_details_with_age_phone):
    """Test that age column is generated correctly"""
    df = read_fake(valid_details_with_age_phone)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (5, 3)  # 5 rows and 3 columns
    assert 'age' in df.columns
    assert all(df['age'] == 35)  # All should be mocked value

def test_read_fake_with_phone_column(mock_generate_age_phone, valid_details_with_age_phone):
    """Test that phone column is generated correctly"""
    df = read_fake(valid_details_with_age_phone)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (5, 3)
    assert 'phone' in df.columns
    assert all(df['phone'] == '+1-555-123-4567')  # All should be mocked value

def test_read_fake_with_age_phone_list_format(mock_generate_age_phone, valid_details_list_with_age_phone):
    """Test that age and phone columns work with list format"""
    df = read_fake(valid_details_list_with_age_phone)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (5, 3)
    assert all(col in df.columns for col in ['name', 'age', 'phone'])
    assert all(df['age'] == 35)
    assert all(df['phone'] == '+1-555-123-4567')

def test_read_fake_age_phone_combined_with_existing(mocker):
    """Test that age and phone work alongside existing columns"""
    mocker.patch.object(lynguine.util.fake.Generate, 'givenName', return_value='Jane')
    mocker.patch.object(lynguine.util.fake.Generate, 'familyName', return_value='Smith')
    mocker.patch.object(lynguine.util.fake.Generate, 'age', return_value=42)
    mocker.patch.object(lynguine.util.fake.Generate, 'phone', return_value='+44-20-1234-5678')
    mocker.patch.object(lynguine.util.fake.Generate, 'email', return_value='jane@example.com')
    
    details = {
        'nrows': 3,
        'cols': {
            'given': 'givenName',
            'family': 'familyName',
            'age': 'age',
            'phone': 'phone',
            'email': 'email'
        }
    }
    
    df = read_fake(details)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (3, 5)
    assert list(df.columns) == ['given', 'family', 'age', 'phone', 'email']
    assert all(df['age'] == 42)
    assert all(df['phone'] == '+44-20-1234-5678')

def test_read_fake_with_birthdate_column(mocker):
    """Test that birthdate column is generated correctly"""
    from datetime import datetime
    test_birthdate = datetime(1990, 5, 15)
    mocker.patch.object(lynguine.util.fake.Generate, 'name', return_value='John Doe')
    mocker.patch.object(lynguine.util.fake.Generate, 'birthdate', return_value=test_birthdate)
    
    details = {
        'nrows': 5,
        'cols': {
            'name': 'name',
            'birthdate': 'birthdate'
        }
    }
    
    df = read_fake(details)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (5, 2)
    assert 'birthdate' in df.columns
    assert all(df['birthdate'] == test_birthdate)

def test_read_fake_age_derived_from_birthdate(mocker):
    """Test that age is calculated correctly from birthdate"""
    from datetime import datetime
    # Mock birthdate to return a specific date
    test_birthdate = datetime(1990, 6, 15)
    expected_age = datetime.now().year - test_birthdate.year
    # Adjust for birthday not yet occurred this year
    today = datetime.now()
    if (today.month, today.day) < (test_birthdate.month, test_birthdate.day):
        expected_age -= 1
    
    mocker.patch.object(lynguine.util.fake.person, 'birthdate', return_value=test_birthdate)
    
    details = {
        'nrows': 3,
        'cols': {
            'age': 'age'
        }
    }
    
    df = read_fake(details)
    assert isinstance(df, pd.DataFrame)
    assert df.shape == (3, 1)
    # All ages should match the expected age calculated from the mocked birthdate
    assert all(df['age'] == expected_age)


# test for read_gsheet
def test_read_gsheet(sample_context, mocker):
    if GSPREAD_AVAILABLE:
        mocker.patch('lynguine.access.io.ctxt', sample_context)
        mocker.patch('lynguine.access.io.extract_dtypes', return_value={'col1': 'int'})
        mocker.patch('lynguine.access.io.extract_full_filename', return_value='sheet_id')
        mocker.patch('lynguine.access.io.extract_sheet', return_value=0)
        mock_spread = mocker.MagicMock()
        mocker.patch('gspread_pandas.Spread', return_value=mock_spread)
        mock_spread.sheet_to_df.return_value = pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]})

        details = {'header': 0}
        result = io_module.read_gsheet(details)

        assert isinstance(result, pd.DataFrame)
        mock_spread.sheet_to_df.assert_called_once()

# test for write_excel
def test_write_excel(mocker):
    excel_writer = pd.ExcelWriter("test.xlsx", engine='xlsxwriter')
    mock_excel_writer = mocker.patch('pandas.ExcelWriter', return_value=excel_writer)
    mock_to_excel = mocker.patch('pandas.DataFrame.to_excel', return_value=pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]}))
    mock_to_excel = mocker.patch('pandas.DataFrame.to_excel', return_value=pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]}))
    
    mocker.patch('lynguine.access.io.extract_full_filename', return_value='test.xlsx')

    df = pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]})
    details = {'header': 0, 'sheet': 'Sheet1'}
    io_module.write_excel(df, details)

    mock_excel_writer.assert_called_once_with('test.xlsx', engine='xlsxwriter', datetime_format="YYYY-MM-DD HH:MM:SS.000")
    mock_to_excel.assert_called_once_with(excel_writer, sheet_name="Sheet1", startrow=0, index=False)

# test for write_csv
def test_write_csv(mocker):
    mock_open = mocker.patch('builtins.open', mocker.mock_open())
    mocker.patch('lynguine.access.io.extract_full_filename', return_value='test.csv')

    df = pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]})
    details = {'delimiter': ',', 'quotechar': '"'}
    io_module.write_csv(df, details)

    mock_open.assert_called_once_with('test.csv', 'w')

# test for write_gsheet
def test_write_gsheet(sample_context, mocker):
    if GSPREAD_AVAILABLE:
        mocker.patch('lynguine.access.io.ctxt', sample_context)
        mocker.patch('lynguine.access.io.extract_full_filename', return_value='sheet_id')
        mocker.patch('lynguine.access.io.extract_sheet', return_value=0)
        mock_spread = mocker.MagicMock()
        mocker.patch('gspread_pandas.Spread', return_value=mock_spread)

        df = pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]})
        details = {'header': 0}
        io_module.write_gsheet(df, details)

        mock_spread.df_to_sheet.assert_called_once()


def test_importing_io_does_not_load_mimesis():
    code = (
        "import sys, lynguine.access.io; "
        "assert 'mimesis' not in sys.modules, 'mimesis imported'; "
        "assert 'lynguine.util.fake' not in sys.modules, 'lynguine.util.fake imported'"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_read_data_gsheet_without_extra_raises_import_error(mocker):
    mocker.patch.object(io_module, "GSPREAD_AVAILABLE", False)
    with pytest.raises(ImportError, match=r"pip install 'lynguine\[gsheets\]'"):
        io_module.read_data({"type": "gsheet", "filename": "sheet_id", "header": 0})


def test_write_data_gsheet_without_extra_raises_import_error(mocker):
    mocker.patch.object(io_module, "GSPREAD_AVAILABLE", False)
    df = pd.DataFrame({"col1": [1, 2]})
    with pytest.raises(ImportError, match=r"pip install 'lynguine\[gsheets\]'"):
        io_module.write_data(df, {"type": "gsheet", "filename": "sheet_id", "header": 0})

# test for gdrf_
def test_gdrf_(mocker):
    # Example usage of gdrf_
    test_reader = io_module.gdrf_(
        default_glob="*.test",
        filereader=lambda x: x,
        name="test_reader",
        docstr="Test directory reader."
    )

    # Check if the function has the correct properties
    assert callable(test_reader)
    assert test_reader.__name__ == "test_reader"
    assert "Test directory reader." in test_reader.__doc__

    # Example details to pass
    details = {'glob': '*.test', 'source': 'source_dir'}

    # Mock the read_directory function and check if it's called correctly
    mock_read_dir = mocker.patch('lynguine.access.io.read_directory', return_value=pd.DataFrame([{'data': 'content'}]))
    test_reader(details)
    mock_read_dir.assert_called_once()

# test for gdwf_
def test_gdwf_(mocker):
    # Example usage of gdwf_
    test_writer = io_module.gdwf_(
        filewriter=lambda x, y: None,
        name="test_writer",
        docstr="Test directory writer."
    )

    # Check if the function has the correct properties
    assert callable(test_writer)
    assert test_writer.__name__ == "test_writer"
    assert "Test directory writer." in test_writer.__doc__

    # Example dataframe and details
    df = pd.DataFrame({'col1': [1, 2], 'col2': [3, 4]})
    details = {'glob': '*.test', 'source': 'source_dir'}

    # Mock the write_directory function and check if it's called correctly
    mock_write_dir = mocker.patch('lynguine.access.io.write_directory')
    test_writer(df, details)
    mock_write_dir.assert_called_once()

# test for populate_directory_readers
def test_populate_directory_readers():
    io_module.populate_directory_readers(io_module.directory_readers)
    for reader in io_module.directory_readers:
        assert hasattr(io_module, reader["name"])

# test for populate_directory_writers
def test_populate_directory_writers():
    io_module.populate_directory_writers(io_module.directory_writers)
    for writer in io_module.directory_writers:
        assert hasattr(io_module, writer["name"])
    
# Test functions
def test_read_json2(mock_read_json_file):
    full_filename = extract_full_filename(json_details)
    mock_read_json_file.return_value = sample_dict
    df = read_json(json_details)
    mock_read_json_file.assert_called_once_with(full_filename)
    assert_frame_equal(df, to_store_dtypes(sample_df))

def test_write_json2(mock_write_json_file):
    full_filename = extract_full_filename(json_details)
    write_json(sample_df, json_details)
    mock_write_json_file.assert_called_once_with(
        sample_df.to_dict("records"),
        full_filename,
    )
    

# File operation tests
def test_write_read_csv(tmpdir):
    details = {
        "filename": "test.csv",
        "directory": str(tmpdir),
        "header": 0,
        "delimiter": ",",
        "quotechar": "\"",
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    write_csv(data, details)
    read_data = read_csv(details)
    assert_frame_equal(to_store_dtypes(data), read_data)

def test_write_read_excel(tmpdir):
    details = {
        "filename": "test.xlsx",
        "directory": str(tmpdir),
        "header": 0,
        "sheet": "Sheet1",
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    write_excel(data, details)
    read_data = read_excel(details)
    assert_frame_equal(to_store_dtypes(data), read_data)

def test_write_read_json(tmpdir):
    details = {
        "filename": "test.json",
        "directory": str(tmpdir),
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    write_json(data, details)
    read_data = read_json(details)
    assert_frame_equal(to_store_dtypes(data), read_data)

def test_write_read_yaml(tmpdir):
    details = {
        "filename": "test.yaml",
        "directory": str(tmpdir),
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    write_yaml(data, details)
    read_data = read_yaml(details)
    assert_frame_equal(read_data, to_store_dtypes(data))

   
def test_write_bibtex_with_unique_ids(tmpdir):
    data = [
        {"ENTRYTYPE": "misc", "ID": "entry1", "title": "Title One"},
        {"ENTRYTYPE": "misc", "ID": "entry2", "title": "Title Two"}
    ]
    filename = os.path.join(tmpdir,"test_unique_ids.bib")
    write_bibtex_file(data, filename)
    assert os.path.exists(filename)
    os.remove(filename)

def test_write_bibtex_with_duplicate_ids(tmpdir):
    data = [
        {"ENTRYTYPE": "misc", "ID": "entry1", "title": "Title One"},
        {"ENTRYTYPE": "misc", "ID": "entry1", "title": "Title Two"}
    ]
    with pytest.raises(ValueError):
        write_bibtex_file(data, os.path.join(tmpdir, "test_duplicate_ids.bib"))

def test_write_bibtex_with_missing_id(tmpdir):
    data = [{"ENTRYTYPE": "misc", "title": "Title One"}]
    with pytest.raises(ValueError):
        write_bibtex_file(data, os.path.join(tmpdir, "test_missing_id.bib"))

def test_write_bibtex_with_invalid_id(tmpdir):
    data = [{"ENTRYTYPE": "misc", "ID": "123 Invalid_ID", "title": "Title One"}]
    with pytest.raises(ValueError):
        write_bibtex_file(data, os.path.join(tmpdir, "test_invalid_id.bib"))

def letter_suffix(n : int) -> str:
    """
    Return the nth letter of the alphabet, where a=0, b=1, c=2, ..., aa=26, ab=27, ..., zz=701, aaa=702, ...

    :param n: The number to be converted to a letter.
    :type n: int
    :return: The letter.
    :rtype: str
    """
    if n < 26:
        return chr(n + 97)
    else:
        return letter_suffix(n // 26 - 1) + letter_suffix(n % 26)
    
def test_to_bibtex_folds_non_latin1_names():
    """Names outside Latin-1 must convert to BibTeX without raising."""
    entry = {
        "ENTRYTYPE": "book",
        "ID": "thai-test20",
        "title": "A Book",
        "year": 2020,
        "author": [{"family": "สมชาย", "given": "ใจดี"}],
        "editor": [{"family": "עברית", "given": "שם"}],
    }
    converted = lynguine.util.fake.to_bibtex(entry)
    converted["author"].encode("ascii")
    converted["editor"].encode("ascii")


def test_to_bibtex_keeps_latin1_accents():
    """Latin-1 names stay available for pylatexenc rather than being stripped."""
    entry = {"author": [{"family": "Müller", "given": "René"}]}
    authors = lynguine.util.fake.to_bibtex_author(entry)
    assert "Ren" in authors
    assert "M" in authors and "ller" in authors


def test_write_read_bibtex(tmpdir):
    lynguine.util.fake.random.seed(20260819)
    details = {
        "filename": "test.bib",
        "directory": str(tmpdir),
    }
    row = lambda: lynguine.util.fake.to_bibtex(lynguine.util.fake.bibliography_entry())
    bib_rows = lynguine.util.fake.rows(200, row)

    # List any duplicated ids.
    ids = [entry["ID"] for entry in bib_rows]
    newids = ids.copy()
    duplicates = [id for id in ids if ids.count(id) > 1]
    if len(duplicates) > 0:
        # Deduplicate ids by adding the seqence a, b, c ..., aa, ab, ac ... to the end of the id.
        for ind in range(len(ids)):
            if ids.count(ids[ind]) > 1:
                dup_num = ids[:ind].count(ids[ind])
                newids[ind] = newids[ind] + letter_suffix(dup_num)
        for ind in range(len(ids)):
            bib_rows[ind]["ID"] = newids[ind]

    # Write the bibtex file.
    # Make sure it's reordered and sorted so that assert equals can match frames.
    data = reorder_dataframe(pd.DataFrame(bib_rows), order=bibtex_column_order).sort_values(by=bibtex_sort_by).reset_index(drop=True)
    
    write_bibtex(data, details)
    read_data, details = read_bibtex(details)
    assert_frame_equal(read_data, to_store_dtypes(data))


def _glob_store_fields(directory):
    """Match read_directory: sourceRoot is the glob directory, not cwd's last folder."""
    return sub_path_environment(os.path.realpath(str(directory))), "."


def test_write_read_json_directory(tmpdir):
    extension = ".json"
    details = {
        "directory": str(tmpdir),
        "source": [
            {
                "directory": str(tmpdir),
                "glob": "*" + extension,
            },
        ],
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    for ind in data.index:
        data.at[ind, "sourceRoot"], data.at[ind, "sourceDirectory"] = _glob_store_fields(tmpdir)
        data.at[ind, "sourceFilename"] = f"{ind}_{data.at[ind, 'name']}{extension}"
    data = data.sort_values(by="sourceFilename").reset_index(drop=True)
    write_json_directory(data, details)
    read_data = read_json_directory(details)
    read_data = read_data.sort_values(by="sourceFilename").reset_index(drop=True)
    assert_frame_equal(to_store_dtypes(data), read_data)

def test_write_read_yaml_directory(tmpdir):
    extension = ".yaml"
    details = {
        "directory": str(tmpdir),
        "source": [
            {
                "directory": str(tmpdir),
                "glob": "*" + extension,
            },
        ],
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    for ind in data.index:
        data.at[ind, "sourceRoot"], data.at[ind, "sourceDirectory"] = _glob_store_fields(tmpdir)
        data.at[ind, "sourceFilename"] = f"{ind}_{data.at[ind, 'name']}{extension}"
    data = data.sort_values(by="sourceFilename").reset_index(drop=True)
    write_yaml_directory(data, details)
    read_data = read_yaml_directory(details)
    assert_frame_equal(to_store_dtypes(data), read_data)

def test_write_read_markdown_directory(tmpdir):
    extension = ".md"
    details = {
        "directory": str(tmpdir),
        "source": [
            {
                "directory": str(tmpdir),
                "glob": "*" + extension,
            },
        ],
    }
    data = pd.DataFrame(lynguine.util.fake.rows(30))
    for ind in data.index:
        data.at[ind, "sourceRoot"], data.at[ind, "sourceDirectory"] = _glob_store_fields(tmpdir)
        data.at[ind, "sourceFilename"] = f"{ind}_{data.at[ind, 'name']}{extension}"
    data = data.sort_values(by="sourceFilename").reset_index(drop=True)
    write_markdown_directory(data, details)
    read_data = read_markdown_directory(details)
    assert_frame_equal(to_store_dtypes(data), read_data)

# test finalize_data
def test_finalize_data_index_name():
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4]})
    details = {'index': {'name': 'test_index'}}

    finalized_df, _ = lynguine.access.io.finalize_data(df, details)

    assert finalized_df.index.name == 'test_index'

def test_finalize_data_invalid_index_spec_warns(mocker):
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4]})
    warn = mocker.patch.object(lynguine.access.io.log, 'warning')

    finalized_df, _ = lynguine.access.io.finalize_data(df, {'index': ['not', 'valid']})

    assert finalized_df.index.name is None
    warn.assert_called_once()
    assert 'no valid name found' in warn.call_args[0][0]

def test_finalize_data_rename_columns():
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4]})
    details = {'rename_columns': {'a': 'x', 'b': 'y'}}

    finalized_df, _ = lynguine.access.io.finalize_data(df, details)

    assert all(column in finalized_df.columns for column in ['x', 'y'])

def test_finalize_data_ignore_columns():
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4], 'c': [5, 6]})
    details = {'ignore_columns': ['c']}

    finalized_df, _ = lynguine.access.io.finalize_data(df, details)

    assert 'c' not in finalized_df.columns

def test_finalize_data_invalid_rename_column():
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4]})
    details = {'rename_columns': {'x': 'new_x'}}

    with pytest.raises(ValueError):
        lynguine.access.io.finalize_data(df, details)

def test_finalize_data_invalid_ignore_column():
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4]})
    details = {'ignore_columns': ['x']}

    with pytest.raises(ValueError):
        lynguine.access.io.finalize_data(df, details)


# test read_data
@pytest.mark.parametrize("data_type, read_func", [
    ('excel', 'lynguine.access.io.read_excel'),
    ('gsheet', 'lynguine.access.io.read_gsheet'),
    ('csv', 'lynguine.access.io.read_csv'),
    ('bibtex', 'lynguine.access.io.read_bibtex'),
    ('json', 'lynguine.access.io.read_json'),
    ('yaml', 'lynguine.access.io.read_yaml'),
    ('markdown', 'lynguine.access.io.read_markdown'),
    ('bibtex_directory', 'lynguine.access.io.read_bibtex_directory'),
    ('json_directory', 'lynguine.access.io.read_json_directory'),
    ('yaml_directory', 'lynguine.access.io.read_yaml_directory'),
    ('markdown_directory', 'lynguine.access.io.read_markdown_directory'),
    ('directory', 'lynguine.access.io.read_plain_directory'),
    ('meta_directory', 'lynguine.access.io.read_meta_directory'),
    ('docx_directory', 'lynguine.access.io.read_docx_directory'),
    ('fake', 'lynguine.access.io.read_fake'),
    ('local', 'lynguine.access.io.read_local'),
    ('uncategorised_type', None),
])
def test_read_data(mocker, data_type, read_func):
    if read_func is None:
        with pytest.raises(ValueError):
            lynguine.access.io.read_data({'type': data_type})
        return
    details = {'type': data_type}
    mock_func = mocker.patch(read_func, return_value=pd.DataFrame({'a': [1, 2]}))

    result, details = lynguine.access.io.read_data(details)

    mock_func.assert_called_once_with(details)
    assert all(result == pd.DataFrame({'a': [1, 2]}))
    assert not result.empty

# test convert_data
def test_convert_data(mocker):
    mock_read_data = mocker.patch('lynguine.access.io.read_data', return_value=(pd.DataFrame({'a': [1, 2]}), {}))
    mock_write_data = mocker.patch('lynguine.access.io.write_data')

    read_details = {'type': 'excel'}
    write_details = {'type': 'csv'}

    lynguine.access.io.convert_data(read_details, write_details)

    mock_read_data.assert_called_once_with(read_details)
    mock_write_data.assert_called_once()

# test data exists
def test_data_exists_file(mocker):
    mocker.patch('os.path.exists', return_value=True)
    details = {'filename': 'test.csv'}
    assert lynguine.access.io.data_exists(details)

    mocker.patch('os.path.exists', return_value=False)
    assert not lynguine.access.io.data_exists(details)


# test load_or_create_df
def test_load_or_create_df_exists(mocker):
    existing_df = pd.DataFrame({'a': [1, 2]})
    details = {'filename': 'test.csv'}
    mocker.patch('lynguine.access.io.data_exists', return_value=True)
    mocker.patch('lynguine.access.io.read_data', return_value=(existing_df, details))

    result = lynguine.access.io.load_or_create_df(details, None)

    assert result[0].equals(existing_df)

# test load_or_create_df
def test_load_or_create_df_not_exists(mocker):
    mocker.patch('lynguine.access.io.data_exists', return_value=False)
    details = {'filename': 'test.csv', 'columns': ['col1', 'col2']}
    index = pd.Index([1, 2], name='index')

    result = lynguine.access.io.load_or_create_df(details, index)

    assert result[0].index.equals(index)
    assert list(result[0].columns) == ['index', 'col1', 'col2']
   
# test load_or_create_df
def test_load_or_create_df_no_index(mocker):
    existing_df = pd.DataFrame({'a': [1, 2]})
    mocker.patch('lynguine.access.io.data_exists', return_value=False)
    mocker.patch('lynguine.access.io.read_data', return_value=existing_df)

    details = {'filename': 'test.csv'}
    with pytest.raises(FileNotFoundError):
        lynguine.access.io.load_or_create_df(details, None)


@pytest.mark.parametrize("data_type, write_func", [
    ('excel', 'lynguine.access.io.write_excel'),
    ('gsheet', 'lynguine.access.io.write_gsheet'),
    ('csv', 'lynguine.access.io.write_csv'),
    ('bibtex', 'lynguine.access.io.write_bibtex'),
    ('json', 'lynguine.access.io.write_json'),
    ('yaml', 'lynguine.access.io.write_yaml'),
    ('markdown', 'lynguine.access.io.write_markdown'),
    ('yaml_directory', 'lynguine.access.io.write_yaml_directory'),
    ('markdown_directory', 'lynguine.access.io.write_markdown_directory'),
    ('meta_directory', 'lynguine.access.io.write_meta_directory'),
    ('uncategorised_type', None),
])
def test_write_data(mocker, data_type, write_func):
    details = {'type': data_type}
    if write_func is None:
        with pytest.raises(ValueError):
            lynguine.access.io.write_data({'type': data_type}, details)
        return
    mock_func = mocker.patch(write_func)
    df = pd.DataFrame({'a': [1, 2]})

    lynguine.access.io.write_data(df, details)

    mock_func.assert_called_once_with(df, details)

# test global data
def test_globals_data_exists(mocker):
    details = {'filename': 'globals.csv'}
    existing_df = pd.DataFrame({'a': [1, 2]})
    mocker.patch('lynguine.access.io.data_exists', return_value=True)
    mocker.patch('lynguine.access.io.read_data', return_value=(existing_df, details))

    result, details = lynguine.access.io.globals_data(details)

    assert result.equals(existing_df)

# test globals_data
def test_globals_data_not_exists(mocker):
    mocker.patch('lynguine.access.io.data_exists', return_value=False)
    details = {'filename': 'globals.csv', 'columns': ['col1', 'col2']}
    index = pd.Index([1, 2], name='index')

    result, details = lynguine.access.io.globals_data(details, index)

    assert result.index.equals(index)
    assert list(result.columns) == ['index', 'col1', 'col2']
    
@pytest.mark.parametrize("config_key", [
    'globals',
    'cache',
    'scores',
    'series',
])
def test_write_functions(mocker, config_key):
    mock_write_data = mocker.patch('lynguine.access.io.write_data')
    config = {config_key: {'type': 'csv'}}
    df = pd.DataFrame({'index': [1, 2], 'col1': [3, 4]}, index=[1, 2])

    lynguine.access.io.write_data(df, config)

    assert mock_write_data.call_count == 1


def test_series_missing_without_index_raises_file_not_found(mocker):
    """series() raises FileNotFoundError (via errno.ENOENT) when store is missing and index is None."""
    mocker.patch("lynguine.access.io.data_exists", return_value=False)
    with pytest.raises(FileNotFoundError):
        lynguine.access.io.series({"filename": "missing.csv"}, index=None)


def test_read_auto_dispatches_docx_extension(mocker):
    """read_auto routes .docx files through read_docx."""
    mocker.patch("lynguine.access.io.extract_full_filename", return_value="/tmp/sample.docx")
    mocker.patch("lynguine.access.io.read_docx_file", return_value={"title": "Docx Title"})
    df = lynguine.access.io.read_auto({"filename": "sample.docx"})
    assert list(df["title"]) == ["Docx Title"]


def test_fake_bibliography_entry_zero_authors_with_editors(monkeypatch):
    """bibliography_entry() handles zero authors with editors without UnboundLocalError."""
    import lynguine.util.fake as fake

    real_randint = fake.random.randint

    def controlled_randint(a, b):
        if (a, b) == (1, 100):
            return 50
        if (a, b) == (1, 9):
            return 0
        if (a, b) == (10, 100):
            return 2
        return real_randint(a, b)

    monkeypatch.setattr(fake, "random_entry_type", lambda: "book")
    monkeypatch.setattr(fake.random, "randint", controlled_randint)
    entry = fake.bibliography_entry()
    assert entry["author"] == []
    assert len(entry["editor"]) == 2


