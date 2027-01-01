"""YAML and markdown store helpers (CIP-0030).

Public names are re-exported from ``lynguine.access.io``.
"""
from __future__ import annotations

import io
import os
from contextlib import contextmanager

from ._safe_write import replace_when_complete


def _facade():
    """Return the public io facade so monkeypatches on that module apply."""
    from lynguine.access import io as _io
    return _io

def _compress_kwargs(details, write=True) -> dict:
    """Pass compress arguments only when the store declares them."""
    kwargs = {}
    compress = details.get('compress') if isinstance(details, dict) else None
    if compress is not None:
        kwargs['compress'] = compress
    if write and isinstance(details, dict) and ('compress_level' in details):
        kwargs['compress_level'] = details['compress_level']
    return kwargs

def gzip_codec_from_name(filename: str) -> str | None:
    """Return ``gzip`` if *filename* declares compression by suffix."""
    lower = str(filename).lower()
    return 'gzip' if lower.endswith(_facade()._GZIP_SUFFIXES) else None

def resolve_text_codec(filename: str, compress=None) -> str | None:
    """Declare gzip from suffix and/or ``compress: gzip`` (CIP-0015).

    A ``.yml`` name is never treated as gzip. ``compress: gzip`` with a
    non-``.gz`` filename is an error.
    """
    by_name = _facade().gzip_codec_from_name(filename)
    if compress not in (None, 'gzip'):
        errmsg = f'Unknown compress codec "{compress}".'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    if compress == 'gzip' and (not by_name):
        errmsg = f'compress: gzip requires a .gz filename, got "{filename}".'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    return by_name

def _raise_if_undeclared_gzip(filename: str, compress=None) -> None:
    """Fail if a non-``.gz`` path contains gzip bytes (no magic sniffing to decode)."""
    if _facade().resolve_text_codec(filename, compress) == 'gzip':
        return
    if not _facade().os.path.isfile(filename):
        return
    with open(filename, 'rb') as fh:
        head = fh.read(2)
    if head == _facade().GZIP_MAGIC:
        errmsg = f'File "{filename}" is gzip-compressed but the name does not end in .gz; rename to .yml.gz / .json.gz or write uncompressed YAML.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)

@contextmanager
def open_text_store(filename, mode, compress=None, compress_level=6):
    """Open a YAML/JSON store as text, optionally gzip-wrapped.

    With mode ``w``, the store is replaced when the block ends without an error.
    """
    codec = _facade().resolve_text_codec(filename, compress)
    if mode in ('w', 'wt'):
        with replace_when_complete(filename) as partial:
            if codec == 'gzip':
                # Not ``gzip.open``, which would put the temporary name in the header.
                with (
                    open(partial, 'wb') as raw,
                    _facade().gzip.GzipFile(os.path.basename(filename), 'wb', compress_level, raw) as packed,
                    io.TextIOWrapper(packed, encoding='utf-8') as stream,
                ):
                    yield stream
            else:
                with open(partial, mode) as stream:
                    yield stream
    elif codec == 'gzip':
        gz_mode = mode if 't' in mode else f'{mode}t'
        with _facade().gzip.open(filename, gz_mode, encoding='utf-8', compresslevel=compress_level) as stream:
            yield stream
    else:
        with open(filename, mode) as stream:
            yield stream

def _legal_raw_in_yaml_block_scalar(data: str) -> bool:
    """True when every character in *data* can appear raw in a YAML block scalar.

    Newline and tab are allowed. Other C0 controls, DEL, CR, C1 controls
    (``U+0080``–``U+009F``), and the noncharacters ``U+FFFE`` / ``U+FFFF``
    cannot appear raw in a YAML stream. PyYAML's ``allow_block`` is too
    conservative for this gate: it is also false for tab, NBSP, and U+2028,
    which currently dump as block scalars and round-trip.
    """
    for ch in data:
        if ch in '\n\t':
            continue
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            return False
        if 0x80 <= code <= 0x9F:
            return False
        if code in (0xFFFE, 0xFFFF):
            return False
    return True


def multiline_str_representer(dumper, data):
    """Dump multiline strings as ``|`` when every character is legal raw.

    When a multiline string contains a character the YAML stream cannot
    carry raw, force double-quoted style so PyYAML escapes it. Leaving the
    style unset is not enough: PyYAML may emit NEL (``U+0085``) in single
    quotes, and reload then treats NEL as a line break.
    """
    if '\n' in data:
        if _legal_raw_in_yaml_block_scalar(data):
            return dumper.represent_scalar('tag:yaml.org,2002:str', data, style='|')
        # Double quotes, not style=None: NEL in single quotes does not round-trip.
        return dumper.represent_scalar('tag:yaml.org,2002:str', data, style='"')
    return dumper.represent_scalar('tag:yaml.org,2002:str', data)

