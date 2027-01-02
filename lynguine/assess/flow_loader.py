"""Stage helpers for CustomDataFrame.from_flow (CIP-0030).

``from_flow`` attaches a Compute engine and loads stores. It does not run
the compute pipeline; callers invoke compute explicitly after load.
"""
from __future__ import annotations

import pandas as pd

from .. import access
from ..config.interface import Interface
from ..util.dates import RUN_DATE, check_run_date, current_run_date, run_scope
from .base import (
    _liquid_expand_access_details,
    _parameter_liquid_context,
    _stamp_path_roots,
)
from .compute import Compute
from .run_date import PHASES, in_liquid, used_by_compute, used_by_store


def _facade():
    """Return the public assess.data facade so monkeypatches still apply."""
    from lynguine.assess import data as _data
    return _data


def _normalise_flow_interface(interface):
    """Accept an Interface or dict and load declared IO plugins."""
    if not isinstance(interface, (dict, Interface)):
        raise ValueError('Interface must be a dictionary or of type Interface.')
    from ..access.io_types import load_plugins, plugins_from_mapping
    load_plugins(plugins_from_mapping(interface))
    return interface


def _run_flow_compute(cls, interface, compute=None, compute_cls=None, compute_profile=None, *, candidate_paths=None, project_root=None):
    """Attach the Compute engine for this flow.

    The current ``from_flow`` contract attaches compute and returns; it does
    not execute the compute pipeline.
    """
    return cls.compute_from_flow(
        interface,
        compute=compute,
        compute_cls=compute_cls,
        compute_profile=compute_profile,
        candidate_paths=candidate_paths,
        project_root=project_root,
    )


# Create a function to determine the processing order
def _flow_key_order(cls, item):
    """Order flow keys: input, input-parameters, output, then the rest."""
    key, _ = item
    if key in cls.types['input'] and key not in cls.types['parameters']:
        return 0  # Process first
    if key in cls.types['input']:
        return 1  # Process second
    if key in cls.types['output'] and key not in cls.types['parameters']:
        return 2  # Process third
    return 3  # Process last


def _prepare_flow_item(item, interface):
    """Stamp base_directory / path roots on a flow access item."""
    if isinstance(item, dict):
        if 'base_directory' not in item:
            if 'base_directory' in interface:
                item['base_directory'] = interface['base_directory']
            else:
                errmsg = 'Base directory not found in interface or item.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
        _stamp_path_roots(item, interface)
    elif isinstance(item, list):
        _stamp_path_roots(item, interface)
    return item


def _load_input_stage(cls, interface):
    """Return interface items in the established from_flow key order."""
    # Sort the items based on the key_order function
    return sorted(interface.items(), key=lambda item: _flow_key_order(cls, item))


def _load_parameters_stage(interface):
    """Pre-read parameter stores so Access specs can Liquid-expand."""
    return _parameter_liquid_context(interface)


_NO_RUN_DATE = (
    'This flow uses "run_date", but the run has no date. Pass run_date=... when loading '
    'it, or set a constant called "run_date" in the flow.'
)


def _flow_date(value):
    """Return a flow's own run date as a date, or None if it is not one."""
    try:
        return pd.to_datetime(value).date()
    except (TypeError, ValueError, AttributeError):
        _facade().log.warning('The constant "run_date" is not a date, so "today" does not use it.')
        return None


def _store_liquid_context(cls, interface, liquid_ctx, run_date):
    """Add the run date to the values for Liquid in stores, if one of them uses it.

    Returns the values, and a test of which strings to expand. With no constants of
    its own, a flow's other templates are left alone, as they are without a run date.
    """
    used = RUN_DATE not in liquid_ctx and any(
        used_by_store(interface[key])
        for key in interface
        if key in cls.types['input'] and key not in cls.types['parameters']
    )
    if not used:
        return liquid_ctx, None
    if run_date is None:
        raise ValueError(_NO_RUN_DATE)
    return {**liquid_ctx, RUN_DATE: run_date.isoformat()}, None if liquid_ctx else in_liquid


