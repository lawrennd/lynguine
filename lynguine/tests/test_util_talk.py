import os
import pytest
from pytest_mock import mocker
import lynguine.util.talk as talk
import lynguine.util.yaml as ny

# Test for talk_field function
def test_talk_field(mocker):
    mock_header_fields = mocker.patch('lynguine.util.yaml.header_fields', return_value={'title': 'Sample Talk'})
    mock_header_field = mocker.patch('lynguine.util.yaml.header_field', return_value='Sample Talk')

    result = talk.talk_field('title', 'sample_talk.md')

    mock_header_fields.assert_called_once_with('sample_talk.md')
    mock_header_field.assert_called_once_with('title', {'title': 'Sample Talk'}, ['_config.yml'])
    assert result == 'Sample Talk'

# Test for extract_all function
def test_extract_all_no_fields(mocker):
    mocker.patch('lynguine.util.yaml.header_fields', return_value={})
    mocker.patch('lynguine.util.yaml.header_field', side_effect=lambda field, fields, _: fields.get(field))

    result = talk.extract_all('sample_talk.md')
    assert result == []

def test_extract_all_with_fields(mocker):
    fields = {
        'posts': True,
        'ipynb': False,
        'docx': True,
        'notespdf': True,
        'slidespdf': True,
        'reveal': False,
        'slidesipynb': True,
        'pptx': True
    }
    mocker.patch('lynguine.util.yaml.header_fields', return_value=fields)
    mocker.patch('lynguine.util.yaml.header_field', side_effect=lambda field, fields, _: fields.get(field))

    result = talk.extract_all('sample_talk.md')
    assert result == [
        'sample_talk.posts.html',
        'sample_talk.docx',
        'sample_talk.notes.pdf',
        'sample_talk.slides.pdf',
        'sample_talk.slides.ipynb',
        'sample_talk.pptx'
    ]


# Test when the file does not exist and is not in the snippets path
def test_extract_inputs_file_not_exist_normalised_path(mocker):
    mocker.patch('os.path.exists', return_value=False)
    mocker.patch('os.path.join', side_effect=lambda a, b: os.path.normpath(f"{a}/{b}"))

    result = talk.extract_inputs('nonexistent.md')
    assert result == ['nonexistent.md']

# Test when the file exists and has includes
def test_extract_inputs_lists_missing_includes(mocker):
    # Mocking os.path.exists to simulate file existence
    exists_side_effect = lambda filename: filename in ['sample_talk.md', 'include1.md']
    mocker.patch('os.path.exists', side_effect=exists_side_effect)
    mocker.patch('os.path.isfile', side_effect=exists_side_effect)
    mocker.patch('builtins.open', mocker.mock_open(read_data='data'))

    # Mocking os.path.join
    mocker.patch('os.path.join', side_effect=lambda a, b: os.path.normpath(f"{a}/{b}"))

    # The talk includes two files, and include1.md includes a third
    mocker.patch(
        'lynguine.util.tex.extract_inputs',
        side_effect=[['include1.md', 'missing_include.md'], ['nested_missing.md']],
    )

    result = talk.extract_inputs('sample_talk.md')
    
    # Checking if the function has recursively included files and still listed missing ones
    assert 'include1.md' in result
    assert 'missing_include.md' in result
    assert 'nested_missing.md' in result  # Found by following include1.md
    assert 'sample_talk.md' not in result  # The original file should not be in the output

# Test for special filename case
def test_extract_inputs_special_filename(mocker):
    mocker.patch('os.path.exists', return_value=True)
    mocker.patch('lynguine.util.tex.extract_inputs', return_value=['\\filename.svg'])
    mocker.patch('builtins.open', mocker.mock_open(read_data=''))

    result = talk.extract_inputs('sample_talk.md')
    
    # Expecting the special filename to be ignored
    assert '\\filename.svg' not in result

def test_extract_bibinputs_not_implemented():
    with pytest.raises(NotImplementedError):
        talk.extract_bibinputs('sample_talk.md')

def test_extract_inputs_file_not_exist(mocker):
    mocker.patch('os.path.exists', return_value=False)
    mocker.patch('os.path.join', side_effect=lambda a, b: f"{a}/{b}")
    mocker.patch('lynguine.util.tex.extract_inputs', return_value=[])

    result = talk.extract_inputs('nonexistent.md')
    assert result == ['nonexistent.md']

def test_extract_inputs_with_includes(mocker):
    mocker.patch('os.path.exists', side_effect=[True, False, True])
    mocker.patch('os.path.join', side_effect=lambda a, b: f"{a}/{b}")
    mocker.patch('lynguine.util.tex.extract_inputs', return_value=['include1.md', 'include2.md'])
    mocker.patch('builtins.open', mocker.mock_open(read_data='data'))

    result = talk.extract_inputs('sample_talk.md')
    assert 'include1.md' in result
    assert 'include2.md' in result 


def test_extract_diagrams_no_file_warning(mocker):
    mocker.patch('os.path.exists', return_value=False)
    warning_mock = mocker.patch('warnings.warn')

    result = talk.extract_diagrams('nonexistent.md', absolute_path=False)
    assert result is None
    warning_mock.assert_called_once()

