"""Liquid mapping and viewer/tally presentation helpers (CIP-0030).

Public methods remain on ``CustomDataFrame`` via ``ViewsMixin``.
"""


from collections.abc import Mapping
from typing import TYPE_CHECKING

from ..config.interface import Interface
from ..util.liquid import liquid_root_identifiers
from ..util.misc import remove_nan, to_camel_case

if TYPE_CHECKING:
    from .data import CustomDataFrame


def _facade():
    """Return the public assess.data facade so monkeypatches still apply."""
    from lynguine.assess import data as _data
    return _data


def _given(index, selector, subindex):
    """The arguments that say which record and entry to use, without those left out."""
    where = {'index': index, 'selector': selector, 'subindex': subindex}
    return {name: value for name, value in where.items() if value is not None}


class ViewsMixin:
    """Presentation views over the authoritative CustomDataFrame store.

    Only ``CustomDataFrame`` uses this class, so ``self`` is annotated as one.
    """

    def update_name_column_map(self: "CustomDataFrame", name: str, column: str) -> None:
        """
        Update the map from valid variable names to columns in the data frame. Valid variable names are needed e.g. for Liquid filters.

        :param name: The name of the variable.
        :type name: str
        :param column: The column in the data frame.
        :type column: str
        """
        if column in self._column_name_map and self._column_name_map[column] != name:
            original_name = self._column_name_map[column]
            # Check if the original name is an auto-generated mapping
            # Auto-generated mappings are either:
            # 1. Identity mappings: column -> column (for valid variable names)
            # 2. camelCase mappings: to_camel_case(column) -> column (for invalid variable names)
            # lynguine should be strict - no implicit overrides allowed
            errmsg = f'''Column "{column}" already exists in the name-column map and there's an attempt to update its value to "{name}" when it's original value was "{original_name}" and that would lead to unexpected behaviours. Try looking to see if you're setting column values to different names across different files and/or file loaders.'''
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        self._name_column_map[name] = column
        self._column_name_map[column] = name

    def _resolve_entry(self: "CustomDataFrame", index, selector, subindex):
        """
        Fill in the parts of an explicit record and entry that were left out (CIP-0040).

        The selector defaults to the current one. The subindex defaults to the one that
        ``_default_subindex`` gives for the record, not to the current one, which
        belongs to the record in focus. The focus is not moved.

        :returns: The index, selector and subindex. The subindex is None if there is no
            selector, or if the record has no entries.
        :raises KeyError: If the index, selector or subindex is not found.
        :raises ValueError: If there is a selector or subindex but no index, or a
            subindex but no selector.
        """
        error = None
        if index is None:
            error = ValueError('A selector or subindex needs an index.')
        elif index not in self.index:
            error = KeyError(f'Index "{index}" not found in data')
        elif selector is not None and selector not in self.get_selectors():
            error = KeyError(f'Selector "{selector}" is not a series column')
        if error is None:
            if selector is None:
                selector = self._selector
            if subindex is None:
                if selector is not None:
                    subindex = self._default_subindex(index, selector)
            elif selector is None:
                error = ValueError('A subindex needs a selector.')
            elif subindex not in self.get_subindices(index=index, selector=selector):
                error = KeyError(f'Subindex "{subindex}" not found in column "{selector}" for index "{index}"')
        if error is not None:
            _facade().log.error(str(error))
            raise error
        return index, selector, subindex

    def _default_subindex(self: "CustomDataFrame", index, selector):
        """
        The entry to use when an index is given without a subindex: the last.

        A subclass whose ``get_subindex`` has another default should override this.

        :returns: The subindex, or None if the record has no entries.
        """
        subindices = self.get_subindices(index=index, selector=selector)
        return subindices[-1] if len(subindices) > 0 else None

    def _default_mapping(self: "CustomDataFrame"):
        """
        Generate the default mapping from config or from columns

        :returns: dictionary of mapping between variable names and column values
        :rtype: dict
        """
        return self._name_column_map

    def mapping(self: "CustomDataFrame", mapping=None, series=None, names=None, *, index=None, selector=None, subindex=None):
        """
        Generate dictionary of mapping between variable names and column values.

        No-arg ``mapping()`` returns every mapped column on the current row.
        ``mapping(names=["store_status"])`` fetches only those names. Names
        that are not in the name-column map are omitted. A name that is in
        the map whose column is absent still raises KeyError.

        Subset and full maps for the current index are memoized. The cache
        is a per-object render memo, not a second data store; it is cleared
        on ``set_index``, ``set_selector``, ``set_subindex``, ``set_value``, and
        new ``from_flow`` instances.

        :param mapping: mapping to use, if None use default mapping
        :param series: series to use, if None use current series
        :param names: optional iterable of variable names to fetch
        :param index: The record to use, without moving the focus. If None, use the
            focus. Not used if ``series`` is given.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: dictionary of mapping between variable names and column values
        :rtype: dict
        """
        # Ensure the index is in the mapping if it has a name and is not already present
        if self.index.name and self.index.name not in self._column_name_map:
            self.update_name_column_map(name=self.index.name, column=self.index.name)
        explicit_mapping = mapping
        cache_key = None
        entry = None
        if series is None and _given(index, selector, subindex):
            entry = self._resolve_entry(index, selector, subindex)
        if explicit_mapping is None and series is None:
            if isinstance(names, str):
                names = [names]
            # The focus is not in the key, because the cache is cleared when it moves.
            cache_key = (self.get_index(),) if entry is None else entry
            cache_key += (None if names is None else frozenset(names),)
            cached = getattr(self, '_mapping_cache', {}).get(cache_key)
            if cached is not None:
                return dict(cached)
        if mapping is None:
            _facade().log.debug('Creating new mapping as mapping is None.')
            source_map = self._name_column_map
            if names is not None:
                if isinstance(names, str):
                    names = [names]
                source_map = {name: source_map[name] for name in names if name in source_map}
            if series is None:
                if names is None:
                    # Full row: skip names whose column is not on the frame.
                    mapping = {name: column for name, column in source_map.items() if column in self.columns or column == self.index.name}
                else:
                    # Named subset: mapped-but-missing columns still KeyError below.
                    mapping = dict(source_map)
                _facade().log.debug('Mapping is "%s"', ', '.join(mapping.keys()))
            else:
                mapping = {name: column for name, column in source_map.items() if column in series.index or column == self.index.name}
        form = {}
        for name, column in mapping.items():
            if series is None:
                if column in self.columns or column == self.index.name:
                    try:
                        if entry is None:
                            _facade().log.debug('Setting column to "%s" to extract mapping.', column)
                            self.set_column(column)
                            value = self.get_value()
                        else:
                            value = self._read_cell(entry[0], column, *entry[1:])
                    except ValueError as e:
                        _facade().log.error(e)
                        value = None
                    _facade().log.debug('Setting "%s" column of format to type=%s.', name, type(value).__name__)
                    form[name] = value
                else:
                    errmsg = f'''Column "{column}" in mapping is not in columns "{', '.join(self.columns)}".'''
                    _facade().log.error(errmsg)
                    raise KeyError(errmsg)
            elif column in series or column == self.index.name:
                from ..util.dtypes import view_missing

                raw = series[column] if column in series else series.name
                form[name] = view_missing(
                    raw, (getattr(self, "declared_dtypes", None) or {}).get(column)
                )
        result = remove_nan(form)
        _facade().log.debug('Mapping now has the following keys "%s"', ', '.join(result))
        if cache_key is not None:
            if not hasattr(self, '_mapping_cache') or self._mapping_cache is None:
                self._mapping_cache = {}
            # A copy, so that a caller's changes do not reach the cache.
            self._mapping_cache[cache_key] = dict(result)
        return result

    def viewer_to_value(self: "CustomDataFrame", viewer, kwargs=None, *, index=None, selector=None, subindex=None):
        """
        Convert a viewer structure to populated values.

        :param viewer: The viewer to create the text of.
        :type viewer: dict or list of dicts
        :param kwargs: The mapping to use to populate the viewer.
        :type kwargs: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The text of the viewer.
        """
        where = _given(index, selector, subindex)
        value = ''
        if type(viewer) is not list:
            viewer = [viewer]
        for view in viewer:
            _facade().log.debug(f'viewer_to_value: Converting "{view}".')
            value += self.view_to_value(view, kwargs, **where)
            if value != '':
                value += '\n\n'
        return value

    def view_to_value(self: "CustomDataFrame", view, kwargs=None, local: Mapping = {}, *, index=None, selector=None, subindex=None):
        """
        Create the text of the view.

        :param view: The view to create the text of.
        :type view: dict
        :param kwargs: The mapping to use to populate the view.
        :type kwargs: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The text of the view.
        """
        where = _given(index, selector, subindex)
        # Ensure view is a dictionary or an Interface
        _facade().log.debug('Entering view to value')
        if isinstance(view, Interface):
            view = view.to_dict()
        elif not isinstance(view, dict):
            raise TypeError('View should be a "dict" or an "Interface".')
        if self.conditions(view, **where):
            if 'local' in view:
                # A new dictionary, so other views do not see these values.
                local = {**local, **view['local']}
            if 'list' in view:
                values = []
                for v in view['list']:
                    values.append(self.view_to_value(v, kwargs, local, **where))
                return values
            if 'field' in view:
                if where:
                    return self._value_for(view['field'], **where)
                return self.get_value_column(view['field'])
            if 'join' in view:
                if 'list' not in view['join']:
                    _facade().log.warning('No field "list" in "concat" viewer.')
                elements = self.view_to_value(view['join'], kwargs, local, **where)
                if 'separator' in view['join']:
                    sep = view['join']['separator']
                else:
                    sep = '\n\n'
                return sep.join(elements)
            if 'compute' in view:
                return self.compute_to_value(view['compute'], **where)
            if 'liquid' in view:
                return self.liquid_to_value(view['liquid'], kwargs, local, **where)
            if 'tally' in view:
                # Don't pass kwargs to tally_to_view as they need to be refreshed for subseries elements.
                return self.tally_to_value(view['tally'], kwargs=None, local=local, **where)
            if 'display' in view:
                return self.display_to_value(view['display'], kwargs, local, **where)
            raise KeyError('View needs to contain a key which is one of "list", "field", "join", "compute", "liquid", "tally", or "display".')

    def summary_viewer_to_value(self: "CustomDataFrame", viewer, kwargs=None, *, index=None, selector=None, subindex=None):
        """
        Convert a summary viewer structure to populated values.

        :param viewer: The summary viewer to create the text of.
        :type viewer: dict or list of dicts
        :param kwargs: The mapping to use to populate the summary viewer.
        :type kwargs: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The text of the summary viewer.
        """
        where = _given(index, selector, subindex)
        value = ''
        if type(viewer) is not list:
            viewer = [viewer]
        for view in viewer:
            value += self.summary_view_to_value(view, kwargs, **where)
            if value != '':
                value += '\n\n'
        return value

    def view_to_tmpname(self: "CustomDataFrame", view):
        """
        Convert a view to a name

        :param view: The view to convert to a name.
        :type view: dict
        :returns: A name derived from the view./
        :rtype: str
        """
        if 'list' in view:
            name = 'list_'
            for v in view['list']:
                name += self.view_to_tmpname(v)
                name += '_'
            return name
        elif 'field' in view:
            return to_camel_case(view['field'])
        elif 'join' in view:
            name = 'join_'
            if 'list' not in view['join']:
                _facade().log.warning('No field "list" in "concat" viewer.')
            name += self.view_to_tmpname(view['join'])
            return name
        elif 'compute' in view:
            return self.compute_to_tmpname(view['compute'])
        elif 'liquid' in view:
            return self.liquid_to_tmpname(view['liquid'])
        elif 'display' in view:
            return self.display_to_tmpname(view['display'])

    def tally_to_value(self: "CustomDataFrame", tally, kwargs=None, local: Mapping = {}, *, index=None, selector=None, subindex=None):
        """
        Create the text of the view.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param kwargs: The mapping to use to populate the tally.
        :type kwargs: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The text of the tally.

        """
        return self.tally_values(tally, kwargs, local, **_given(index, selector, subindex))

    def _value_for(self: "CustomDataFrame", column, *, index=None, selector=None, subindex=None):
        """
        The value of a column for a view.

        With no index this moves the focused column, as views always have.
        """
        if not _given(index, selector, subindex):
            self.set_column(column)
            return self.get_value()
        index, selector, subindex = self._resolve_entry(index, selector, subindex)
        return self._read_cell(index, column, selector, subindex)

    def conditions(self: "CustomDataFrame", view, *, index=None, selector=None, subindex=None) -> bool:
        """
        Check if a given data viewer should be displayed.

        :param view: The data viewer to check.
        :type view: dict or Interface
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: True if the data viewer should be displayed, False otherwise.
        :rtype: bool
        """
        where = _given(index, selector, subindex)
        if 'conditions' not in view:
            return True
        else:
            for condition in view['conditions']:
                if 'present' in condition:
                    if not condition['present']['field'] in self.columns:
                        return False
                    else:
                        if _facade().pd.isna(self._value_for(condition['present']['field'], **where)):
                            return False
                        else:
                            return True
                if 'equal' in condition:
                    if not self._value_for(condition['equal']['field'], **where) == condition['equal']['value']:
                        return False
        return True

    def display_to_value(self: "CustomDataFrame", display, kwargs=None, local: Mapping = {}, *, index=None, selector=None, subindex=None):
        """
        Convert a display string to a string.

        :param display: The display string to convert.
        :type display: str
        :param kwargs: The mapping to use for the display string, defaults to None
        :type kwargs: dict, optional
        :param local: Local overrides to use on top of the kwargs for substitution in the display string, defaults to {}
        :type local: dict, optional
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The string extracted from the display string.
        :rtype: str
        :raises KeyError: If the mapping doesn't contain the key requested in the display string.
        """
        if kwargs is None:
            kwargs = self.mapping(**_given(index, selector, subindex))
        kwargs = {**kwargs, **local}
        try:
            return display.format(**kwargs)
        except KeyError as err:
            raise KeyError(f'''The mapping doesn't contain the key {err} requested in "{display}". Set the mapping in "_referia.yml".''') from err

    def liquid_to_value(self: "CustomDataFrame", display, kwargs=None, local: Mapping = {}, *, index=None, selector=None, subindex=None):
        """
        Convert a liquid template to a string.

        :param display: The liquid template to convert.
        :type display: str
        :param kwargs: The mapping to use for the liquid template, defaults to None
        :type kwargs: dict, optional
        :param local: Local overrides to use on top of the kwargs for substitution in the liquid template, defaults to {}
        :type local: dict, optional
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        """
        where = _given(index, selector, subindex)
        _facade().log.debug('Calling liquid_to_value with display argument "%s".', display)
        if self.compute is None:
            errmsg = 'Compute needs to be initialised before liquid_to_value is called.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
        omitted = kwargs is None or kwargs == {}
        if omitted:
            try:
                names = liquid_root_identifiers(display)
            except Exception as err:
                _facade().log.warning('Liquid identifier extraction failed (%s); using full mapping().', err)
                kwargs = self.mapping(**where)
            else:
                if names:
                    kwargs = self.mapping(names=names, **where)
                else:
                    kwargs = {}
        context = dict(kwargs)
        context.update(local)
        _facade().log.debug('Kwargs keys: %s', list(context.keys()))
        try:
            from ..util.liquid import render_template

            return render_template(self.compute._liquid_env, display, remove_nan(context))
        except Exception as err:
            errmsg = f'In {display}\n\n {err}'
            _facade().log.error(errmsg)
            raise Exception(errmsg) from err

    def tally_to_tmpname(self: "CustomDataFrame", tally):
        """Convert a tally to a temporary name"""
        tmpname = ''
        if 'begin' in tally:
            tmpname += 'begin_'
            tmpname += self.view_to_tmpname(tally['begin'])
        tmpname += 'display_'
        tmpname += self.view_to_tmpname(tally)
        if 'end' in tally:
            tmpname += 'end_'
            tmpname += self.view_to_tmpname(tally['end'])
        return tmpname

    def tally_values(self: "CustomDataFrame", tally, kwargs=None, local: Mapping = {}, *, index=None, selector=None, subindex=None):
        """
        Create the text of the tally. A tally has a "begin" field, and an "end" field and is used for summarising a series.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param kwargs: The mapping to use to populate the tally.
        :type kwargs: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The text of the tally.
        """
        value = ''
        if 'begin' in tally:
            value += tally['begin']
            if value != '':
                value += '\n\n'
        if _given(index, selector, subindex):
            index, selector, subindex = self._resolve_entry(index, selector, subindex)
            for entry in self.tally_series(tally, **_given(index, selector, subindex)):
                value += self.view_to_value(tally, kwargs, local, index=index, selector=selector, subindex=entry)
                if value != '':
                    value += '\n\n'
        else:
            orig_subindex = self.get_subindex()
            subindices = self.tally_series(tally)
            for subindex in subindices:
                self.set_subindex(subindex)
                value += self.view_to_value(tally, kwargs, local)
                if value != '':
                    value += '\n\n'
            self.set_subindex(orig_subindex)
        if 'end' in tally:
            value += tally['end']
            if value != '':
                value += '\n\n'
        return value

    def tally_series(self: "CustomDataFrame", tally, *, index=None, selector=None, subindex=None):
        """
        Return the series to be used for a tally.

        The option names assume the series is sorted with the latest entry first. The
        order is not checked. The ``which`` options are:

        - ``pop`` and ``bottom``: the first and the last entry.
        - ``previous`` and ``next``: the entry after or before the current one in that
          order. If there is none, the current entry is used and a warning is logged.
        - ``earlier`` and ``later``: every entry after or before the current one.
        - ``others``: every entry but the current one.
        - ``all``: every entry, as when ``which`` is not given.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``_resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :returns: The series to be used for a tally.
        :rtype: pd.Series

        """
        if _given(index, selector, subindex):
            index, selector, orig_subindex = self._resolve_entry(index, selector, subindex)
            subindices = self.get_subindices(**_given(index, selector, None))
        else:
            orig_subindex = self.get_subindex()
            subindices = self.get_subindices()
        if subindices is None:
            return None
        if isinstance(subindices, list) or len(subindices) == 0:
            return []
        cur_loc = 0
        if orig_subindex in subindices:
            found = subindices.get_loc(orig_subindex)
            if isinstance(found, int):
                cur_loc = found
            elif 'which' in tally and tally['which'] in ('previous', 'next', 'earlier', 'later', 'others'):
                # 2027-01-01_tally-repeated-entries
                raise ValueError(f'The entry "{orig_subindex}" is repeated, so "{tally["which"]}" is ambiguous.')
        else:
            orig_subindex = subindices[0]

        def subind_val(ind, reverse=False):
            try:
                # A negative position would count from the end instead of failing.
                if ind < 0:
                    raise IndexError(ind)
                return _facade().pd.Index([subindices[ind]], dtype=subindices.dtype)
            except IndexError:
                _facade().log.warning('Requested invalid index in Data.tally_series()')
                return _facade().pd.Index([subindices[cur_loc]], dtype=subindices.dtype)

        def subind_series(ind, starter=True, reverse=False):
            try:
                if starter:
                    return _facade().pd.Index(subindices[ind:], dtype=subindices.dtype)
                else:
                    return _facade().pd.Index(subindices[:ind], dtype=subindices.dtype)
            except IndexError:
                _facade().log.warning('Requested invalid index in Data.tally_series()')
                if starter:
                    return _facade().pd.Index(subindices[cur_loc:], dtype=subindices.dtype)
                else:
                    return _facade().pd.Index(subindices[:cur_loc], dtype=subindices.dtype)
        if 'reverse' not in tally or not tally['reverse']:
            reverse = False
        else:
            reverse = True
        if 'which' not in tally:
            return subindices
        elif tally['which'] == 'pop':
            return subind_val(0, reverse=reverse)
        elif tally['which'] == 'bottom':
            return subind_val(len(subindices) - 1, reverse=reverse)
        elif tally['which'] == 'previous':
            return subind_val(cur_loc + 1, reverse=reverse)
        elif tally['which'] == 'next':
            return subind_val(cur_loc - 1, reverse=reverse)
        elif tally['which'] == 'earlier':
            return subind_series(cur_loc + 1, reverse=reverse)
        elif tally['which'] == 'later':
            return subind_series(cur_loc, starter=False, reverse=reverse)
        elif tally['which'] == 'others':
            return subind_series(cur_loc, starter=False, reverse=reverse).append(subind_series(cur_loc + 1))
        elif tally['which'] == 'all':
            return subindices
        else:
            errmsg = 'Unrecognised subindices specifier in tally.'
            _facade().log.error(errmsg)
            raise ValueError(errmsg)