def _add_run_date(cls, cdf, interface, run_date):
    """Add the constant ``run_date``, if the flow uses it and has no such column.

    It is added only where it is used, so that a run date changes nothing else.
    Constants are never saved.
    """
    if RUN_DATE in cdf.columns or RUN_DATE == cdf.index.name or RUN_DATE in cdf._name_column_map:
        return
    keys = [key for key in interface if key not in cls.valid_data_types() and used_by_compute(interface[key])]
    if run_date is None:
        # Other keys belong to an application, which may define the name itself.
        if any(key in PHASES for key in keys):
            raise ValueError(_NO_RUN_DATE)
        return
    if keys:
        constants = cdf._singleton('constants') if 'constants' in cdf._d else None
        values = {} if constants is None else dict(constants)
        name = 'constants' if constants is None else constants.name
        cdf._add_singleton('constants', name, pd.Series({**values, RUN_DATE: run_date.isoformat()}, dtype=object))
        cdf._colspecs['constants'] = list(cdf._singleton('constants').index)
        cdf._augment_column_names(cdf._d['constants'])


def _with_declared_dtypes(cdf, store, item):
    """Cast the declared columns of a store that is about to be added (CIP-0024)."""
    declared = getattr(cdf, "declared_dtypes", None) or {}
    if not declared:
        return store
    from ..util.dtypes import apply_declared_dtypes

    source = item.get("filename") if isinstance(item, dict) else None
    return apply_declared_dtypes(store, declared, source=source)


def _allocate_writable_stores(cdf, interface, persisted_explode_frames):
    """Record the interface and any persisted explode snapshots on the frame."""
    cdf.interface = interface
    cdf._persisted_explode_frames = persisted_explode_frames
    return cdf



def load_from_flow(cls, interface, compute=None, compute_cls=None, compute_profile=None, *, candidate_paths=None, project_root=None, run_date=None):
    """
    Construct a CustomDataFrame from a interface object.

    :param interface: Interface object.
    :type interface: lynguine.config.interface.Interface or dict.
    :param compute: Optional Compute instance or compute config (CIP-0007 DI).
    :param compute_cls: Optional Compute subclass when building from interface.
    :param compute_profile: Optional profile override (CIP-0007 Phase 3).
    :param candidate_paths: Operator-supplied candidate paths (CIP-0025).
    :param project_root: Project root confining ``candidate_paths``.
    :param run_date: The date of the run (CIP-0044).
    :return: A CustomDataFrame object.
    """
    interface = _normalise_flow_interface(interface)
    check_run_date(run_date)
    if isinstance(compute, Compute) and run_date is None:
        run_date = compute._run_date
    # Stores build engines of their own, which get the date from this scope.
    with run_scope(run_date):
        return _load_from_flow(
            cls,
            interface,
            compute=compute,
            compute_cls=compute_cls,
            compute_profile=compute_profile,
            candidate_paths=candidate_paths,
            project_root=project_root,
            run_date=current_run_date(),
        )


