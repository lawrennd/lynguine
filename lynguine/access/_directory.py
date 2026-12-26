"""Directory glob readers and writers (CIP-0030).

Public names are re-exported from ``lynguine.access.io``.
"""
from __future__ import annotations

import codecs
import difflib
import os
import errno
import glob
import gzip
import fnmatch
import functools
from contextlib import contextmanager
from datetime import datetime

import sys
import re
import tempfile

import yaml
import json

import numpy as np
import pandas as pd

import frontmatter
import pypandoc

import bibtexparser as bp


from ._yaml_markdown import (
    read_yaml_file,
    read_markdown_file,
    read_yaml_meta_file,
    write_yaml_file,
    write_markdown_file,
    write_yaml_meta_file,
)
from ._tabular import read_json_file, write_json_file
from ._bibtex_tex import (
    read_bibtex_file,
    read_file,
    read_docx_file,
    write_bibtex_file,
    write_docx_file,
)


def _facade():
    """Return the public io facade so monkeypatches on that module apply."""
    from lynguine.access import io as _io
    return _io

def _relative_posix(path, directory):
    """Return ``path`` relative to ``directory`` with POSIX separators."""
    rel = _facade().os.path.relpath(_facade().os.path.realpath(path), _facade().os.path.realpath(directory))
    return rel.replace('\\', '/')

def _store_path_fields(filename, source_directory=None):
    """Return ``(root, directory, basename)`` for directory-source store_fields.

    When ``source_directory`` is the glob root, the directory field is
    relative to that root even if cwd is a child view (CIP-0018 inherit
    bind). ``extract_root_directory`` uses cwd as a prefix and otherwise
    keeps only the last path component, which truncated catalog
    ``configPath`` values and 404'd listing links.
    """
    split_path = _facade().os.path.split(filename)
    if source_directory:
        rel = _facade()._relative_posix(split_path[0], source_directory)
        if rel in ('.', ''):
            rel = '.'
        root = _facade().sub_path_environment(_facade().os.path.realpath(source_directory))
        return (root, rel, split_path[1])
    root, direc = _facade().extract_root_directory(split_path[0])
    return (root, direc, split_path[1])

def _matches_exclude(rel_posix, patterns):
    """True if a POSIX-relative path matches any directory-source exclude glob.

    ``prefix/**`` matches ``prefix`` itself and every descendant. Other
    patterns use ``fnmatch`` against the relative path (and the basename).
    """
    rel = (rel_posix or '').lstrip('./')
    if not rel or rel == '.':
        return False
    for raw in patterns or []:
        if raw is None:
            continue
        pat = str(raw).replace('\\', '/')
        if not pat:
            continue
        if pat.endswith('/**'):
            prefix = pat[:-3].rstrip('/')
            if prefix == '':
                return True
            if rel == prefix or rel.startswith(prefix + '/'):
                return True
            continue
        if _facade().fnmatch.fnmatch(rel, pat) or _facade().fnmatch.fnmatch(_facade().os.path.basename(rel), pat):
            return True
    return False

