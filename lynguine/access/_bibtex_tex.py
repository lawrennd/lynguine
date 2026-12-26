"""BibTeX, docx, talk, and TeX file helpers (CIP-0030).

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


def _facade():
    """Return the public io facade so monkeypatches on that module apply."""
    from lynguine.access import io as _io
    return _io

def read_bibtex(details):
    """
    Read data from a bibtex file.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = _facade().extract_full_filename(details)
    data = _facade().read_bibtex_file(filename)
    return (_facade()._store_frame(_facade().reorder_dataframe(_facade().pd.DataFrame(data), _facade().bibtex_column_order).sort_values(by=_facade().bibtex_sort_by).reset_index(drop=True)), details)

def write_bibtex(df, details):
    """
    Write data to a bibtex file.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    """
    filename = _facade().extract_full_filename(details)
    data_dict = df.to_dict('records')
    # Remove all the nan and missing values from the dictionary.
    for num, entry in enumerate(data_dict):
        data_dict[num] = _facade().remove_nan(entry)
    _facade().write_bibtex_file(data_dict, filename)

def read_bibtex_file(filename):
    """
    Read a bibtex file and return a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param filename: The filename of the bibtex file.
    :type filename: str
    :return: The data read from the file.
    :rtype: dict
    """
    parser = _facade().bp.bparser.BibTexParser()
    parser.ignore_nonstandard_types = False
    parser.homogenize_fields = False
    parser.common_strings = False
    with open(filename, 'r') as stream:
        _facade().log.debug(f'Reading bibtex file "{filename}"')
        data = _facade().bp.load(stream, parser)
    return _facade().reorder_dictionary(data.entries, _facade().bibtex_column_order)

def write_bibtex_file(data, filename):
    """
    Write a bibtex file from a python dictionary.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the bibtex file.
    :type filename: str
    """
    # Ensure that the data ID entries are unique
    ids = []
    for entry in data:
        if 'ID' in entry:
            ids.append(entry['ID'])
        else:
            raise ValueError(f'Entry {entry} does not have an ID field.')
    if len(ids) != len(set(ids)):
        raise ValueError(f'There are repeated IDs in the data.')
    # Ensure that the ids are valid keys for bibtex.
    for entry in data:
        # invalid bibtex identifier characters are: @',#}{~% and whitespace characters such as space, tab, newline, and carriage return.
        # Check they aren't in the ID.
        if re.search("[@',#}{~% \\t\\n\\r]", entry['ID']):
            raise ValueError(f"The ID {entry['ID']} contains invalid characters.")
    bibdata = _facade().bp.bibdatabase.BibDatabase()
    bibdata.entries = data
    writer = _facade().bp.bwriter.BibTexWriter()
    writer.indent = '  '
    writer.order_entries_by = _facade().bibtex_sort_by
    writer.display_order = _facade().bibtex_column_order
    with open(filename, 'w') as stream:
        _facade().log.debug(f'Writing bibtex file "{filename}".')
        _facade().bp.dump(bibdata, stream, writer)

def read_docx_file(filename, include_content=True):
    """
    Read information from a docx file.

    :param filename: The filename of the docx file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    :rtype: dict
    """
    directory = tempfile.gettempdir()
    tmpfile = _facade().os.path.join(directory, 'tmp.md')
    extra_args = []
    extra_args.append('--standalone')
    extra_args.append('--track-change=all')
    _facade().pypandoc.convert_file(filename, 'markdown', outputfile=tmpfile, extra_args=extra_args)
    data = _facade().read_markdown_file(tmpfile, include_content)
    return _facade().remove_nan(data)

def read_docx(details):
    """
    Read data from a docx file via pandoc markdown conversion.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    """
    filename = _facade().extract_full_filename(details)
    data = _facade().read_docx_file(filename)
    return _facade()._store_frame(_facade().pd.DataFrame([data]))

def read_talk_file(filename, include_content=True):
    """
    Read a markdown talk file.

    :param filename: The filename of the talk file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    """
    data = _facade().read_markdown_file(filename, include_content)
    return _facade().remove_nan(data)

def read_talk_include_file(filename, include_content=True):
    """
    Read a markdown talk include file.

    :param filename: The filename of the talk include file.
    :type filename: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    :return: The data read from the file.
    """
    data = _facade().read_markdown_file(filename, include_content)
    return _facade().remove_nan(data)

def write_docx_file(data, filename, content, include_content=True):
    """
    Write a docx file from a python dictionary.

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the docx file.
    :type filename: str
    :param content: The content of the docx file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    directory = tempfile.gettempdir()
    tmpfile = _facade().os.path.join(directory, 'tmp.md')
    _facade().write_markdown_file(data, tmpfile, content, include_content)
    _facade().log.debug(f'Converting markdown file "{tmpfile}" to docx file "{filename}"')
    extra_args = []
    if 'reference-doc' in data:
        extra_args.append('--reference-doc=' + data['reference-doc'])
    _facade().pypandoc.convert_file(tmpfile, 'docx', outputfile=filename, extra_args=extra_args)

def write_tex_file(data, filename, content, include_content=True):
    """
    Write a docx file from a python dictionary.

    :param data: The data to be written.
    :type data: dict
    :param filename: The filename of the docx file.
    :type filename: str
    :param content: The content of the docx file.
    :type content: str
    :param include_content: Whether to include the content in the data.
    :type include_content: bool
    """
    directory = tempfile.gettempdir()
    tmpfile = _facade().os.path.join(directory, 'tmp.md')
    _facade().write_markdown_file(data, tmpfile, content, include_content)
    _facade().log.debug(f'Converting markdown file "{tmpfile}" to tex file "{filename}"')
    extra_args = []
    _facade().pypandoc.convert_file(tmpfile, 'tex', outputfile=filename, extra_args=extra_args)

def read_txt_file(filename):
    """Read a text file and return a dictionary with the content.

    Trusted-caller I/O: does not confine ``filename`` (CIP-000A).
    """
    with open(filename, 'r') as f:
        content = f.read()
    return {'content': content}

def read_file(filename):
    """ "Attempt to read the file given the extention."""
    typ = _facade().extract_file_type(filename)
    return _facade().default_file_reader(typ)(filename)