def _load_from_flow(cls, interface, *, compute, compute_cls, compute_profile, candidate_paths, project_root, run_date):
    """Load the stores of a flow. The caller has opened a scope with the run date."""
    # TODO: For input, convert this to a simple "read_data" operation
    # and have the merges handled by read_hstack and
    # read_vstack. Make it illegal to do a read_hstack or
    # read_vstack if it's an output.
    selector = None
    # Initialize compute from the interface so it can be used below.
    compute = _run_flow_compute(cls, interface, compute=compute, compute_cls=compute_cls, compute_profile=compute_profile, candidate_paths=candidate_paths, project_root=project_root)
    cdf = cls({}, compute=compute, interface=interface)
    cdf._bind_declared_dtypes(interface)
    persisted_explode_frames = {}
    found_data = False
    # Parameters load after input in key_order; pre-read them so Access
    # specs can Liquid-template query:/filename:/limit: against knobs.
    liquid_ctx = _load_parameters_stage(interface)
    # Set on every load, so that an engine used again does not keep an earlier flow's.
    compute._flow_run_date = _flow_date(liquid_ctx[RUN_DATE]) if RUN_DATE in liquid_ctx else None
    liquid_ctx, liquid_only = _store_liquid_context(cls, interface, liquid_ctx, run_date)

    sorted_items = _load_input_stage(cls, interface)

    def _prepare_item(item):
        return _prepare_flow_item(item, interface)
    # Explicit import: access/ has no __init__.py and package init only
    # binds access.io, so access.download is unbound in a fresh process
    # (e.g. the Phase5 server subprocess) unless imported here.
    from ..access.download import materialise as _materialise_remote
    # ods CIP-0003: materialise remotes on non-input slots first so a
    # catalogue under cache: lands before input data_resources expand.
    # Reads still follow key_order (input before empty cache creation).
    for key, item in sorted_items:
        if key not in cls.valid_data_types():
            continue
        if key in cls.types['input']:
            continue
        item = _prepare_item(item)
        if isinstance(item, (dict, list)):
            _materialise_remote(item, interface)
    for key, item in sorted_items:
        # Check if the interface key is a valid data key
        if key in cls.valid_data_types():  # input, output, cache, parameters
            if key not in cls.types['input'] and isinstance(item, dict) and (item.get('type') == 'csv') and (item.get('column_names') is not None):
                errmsg = f'column_names describes an input file with no header row, so it cannot be declared on "{key}". Use "columns" there.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
            if key not in cls.types['input'] and isinstance(item, dict) and (access.io.row_number_index_name(item) is not None):
                errmsg = f'A row_number index is generated when input is read, so it cannot be declared on "{key}". Use "index: {access.io.row_number_index_name(item)}" there.'
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
            # Augment the item with base_directory if it's not already present
            item = _prepare_item(item)
            _facade().log.debug(f'Adding data key "{key}" to the CustomDataFrame.')
            if 'mapping' in item:
                mapping = item['mapping']
            else:
                mapping = []
            if key in cdf._d and (not cdf._d[key].empty):
                errmsg = f'''Attempting to set the "{key}" portion of the data frame from flow, but have found one already exists. Current keys are "{', '.join(cdf._d.keys())}".'''
                _facade().log.error(errmsg)
                raise ValueError(errmsg)
            found_data = True
            # Pure Access input: expand {{param}} before read_data.
            read_item = item
            if liquid_ctx and key in cls.types['input'] and (key not in cls.types['parameters']) and isinstance(item, dict):
                read_item = _liquid_expand_access_details(item, liquid_ctx, liquid_only)
            # CIP-0009: materialise remote: before data_exists / read_data.
            if isinstance(read_item, (dict, list)):
                _materialise_remote(read_item, interface)
            if key not in cls.types['input']:  # allow creation of non-inputs if they don't exist
                if isinstance(item, dict):
                    if 'select' in item and key not in cls.types['parameters']:
                        idx_spec = item.get('index')
                        if not isinstance(idx_spec, str) or not idx_spec.strip():
                            raise ValueError(f"Singleton store '{key}' declaring 'select' must also declare an explicit non-empty string 'index' column name.")
                    is_child_grain_explode = key in cls.types['output'] and isinstance(item.get('explode'), dict) and (not cdf.empty)
                    if is_child_grain_explode:
                        _facade().log.debug(f"Skipping read of child-grain explode store '{key}' into parent-grain frame (parent index '{cdf.index.name}'); snapshotting persisted output-only columns if store exists.")
                        if access.io.data_exists(item):
                            clean_explode_item = {k: v for k, v in item.items() if k not in ('explode', 'pack', 'also_materialize', 'omit_nested_keys', 'columns', 'select_columns')}
                            exp_idx = access.io._store_index_name(item) or item['explode'].get('index')
                            if exp_idx and 'index' not in clean_explode_item:
                                clean_explode_item['index'] = exp_idx
                            persisted_df, _ = access.io.read_data(clean_explode_item)
                            if isinstance(persisted_df, pd.DataFrame) and (not persisted_df.empty):
                                if exp_idx and exp_idx in persisted_df.columns:
                                    persisted_df = persisted_df.set_index(exp_idx, drop=True)
                                if not persisted_df.index.is_unique:
                                    persisted_df = persisted_df[~persisted_df.index.duplicated(keep='first')]
                                persisted_explode_frames[key] = persisted_df
                        newdf = pd.DataFrame(index=cdf.index, columns=[])
                    elif access.io.data_exists(item):
                        newdf = cdf._finalize_df(*access.io.read_data(item))
                    else:
                        _facade().log.info(f"Data for type '{key}' not found, creating new..")
                        if 'columns' in item:
                            columns = item['columns']
                        elif key in cls.types['cache']:
                            columns = interface.get_cache_columns()
                        elif key in cls.types['output']:
                            columns = interface.get_output_columns()
                        elif key in cls.types['parameters']:
                            columns = []
                        else:
                            raise ValueError(f'''Unrecognised key type "{key}". Valid data types are "{', '.join(cls.valid_data_types())}".''')
                        if key in cls.types['parameters'] or 'select' in item:
                            newdf = pd.Series({col: None for col in columns}, dtype=object, name=item.get('select', key))
                        else:
                            newdf = pd.DataFrame(index=cdf.index, columns=columns)
                            # Creating from cdf.index can leave index.name None
                            # (e.g. empty RangeIndex); name it from the flow
                            # config so save_flows does not write column "0".
                            if newdf.index.name is None and 'index' in item:
                                idx = item['index']
                                newdf.index.name = idx['name'] if isinstance(idx, dict) else idx
                else:
                    raise ValueError(f'Item data descriptions must be in the form of a dictionary unless they are of type "input", when a list is valid and implies an "hstack" type is needed. The type of item you have provided for the key "{key}" is "{type(item)}".')
            elif key in cls.types['parameters'] and isinstance(read_item, dict) and (read_item.get('type') == 'hstack') and isinstance(read_item.get('specifications'), list) and any(isinstance(s, dict) and 'select' in s for s in read_item['specifications']):
                merged_vals = {}
                for sub_spec in read_item['specifications']:
                    if not isinstance(sub_spec, dict):
                        continue
                    sub_copy = dict(sub_spec)
                    if 'base_directory' not in sub_copy and 'base_directory' in read_item:
                        sub_copy['base_directory'] = read_item['base_directory']
                    _stamp_path_roots(sub_copy, interface)
                    sub_df = cdf._finalize_df(*access.io.read_data(sub_copy), strict_columns=False)
                    if isinstance(sub_df, pd.DataFrame):
                        if 'select' in sub_copy and sub_copy['select'] in sub_df.index:
                            sel_row = sub_df.loc[sub_copy['select']]
                            sub_ds = sel_row.iloc[-1] if isinstance(sel_row, pd.DataFrame) else sel_row
                        elif len(sub_df) == 1:
                            sub_ds = sub_df.iloc[0]
                        else:
                            continue
                    elif isinstance(sub_df, pd.Series):
                        sub_ds = sub_df
                    else:
                        continue
                    for col_name, col_val in sub_ds.items():
                        if col_name not in merged_vals:
                            merged_vals[col_name] = col_val
                if 'mapping' in read_item and isinstance(read_item['mapping'], dict):
                    for mname, mcol in read_item['mapping'].items():
                        cdf.update_name_column_map(column=mcol, name=mname)
                newdf = pd.Series(merged_vals, dtype=object, name=key)
            else:
                newdf = cdf._finalize_df(*access.io.read_data(read_item), strict_columns=False)
            is_singleton_spec = key in cls.types['parameters'] or (key not in cls.types['input'] and isinstance(item, dict) and ('select' in item))
            if is_singleton_spec:
                _facade().log.debug(f'Adding singleton/parameter type with key "{key}".')
                if isinstance(newdf, pd.DataFrame):
                    if isinstance(item, dict) and 'select' in item:
                        sel_key = item['select']
                        _facade().log.debug(f'Selecting item with index "{sel_key}" for singleton type "{key}".')
                        if sel_key in newdf.index:
                            selected = newdf.loc[sel_key]
                            newds = selected.iloc[-1] if isinstance(selected, pd.DataFrame) else selected
                            newdf = newds.copy().astype(object)
                            newdf.name = sel_key
                        else:
                            cols = list(newdf.columns)
                            newdf = pd.Series({col: None for col in cols}, dtype=object, name=sel_key)
                    elif len(newdf) == 1:
                        _facade().log.debug(f'Converting single-row DataFrame to Series for parameter type "{key}".')
                        newdf = newdf.iloc[0]
                    elif len(newdf) == 0:
                        newdf = pd.Series({col: None for col in newdf.columns}, dtype=object)
                    else:
                        errmsg = f'"{key}" holds one value for each column, but its source has {len(newdf)} rows. Name the one to use with "select:".'
                        _facade().log.error(errmsg)
                        raise ValueError(errmsg)
                if isinstance(newdf, pd.Series) and isinstance(item, dict) and ('columns' in item):
                    missing_cols = [c for c in item['columns'] if c not in newdf.index]
                    if missing_cols:
                        newdf = newdf.copy().astype(object)
                        for col in missing_cols:
                            newdf.at[col] = None
            if key not in cls.types['series'] and (not isinstance(newdf, pd.Series)):
                # Remove duplicates in newdf index
                if not newdf.index.is_unique:
                    if newdf.index.isna().all():
                        # Usually "index" was also listed in "columns", so a
                        # column missing from the source was added empty.
                        errmsg = f'Index column "{newdf.index.name}" for "{key}" has no values. Check that the source has a column with this name.'
                        _facade().log.error(errmsg)
                        raise ValueError(errmsg)
                    _facade().log.warning(f'Removing rows from "{key}". {access.io.describe_duplicate_index(newdf.index, newdf.index.name)} Set "on_duplicate_index: raise" to stop instead.')
                    newdf = newdf[~newdf.index.duplicated(keep='first')]
            if cdf.empty:
                _facade().log.debug(f'Creating new CustomDataFrame in from_flow from key "{key}".')
                compute = cdf.compute
                if isinstance(newdf, pd.DataFrame):
                    cdf = cls(data=newdf, colspecs={key: list(newdf.columns)}, selector=selector, interface=interface)
                elif isinstance(newdf, pd.Series):
                    cdf = cls(data=newdf, colspecs={key: list(newdf.index)}, selector=selector, interface=interface)
                else:
                    errmsg = f'Something has gone wrong, the data type of the new data frame is "{type(newdf)} whereas we expect either pd.DataFrame or pd.Series".'
                    _facade().log.error(errmsg)
                    raise ValueError(errmsg)
                cdf.compute = compute
                if is_singleton_spec:
                    # The constructor made a table with one row from it.
                    cdf._add_singleton(key, newdf.name, _with_declared_dtypes(cdf, newdf, item))
            else:
                _facade().log.debug(f'Adding key "{key}" to CustomDataFrame.')
                newdf = _with_declared_dtypes(cdf, newdf, item)
                if isinstance(newdf, pd.Series):
                    cdf._add_singleton(key, newdf.name, newdf)
                else:
                    cdf._set_store(key, newdf)
                cdf._colspecs[key] = list(cdf._store_columns(key))
            if isinstance(mapping, dict):
                mapping = [mapping]
            for mapp in mapping:
                for name, column in mapp.items():
                    if column in cdf._d[key]:
                        cdf.update_name_column_map(name, column)
            cdf._augment_column_names(cdf._d[key])
    if not found_data:
        errmsg = f'''No valid data found in interface. Data fields must be one of "{', '.join(cls.valid_data_types())}"'''
        _facade().log.error(errmsg)
        raise ValueError(errmsg)
    else:
        cdf = _allocate_writable_stores(cdf, interface, persisted_explode_frames)
        _add_run_date(cls, cdf, interface, run_date)
    if 'series' in interface:
        if 'selector' in interface['series']:
            cdf.set_selector(interface['series']['selector'])
            _facade().log.debug(f'Setting selector to "{selector}" for series type.')
    return cdf