def read_directory(details, filereader=None, filereader_args={}, default_glob='*', source=None, batch_reader=None):
    """
    Read data from a directory of files.

    Opt-in ``recursive: true`` on a source entry (or on ``details``) enables
    ``glob.glob(..., recursive=True)`` so patterns such as ``**/*.yml`` walk
    nested trees. Default is non-recursive; ``**`` is only meaningful when
    ``recursive`` is true (CIP-000F).

    Opt-in ``fields`` on a source entry (or on ``details``) projects each
    mapping-valued file to the listed top-level keys before normalize
    (CIP-000F). Absent ``fields`` keeps full-document behaviour.

    ``include_start_directory`` (source entry or ``details``, default
    ``True``) controls whether matches whose immediate parent is the source
    ``directory`` itself are kept. Set ``False`` for descendants-only
    discovery (e.g. nested ``**/_referia.yml`` without the file in ``.``).

    Opt-in ``payload_field`` (source entry or ``details``) wraps a file whose
    top level is a list as ``{payload_field: list}``, giving one row per file
    with a list cell that ``explode`` can consume (CIP-0036).

    ``columns`` on a source entry is read only when ``batch_reader`` is given,
    and is passed to that reader as a column projection (CIP-0037). It is
    never taken from ``details``: a store's top-level ``columns`` already
    declares columns that finalisation creates when missing, and the
    Interface appends mapped names to it. The other directory readers ignore
    ``columns``.

    Opt-in ``exclude`` (source entry or ``details``, list of glob strings)
    drops matches whose path relative to the source directory matches any
    pattern after glob / regexp / ``include_start_directory`` (CIP-0018).
    ``today/**`` omits that directory and everything under it. Absent or
    empty ``exclude`` keeps today's match set.

    :param details: The details of the directory to be read.
    :type details: dict
    :param filereader: The function to be used to read the file.
    :type filereader: function
    :param filereader_args: The arguments to be passed to the filereader.
    :type filereader_args: dict
    :param default_glob: The default glob to be used if none is specified.
    :type default_glob: str
    :param source: The source information for the data.
    :type source: dict
    :param batch_reader: Optional replacement for ``read_files``. Called as
        ``batch_reader(filelist, store_fields, source_directory=..., columns=...)``
        once per source entry and returns a frame (CIP-0037).
    :type batch_reader: function or None
    :raises ValueError: if the same filename is specified multiple times.
    """
    # Batches of (confined paths, fields, directory, payload_field, columns)
    # so per-source options apply.
    batches = []
    if 'source' in details:
        sources = details['source']
        if type(sources) is not list:
            sources = [sources]
        for source in sources:
            if 'glob' in source:
                glob_text = source['glob']
            else:
                glob_text = default_glob
            if 'directory' in source:
                directory = _facade().os.path.expandvars(source['directory'])
                # Make relative paths relative to base_directory if specified
                if not _facade().os.path.isabs(directory) and 'base_directory' in details:
                    directory = _facade().os.path.join(details['base_directory'], directory)
                directory = _facade().confine_configured_path(directory, details)
            else:
                directory = '.'
            # Source entry wins; else top-level details; default false.
            recursive = bool(source.get('recursive', details.get('recursive', False)))
            include_start_directory = source.get('include_start_directory', details.get('include_start_directory', True))
            if 'fields' in source:
                fields = source['fields']
            else:
                fields = details.get('fields')
            payload_field = source.get('payload_field', details.get('payload_field'))
            columns = source.get('columns')
            globname = _facade().os.path.join(directory, glob_text)
            # glob.glob already returns paths that include the directory prefix;
            # do not rejoin directory onto matches (relative dirs double-joined).
            newfiles = _facade().glob.glob(globname, recursive=recursive)
            _facade().log.debug(f'Reading directory "{globname}" recursive={recursive} include_start_directory={include_start_directory} matches={len(newfiles)}')
            if len(newfiles) == 0:
                _facade().log.warning(f'No files match "{globname}"')
            if 'regexp' in source:
                regexp = source['regexp']
                addfiles = [filename for filename in newfiles if _facade().re.match(regexp, _facade().os.path.basename(filename))]
                if len(addfiles) == 0:
                    _facade().log.warning(f'No files match "regexp"')
            else:
                addfiles = newfiles
            if include_start_directory is False:
                start_dir = _facade().os.path.realpath(directory)
                addfiles = [filename for filename in addfiles if _facade().os.path.realpath(_facade().os.path.dirname(filename)) != start_dir]
            exclude = source.get('exclude', details.get('exclude', []))
            if exclude in (None, False):
                exclude = []
            elif isinstance(exclude, str):
                exclude = [exclude]
            if exclude:
                kept = []
                dropped = 0
                for filename in addfiles:
                    rel = _facade()._relative_posix(filename, directory)
                    if _facade()._matches_exclude(rel, exclude):
                        dropped += 1
                        continue
                    kept.append(filename)
                addfiles = kept
                _facade().log.debug(f'exclude={list(exclude)} dropped={dropped} kept={len(addfiles)}')
            if addfiles:
                confined = [_facade().confine_configured_path(filename, details) for filename in addfiles]
                batches.append((confined, fields, directory, payload_field, columns))
        if len(batches) == 0:
            _facade().log.warning(f'No files in "{sources}".')
    else:
        _facade().log.warning(f'No source in "{details}".')
    all_files = [filename for files, _fields, _directory, _payload_field, _columns in batches for filename in files]
    if len(all_files) != len(set(all_files)):
        errmsg = 'There are repeated files listed in the file list.'
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    frames = []
    for filelist, fields, directory, payload_field, columns in batches:
        if batch_reader is not None:
            frames.append(batch_reader(filelist, details['store_fields'], source_directory=directory, columns=columns))
            continue
        frames.append(_facade().read_files(filelist, details['store_fields'], filereader, filereader_args, fields=fields, source_directory=directory, payload_field=payload_field))
    if not frames:
        return _facade().pd.DataFrame()
    if len(frames) == 1:
        return _facade()._store_frame(frames[0])
    return _facade()._store_frame(_facade().pd.concat(frames, ignore_index=True))

