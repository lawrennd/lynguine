"""Liquid mapping and viewer/tally presentation helpers (CIP-0030).

Public methods remain on ``CustomDataFrame`` via ``ViewsMixin``.
"""


from collections.abc import Mapping

from ..config.interface import Interface
from ..util.liquid import liquid_root_identifiers
from ..util.misc import remove_nan, to_camel_case


def _facade():
    """Return the public assess.data facade so monkeypatches still apply."""
    from lynguine.assess import data as _data
    return _data


class ViewsMixin:
    """Presentation views over the authoritative CustomDataFrame store."""

    def update_name_column_map(self, name: str, column: str) -> None:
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

    def _default_mapping(self):
        """
        Generate the default mapping from config or from columns

        :returns: dictionary of mapping between variable names and column values
        :rtype: dict
        """
        return self._name_column_map

    def mapping(self, mapping=None, series=None, names=None):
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
        :returns: dictionary of mapping between variable names and column values
        :rtype: dict
        """
        # Ensure the index is in the mapping if it has a name and is not already present
        if self.index.name and self.index.name not in self._column_name_map:
            self.update_name_column_map(name=self.index.name, column=self.index.name)
        explicit_mapping = mapping
        cache_key = None
        if explicit_mapping is None and series is None:
            if isinstance(names, str):
                names = [names]
            cache_key = (self.get_index(), None if names is None else frozenset(names))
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
                    _facade().log.debug('Setting column to "%s" to extract mapping.', column)
                    self.set_column(column)
                    try:
                        value = self.get_value()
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
            self._mapping_cache[cache_key] = result
        return result

    def viewer_to_value(self, viewer, kwargs=None):
        """
        Convert a viewer structure to populated values.

        :param viewer: The viewer to create the text of.
        :type viewer: dict or list of dicts
        :param kwargs: The mapping to use to populate the viewer.
        :type kwargs: dict
        :returns: The text of the viewer.
        """
        value = ''
        if type(viewer) is not list:
            viewer = [viewer]
        for view in viewer:
            _facade().log.debug(f'viewer_to_value: Converting "{view}".')
            value += self.view_to_value(view, kwargs)
            if value != '':
                value += '\n\n'
        return value

    def view_to_value(self, view, kwargs=None, local: Mapping = {}):
        """
        Create the text of the view.

        :param view: The view to create the text of.
        :type view: dict
        :param kwargs: The mapping to use to populate the view.
        :type kwargs: dict
        :returns: The text of the view.
        """
        # Ensure view is a dictionary or an Interface
        _facade().log.debug('Entering view to value')
        if isinstance(view, Interface):
            view = view.to_dict()
        elif not isinstance(view, dict):
            raise TypeError('View should be a "dict" or an "Interface".')
        if self.conditions(view):
            if 'local' in view:
                # A new dictionary, so other views do not see these values.
                local = {**local, **view['local']}
            if 'list' in view:
                values = []
                for v in view['list']:
                    values.append(self.view_to_value(v, kwargs, local))
                return values
            if 'field' in view:
                return self.get_value_column(view['field'])
            if 'join' in view:
                if 'list' not in view['join']:
                    _facade().log.warning('No field "list" in "concat" viewer.')
                elements = self.view_to_value(view['join'], kwargs, local)
                if 'separator' in view['join']:
                    sep = view['join']['separator']
                else:
                    sep = '\n\n'
                return sep.join(elements)
            if 'compute' in view:
                return self.compute_to_value(view['compute'])
            if 'liquid' in view:
                return self.liquid_to_value(view['liquid'], kwargs, local)
            if 'tally' in view:
                # Don't pass kwargs to tally_to_view as they need to be refreshed for subseries elements.
                return self.tally_to_value(view['tally'], kwargs=None, local=local)
            if 'display' in view:
                return self.display_to_value(view['display'], kwargs, local)
            raise KeyError('View needs to contain a key which is one of "list", "field", "join", "compute", "liquid", "tally", or "display".')

    def summary_viewer_to_value(self, viewer, kwargs=None):
        """
        Convert a summary viewer structure to populated values.

        :param viewer: The summary viewer to create the text of.
        :type viewer: dict or list of dicts
        :param kwargs: The mapping to use to populate the summary viewer.
        :type kwargs: dict
        :returns: The text of the summary viewer.
        """
        value = ''
        if type(viewer) is not list:
            viewer = [viewer]
        for view in viewer:
            value += self.summary_view_to_value(view, kwargs)
            if value != '':
                value += '\n\n'
        return value

    def view_to_tmpname(self, view):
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

    def tally_to_value(self, tally, kwargs=None, local: Mapping = {}):
        """
        Create the text of the view.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param kwargs: The mapping to use to populate the tally.
        :type kwargs: dict
        :returns: The text of the tally.

        """
        return self.tally_values(tally, kwargs, local)

    def conditions(self, view) -> bool:
        """
        Check if a given data viewer should be displayed.

        :param view: The data viewer to check.
        :type view: dict or Interface
        :returns: True if the data viewer should be displayed, False otherwise.
        :rtype: bool
        """
        if 'conditions' not in view:
            return True
        else:
            for condition in view['conditions']:
                if 'present' in condition:
                    if not condition['present']['field'] in self.columns:
                        return False
                    else:
                        self.set_column(condition['present']['field'])
                        if _facade().pd.isna(self.get_value()):
                            return False
                        else:
                            return True
                if 'equal' in condition:
                    self.set_column(condition['equal']['field'])
                    if not self.get_value() == condition['equal']['value']:
                        return False
        return True

    def display_to_value(self, display, kwargs=None, local: Mapping = {}):
        """
        Convert a display string to a string.

        :param display: The display string to convert.
        :type display: str
        :param kwargs: The mapping to use for the display string, defaults to None
        :type kwargs: dict, optional
        :param local: Local overrides to use on top of the kwargs for substitution in the display string, defaults to {}
        :type local: dict, optional
        :returns: The string extracted from the display string.
        :rtype: str
        :raises KeyError: If the mapping doesn't contain the key requested in the display string.
        """
        if kwargs is None:
            kwargs = self.mapping()
        kwargs = {**kwargs, **local}
        try:
            return display.format(**kwargs)
        except KeyError as err:
            raise KeyError(f'''The mapping doesn't contain the key {err} requested in "{display}". Set the mapping in "_referia.yml".''') from err

    def liquid_to_value(self, display, kwargs=None, local: Mapping = {}):
        """
        Convert a liquid template to a string.

        :param display: The liquid template to convert.
        :type display: str
        :param kwargs: The mapping to use for the liquid template, defaults to None
        :type kwargs: dict, optional
        :param local: Local overrides to use on top of the kwargs for substitution in the liquid template, defaults to {}
        :type local: dict, optional
        """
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
                kwargs = self.mapping()
            else:
                if names:
                    kwargs = self.mapping(names=names)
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

    def tally_to_tmpname(self, tally):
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

    def tally_values(self, tally, kwargs=None, local: Mapping = {}):
        """
        Create the text of the tally. A tally has a "begin" field, and an "end" field and is used for summarising a series.

        :param tally: The tally to create the text of.
        :type tally: dict
        :param kwargs: The mapping to use to populate the tally.
        :type kwargs: dict
        :returns: The text of the tally.
        """
        value = ''
        if 'begin' in tally:
            value += tally['begin']
            if value != '':
                value += '\n\n'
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

    def tally_series(self, tally):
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
        :returns: The series to be used for a tally.
        :rtype: pd.Series

        """
        orig_subindex = self.get_subindex()
        subindices = self.get_subindices()
        if subindices is None:
            return None
        if len(subindices) == 0:
            return []
        if orig_subindex in subindices:
            cur_loc = subindices.get_loc(orig_subindex)
        else:
            cur_loc = 0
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
