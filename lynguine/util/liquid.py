"""Liquid template helpers (CIP-0007 util layer).

LAYER: access-safe / compute-shared. Used by assess compute for rendering;
must not import ``lynguine.assess``.
"""

import os
import lynguine
import liquid as liq  # More descriptive alias
import urllib.parse

from liquid.filter import string_filter


def liquid_root_identifiers(source, env=None):
    """Return root Liquid variable names referenced by a template.

    Dot paths and indexes contribute only the first segment:
    ``{{ store_status.output.path }}`` → ``{"store_status"}``,
    ``{{ embeddings[0] }}`` → ``{"embeddings"}``. Assigned locals
    (``{% assign x = store_status %}{{ x }}``) are omitted; the
    referenced global (``store_status``) is kept.

    Parse with a strict Environment by default so syntax errors raise
    and CIP-0016 can fall back to full ``mapping()``. Do not pass the
    Compute ``Mode.LAX`` env here — LAX swallows bad tags.

    :param source: Liquid template source.
    :type source: str
    :param env: Optional Liquid environment. If omitted, a default
        strict ``Environment`` is used.
    :return: Root identifiers named by the template.
    :rtype: set[str]
    """
    parse_env = env if env is not None else liq.Environment()
    template = parse_env.from_string(source)
    return set(template.global_variables())


def load_template_env(ext=".md", template_dir=None):
    """
    Load in the templates to be used for lists.

    :param ext: The extension of the templates to be loaded, default is Markdown.
    :type ext: str
    :param template_dir: Optional custom directory for templates.
    :type template_dir: str or None
    :return: The template environment.
    :rtype: liquid.Environment
    """
    if template_dir is None:
        template_dir = os.path.join(os.path.dirname(lynguine.__file__), "templates")

    template_path = [template_dir]
    try:
        # Check if we're using a newer or older version of python-liquid
        if hasattr(liq, 'loaders'):
            # Older version with loaders as an attribute
            env = liq.Environment(loader=liq.loaders.FileExtensionLoader(search_path=template_path, ext=ext))
        else:
            # Newer version where FileSystemLoader is directly in the package
            env = liq.Environment(loader=liq.FileSystemLoader(template_path))
        return env
    except Exception as e:
        # Handle specific exceptions as needed
        raise RuntimeError(f"Failed to load template environment: {e}")

from liquid.filter import string_filter

@string_filter
def url_escape(string):
    """
    Filter to escape urls for liquid

    :param string: The string to be escaped.
    :type string: str
    :return: The escaped string.
    :rtype: str
    """
    try:
        return urllib.parse.quote(string.encode('utf8'))
    except UnicodeEncodeError:
        raise ValueError("String encoding to UTF-8 failed")

@string_filter
def markdownify(string):
    """
    Filter to convert markdown to html for liquid

    :param string: The string to be converted to html.
    :type string: str
    :return: The html.
    :rtype: str
    """
    try:
        return lynguine.util.misc.markdown2html(string)
    except Exception as e:
        raise ValueError(f"Error converting markdown to HTML: {e}")

@string_filter
def relative_url(string):
    """
    Filter to convert to a relative_url a jupyter notebook under liquid

    :param string: The string to be converted to a relative url.
    :type string: str
    :return: The relative url.
    :rtype: str
    """
    return urllib.parse.urljoin("/notebooks/", string.lstrip('/'))

@string_filter
def absolute_url(string):
    """
    Filter to convert to an absolute_url a jupyter notebook under liquid

    :param string: The string to be converted to an absolute url.
    :type string: str
    :return: The absolute url.
    :rtype: str
    """
    base_url = "http://localhost:8888/notebooks/"
    # Remove leading slashes to avoid urljoin treating the path as absolute
    return urllib.parse.urljoin(base_url, string.lstrip('/'))

@string_filter
def to_i(string):
    """
    Filter to convert the liquid entry to an integer under liquid.

    :param string: The string to be converted to an integer.
    :type string: str
    :return: The integer value.
    :rtype: int
    """
    try:
        if string:
            return int(float(string))
        return 0
    except ValueError:
        raise ValueError(f"Invalid input for conversion to integer: '{string}'")
   