def read_parquet_directory(details):
    """Read every Parquet file under the ``source`` entries as rows (CIP-0037).

    Takes the same ``source`` entries as the other directory readers
    (``directory``, ``glob``, ``recursive``, ``regexp``, ``exclude``,
    ``include_start_directory``); ``glob`` defaults to ``*.parquet``. An
    optional ``columns`` list on a source entry projects that entry's files at
    read time. Top-level ``columns`` keeps its usual meaning (columns to
    create when missing) and is not a projection. Read-only; use
    ``type: parquet`` to write.

    Under ``projection: partial`` (CIP-0033), ``select_columns`` or
    ``ignore_columns`` on ``details`` further narrows each file at read time;
    names a file lacks are skipped, and the path fields are always kept.
    """
    details = _facade().update_store_fields(details)
    globname = details.get('glob')
    if globname is None or globname == '':
        globname = '*.parquet'
    batch_reader = _facade().read_parquet_files
    partial = _facade()._partial_projection(details)
    if partial is not None:
        extra = _facade()._rename_keys(details)
        batch_reader = _facade().functools.partial(_facade().read_parquet_files, narrow=lambda names: partial.narrow(names, extra))
    return _facade().read_directory(details=details, default_glob=globname, source=details.get('source'), batch_reader=batch_reader)

def write_directory(df, details, filewriter=None, filewriter_args={}):
    """
    Write scoring data to a directory of files.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    :param filewriter: The function to be used to write the file.
    :type filewriter: function
    :param filewriter_args: The arguments to be passed to the filewriter.
    :type filewriter_args: dict
    :raises ValueError: if the same filename is specified multiple times.
    """
    filename_field = details['store_fields']['filename']
    directory_field = details['store_fields']['directory']
    root_field = details['store_fields']['root']
    filenames = []
    # Check that none of the filenames are the same.
    for index, row in df.iterrows():
        # Don't write a file that contains only nulls
        if not row.isnull().values.all():
            directoryname = _facade().os.path.expandvars(_facade().os.path.join(row[root_field], row[directory_field]))
            # Make relative paths relative to base_directory if specified
            if not _facade().os.path.isabs(directoryname) and 'base_directory' in details:
                directoryname = _facade().os.path.join(details['base_directory'], directoryname)
            fullfilename = _facade().confine_configured_path(_facade().os.path.join(directoryname, row[filename_field]), details)
            directoryname = _facade().os.path.dirname(fullfilename)
            if not _facade().os.path.exists(directoryname):
                _facade().os.makedirs(directoryname)
            if fullfilename in filenames:
                raise ValueError('The specified filed name "{fullfilename}" has already been used for a different row of the data.')
            filenames.append(fullfilename)
            if filewriter is None:
                typ = _facade().extract_file_type(fullfilename)
                filewriter = _facade().default_file_writer(typ)
            row_dict = row.to_dict()
            row_dict = _facade().remove_nan(row_dict)
            # Don't save the file information because that's situational.
            del row_dict[filename_field]
            del row_dict[root_field]
            del row_dict[directory_field]
            if filewriter_args is None:
                filewriter(row_dict, fullfilename)
            else:
                filewriter(row_dict, fullfilename, **filewriter_args)

def default_file_reader(typ):
    """
    Return the default file reader for a given type.

    :param typ: The type of file to be read.
    :type typ: str
    :return: The default file reader.
    :rtype: function
    :raises ValueError: if the type is not recognised.
    """
    if typ == 'markdown':
        return _facade().read_markdown_file
    if typ == 'yaml':
        return _facade().read_yaml_file
    if typ == 'json':
        return _facade().read_json_file
    if typ == 'bibtex':
        return _facade().read_bibtex_file
    if typ == 'docx':
        return _facade().read_docx_file
    if typ == 'txt':
        return _facade().read_txt_file
    raise ValueError(f'Unrecognised type of file "{typ}".')

def default_file_writer(typ):
    """
    Return the default file writer for a given type.

    :param typ: The type of file to be written.
    :type typ: str
    :return: The default file writer.
    :rtype: function
    :raises ValueError: if the type is not recognised.
    """
    if typ == 'markdown':
        return _facade().write_markdown_file
    if typ == 'yaml':
        return _facade().write_yaml_file
    if typ == 'json':
        return _facade().write_json_file
    if typ == 'bibtex':
        return _facade().write_bibtex_file
    if typ == 'docx':
        return _facade().write_docx_file
    raise ValueError(f'Unrecognised type of file "{typ}".')

directory_readers = [{'default_glob': '*.yml', 'filereader': read_yaml_file, 'name': 'read_yaml_directory', 'docstr': 'Read a directory of yaml files.'}, {'default_glob': '*.json', 'filereader': read_json_file, 'name': 'read_json_directory', 'docstr': 'Read a directory of json files.'}, {'default_glob': '*.bib', 'filereader': read_bibtex_file, 'name': 'read_bibtex_directory', 'docstr': 'Read a directory of bibtex files.'}, {'default_glob': '*.md', 'filereader': read_markdown_file, 'name': 'read_markdown_directory', 'docstr': 'Read a directory of markdown files.'}, {'default_glob': '*', 'filereader': read_file, 'name': 'read_plain_directory', 'docstr': 'Read a directory of files.'}, {'default_glob': '*', 'filereader': read_yaml_meta_file, 'name': 'read_meta_directory', 'docstr': 'Read a directory of yaml meta files.'}, {'default_glob': '*.docx', 'filereader': read_docx_file, 'name': 'read_docx_directory', 'docstr': 'Read a directory of word files.'}]