def test_extract_diagrams_with_files(mocker):
    mocker.patch('os.path.exists', return_value=True)
    mocker.patch('os.path.join', side_effect=lambda a, b: f"{a}/{b}")
    mocker.patch('lynguine.util.tex.extract_inputs', return_value=[])
    mocker.patch('lynguine.util.tex.extract_diagrams', return_value=['diagram1', 'diagram2'])
    mocker.patch('builtins.open', mocker.mock_open(read_data='data'))

    result = talk.extract_diagrams('sample_talk.md', diagrams_dir='/diagrams', snippets_path='/snippets', absolute_path=False)
    assert 'diagram1.svg' in result
    assert 'diagram2.svg' in result


def test_extract_diagrams_expands_macro_paths(mocker):
    snippet = (
        "\\define{\\basisfunction}{quadratic_basis}\n"
        "\\includediagram{\\diagramsDir/ml/\\concat{\\basisfunction}{000}}\n"
        "\\includediagram{\\diagramsDir/ml/quadratic_function000}\n"
    )
    mocker.patch('os.path.exists', return_value=True)
    mocker.patch('lynguine.util.talk.extract_inputs', return_value=[])
    mocker.patch('builtins.open', mocker.mock_open(read_data=snippet))

    result = talk.extract_diagrams(
        'sample_talk.md',
        diagrams_dir='./slides/diagrams',
        snippets_path='.',
        absolute_path=False,
    )

    assert './slides/diagrams/ml/quadratic_basis000.svg' in result
    assert './slides/diagrams/ml/quadratic_basis000.emf' in result
    assert './slides/diagrams/ml/quadratic_function000.svg' in result
    assert './slides/diagrams/ml/quadratic_function000.emf' in result
    assert not any('\\concat' in path for path in result)


def test_extract_diagrams_includegooglebook_png(mocker):
    snippet = (
        "\\figure{\\includegooglebook{XG43AQAAMAAJ}{PA88}}"
        "{caption}{monthly-magazine-ceres-piazzi}\n"
    )
    mocker.patch('os.path.exists', return_value=True)
    mocker.patch('lynguine.util.talk.extract_inputs', return_value=[])
    mocker.patch('builtins.open', mocker.mock_open(read_data=snippet))

    result = talk.extract_diagrams(
        'sample_talk.md',
        diagrams_dir='./slides/diagrams',
        snippets_path='.',
        absolute_path=False,
        diagram_exts=['svg', 'png', 'emf', 'pdf'],
    )

    assert './slides/diagrams/books/XG43AQAAMAAJ-PA88.png' in result
    # Google Books screenshots are PNG-only; do not invent svg/emf/pdf deps.
    assert './slides/diagrams/books/XG43AQAAMAAJ-PA88.svg' not in result
    assert './slides/diagrams/books/XG43AQAAMAAJ-PA88.emf' not in result


def test_extract_diagrams_inherits_parent_defines_across_includes(tmp_path):
    child = tmp_path / "anne-bob-talk.md"
    child.write_text("\\includediagram{\\diagramsDir/\\concat{\\stubname}{000}}\n")
    middle = tmp_path / "middle.md"
    middle.write_text("\\include{anne-bob-talk.md}\n")
    parent = tmp_path / "conversation-tedx.md"
    parent.write_text(
        "\\define{\\stubname}{anne-bob-conversation}\n"
        "\\include{middle.md}\n"
    )

    result = talk.extract_diagrams(
        str(parent),
        diagrams_dir="./slides/diagrams",
        snippets_path=str(tmp_path),
        absolute_path=False,
    )

    assert "./slides/diagrams/anne-bob-conversation000.svg" in result
    assert "./slides/diagrams/anne-bob-conversation000.emf" in result
    assert not any("\\stubname" in path for path in result)


def test_extract_diagrams_child_defines_do_not_leak_to_siblings(tmp_path):
    defining = tmp_path / "defining.md"
    defining.write_text("\\define{\\stubname}{from-child}\n")
    using = tmp_path / "using.md"
    using.write_text("\\includediagram{\\diagramsDir/\\concat{\\stubname}{000}}\n")
    parent = tmp_path / "talk.md"
    parent.write_text("\\include{defining.md}\n\\include{using.md}\n")

    result = talk.extract_diagrams(
        str(parent),
        diagrams_dir="./slides/diagrams",
        snippets_path=str(tmp_path),
        absolute_path=False,
    )

    assert not any("from-child" in path for path in result)
    assert not any("\\stubname" in path for path in result)


def test_extract_diagrams_local_define_overrides_parent(tmp_path):
    child = tmp_path / "child.md"
    child.write_text(
        "\\define{\\stubname}{local-name}\n"
        "\\includediagram{\\diagramsDir/\\concat{\\stubname}{000}}\n"
    )
    parent = tmp_path / "parent.md"
    parent.write_text(
        "\\define{\\stubname}{parent-name}\n"
        "\\include{child.md}\n"
    )

    result = talk.extract_diagrams(
        str(parent),
        diagrams_dir="./slides/diagrams",
        snippets_path=str(tmp_path),
        absolute_path=False,
    )

    assert "./slides/diagrams/local-name000.emf" in result
    assert not any("parent-name" in path for path in result)