# Custom dumper that forces block scalars for multiline strings
class LynguineSafeDumper(_facade().yaml.SafeDumper):

    def choose_scalar_style(self):
        """Override to force block scalar style for multiline strings."""
        # Call parent to get initial style choice
        if self.event.style:
            self.event.style = self.event.style
        # Default from parent
        elif not self.simple_key_context and (self.flow_level and self.event.value in '[]{}:,'):
            self.event.style = "'"
        # Force block literal style for multiline strings
        if '\n' in self.event.value and self.event.style == '|':
            # Keep the block scalar style that was requested
            return self.event.style
        return super().choose_scalar_style()

def _dig_mapping_path(mapping, path):
    """Return ``mapping`` value at a dotted path, or ``None`` if missing."""
    current = mapping
    for part in str(path).split('.'):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current

def _project_yaml_document_fields(data, fields):
    """Project a YAML document mapping to flat columns for constants use.

    ``fields`` entries may be:

    - a string top-level key or dotted path (``ghub.repository``);
    - a mapping with ``field`` and either ``path`` (dotted dig) or
      ``liquid`` (template rendered against the document as context).
    """
    if not isinstance(fields, list):
        raise ValueError(f'"fields" for yaml document projection must be a list, got {type(fields).__name__}.')
    projected = {}
    liquid_env = None
    for entry in fields:
        if isinstance(entry, str):
            if '.' in entry:
                projected[entry] = _facade()._dig_mapping_path(data, entry)
            else:
                projected[entry] = data.get(entry)
            continue
        if isinstance(entry, dict):
            if 'field' not in entry:
                raise ValueError('Each mapping in yaml "fields" must include a "field" name.')
            name = entry['field']
            if 'liquid' in entry:
                if liquid_env is None:
                    from ..util.liquid import lax_environment
                    liquid_env = lax_environment()
                from ..util.liquid import render_template
                projected[name] = render_template(liquid_env, entry['liquid'], data)
            elif 'path' in entry:
                projected[name] = _facade()._dig_mapping_path(data, entry['path'])
            else:
                projected[name] = data.get(name)
            continue
        raise ValueError(f'Unsupported yaml "fields" entry type {type(entry).__name__}; expected str or mapping.')
    return projected

def _yaml_mapping_to_frame(data, details):
    """Load a YAML mapping as a single-row DataFrame (constants / parameters)."""
    if 'fields' in details and details['fields'] is not None:
        data = _facade()._project_yaml_document_fields(data, details['fields'])
    if all(not isinstance(v, (list, dict)) for v in data.values()):
        index_name = details.get('index', 'value')
        return _facade()._store_frame(_facade().pd.DataFrame(data, index=[index_name]))
    # Nested values remain as cell objects (same pattern as read_markdown).
    return _facade()._store_frame(_facade().pd.DataFrame([data]))

def read_yaml(details):
    """
    Read data from a yaml file.

    A top-level YAML mapping is always treated as a **single-row** table
    (constants / parameters). All-scalar maps keep an explicit index
    (default ``value``). Maps with nested dict/list values become one row
    with those values as cell objects, matching ``read_markdown``.

    Optional ``fields`` projects the document before the row is formed
    (top-level keys, dotted paths, or ``field`` + ``path`` / ``liquid``).

    A YAML sequence of mappings remains a multi-row table.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    :raises ValueError: If the document is neither a mapping nor a sequence.
    """
    filename = _facade().extract_full_filename(details)
    data = _facade().read_yaml_file(filename, **_facade()._compress_kwargs(details, write=False))
    if isinstance(data, dict):
        return _facade()._yaml_mapping_to_frame(data, details)
    if isinstance(data, list):
        return _facade()._store_frame(_facade().pd.DataFrame(data))
    raise ValueError(f'YAML file "{filename}" must contain a mapping or a sequence of mappings for tabular load; got {type(data).__name__}.')

def read_markdown(details):
    """
    Read data from a markdown file.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = _facade().extract_full_filename(details)
    data = _facade().read_markdown_file(filename)
    return _facade()._store_frame(_facade().pd.DataFrame([data]))

def write_markdown(df, details):
    """
    Write data to a markdown file.

    :param df: The data to be written.
    :type df: pandas.DataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = _facade().extract_full_filename(details)
    data_dict = df.to_dict('records')
    # Remove all the nan and missing values from the dictionary.
    for num, entry in enumerate(data_dict):
        data_dict[num] = _facade().remove_nan(entry)
    _facade().write_markdown_file(data_dict, filename)