directory_writers = [{'filewriter': write_json_file, 'name': 'write_json_directory', 'docstr': 'Write a directory of json files.'}, {'filewriter': write_yaml_file, 'name': 'write_yaml_directory', 'docstr': 'Write a directory of yaml files.'}, {'filewriter': write_markdown_file, 'name': 'write_markdown_directory', 'docstr': 'Write a directory of markdown files.'}, {'filewriter': write_yaml_meta_file, 'name': 'write_meta_directory', 'docstr': 'Write a directory of yaml meta files.'}]

def gdrf_(default_glob, filereader, name='', docstr=''):
    """
    Function generator for different directory readers.

    :param default_glob: The default glob to be used for the directory reader.
    :type default_glob: str
    :param filereader: The function to be used to read the files.
    :type filereader: function
    :param name: The name of the function to be created.
    :type name: str
    :param docstr: The docstring for the function to be created.
    :type docstr: str
    :return: The function to be created.
    :rtype: function
    """

    def directory_reader(details):
        """
        Return a function for reading the directory.

        :param details: The details of the directory to be read.
        :type details: dict
        :return: The directory reader function
        :rtype: function
        """
        details = _facade().update_store_fields(details)
        globname = None
        if 'glob' in details:
            globname = details['glob']
        if globname is None or globname == '':
            globname = default_glob
        if 'source' in details:
            source = details['source']
        else:
            source = None
        return _facade().read_directory(details=details, filereader=filereader, default_glob=globname, source=source)
    directory_reader.__name__ = name
    directory_reader.__doc__ = docstr
    return directory_reader

def update_store_fields(details):
    """
    Add default store fields values

    :param details: The details to update with.
    :type details: dict
    :return: The updated details.
    :rtype: dict
    """
    # TK: Perhaps this should be set in config defaults somewhere.
    # Extracts info about where the directory read file data is to be written.
    if 'store_fields' not in details:
        details['store_fields'] = {'directory': 'sourceDirectory', 'filename': 'sourceFilename', 'root': 'sourceRoot'}
    else:
        if 'directory' not in details['store_fields']:
            details['store_fields']['directory'] = 'sourceDirectory'
        if 'filename' not in details['store_fields']:
            details['store_fields']['filename'] = 'sourceFilename'
        if 'root' not in details['store_fields']:
            details['store_fields']['root'] = 'sourceRoot'
    return details

def gdwf_(filewriter, name='', docstr=''):
    """
    Function generator for different directory writers.

    :param filewriter: The function to be used to write the files.
    :type filewriter: function
    :param name: The name of the function to be created.
    :type name: str
    :param docstr: The docstring for the function to be created.
    :type docstr: str
    :return: The function to be created.
    :rtype: function
    """

    def directory_writer(df, details):
        """
        Return a function for writing the directory.

        :param df: The data to be written.
        :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
        :param details: The details of the directory to be written.
        :type details: dict
        :return: The directory writer function
        :rtype: function
        """
        details = _facade().update_store_fields(details)
        return _facade().write_directory(df=df, details=details, filewriter=filewriter)
    directory_writer.__name__ = name
    directory_writer.__doc__ = docstr
    return directory_writer

def populate_directory_readers(readers):
    """
    Populate the directory readers automatically creates functions for reading directories.

    :param readers: The readers to be created.
    :type readers: list
    """
    this_module = _facade()
    for reader in readers:
        setattr(this_module, reader['name'], gdrf_(**reader))

def populate_directory_writers(writers):
    """
    This function automatically create functions for writing directories.

    :param writers: The writers to be created.
    :type writers: list
    """
    this_module = _facade()
    for writer in writers:
        setattr(this_module, writer['name'], gdwf_(**writer))

read_yaml_directory = gdrf_(**directory_readers[0])

read_json_directory = gdrf_(**directory_readers[1])

read_bibtex_directory = gdrf_(**directory_readers[2])

read_markdown_directory = gdrf_(**directory_readers[3])

read_plain_directory = gdrf_(**directory_readers[4])

read_meta_directory = gdrf_(**directory_readers[5])

read_docx_directory = gdrf_(**directory_readers[6])

write_json_directory = gdwf_(**directory_writers[0])

write_yaml_directory = gdwf_(**directory_writers[1])

write_markdown_directory = gdwf_(**directory_writers[2])

write_meta_directory = gdwf_(**directory_writers[3])

populate_directory_readers(directory_readers)

populate_directory_writers(directory_writers)

