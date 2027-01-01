"""Liquid template helpers (CIP-0007 util layer, CIP-0022 Liquid 3).

LAYER: access-safe / compute-shared. Used by assess compute for rendering;
must not import ``lynguine.assess``.
"""

import os
import urllib.parse
from functools import lru_cache

import liquid as liq  # More descriptive alias
import numpy as np
from liquid import FilterContext
from liquid.filters.date import date as _liquid_date

import lynguine
from lynguine.util.dates import warn_if_clock_needed
from lynguine.util.misc import remove_nan


def liquid_root_identifiers(source, env=None):
    """Return root Liquid variable names referenced by a template.

    Dot paths and indexes contribute only the first segment:
    ``{{ store_status.output.path }}`` → ``{"store_status"}``,
    ``{{ embeddings[0] }}`` → ``{"embeddings"}``. Assigned locals
    (``{% assign x = store_status %}{{ x }}``) are omitted; the
    referenced global (``store_status``) is kept.

    Parse with a strict Environment by default so syntax errors raise
    and CIP-0016 can fall back to full ``mapping()``. Do not pass the
    Compute lax env here — lax parsing swallows bad tags.

    :param source: Liquid template source.
    :type source: str
    :param env: Optional Liquid environment. If omitted, a default
        strict ``Environment`` is used.
    :return: Root identifiers named by the template.
    :rtype: set[str]
    """
    parse_env = env if env is not None else liq.Environment()
    template = parse_env.parse(source)
    return set(template.global_variables())


def lax_environment(**kwargs):
    """Return a Liquid 3 environment that matches Liquid 2 ``Mode.LAX``.

    Unknown tags and missing variables render as empty rather than raising.
    """
    kwargs.setdefault("parser", liq.LaxLegacyParser)
    return liq.Environment(**kwargs)


def _python_bools(value):
    """Return ``value`` with any numpy booleans in it as Python ones.

    Liquid only treats Python's own ``False`` as false. Lists, tuples and
    dictionaries are searched, and copied only if something in them changes.
    """
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, dict):
        changed = {
            key: new
            for key, item in value.items()
            if (new := _python_bools(item)) is not item
        }
        return {**value, **changed} if changed else value
    if isinstance(value, (list, tuple)):
        items = [_python_bools(item) for item in value]
        if all(new is item for new, item in zip(items, value, strict=True)):
            return value
        return items if isinstance(value, list) else tuple(items)
    return value


def render_template(env, source, mapping=None, **kwargs):
    """Parse ``source`` and render with a mapping.

    Callers may still pass template variables as kwargs. Liquid 3
    ``Template.render`` takes a mapping, not keyword arguments.

    A boolean column holds numpy booleans. They are rendered as Python ones, so
    that a false value is false in a condition.
    """
    data = dict(mapping or {})
    data.update(kwargs)
    return env.parse(source).render(_python_bools(data))


def environment_settings(env):
    """Return a copy of the filters, tags and other settings of an environment."""
    return {
        name: dict(value) if isinstance(value, dict) else value
        for name, value in vars(env).items()
    }


@lru_cache(maxsize=1)
def _standard_environment():
    """lynguine's own environment. It is shared, so nothing may change it."""
    return register_liquid_filters(lax_environment())


def render_liquid(template, **kwargs):
    """Render a Liquid template with lynguine's own settings and filters.

    This is the compute function ``render_liquid``. An engine whose Liquid settings
    have been changed uses ``lynguine.util.text.render_liquid`` instead.

    :param template: The template to be rendered.
    :type template: str
    :param kwargs: Values for the template. Missing ones (NaN) are left out.
    :return: The rendered template.
    :rtype: str
    """
    return render_template(_standard_environment(), template, remove_nan(kwargs))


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
        env = liq.Environment(loader=liq.FileSystemLoader(template_path))
        return env
    except Exception as e:
        # Handle specific exceptions as needed
        raise RuntimeError(f"Failed to load template environment: {e}") from e


def _string_filter(fn):
    """Wrap a string helper as a Liquid 3 filter callable."""

    def wrapped(context: FilterContext, left: object, *args, **kwargs):
        return fn(context.to_str(left, ""), *args, **kwargs)

    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _date(context: FilterContext, obj: object, fmt: str) -> object:
    """Liquid's own ``date`` filter, with a warning if it reads the clock (CIP-0044)."""
    result = _liquid_date(context, obj, fmt)
    if fmt and result is not obj:
        warn_if_clock_needed(obj)
    return result


def add_date_filter(env):
    """Make ``date`` warn when it reads the clock. Its results do not change."""
    env.filters["date"] = _date
    return env


def register_liquid_filters(env):
    """Install lynguine's custom filters on a Liquid 3 environment."""
    add_date_filter(env)
    env.filters["url_escape"] = _string_filter(url_escape)
    env.filters["markdownify"] = _string_filter(markdownify)
    env.filters["relative_url"] = _string_filter(relative_url)
    env.filters["absolute_url"] = _string_filter(absolute_url)
    env.filters["to_i"] = _string_filter(to_i)
    return env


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
    except UnicodeEncodeError as err:
        raise ValueError("String encoding to UTF-8 failed") from err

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
        raise ValueError(f"Error converting markdown to HTML: {e}") from e

def relative_url(string):
    """
    Filter to convert to a relative_url a jupyter notebook under liquid

    :param string: The string to be converted to a relative url.
    :type string: str
    :return: The relative url.
    :rtype: str
    """
    return urllib.parse.urljoin("/notebooks/", string.lstrip('/'))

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

def to_i(string):
    """
    Filter to convert the liquid entry to an integer under liquid.

    :param string: The string to be converted to an integer.
    :type string: str
    :return: The integer value.
    :rtype: int
    """
    try:
        if not string:
            return 0
        try:
            return int(string)
        except ValueError:
            # Only text such as "3.7" goes through float, which rounds large numbers.
            return int(float(string))
    except (ValueError, OverflowError) as err:
        raise ValueError(f"Invalid input for conversion to integer: '{string}'") from err