def write_yaml(df, details):
    """
    Write data to a yaml file.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = _facade().extract_full_filename(details)
    data_dict = df.to_dict('records')
    keep_nulls = bool(details.get('keep_nulls'))
    logical = None
    if isinstance(details, dict):
        logical = details.get('_logical_dtypes')
        if logical is None and isinstance(details.get('dtypes'), dict):
            logical = details.get('dtypes')
    if logical:
        from lynguine.util.dtypes import parse_dtypes_declaration, yaml_ready_value

        logical = parse_dtypes_declaration(logical, source='yaml')
        keep_nulls = True
    for num, entry in enumerate(data_dict):
        if keep_nulls:
            cleaned = {}
            for key, val in entry.items():
                if logical and key in logical:
                    cleaned[key] = yaml_ready_value(val, logical[key])
                elif isinstance(val, float) and _facade().pd.isna(val):
                    cleaned[key] = None
                else:
                    cleaned[key] = val
            data_dict[num] = cleaned
        else:
            data_dict[num] = _facade().remove_nan(entry)
    _facade().write_yaml_file(data_dict, filename, **_facade()._compress_kwargs(details))

def is_markdown_yaml_path(filename):
    """True when ``filename`` is a markdown file used as a YAML store."""
    root, ext = _facade().os.path.splitext(str(filename or ''))
    if ext.lower() == '.gz':
        _, ext = _facade().os.path.splitext(root)
    return ext.lower() in _facade()._MARKDOWN_YAML_EXTS

def _pop_markdown_body(data):
    """Take the document body from ``content`` (or legacy ``contents``)."""
    body = ''
    write_data = dict(data)
    if 'content' in write_data:
        body = write_data.pop('content')
        write_data.pop('contents', None)
    elif 'contents' in write_data:
        body = write_data.pop('contents')
    if _facade().pd.isna(body):
        body = ''
    return (write_data, body)

def read_yaml_file(filename, compress=None):
    """Read a yaml file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename``. Configured or
    untrusted names must go through ``extract_full_filename`` first (CIP-000A).
    ``.yml.gz`` is gzip YAML (CIP-0015); a ``.yml`` file whose bytes are
    gzip is an error (no magic-byte decode).

    A ``.md`` / ``.markdown`` path is YAML frontmatter plus a body. The
    body is stored as ``content`` so the file is a YAML mapping with one
    extra field, not a second document that ``safe_load`` would drop.
    """
    _facade()._raise_if_undeclared_gzip(filename, compress)
    if _facade().is_markdown_yaml_path(filename) and (not compress):
        return _facade()._read_yaml_markdown(filename)
    with _facade().open_text_store(filename, 'r', compress=compress) as stream:
        try:
            _facade().log.debug(f'Reading yaml file "{filename}"')
            data = _facade().safe_load_yaml(stream)
        except _facade().yaml.YAMLError as exc:
            _facade().log.warning(exc)
            data = {}
    return data

def _read_yaml_markdown(filename):
    """Load markdown frontmatter as a YAML mapping; body → ``content``."""
    with open(filename) as stream:
        try:
            _facade().log.debug(f'Reading yaml markdown file "{filename}"')
            post = _facade().frontmatter.load(stream)
        except _facade().yaml.YAMLError as exc:
            _facade().log.warning(exc)
            return {}
    meta = post.metadata
    if not isinstance(meta, dict):
        return meta
    data = dict(meta)
    if 'content' not in data:
        data['content'] = post.content or ''
    data.pop('contents', None)
    return data

def yaml_prep(data):
    """
    Prepare any fields for writing in yaml

    :param data: The data to be prepared.
    :type data: dict
    :return: The prepared data.
    :rtype: dict
    """
    writedata = data.copy()
    if type(writedata) is list:
        for num, el in enumerate(writedata):
            writedata[num] = yaml_prep(el)
        return writedata
    for key, item in writedata.items():
        # numpy parses strings as dtype specs, so "08…" (e.g. a sha256) raises.
        if isinstance(item, (str, bytes)):
            continue
        if _facade().pd.api.types.is_datetime64_dtype(item) or type(item) is _facade().pd.Timestamp:
            writedata[key] = item.strftime('%Y-%m-%d %H:%M:%S.%f')
    return writedata

def write_yaml_file(data, filename, compress=None, compress_level=6):
    """
    Write a yaml file from a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).
    ``.yml.gz`` writes gzip YAML (CIP-0015).

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the yaml file.
    :type filename: str
    """
    writedata = _facade().yaml_prep(data)
    if _facade().is_markdown_yaml_path(filename) and (not compress):
        payload = writedata
        if isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], dict):
            payload = payload[0]
        if isinstance(payload, dict):
            write_data, body = _facade()._pop_markdown_body(payload)
            _facade().write_markdown_file(write_data, filename, content=body)
            return
    _facade().log.debug(f'Writing yaml file "{filename}".')
    # The error is caught outside the block, so that a partial file is not kept.
    try:
        with _facade().open_text_store(filename, 'w', compress=compress, compress_level=compress_level) as stream:
            # Use custom dumper that forces block scalars for multiline strings
            _facade().yaml.dump(writedata, stream, Dumper=_facade().LynguineSafeDumper, sort_keys=False, allow_unicode=True)
    except _facade().yaml.YAMLError as exc:
        _facade().log.warning(f'Did not save "{filename}": {exc}')

def read_yaml_meta_file(filename):
    """
    Read meta information associated with a file as a yaml and return
    a python dictionary if it exists.

    :param filename: The filename of the file.
    :type filename: str
    :return: The meta information.
    :rtype: dict
    """
    metafile = filename + '.yml'
    if _facade().os.path.exists(metafile):
        data = _facade().read_yaml_file(metafile)
    else:
        data = {}
    return data

def write_yaml_meta_file(data, filename):
    """
    Write meta information associated with a file to a yaml.

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the file.
    :type filename: str
    """
    metafile = filename + '.yml'
    _facade().write_yaml_file(data, metafile)

def read_markdown_file(filename, include_content=True):
    """
    Read a markdown file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param filename: The filename of the markdown file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    :rtype: dict
    """
    with open(filename) as stream:
        try:
            _facade().log.debug(f'Reading markdown file {filename}')
            post = _facade().frontmatter.load(stream)
            data = post.metadata
            if include_content:
                data['content'] = post.content
        except _facade().yaml.YAMLError as exc:
            _facade().log.warning(exc)
            data = {}
    return data

def write_markdown_file(data, filename, content=None, include_content=True):
    """
    Write a markdown file from a python dictionary

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the markdown file.
    :type filename: str
    :param content: The content of the markdown file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    if content is None:
        if include_content and ('contents' in data or 'content' in data):
            write_data, content = _facade()._pop_markdown_body(data)
        else:
            if not include_content:
                content = ''
            write_data, _ = _facade()._pop_markdown_body(data)
    else:
        write_data, _ = _facade()._pop_markdown_body(data)
    _facade().log.debug(f'Writing markdown file "{filename}"')
    if _facade().pd.isna(content):
        content = ''
    post = _facade().frontmatter.Post(content, **write_data)
    # Serialize ourselves: older python-frontmatter ``dump`` encodes to bytes
    # and expects a binary file; newer versions write ``str`` and expect text
    # mode. ``dumps`` returns str in both — encode once and write binary.
    text = _facade().frontmatter.dumps(post, sort_keys=False)
    raw = text if isinstance(text, bytes) else text.encode('utf-8')
    with replace_when_complete(filename) as partial, open(partial, 'wb') as stream:
        stream.write(raw)

def write_url_file(data, filename, content, include_content=True):
    """
    Write a url to a file

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the url file.
    :type filename: str
    :param content: The content of the url file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    # This is with writing links to prefilled google forms in mind.
    raise NotImplementedError('The write url file function has not been implemented.')

def create_document_content(**kwargs):
    """
    Create a document content from the arguments.
    :param content: The content of the document.
    :type content: str
    :param filename: The filename of the document.
    :type filename: str
    :param directory: The directory of the document.
    :type directory: str
    :return: The data, filename and content of the document.
    :rtype: tuple
    """
    filename = _facade().extract_full_filename(kwargs)
    if 'content' in kwargs:
        content = kwargs['content']
    else:
        content = ''
    data = {}
    for key, item in kwargs.items():
        if key not in ['filename', 'directory', 'content']:
            data[key] = item
    return (data, filename, content)

def create_letter(**kwargs):
    """
    Create a markdown letter.
    :param content: The content of the letter.
    :type content: str
    :param filename: The filename of the letter.
    :type filename: str
    :param directory: The directory of the letter.
    :type directory: str
    :return: The data, filename and content of the letter.
    :rtype: tuple
    """
    data, filename, content = _facade().create_document_content(**kwargs)
    _facade().write_letter_file(data=data, filename=filename, content=content)

def write_letter_file(data, filename, content, include_content=True):
    """
    Write a letter file from a python dictionary

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the letter.
    :type filename: str
    :param content: The content of the letter.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    if include_content and content in data:
        write_data = {key: item for key, item in data.items() if key != 'content'}
        content = data[content]
    else:
        if not include_content:
            content = ''
        write_data = data
    _facade().log.debug(f'Writing markdown letter file "{filename}"')
    post = _facade().frontmatter.Post(content, **write_data)
    # Same version-safe write as write_markdown_file (dumps → utf-8 → wb).
    text = _facade().frontmatter.dumps(post, sort_keys=False)
    raw = text if isinstance(text, bytes) else text.encode('utf-8')
    with replace_when_complete(filename) as partial, open(partial, 'wb') as stream:
        stream.write(raw)

def write_formlink(data, filename, content, include_content=True):
    """
    Write a url to prepopulate a Google form
    """
    _facade().write_url_file(data, filename, content, include_content)

