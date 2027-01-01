import contextlib
import copy
import datetime
import hashlib
import json
import os
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, is_dataclass
from functools import partial, update_wrapper
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .data import CustomDataFrame

import numpy as np
import pandas as pd

from ..access.documents.labelled import pdf_label_values
from ..access.documents.outline import pdf_outline_ranges
from ..access.documents.segment import (
    document_segment,
    extract_form_fields,
    extract_paper_frontmatter,
    extract_references,
)
from ..config.context import Context
from ..config.interface import Interface
from ..log import Logger
from ..util.dates import check_run_date, current_run_date, run_scope, today_function
from ..util.misc import extract_full_filename, isna
from ..util.text import (
    audit_extract_anonymisation,
    render_liquid,
    split_paragraph_units,
)
from .views import _given

cntxt = Context(name="lynguine")


#: Effects whose ``call`` step may run on a worker thread (CIP-0034, decided
#: 2026-12-23).
#:
#: ==============  ======  ========================================================
#: effect          pooled  reason
#: ==============  ======  ========================================================
#: external        yes     Latency is network/server wait; the call returns a
#:                         value and does not touch the frame.
#: read-io         yes     Latency is disk or remote read; same return-value shape.
#: pure            no      CPU-bound in Python, so the GIL gives no speed-up and
#:                         ordering stays easiest to reason about.
#: pure-seeded     no      Seeded RNG state must be consumed in a fixed order.
#: state-passing   no      Output depends on state threaded between calls.
#: (undeclared)    no      Unknown functions are assumed unsafe until declared.
#: ==============  ======  ========================================================
#:
#: An entry is pooled only when it also needs no compute context and has no
#: ``function_args`` (those resolve other compute functions against ``data``).
#: Callers that pool ``call`` must still run ``plan`` and ``apply`` on one thread.
POOLABLE_EFFECTS = frozenset({"external", "read-io"})

_CANDIDATES_LOCK = threading.Lock()


@dataclass(frozen=True)
class ComputePlan:
    """Everything ``call`` and ``apply`` need for one compute entry at one index.

    Built by ``Compute.plan``; ``call`` never reads
    the frame, so a plan with ``parallel_safe=True`` may be called off-thread.

    ``selector`` and ``subindex`` name the entry of a series. They are None if the
    compute does not read or write a series (CIP-0040).
    """

    index: Any
    function_name: str
    callable_fn: Callable[..., Any]
    kwargs: dict
    columns: list | None
    multi_output: bool
    refresh: bool
    mode: str
    separator: str
    missing_vals: list
    force_write: bool
    on_error: str
    memo_key: tuple | None
    pending_digest: str | None
    needs_context: bool
    effect: str | None
    parallel_safe: bool
    pre_error: BaseException | None = None
    selector: Any = None
    subindex: Any = None


@dataclass(frozen=True)
class ComputeOutcome:
    """Result of ``Compute.call``: a value, or the exception it raised."""

    ok: bool
    value: Any = None
    error: BaseException | None = None


def _is_parallel_safe(list_function: Mapping | None, compute: Mapping) -> bool:
    """Apply the ``POOLABLE_EFFECTS`` policy to one registry entry and compute spec."""
    if not list_function:
        return False
    if list_function.get("context"):
        return False
    if compute.get("function_args"):
        return False
    return list_function.get("effect") in POOLABLE_EFFECTS


class _NeedsFocusError(ValueError):
    """A function that reads the frame itself was planned for a record not in focus."""


def _has_column(data: Any, column: Any) -> bool:
    """Check column membership without materialising ``CustomDataFrame.columns``."""
    if hasattr(type(data), "has_column"):
        return bool(data.has_column(column))
    return column in data.columns


def _uses_series(data: Any, compute: Mapping, columns: list | None) -> bool:
    """Whether a compute entry reads or writes one entry of a series (CIP-0040).

    A view, or another compute function, may read any column, so either counts if the
    frame has a selector.
    """
    if not hasattr(type(data), "isseries"):
        return False
    if (compute.get("view_args") or compute.get("function_args")) and data.get_selector() is not None:
        return True
    row_args = compute.get("row_args")
    names = [*(columns or []), *(row_args.values() if isinstance(row_args, Mapping) else [])]
    return any(isinstance(name, str) and data.isseries(name) for name in names)


def _focused_entry(data: Any) -> tuple[Any, Any]:
    """The selector and subindex that a write to the focus would use.

    With no subindex set, that is the last entry, so it is named here. An entry added
    later does not then change where the value goes.
    """
    selector, subindex = data._selector, data._subindex
    if selector is not None and subindex is None:
        subindices = data.get_subindices()
        if len(subindices) > 0 and not isna(subindices[-1]):
            subindex = subindices[-1]
    return selector, subindex


def _function_attr(function: Any, name: str) -> Any:
    """Return an attribute that ``gcf_`` set on ``function``, else ``None``.

    Reads the instance ``__dict__`` so mock objects, which fabricate any
    attribute on access, are treated as plain callables.
    """
    try:
        return vars(function).get(name)
    except TypeError:
        return None


def _raise_pre_error(**_kwargs):
    raise RuntimeError("ComputePlan.pre_error is handled by Compute.call.")


def _extract_phase_computes(interface) -> list | None:
    """Return the single phase list from ``interface``, or ``None`` if absent."""
    phase_keys = [
        key
        for key in ("precompute", "compute", "postcompute")
        if key in interface
    ]
    if len(phase_keys) > 1:
        raise ValueError(
            "Compute.run accepts exactly one phase key "
            f"(precompute/compute/postcompute); got {phase_keys}."
        )
    if not phase_keys:
        return None
    computes = interface[phase_keys[0]]
    if not isinstance(computes, list):
        computes = [computes]
    return computes


def _on_error_mode(compute: dict) -> str:
    """How ``run`` treats a failure of this compute entry.

    ``raise`` (the default) aborts the rest of the list. ``empty`` logs the
    exception, records a notice with the function name only, stores an empty
    mapping, and continues. The notice is for the caller; it does not include
    the exception text.
    """
    mode = compute.get("on_error", "raise")
    if mode is None or mode == "":
        return "raise"
    mode = str(mode).strip().lower()
    if mode not in {"raise", "empty"}:
        raise ValueError(f"on_error must be 'raise' or 'empty', got {mode!r}.")
    return mode


def _mapping_from_multi_return(new_vals: Any) -> Mapping[str, Any] | None:
    """Return a name→value mapping for named multi-output, or ``None``.

    Accepts plain ``Mapping``, dataclasses, and ``namedtuple``-style
    ``_asdict()`` objects. Extra keys are the caller's concern (ignored later).
    """
    if isinstance(new_vals, Mapping):
        return new_vals
    if is_dataclass(new_vals) and not isinstance(new_vals, type):
        return asdict(new_vals)
    asdict_fn = getattr(new_vals, "_asdict", None)
    if callable(asdict_fn):
        mapped = asdict_fn()
        if isinstance(mapped, Mapping):
            return mapped
    return None


def _unpack_multi_output(fname: str, columns: list, new_vals: Any) -> list:
    """Order multi-field returns for writeback (CIP-001F Capability 1).

    * Mapping / dataclass / namedtuple → assign by **name**; missing
      configured names (except ``_``) error; extra keys ignored.
    * tuple / list → positional zip (legacy behaviour).
    """
    mapped = _mapping_from_multi_return(new_vals)
    if mapped is not None:
        missing = [c for c in columns if c != "_" and c not in mapped]
        if missing:
            provided = sorted(str(k) for k in mapped.keys())
            raise ValueError(
                f'Multiple columns provided for return values of "{fname}" '
                f"but Mapping/dataclass return is missing field(s) "
                f"{missing!r} (provided keys: {provided})."
            )
        return [mapped.get(c) if c != "_" else None for c in columns]

    if isinstance(new_vals, (tuple, list)):
        return list(new_vals)

    raise ValueError(
        f'Multiple columns provided for return values of "{fname}" but '
        f"return value is neither a Mapping/dataclass/namedtuple nor a "
        f"tuple/list (got {type(new_vals).__name__})."
    )


_BOOL_TRUE = frozenset({"1", "true", "yes", "on"})
_BOOL_FALSE = frozenset({"0", "false", "no", "off"})


def _is_missing_for_coercion(value: Any) -> bool:
    """``None`` / scalar NA pass through coercion unchanged (store empties)."""
    if value is None:
        return True
    try:
        return bool(isna(value)) and not isinstance(value, (str, bytes, list, tuple, dict))
    except (TypeError, ValueError):
        return False


def _coerce_compute_arg(name: str, value: Any, type_name: str) -> Any:
    """Coerce one resolved compute argument (CIP-001F Capability 3).

    Missing values (``None`` / scalar NA) are returned unchanged. Already-correct
    types pass through. Empty strings and unparseable values raise ``ValueError``.
    ``mapping`` / ``sequence`` require already-structured values (no JSON parse).
    """
    declared = str(type_name).strip().lower()
    if _is_missing_for_coercion(value):
        return value

    if declared in {"int", "integer"}:
        if isinstance(value, (bool, np.bool_)):
            return int(value)
        if isinstance(value, (int, np.integer)):
            return int(value)
        if isinstance(value, (float, np.floating)):
            if not np.isfinite(value) or float(value) != int(value):
                raise ValueError(
                    f"Cannot coerce argument {name!r} to int from non-integral "
                    f"float {value!r}."
                )
            return int(value)
        if isinstance(value, str):
            text = value.strip()
            if text == "":
                raise ValueError(f"Cannot coerce argument {name!r} to int from empty string.")
            try:
                return int(text, 10)
            except ValueError as err:
                try:
                    f = float(text)
                except ValueError as exc:
                    raise ValueError(
                        f"Cannot coerce argument {name!r} to int from {value!r}."
                    ) from exc
                if not np.isfinite(f) or f != int(f):
                    raise ValueError(
                        f"Cannot coerce argument {name!r} to int from {value!r}."
                    ) from err
                return int(f)
        raise ValueError(
            f"Cannot coerce argument {name!r} to int from type "
            f"{type(value).__name__}."
        )

    if declared in {"float", "number"}:
        if isinstance(value, (bool, np.bool_)):
            return float(value)
        if isinstance(value, (int, float, np.integer, np.floating)):
            f = float(value)
            if not np.isfinite(f):
                raise ValueError(
                    f"Cannot coerce argument {name!r} to float from non-finite {value!r}."
                )
            return f
        if isinstance(value, str):
            text = value.strip()
            if text == "":
                raise ValueError(
                    f"Cannot coerce argument {name!r} to float from empty string."
                )
            try:
                f = float(text)
            except ValueError as exc:
                raise ValueError(
                    f"Cannot coerce argument {name!r} to float from {value!r}."
                ) from exc
            if not np.isfinite(f):
                raise ValueError(
                    f"Cannot coerce argument {name!r} to float from non-finite {value!r}."
                )
            return f
        raise ValueError(
            f"Cannot coerce argument {name!r} to float from type "
            f"{type(value).__name__}."
        )

    if declared == "any":
        return value

    if declared in {"bool", "boolean"}:
        # numpy.bool_ is what a bool column yields; its type name prints as "bool".
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if isinstance(value, (int, np.integer)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            text = value.strip().lower()
            if text in _BOOL_TRUE:
                return True
            if text in _BOOL_FALSE:
                return False
            if text == "":
                raise ValueError(
                    f"Cannot coerce argument {name!r} to bool from empty string."
                )
            raise ValueError(f"Cannot coerce argument {name!r} to bool from {value!r}.")
        raise ValueError(
            f"Cannot coerce argument {name!r} to bool from type "
            f"{type(value).__name__}."
        )

    if declared in {"str", "string"}:
        return str(value)

    if declared in {"matrix", "array"}:
        if isinstance(value, pd.Series):
            arr = value.to_numpy()
            if len(arr) > 0 and isinstance(arr[0], (np.ndarray, list, tuple)):
                try:
                    return np.stack([np.asarray(v) for v in arr])
                except ValueError:
                    return arr
            return arr
        try:
            return np.asarray(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Cannot coerce argument {name!r} to {declared} from "
                f"{type(value).__name__}."
            ) from exc

    if declared in {"mapping", "dict"}:
        if isinstance(value, Mapping):
            return value
        raise ValueError(
            f"Argument {name!r} declared as mapping must already be a Mapping "
            f"(got {type(value).__name__}); JSON string parsing is not enabled."
        )

    if declared in {"sequence", "list", "tuple"}:
        if isinstance(value, (str, bytes)):
            raise ValueError(
                f"Argument {name!r} declared as sequence must already be a "
                f"list/tuple (got str/bytes); refusing to treat text as a sequence."
            )
        if isinstance(value, Sequence):
            return value
        if isinstance(value, pd.Series):
            return value.tolist()
        if isinstance(value, np.ndarray) and value.ndim >= 1:
            return value.tolist()
        raise ValueError(
            f"Argument {name!r} declared as sequence must already be a Sequence "
            f"(got {type(value).__name__}); JSON string parsing is not enabled."
        )

    raise ValueError(
        f"Unknown arg type {type_name!r} for compute argument {name!r}."
    )


def _merge_arg_types(
    hook_types: Mapping[str, str] | None,
    yaml_types: Mapping[str, str] | None,
) -> dict[str, str]:
    """Combine hook types with YAML ``arg_types`` (YAML keys win)."""
    merged: dict[str, str] = {}
    if hook_types:
        merged.update({str(k): str(v) for k, v in hook_types.items()})
    if yaml_types:
        merged.update({str(k): str(v) for k, v in yaml_types.items()})
    return merged


def _coerce_compute_kwargs(
    kwargs: Mapping[str, Any],
    type_map: Mapping[str, str],
) -> dict[str, Any]:
    """Return a copy of ``kwargs`` with declared names coerced."""
    if not type_map:
        return dict(kwargs)
    out = dict(kwargs)
    for name, declared in type_map.items():
        if name not in out:
            continue
        out[name] = _coerce_compute_arg(name, out[name], declared)
    return out


def _memo_inputs_enabled(compute: Mapping[str, Any]) -> bool:
    """Whether this entry opts into CIP-001F input-hash memoisation."""
    if compute.get("skip_if_inputs_unchanged") is True:
        return True
    memo = compute.get("memo")
    if memo is True or memo == "inputs":
        return True
    if isinstance(memo, str) and memo.strip().lower() == "inputs":
        return True
    return False


def _memo_index_key(index: Any) -> Any:
    """Stable memo dict key for a focused index value."""
    if isinstance(index, (str, int, float, bool, tuple)):
        return index
    try:
        hash(index)
        return index
    except TypeError:
        return str(index)


def _jsonable_for_memo(value: Any) -> Any:
    """Convert a resolved kwarg into a JSON-stable form for hashing."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not np.isfinite(value):
            return {"__nonfinite__": str(value)}
        return value
    if isinstance(value, (np.integer, np.floating)):
        item = value.item()
        if isinstance(item, float) and not np.isfinite(item):
            return {"__nonfinite__": str(item)}
        return item
    if isinstance(value, np.ndarray):
        return {
            "__ndarray__": True,
            "dtype": str(value.dtype),
            "shape": list(value.shape),
            "data": value.tolist(),
        }
    if isinstance(value, Mapping):
        return {
            str(k): _jsonable_for_memo(v)
            for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_jsonable_for_memo(v) for v in value]
    if _is_missing_for_coercion(value):
        return None
    return {"__repr__": repr(value), "__type__": type(value).__name__}


def _input_memo_digest(
    fname: str,
    kwargs: Mapping[str, Any],
    stores: Sequence[tuple[str, int | None]] = (),
) -> str:
    """SHA-256 digest of function identity + resolved/coerced kwargs.

    ``stores`` lists ``(path, mtime_ns)`` for each store read by
    ``store_args`` (CIP-0031); it is left out of the payload when empty so
    digests for entries without stores are unchanged.
    """
    payload = {
        "function": fname,
        "args": {str(k): _jsonable_for_memo(kwargs[k]) for k in sorted(kwargs, key=str)},
    }
    if stores:
        payload["stores"] = [[path, mtime] for path, mtime in stores]
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


#: Interface keys that ``store_args`` refuses: the focused frame is reached
#: through ``row_args`` / ``column_args`` instead (CIP-0031).
STORE_ARGS_RESERVED = frozenset({"input", "output", "data"})

_STORE_ARGS_SPEC_KEYS = frozenset({"store", "column", "align", "default"})


def _is_store_spec(value: Any) -> bool:
    """Whether an interface value is a store mapping ``store_args`` can read.

    A store has a ``type`` and either a single ``filename`` or a directory
    ``source``. Only single-file stores are readable; directory stores are
    recognised so they can be refused by name.
    """
    if not isinstance(value, Mapping):
        return False
    if not value.get("type"):
        return False
    return bool(value.get("filename")) or "source" in value


def _store_column_values(series: pd.Series) -> list:
    """Plain Python list with pandas missing values as ``None``."""
    values = series.astype(object)
    return values.where(values.notna(), None).tolist()


class Compute:
    """
    The Compute class handles computation operations on data frames.
    
    This class is responsible for executing various computation operations specified
    in an interface configuration. It supports precomputation, computation, and
    post-computation operations, along with liquid template rendering.
    
    The computation operations are specified in the interface using a dictionary or list
    of dictionaries with fields like 'function', 'field', 'args', etc.
    
    Attributes:
        _computes (dict): Dictionary of computation operations divided by type
            ('precompute', 'compute', 'postcompute').
        _liquid_env: The liquid template environment for rendering templates.
        logger: Logger instance for logging messages.
    """

    # The application's run date, and one that the flow being loaded sets (CIP-0044).
    _run_date: datetime.date | None = None
    _flow_run_date: datetime.date | None = None
    
    def __init__(
        self,
        interface,
        compute_profile: str | None = None,
        *,
        load_seed_components: bool = True,
        minimum_evidence: str = "L1",
        candidate_paths=None,
        project_root=None,
        run_date: datetime.date | None = None,
    ):
        """Initialize the compute object.

        Creates a new Compute object with the specified interface, setting up
        computation operations, liquid environment, and logger.

        CIP-0021 / CIP-0025: ``compute_profile`` ``restricted`` / ``unrestricted``
        composes the vongole registry onto this engine; ``development`` further
        composes operator-loaded candidates from ``candidate_paths`` confined
        to ``project_root``. ``access`` keeps lynguine access names only.

        :param interface: The interface to be used for computation operations.
        :type interface: lynguine.config.interface.Interface or dict
        :param compute_profile: Optional override; else read from interface.
        :param load_seed_components: Load vongole seeds when composing registry.
        :param minimum_evidence: Minimum vongole evidence level for admissions.
        :param candidate_paths: Operator-supplied candidate paths (development only).
        :param project_root: Project root confining ``candidate_paths``.
        :param run_date: The date of the run (CIP-0044). By default, that of the
            ``run_scope`` that is open, if any. It is never the current date.
        :return: None
        """
        from .select import (
            _REGISTRY_PROFILES,
            PROFILE_DEVELOPMENT,
            VALID_PROFILES,
            profile_from_interface,
        )

        profile = profile_from_interface(interface, compute_profile)
        if profile not in VALID_PROFILES:
            raise ValueError(
                f"Unknown compute_profile {profile!r}; "
                f"expected one of {sorted(VALID_PROFILES)}"
            )
        if candidate_paths is not None and profile != PROFILE_DEVELOPMENT:
            raise ValueError(
                "candidate_paths is only valid when compute_profile='development'"
            )
        self._run_date = check_run_date(run_date) or current_run_date()
        self._compute_profile = profile
        self._minimum_evidence = minimum_evidence
        self._compose_registry = profile in _REGISTRY_PROFILES
        if not hasattr(self, "_candidates_used"):
            self._candidates_used: list[str] = []

        self.setup_logger()
        self._publish_access_namespace()

        if self._compose_registry and load_seed_components:
            from vongole.seeds import load_seeds

            load_seeds()
        if profile == PROFILE_DEVELOPMENT and candidate_paths is not None:
            from vongole.candidates import load_candidate_paths

            load_candidate_paths(candidate_paths, project_root=project_root)

        # Declared stores are read from this interface only when a compute
        # entry with ``store_args`` runs (CIP-0031).
        self._interface = interface
        # Resolved store path → (mtime_ns, size, frame).
        self._store_cache: dict[str, tuple[int, int, pd.DataFrame]] = {}

        self._computes = {}
        for comptype in ["precompute", "compute", "postcompute"]:
            if comptype in interface:
                if isinstance(interface[comptype], dict):
                    interface[comptype] = [interface[comptype]]
                    self._computes[comptype]=interface[comptype]
                elif isinstance(interface[comptype], list):
                    self._computes[comptype]=interface[comptype]
            else:
                self._computes[comptype] = []
        self.load_liquid(interface)
        self.add_liquid_filters()
        # Filled by the most recent ``run`` when an entry uses ``on_error: empty``.
        # Each item is ``{"function": name, "index": index}`` — no exception text.
        self.on_error_notices = []
        # Session-local input-hash memo (CIP-001F): keyed by
        # ``(index, function_name, field_tuple)`` → digest string.
        self._input_memo: dict[tuple, str] = {}

    @property
    def run_date(self) -> datetime.date | None:
        """The date of the run: the flow's own, or else the application's (CIP-0044)."""
        return self._flow_run_date or self._run_date or current_run_date()

    def _record_candidate_used(self, name: str) -> None:
        with _CANDIDATES_LOCK:
            if name not in self._candidates_used:
                self._candidates_used.append(name)

    def candidates_used(self) -> list[str]:
        """Return candidate names resolved during this engine's lifetime (CIP-0025)."""
        return list(self._candidates_used)

    @property
    def compute_profile(self) -> str:
        """Active compute profile (``access`` / ``restricted`` / ``unrestricted`` / ``development``)."""
        return self._compute_profile

    def _publish_access_namespace(self) -> None:
        """Refresh vongole's access namespace (CIP-0021).

        Best-effort if an older vongole without ``set_access_namespace`` is
        installed.
        """
        try:
            from vongole.registry import set_access_namespace
        except ImportError:
            return
        names = [
            entry["name"] for entry in self._access_compute_functions_list()
        ]
        set_access_namespace(names)

    def _restricted_lookup_error(self, function: str, exc: Exception) -> ValueError:
        from vongole.registry import get_registry

        return ValueError(
            f"Function {function!r} is not available under "
            f"compute_profile={self._compute_profile!r} "
            f"(lynguine access ∪ vongole-admitted only; "
            f"registry_size={len(get_registry())})"
        )

    def _lookup_error_for_missing(self, function: str, exc: ValueError) -> ValueError:
        from .select import PROFILE_DEVELOPMENT, PROFILE_RESTRICTED

        profile = getattr(self, "_compute_profile", "access")
        if profile != PROFILE_DEVELOPMENT:
            try:
                from vongole.candidates import candidate_not_admitted_error
            except ImportError:
                candidate_not_admitted_error = None  # type: ignore[assignment]
            if candidate_not_admitted_error is not None:
                cand_err = candidate_not_admitted_error(str(function), profile)
                if cand_err is not None:
                    return cand_err
        if profile == PROFILE_RESTRICTED:
            return self._restricted_lookup_error(function, exc)
        return exc

    def setup_logger(self):
        """
        Setup the logger for the Compute class.
        
        Initializes the logger with the appropriate name, log level, and output file
        based on the context configuration.

        :return: None
        """
        self.logger = Logger(
            name=__name__,
            level=cntxt["logging"]["level"],
            filename=cntxt["logging"]["filename"],
        )
        

    @property
    def computes(self):
        """
        Return the compute operations.

        :return: The list of compute operations defined in the interface.
        :rtype: list
        """
        return self._computes["compute"]

    @property
    def precomputes(self):
        """
        Return the precompute operations.
        
        These operations are executed before the main compute operations.

        :return: The list of precompute operations defined in the interface.
        :rtype: list
        """
        return self._computes["precompute"]

    @property
    def postcomputes(self):
        """
        Return the postcompute operations.
        
        These operations are executed after the main compute operations.

        :return: The list of postcompute operations defined in the interface.
        :rtype: list
        """
        return self._computes["postcompute"]
    
        
    def resolve_arg_types(self, fname: str) -> Mapping[str, str] | None:
        """Return declared argument types for ``fname``, or ``None``.

        When composing the vongole registry (CIP-0021 / CIP-0025), read
        ``Spec.inputs`` for admitted names and, under ``development``,
        registered candidates. Otherwise return ``None`` so no coercion runs
        unless the YAML entry supplies ``arg_types`` (CIP-001F Capability 3).
        """
        if not getattr(self, "_compose_registry", False):
            return None
        from vongole.registry import get_registry

        entry = get_registry().get(fname)
        if entry is not None:
            return dict(entry.spec.inputs)
        from .select import PROFILE_DEVELOPMENT

        if getattr(self, "_compute_profile", None) == PROFILE_DEVELOPMENT:
            try:
                from vongole.candidates import get_candidates
            except ImportError:
                return None
            cand = get_candidates().get(fname)
            if cand is not None:
                return dict(cand.spec.inputs)
        return None

    def _declared_store_names(self) -> list[str]:
        """Interface keys ``store_args`` may name (CIP-0031)."""
        interface = getattr(self, "_interface", None)
        if interface is None:
            return []
        return sorted(
            str(key)
            for key, value in interface.items()
            if key not in STORE_ARGS_RESERVED and _is_store_spec(value)
        )

    def _store_details(self, name: str) -> tuple[dict, str]:
        """Return read details and the confined file path for declared store ``name``.

        ``directory`` is resolved against the interface directory. Path roots
        come from the Interface, never from the store's YAML; with no roots the
        read is confined to the interface directory (REQ-000A).

        :raises ValueError: If ``name`` is reserved, undeclared, a directory
            store, or resolves outside the allowed roots.
        """
        interface = getattr(self, "_interface", None)
        if interface is None:
            raise ValueError(
                "store_args needs the interface this Compute was constructed with."
            )
        declared = self._declared_store_names()
        if name in STORE_ARGS_RESERVED:
            raise ValueError(
                f"store_args cannot read {name!r}; use row_args or column_args "
                f"for the focused frame. Declared stores: {declared}."
            )
        if not isinstance(name, str) or name not in declared:
            raise ValueError(
                f"store_args store {name!r} is not a declared store. "
                f"Declared stores: {declared}."
            )
        details = copy.deepcopy(dict(interface[name]))
        if not details.get("filename"):
            raise ValueError(
                f"store_args store {name!r} is a directory store; only "
                "single-file stores (type and filename) can be read."
            )
        if "base_directory" in interface:
            base_directory = interface["base_directory"]
        else:
            base_directory = getattr(interface, "directory", None)
        if not isinstance(base_directory, str) or not base_directory:
            base_directory = "."
        details.setdefault("base_directory", base_directory)
        if details.get("directory") is None:
            details["directory"] = "."
        details.pop("allowed_roots", None)
        details.pop("unbounded_paths", None)
        if getattr(interface, "unbounded_paths", False) is True:
            details["unbounded_paths"] = True
        else:
            roots = getattr(interface, "allowed_roots", None)
            if isinstance(roots, (list, tuple)) and roots:
                details["allowed_roots"] = list(roots)
            else:
                details["allowed_roots"] = [details["base_directory"]]
        return details, extract_full_filename(details)

    def _read_store(self, name: str) -> tuple["pd.DataFrame | None", str]:
        """Read declared store ``name``, or ``None`` if its file does not exist.

        The frame is indexed by the store's declared ``index``. Reads are cached
        per path and invalidated when the file's mtime or size changes.
        """
        from ..access import io as access_io

        details, path = self._store_details(name)
        if not os.path.exists(path):
            self._store_cache.pop(path, None)
            return None, path
        stat = os.stat(path)
        cached = self._store_cache.get(path)
        if cached is not None and cached[:2] == (stat.st_mtime_ns, stat.st_size):
            return cached[2], path
        frame, _ = access_io.read_data(details)
        index = details.get("index")
        if isinstance(index, Mapping):
            index_name = access_io.row_number_index_name(details) or index.get("name")
        else:
            index_name = index
        if isinstance(index_name, str) and index_name in frame.columns:
            frame = frame.set_index(index_name)
        self._store_cache[path] = (stat.st_mtime_ns, stat.st_size, frame)
        return frame, path

    def _store_column(self, spec: Mapping, key: str | None = None) -> list:
        """Resolve one ``store_args`` spec to a list (CIP-0031).

        ``spec`` has ``store`` and ``column`` (a column or the store's index
        name), and optionally ``align`` (another store with the same index
        name, whose row order is used; missing rows become ``None``) and
        ``default`` (returned when a store file does not exist; ``[]``).

        :raises ValueError: For a malformed spec, an undeclared or reserved
            store, a missing column, or stores that cannot be aligned.
        """
        label = f"store_args[{key!r}]" if key is not None else "store_args"
        if not isinstance(spec, Mapping):
            raise ValueError(
                f"{label} must be a mapping with 'store' and 'column', "
                f"got {type(spec).__name__}."
            )
        unknown = sorted(str(k) for k in set(spec) - _STORE_ARGS_SPEC_KEYS)
        if unknown:
            raise ValueError(
                f"{label} has unknown keys {unknown}; expected "
                f"{sorted(_STORE_ARGS_SPEC_KEYS)}."
            )
        for required in ("store", "column"):
            if not spec.get(required):
                raise ValueError(f"{label} is missing {required!r}.")
        store, column, align = spec["store"], spec["column"], spec.get("align")
        default = spec.get("default", [])

        frame, path = self._read_store(store)
        if frame is None:
            self.logger.debug(f"{label}: store {store!r} has no file at {path!r}; using default.")
            return copy.deepcopy(default)
        if column in frame.columns:
            series = frame[column]
        elif column == frame.index.name:
            series = pd.Series(frame.index, index=frame.index)
        else:
            raise ValueError(
                f"{label}: store {store!r} has no column {column!r}. "
                f"Columns: {[str(c) for c in frame.columns]}; "
                f"index: {frame.index.name!r}."
            )
        if align is None:
            return _store_column_values(series)

        align_frame, align_path = self._read_store(align)
        if align_frame is None:
            self.logger.debug(f"{label}: align store {align!r} has no file at {align_path!r}; using default.")
            return copy.deepcopy(default)
        if frame.index.name is None or frame.index.name != align_frame.index.name:
            raise ValueError(
                f"{label}: cannot align store {store!r} (index "
                f"{frame.index.name!r}) to store {align!r} (index "
                f"{align_frame.index.name!r}); the index names must match."
            )
        if not frame.index.is_unique:
            raise ValueError(
                f"{label}: store {store!r} has duplicate {frame.index.name!r} "
                f"values, so it cannot be aligned to store {align!r}."
            )
        return _store_column_values(series.reindex(align_frame.index))

    def _store_stamps(self, store_args: Mapping) -> list[tuple[str, int | None]]:
        """Sorted ``(path, mtime_ns)`` for every store a ``store_args`` map reads.

        Covers ``align`` stores too; ``mtime_ns`` is ``None`` for a missing file.
        """
        names = set()
        for spec in store_args.values():
            if isinstance(spec, Mapping):
                names.update(
                    name for name in (spec.get("store"), spec.get("align")) if name
                )
        stamps = set()
        for name in names:
            _, path = self._store_details(name)
            mtime = os.stat(path).st_mtime_ns if os.path.exists(path) else None
            stamps.add((path, mtime))
        return sorted(stamps, key=lambda stamp: stamp[0])

    def prep(self, settings : dict, data : "CustomDataFrame | pd.DataFrame") -> dict:
        """
        Prepare a compute entry for use.
        
        Processes the settings dictionary to create a standardized compute entry
        with function, arguments, and refresh flag.

        :param settings: The settings to be used for the computation.
        :type settings: dict
        :param data: The data to be used in the computation.
        :type data: lynguine.assess.data.CustomDataFrame or pandas.DataFrame
        :return: The prepared compute entry.
        :rtype: dict

        """
        self.logger.debug(f"Preparing compute entry with settings \"{settings}\".")
        compute_prep = {
            "function": self.gcf_(function=settings["function"], data=data),
            "args" : self.gca_(**settings),
            "refresh" : "refresh" in settings and settings["refresh"],
        }
        if "field" in settings:
            compute_prep["field"] = settings["field"]
        return compute_prep

    def gca_(self, function, field=None, refresh=False, args: Mapping = {}, row_args: Mapping = {}, view_args: Mapping = {}, function_args: Mapping = {}, subseries_args: Mapping = {}, column_args: Mapping = {}, store_args: Mapping = {}, mode=None, separator=None, on_error=None, arg_types=None, skip_if_inputs_unchanged=None, memo=None):
        """
        Args generator for compute functions.

        :param function: The name of the function to be used.
        :type function: str
        :param field: The field to be used.
        :type field: str
        :param refresh: Whether to refresh the field.
        :type refresh: bool
        :param args: The arguments to be used.
        :type args: dict
        :param row_args: The row arguments to be used.
        :type row_args: dict
        :param view_args: The view arguments to be used.
        :type view_args: dict
        :param function_args: The function arguments to be used.
        :type function_args: dict
        :param subseries_args: The subseries arguments to be used.
        :type subseries_args: dict
        :param column_args: The column arguments to be used.
        :type column_args: dict
        :param store_args: Argument name → ``{store, column, align?, default?}``
            reading a column of a declared store (CIP-0031).
        :type store_args: dict
        :param mode: Write mode for the compute entry (accepted and ignored here).
        :param separator: Append/prepend separator (accepted and ignored here).
        :param on_error: Per-entry error mode (accepted and ignored here; handled in ``run``).
        :param arg_types: Optional name→type map; overrides ``resolve_arg_types``.
        :param skip_if_inputs_unchanged: Reserved for CIP-001F memo (ignored here).
        :param memo: Reserved synonym for input memo (ignored here).
        :return: The arguments to be used.
        :rtype: dict
        """

        found_function = False
        for list_function in self._function_list():
            if list_function["name"] == function:
                found_function = True
                break
        if not found_function:
            from .select import missing_component_hint

            errmsg = missing_component_hint(function)
            self.logger.error(errmsg)
            exc = ValueError(errmsg)
            raise self._lookup_error_for_missing(function, exc) from exc
        if arg_types is not None and not isinstance(arg_types, Mapping):
            raise ValueError(
                f"arg_types must be a mapping of argument name to type string, "
                f"got {type(arg_types).__name__}."
            )
        if not isinstance(store_args, Mapping):
            raise ValueError(
                f"store_args must be a mapping of argument name to store spec, "
                f"got {type(store_args).__name__}."
            )
        return {
            "subseries_args" : subseries_args,
            "column_args" : column_args,
            "store_args" : dict(store_args),
            "row_args" : row_args,
            "view_args" : view_args,
            "function_args" : function_args,
            "args" : args,
            "default_args" : list_function["default_args"],
            "arg_types" : dict(arg_types) if arg_types else {},
        }


    def gcf_(self, function, data):
        """
        Function generator for compute functions.
        
        Creates and returns a function to be used for computation based on the
        function name specified. The returned function will access values from
        the data object according to the argument specifications.

        :param function: The name of the function to be used.
        :type function: str
        :param data: The data object to be used in the function.
        :type data: lynguine.assess.data.CustomDataFrame
        :return: The compute function that will be executed.
        :rtype: function
        :raises ValueError: If the specified function is not found in the list of available functions.
        """
        list_function = next((f for f in self._function_list() if f["name"] == function), None)
        if not list_function:
            from .select import missing_component_hint

            exc = ValueError(missing_component_hint(function))
            raise self._lookup_error_for_missing(function, exc) from exc


        def resolve_kwargs(data, args: Mapping = {}, subseries_args: Mapping = {}, column_args: Mapping = {}, row_args: Mapping = {}, view_args: Mapping = {}, function_args: Mapping = {}, default_args: Mapping = {}, arg_types=None, store_args: Mapping = {}, *, index=None, selector=None, subindex=None):
            """Resolve and coerce kwargs without calling the underlying function.

            With an index, nothing here reads or moves the focus (CIP-0040).
            """
            where = _given(index, selector, subindex)
            kwargs = dict(default_args)
            kwargs.update(args)
            for key, value in function_args.items():
                kwargs[key] = self.gcf_(value, data)
                if where:
                    kwargs[key] = update_wrapper(partial(kwargs[key], **where), kwargs[key])
            for key, spec in store_args.items():
                if key in kwargs:
                    self.logger.warning(f"Key \"{key}\" from store_args overrides a value already in kwargs.")
                kwargs[key] = self._store_column(spec, key=key)
            for key, column in column_args.items():
                if where:
                    kwargs[key] = data._column_values(column)
                    continue
                orig_col = data.get_column()
                data.set_column(column)
                if key in kwargs:
                    self.logger.warning(f"No key \"{key}\" already column_args found in kwargs.")
                kwargs[key] = data.get_column_values()
                if orig_col is not None:
                    data.set_column(orig_col)

            for key, column in subseries_args.items():
                if where:
                    data._require_column(column)
                    kwargs[key] = data.get_subseries_values(column, index=index)
                    continue
                orig_col = data.get_column()
                data.set_column(column)
                if key in kwargs:
                    self.logger.warning(f"No key \"{key}\" from subseries_args already found in kwargs.")
                kwargs[key] = data.get_subseries_values()
                data.set_column(orig_col)

            ## Arguments based on liquid, or format, or join.
            for key, view in view_args.items():
                if where:
                    kwargs[key] = data.view_to_value(view, **where)
                    continue
                orig_col = data.get_column()
                kwargs[key] = data.view_to_value(view)
                data.set_column(orig_col)

            for key, column in row_args.items():
                if key in kwargs:
                    self.logger.warning(f"No key \"{key}\" from row_args already found in kwargs.")
                # if it's a series or a dictionary return element
                if isinstance(data, (pd.Series, dict)):
                    # Check if column is actually a valid key/index
                    if isinstance(column, str) and column in data:
                        kwargs[key] = data[column]
                    else:
                        # column is not a valid key - this is likely a parameter value
                        # that should be passed directly, not treated as a column name
                        available_keys = list(data.keys()) if isinstance(data, dict) else list(data.index)
                        errmsg = f"Invalid key '{column}' in row_args for key '{key}' when data is {type(data).__name__}. Available keys: {available_keys}. If '{column}' is meant to be a parameter value, it should not be in row_args."
                        self.logger.error(errmsg)
                        raise ValueError(errmsg)
                else:
                    # Columns plus the frame index name (explode identity is often
                    # the index, not a column — CustomDataFrame.get_value_column
                    # already returns the current index when asked for index.name).
                    index_name = getattr(getattr(data, "index", None), "name", None)
                    if isinstance(column, str) and (
                        _has_column(data, column)
                        or (isinstance(index_name, str) and column == index_name)
                    ):
                        if where:
                            kwargs[key] = data._read_cell(index, column, selector, subindex)
                        else:
                            kwargs[key] = data.get_value_column(column)
                    else:
                        # column is not a valid column name - this is likely a parameter value
                        # that should be passed directly, not treated as a column name
                        errmsg = f"Invalid column name '{column}' in row_args for key '{key}'. Available columns: {list(data.columns)}. If '{column}' is meant to be a parameter value, it should not be in row_args."
                        self.logger.error(errmsg)
                        raise ValueError(errmsg)
            type_map = _merge_arg_types(
                self.resolve_arg_types(list_function["name"]),
                arg_types,
            )
            if type_map:
                kwargs = _coerce_compute_kwargs(kwargs, type_map)
            return kwargs

        def compute_function(data, args: Mapping = {}, subseries_args: Mapping = {}, column_args: Mapping = {}, row_args: Mapping = {}, view_args: Mapping = {}, function_args: Mapping = {}, default_args: Mapping = {}, arg_types=None, store_args: Mapping = {}, *, index=None, selector=None, subindex=None):
            """
            Compute a function using arguments found in subseries, columns, or the same row.
            
            This function applies the computation with arguments that can come from
            different sources in the data frame:
            - subseries: Values from a sub-series specified by a column and value
            - columns: Values from entire columns
            - rows: Values from the current row
            - direct args: Values provided directly in the args dictionary
            - function args: Values produced by other compute functions
            - store args: Columns of declared stores outside the focused frame
            
            :param data: The data frame to operate on.
            :type data: lynguine.assess.data.CustomDataFrame
            :param args: Direct arguments to be used in the function, defaults to {}.
            :type args: dict, optional
            :param subseries_args: Arguments to extract from subseries, defaults to {}.
            :type subseries_args: dict, optional
            :param column_args: Arguments to extract from columns, defaults to {}.
            :type column_args: dict, optional
            :param row_args: Arguments to extract from the current row, defaults to {}.
            :type row_args: dict, optional
            :param view_args: Arguments for view operations, defaults to {}.
            :type view_args: dict, optional
            :param function_args: Arguments that are themselves functions, defaults to {}.
            :type function_args: dict, optional
            :param default_args: Default arguments for the function, defaults to {}.
            :type default_args: dict, optional
            :param arg_types: YAML type map; overrides ``resolve_arg_types`` (CIP-001F).
            :type arg_types: dict, optional
            :param store_args: Arguments read from columns of declared stores (CIP-0031).
            :type store_args: dict, optional
            :param index: The record to read, without moving the focus. If None, use the focus.
            :param selector: For a series, the column that tells its entries apart.
            :param subindex: For a series, the entry to read.
            :return: The result of the computation.
            :rtype: Any
            """

            kwargs = resolve_kwargs(
                data,
                args=args,
                subseries_args=subseries_args,
                column_args=column_args,
                row_args=row_args,
                view_args=view_args,
                function_args=function_args,
                default_args=default_args,
                arg_types=arg_types,
                store_args=store_args,
                **_given(index, selector, subindex),
            )
            # kwargs.update(remove_nan(data.mapping(args)))
            self.logger.debug(f"The keyword arguments for the compute function are {kwargs}.")
            return invoke(**kwargs)

        def invoke(**kwargs):
            """Call the registered function with resolved kwargs; never reads ``data``."""
            from .select import PROFILE_DEVELOPMENT

            if getattr(self, "_compute_profile", None) == PROFILE_DEVELOPMENT:
                try:
                    from vongole.candidates import (
                        development_resolution_scope,
                        get_candidates,
                    )
                except ImportError:
                    development_resolution_scope = None  # type: ignore[assignment]
                    get_candidates = None  # type: ignore[assignment]
                if (
                    development_resolution_scope is not None
                    and get_candidates is not None
                ):
                    if list_function["name"] in get_candidates():
                        self._record_candidate_used(list_function["name"])
                    with development_resolution_scope(self._record_candidate_used):
                        if "context" in list_function and list_function["context"]:
                            return list_function["function"](self, **kwargs)
                        return list_function["function"](**kwargs)
            if "context" in list_function and list_function["context"]:# if the compute context is required
                return list_function["function"](self, **kwargs)
            return list_function["function"](**kwargs)

        compute_function.__name__ = list_function["name"]
        if "docstr" in list_function:
            compute_function.__doc__ = list_function["docstr"]
        # The function carries its parts as attributes, which its own type does not allow.
        with_parts: Any = compute_function
        with_parts.resolve_kwargs = resolve_kwargs
        with_parts.invoke = invoke
        with_parts.list_function = list_function
        return with_parts

    def run(self, data : "CustomDataFrame", interface : Interface | dict, *, index=None, selector=None, subindex=None) -> None:
        """
        Run a **single** compute-phase list on one record: by default, the focused one.

        Given an index, this does not read or move the focus. Hooks that a subclass runs
        in ``set_index`` are then not run (CIP-0040).

        Pass exactly one of ``precompute``, ``compute``, or ``postcompute`` in
        ``interface``. Stored ``_computes`` lists are ignored here — use
        ``run_pipeline`` (or ``run_all(..., pre=, post=)``) for three-phase
        dispatch (CIP-0011). Review UI hooks should pass their list under the
        matching phase key (``precompute`` / ``postcompute``), not rename into
        ``compute``.

        For each compute operation, it:
        1. Prepares the operation with the settings and data
        2. Gets the current value for the target field
        3. Determines whether to compute (based on refresh flag and existing value)
        4. Computes the new value and sets it in the data frame

        :param data: The data to be processed.
        :type data: lynguine.assess.data.CustomDataFrame
        :param interface: Mapping with exactly one phase list key.
        :type interface: lynguine.config.interface.Interface or dict
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``CustomDataFrame._resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :return: None
        :raises ValueError: If a compute operation is missing required fields,
            or if more than one phase key is present.
        """

        computes = _extract_phase_computes(interface)
        if computes is None:
            msg = (
                "Interface does not contain a compute phase section "
                "(precompute, compute, or postcompute)."
            )
            self.logger.info(msg)
            return

        self.on_error_notices = []

        with self.function_list_scope():
            for compute in computes:
                compute_plan = self.plan(data, compute, **_given(index, selector, subindex))
                if compute_plan is None:
                    continue
                self.apply(data, compute_plan, self.call(compute_plan))

    def plan(self, data: "CustomDataFrame", compute: dict, *, index=None, selector=None, subindex=None) -> "ComputePlan | None":
        """Read one record and decide what one compute entry should do (CIP-0034).

        With no index this reads the focus. Given one, it neither reads nor moves the
        focus (CIP-0040). It does not make concurrent use of one frame from several
        threads safe.

        Returns ``None`` when there is nothing to call: a soft-fill skip (outputs
        present, no refresh) or an input-memo hit. Otherwise the plan carries
        fully resolved kwargs, so ``call`` does not touch ``data``.

        Missing ``function`` and an invalid ``on_error`` always raise. Other
        failures while preparing raise under ``on_error: raise``; under
        ``empty`` they are carried as ``pre_error`` for ``apply`` to record.

        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``CustomDataFrame._resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :raises KeyError: If the index, selector or subindex is not found.
        :raises ValueError: If the function reads the frame itself, and the record named
            is not in focus.
        """
        if "function" not in compute:
            errmsg = "Compute entry has no function associated with it."
            self.logger.error(errmsg)
            raise ValueError(errmsg)
        on_error = _on_error_mode(compute)
        memo_on = _memo_inputs_enabled(compute)
        explicit = bool(_given(index, selector, subindex))
        if not explicit:
            index = data.get_index()

        # Some computes return multiple outputs, in which case field is a list of columns
        multi_output = False
        if "field" in compute:
            columns = compute["field"]
            if isinstance(columns, list):
                multi_output = True
            else:
                columns = [columns]
        else:
            columns = None

        uses_series = _uses_series(data, compute, columns)
        if explicit:
            if uses_series or selector is not None or subindex is not None:
                index, selector, subindex = data._resolve_entry(index, selector, subindex)
            elif index not in data.index:
                errmsg = f"Index \"{index}\" not found in data"
                self.logger.error(errmsg)
                raise KeyError(errmsg)
        where = _given(index, selector, subindex) if explicit else {}

        def entry():
            """The entry to write. The focused one is known only after reading."""
            if explicit or not uses_series:
                return selector, subindex
            return _focused_entry(data)

        refresh = compute.get("refresh", False) if "refresh" in compute else False
        mode = compute.get("mode", "replace")
        separator = compute.get("separator", "\n\n---\n\n")
        accumulating = mode in ["append", "prepend"]

        fname = str(compute.get("function") or "")
        force_write = False
        pending_digest = None
        memo_key = None
        list_function = None
        try:
            compute_prep = self.prep(compute, data)
            function = compute_prep["function"]
            fname = function.__name__
            fargs = compute_prep["args"]
            list_function = _function_attr(function, "list_function")

            missing_vals = []
            if columns is not None:
                # If we're not refreshing, need to determine which columns aren't set so they can be refreshed.
                if not refresh:
                    for column in columns:
                        if not _has_column(data, column):
                            missing_vals.append(True)
                            continue
                        if column == "_":  # If the column is called "_" then ignore that argument
                            missing_vals.append(False)
                            continue
                        if explicit:
                            val = data._read_cell(index, column, selector, subindex)
                        else:
                            val = data.get_value_column(column)
                        if not isinstance(val, list) and isna(val):
                            missing_vals.append(True)  # The value is missing.
                        else:
                            missing_vals.append(False)
                else:
                    # When refreshing, treat all columns as if they need updating
                    missing_vals = [True] * len(columns)

                # Soft-fill skip, append/prepend always run, or memo may still need
                # to compare digests when outputs are already present (CIP-001F).
                should_run = (
                    refresh
                    or any(missing_vals)
                    or accumulating
                    or (memo_on and not accumulating)
                )
                if not should_run:
                    return None

            invoke = _function_attr(function, "invoke")
            resolve_kwargs = getattr(function, "resolve_kwargs", None)
            resolved = None
            if columns is not None and memo_on and not accumulating and resolve_kwargs is not None:
                resolved = resolve_kwargs(data, **fargs, **where)
                pending_digest = _input_memo_digest(
                    fname, resolved, self._store_stamps(fargs.get("store_args") or {})
                )
                memo_key = (
                    _memo_index_key(index),
                    fname,
                    tuple(columns),
                    *(_memo_index_key(part) for part in entry()),
                )
                if (
                    not refresh
                    and not any(missing_vals)
                    and self._input_memo.get(memo_key) == pending_digest
                ):
                    self.logger.debug(
                        "Skipping compute function \"%s\" at index=\"%s\" "
                        "(input memo unchanged).",
                        fname,
                        index,
                    )
                    return None
                if not refresh and not any(missing_vals):
                    # Inputs changed while outputs are present — must write.
                    force_write = True

            if invoke is not None:
                kwargs = resolved if resolved is not None else function.resolve_kwargs(data, **fargs, **where)
                callable_fn = invoke
                parallel_safe = _is_parallel_safe(list_function, fargs)
            else:
                # Not built by ``gcf_``: the function reads ``data`` itself, so
                # it can only run in place.
                if explicit and (
                    index != data.get_index()
                    or (subindex is not None and subindex != data.get_subindex())
                ):
                    raise _NeedsFocusError(
                        f"Compute function \"{fname}\" reads the frame itself, so it can "
                        f"only be planned for the record in focus."
                    )

                def callable_fn(_function=function, _fargs=fargs):
                    return _function(data, **_fargs)

                kwargs = {}
                parallel_safe = False

            self.logger.debug(
                f"Planned compute function \"{fname}\" storing in field(s) \"{columns}\" "
                f"with index=\"{index}\" with refresh=\"{refresh}\" and arguments \"{fargs}\"."
            )
            selector, subindex = entry()
        except _NeedsFocusError:
            raise
        except Exception as exc:
            if on_error != "empty":
                raise
            selector, subindex = entry()
            return ComputePlan(
                index=index,
                function_name=fname,
                callable_fn=_raise_pre_error,
                kwargs={},
                columns=columns,
                multi_output=multi_output,
                refresh=refresh,
                mode=mode,
                separator=separator,
                missing_vals=[True] * len(columns) if columns is not None else [],
                force_write=False,
                on_error=on_error,
                memo_key=None,
                pending_digest=None,
                needs_context=bool(list_function and list_function.get("context")),
                effect=list_function.get("effect") if list_function else None,
                parallel_safe=False,
                pre_error=exc,
                selector=selector,
                subindex=subindex,
            )

        return ComputePlan(
            index=index,
            function_name=fname,
            callable_fn=callable_fn,
            kwargs=kwargs,
            columns=columns,
            multi_output=multi_output,
            refresh=refresh,
            mode=mode,
            separator=separator,
            missing_vals=missing_vals,
            force_write=force_write,
            on_error=on_error,
            memo_key=memo_key,
            pending_digest=pending_digest,
            needs_context=bool(list_function and list_function.get("context")),
            effect=list_function.get("effect") if list_function else None,
            parallel_safe=parallel_safe,
            selector=selector,
            subindex=subindex,
        )

    def call(self, plan: "ComputePlan") -> "ComputeOutcome":
        """Run the planned function and capture its value or exception (CIP-0034).

        Never reads or writes the frame. Safe on a worker thread when
        ``plan.parallel_safe`` is true; this method does not check that flag.
        """
        if plan.pre_error is not None:
            return ComputeOutcome(ok=False, error=plan.pre_error)
        try:
            return ComputeOutcome(ok=True, value=plan.callable_fn(**plan.kwargs))
        except Exception as exc:
            return ComputeOutcome(ok=False, error=exc)

    def apply(self, data: "CustomDataFrame", plan: "ComputePlan", outcome: "ComputeOutcome") -> None:
        """Write one outcome back to the frame at the plan's record and entry (CIP-0034).

        This does not read or move the focus, so hooks that a subclass runs in
        ``set_index`` are not run (CIP-0040).

        Under ``on_error: raise`` a failed outcome re-raises its exception.
        Under ``empty`` it logs the exception class, appends a notice, and
        stores ``{}`` so ``refresh: false`` does not retry the entry.
        """
        fname = plan.function_name
        index = plan.index
        columns = plan.columns
        missing_vals = plan.missing_vals
        mode = plan.mode
        refresh = plan.refresh
        force_write = plan.force_write

        if outcome.ok:
            new_vals = outcome.value
        else:
            if plan.on_error != "empty":
                if outcome.error is None:
                    raise TypeError("A failed outcome needs an error.")
                raise outcome.error
            # Lynguine's Logger.error accepts only message % args (no exc_info).
            # Log the exception class only — message text can contain paths.
            self.logger.error(
                "Compute function %s failed at index %s (%s); storing an empty value and continuing.",
                fname,
                index,
                type(outcome.error).__name__,
            )
            if not hasattr(self, "on_error_notices"):
                self.on_error_notices = []
            self.on_error_notices.append({"function": fname, "index": index})
            if columns is None:
                return
            # ``{}`` is not a missing value, so ``refresh: false`` will not
            # run this entry again. A tuple keeps multi-output unpacking.
            new_vals = tuple({} for _ in columns) if plan.multi_output else {}
            missing_vals = [True] * len(columns)

        if columns is None:
            return

        if plan.multi_output:
            try:
                new_vals = _unpack_multi_output(fname, columns, new_vals)
            except ValueError as unpack_exc:
                self.logger.error(str(unpack_exc))
                raise
        else:
            new_vals = [new_vals]

        separator = plan.separator

        # Distribute the updated values to the columns
        for column, new_val, missing_val in zip(columns, new_vals, missing_vals):
            if column == "_":
                continue
            # Always write for append/prepend modes, respect refresh/missing_val for replace
            should_write = (
                (mode in ["append", "prepend"]) or  # Accumulating modes always write
                refresh or                           # Explicit refresh requested
                missing_val or                       # Field is empty
                force_write                          # Memo miss with present outputs
            )

            if should_write and data.ismutable(column):
                # Apply write mode logic
                if mode == "append" or mode == "prepend":
                    # Read current value for append/prepend modes
                    try:
                        data._require_column(column)
                        current_val = data._read_cell(index, column, plan.selector, plan.subindex)
                        # Check if current value is non-empty
                        if current_val and not isna(current_val) and str(current_val).strip():
                            if mode == "append":
                                # Append: current + separator + new
                                new_val = str(current_val) + separator + str(new_val)
                                self.logger.debug(f"Appending to column \"{column}\" with separator.")
                            elif mode == "prepend":
                                # Prepend: new + separator + current
                                new_val = str(new_val) + separator + str(current_val)
                                self.logger.debug(f"Prepending to column \"{column}\" with separator.")
                    except (KeyError, AttributeError):
                        # Column doesn't exist yet, just use new value
                        pass
                elif mode != "replace":
                    errmsg = f"Invalid mode '{mode}' specified for compute operation. Valid modes are: 'replace', 'append', 'prepend'."
                    self.logger.error(errmsg)
                    raise ValueError(errmsg)

                self.logger.debug(f"Setting column \"{column}\" in data structure to value \"{new_val}\" from compute (mode: {mode}).")
                data._put_cell(index, column, new_val, plan.selector, plan.subindex)

        if (
            outcome.ok
            and plan.pending_digest is not None
            and plan.memo_key is not None
        ):
            self._input_memo[plan.memo_key] = plan.pending_digest

        

    def preprocess(self, data : "CustomDataFrame", interface : Interface | None = None) -> None:
        """
        Run stored (or interface) ``precompute`` operations on the focused index.

        Delegates to ``run`` with the precompute list under ``interface["compute"]``
        so writeback matches the main assess path (CIP-0011).

        :param data: The data to be preprocessed.
        :type data: lynguine.assess.data.CustomDataFrame
        :param interface: Optional interface; if it has ``precompute``, that list
            is used, otherwise ``self.precomputes``.
        :type interface: lynguine.config.interface.Interface or dict or None
        :return: None
        """
        if interface is not None and "precompute" in interface:
            computes = interface["precompute"]
        else:
            computes = self._computes.get("precompute") or []
        if not computes:
            self.logger.info("No precompute operations to run.")
            return
        if not isinstance(computes, list):
            computes = [computes]
        self.run(data, {"precompute": computes})

    def run_pipeline(self, data : "CustomDataFrame", *, index=None, selector=None, subindex=None) -> None:
        """
        Run stored ``precompute`` → ``compute`` → ``postcompute`` on one record: by
        default, the focused one.

        Each phase is dispatched through ``run`` under its own phase key so
        ``column_args`` / writeback behaviour stay consistent (CIP-0011).

        :param data: The data to process.
        :type data: lynguine.assess.data.CustomDataFrame
        :param index: The record to use, without moving the focus. If None, use the focus.
        :param selector: For a series, the column that tells its entries apart. See
            ``CustomDataFrame._resolve_entry`` for the defaults.
        :param subindex: For a series, the entry to use.
        :return: None
        """
        for phase in ("precompute", "compute", "postcompute"):
            computes = self._computes.get(phase) or []
            if not computes:
                continue
            self.run(data, {phase: computes}, **_given(index, selector, subindex))

    def compute_pre(self, data : "CustomDataFrame") -> None:
        """Compatibility: ``run_all`` with ``pre=True`` (precompute + compute)."""
        self.run_all(data, pre=True, post=False)

    def compute_post(self, data : "CustomDataFrame") -> None:
        """Compatibility: ``run_all`` with ``post=True`` (compute + postcompute)."""
        self.run_all(data, pre=False, post=True)

    def run_onchange(self, data : "CustomDataFrame", index : object, column : str) -> None:
        """
        Run compute operations when a specific cell changes.
        
        This method is used to run compute operations when a specific cell in the
        data frame changes. It checks if the changed cell is used as an argument
        in any compute operation and runs those operations if needed.
        
        :param data: The data frame containing the changed cell.
        :type data: lynguine.assess.data.CustomDataFrame
        :param index: The index of the changed cell.
        :type index: object
        :param column: The column of the changed cell.
        :type column: str
        :return: None
        """
        self.logger.debug(f"Running onchange for {column} at index {index} (not yet implemented).")

        
    def run_all(
        self,
        data : "CustomDataFrame",
        interface : Interface | None = None,
        pre : bool = False,
        post : bool = False,
    ) -> None:
        """
        Run compute operations on all indices in the data frame.

        When ``pre`` or ``post`` is true, builds a phase list from stored
        ``_computes`` (old referia shape: optional precompute, always compute,
        optional postcompute) and runs it per index. When both flags are false
        and ``interface`` is given, runs that interface's ``compute`` list only
        (legacy single-phase batch). When both flags are false and ``interface``
        is omitted, runs ``run_pipeline`` per index.

        Each index is passed on, so the focus does not move, and hooks that a subclass
        runs in ``set_index`` are not run. A compute on a series uses each record's
        default entry: see ``CustomDataFrame._default_subindex`` (CIP-0040).

        :param data: The data to process.
        :type data: lynguine.assess.data.CustomDataFrame
        :param interface: Optional single-phase interface for the legacy path.
        :type interface: lynguine.config.interface.Interface or dict or None
        :param pre: Include stored ``precompute`` entries.
        :param post: Include stored ``postcompute`` entries.
        :return: None
        """

        with self.function_list_scope():
            for index in data.index:
                self.logger.debug(f"Running all computations for index {index}.")
                if pre or post:
                    ops = []
                    if pre:
                        ops.extend(self._computes.get("precompute") or [])
                    ops.extend(self._computes.get("compute") or [])
                    if post:
                        ops.extend(self._computes.get("postcompute") or [])
                    if ops:
                        self.run(data, {"compute": ops}, index=index)
                elif interface is not None:
                    self.run(data, interface, index=index)
                else:
                    self.run_pipeline(data, index=index)
        
    def _access_compute_functions_list(self) -> list[dict]:
        """Lynguine access-only compute entries (CIP-0021 access namespace)."""
        from ..util import liquid

        # Changed settings belong to this engine, so the function must be given it.
        standard = self._uses_standard_liquid()
        return [
            {
                "name" : "render_liquid",
                "function" : liquid.render_liquid if standard else render_liquid,
                "context" : not standard,
                "default_args" : {
                },
                "docstr": "Render a liquid template.",
            },
            {
                "name" : "today",
                "function" : today_function(self.run_date),
                "context" : False, # no compute context required
                "default_args": {
                    "format": "%Y-%m-%d",
                },
                "docstr" : (
                    "Deprecated: use the constant run_date. Returns the run date, "
                    "or the current date if the run has none."
                ),
            },
            {
                "name": "document_segment",
                "function": document_segment,
                "context": False,
                "default_args": {
                    "strategy": "auto",
                    "aspect": "body_chunks",
                    "reader": "pdf",
                    "on_sparse_text": "error",
                },
                "docstr": (
                    "Segment a PDF/DOCX path into unit dicts (CIP-0013). "
                    "Store in one field (list); flows explode with output.explode "
                    "(CIP-0014). Programmatic callers may use units_to_frame / "
                    "segment_pdf_frame."
                ),
            },
            {
                "name": "split_paragraph_units",
                "function": split_paragraph_units,
                "context": False,
                "default_args": {
                    "only_candidates": True,
                    "min_chars": 40,
                    "max_units": 12,
                },
                "docstr": (
                    "Split a text body into paragraph unit dicts for "
                    "input.explode (CIP-0014). When only_candidates is true, "
                    "only candidate=true rows produce units. Sets listing "
                    "title/description and PII-redacts extract_text via "
                    "RedactTerms (CIP-001A)."
                ),
            },
            {
                "name": "audit_extract_anonymisation",
                "function": audit_extract_anonymisation,
                "context": False,
                "default_args": {},
                "docstr": (
                    "Audit unit extract_text for residual contact PII "
                    "(name / email / phone / profile URL). Returns flag "
                    "dict only — never residual substrings."
                ),
            },
            {
                "name": "extract_references",
                "function": extract_references,
                "context": False,
                "default_args": {
                    "strategy": "auto",
                    "reader": "pdf",
                    "on_sparse_text": "error",
                },
                "docstr": (
                    "Extract bibliographic reference strings from a PDF "
                    "(aspect=references; CIP-0013)."
                ),
            },
            {
                "name": "extract_form_fields",
                "function": extract_form_fields,
                "context": False,
                "default_args": {
                    "strategy": "auto",
                    "reader": "pdf",
                    "on_sparse_text": "error",
                },
                "docstr": (
                    "Extract a single structured form_fields record from a PDF "
                    "(CIP-0013 YAML strategies / form_fields engine)."
                ),
            },
            {
                "name": "pdf_outline_ranges",
                "function": pdf_outline_ranges,
                "context": False,
                "default_args": {"bound": "first"},
                "docstr": (
                    "Section page ranges from a PDF's bookmarks; with "
                    "section/bound returns one page number for soft-fill."
                ),
            },
            {
                "name": "pdf_label_values",
                "function": pdf_label_values,
                "context": False,
                "default_args": {},
                "docstr": (
                    "Values beside bold labels on one PDF page, paired by "
                    "position (two-column generated forms)."
                ),
            },
            {
                "name": "extract_paper_frontmatter",
                "function": extract_paper_frontmatter,
                "context": False,
                "default_args": {
                    "strategy": "auto",
                    "reader": "pdf",
                    "on_sparse_text": "error",
                },
                "docstr": (
                    "Extract title and authors from an academic PDF first page "
                    "(CIP-0013 paper_frontmatter aspect / academic_paper_front.v1)."
                ),
            },
        ]

    def _compute_functions_list(self) -> list[dict]:
        """
        List of available compute functions.

        Access profile: lynguine access names only. Restricted / unrestricted
        (CIP-0021): access names plus vongole-admitted components. Development
        (CIP-0025): also includes operator-loaded vongole candidates.

        :return: List of available compute functions.
        :rtype: list[dict]
        """
        base = self._access_compute_functions_list()
        if not getattr(self, "_compose_registry", False):
            return base
        from vongole.registry import admitted_compute_entries

        admitted = admitted_compute_entries(
            minimum_level=getattr(self, "_minimum_evidence", "L1")
        )
        combined = list(base) + admitted
        from .select import PROFILE_DEVELOPMENT

        if getattr(self, "_compute_profile", None) == PROFILE_DEVELOPMENT:
            try:
                from vongole.candidates import candidate_compute_entries
            except ImportError:
                candidate_compute_entries = None  # type: ignore[assignment]
            if candidate_compute_entries is not None:
                seen = {entry["name"] for entry in combined}
                for entry in candidate_compute_entries(
                    on_invoke=self._record_candidate_used
                ):
                    if entry["name"] not in seen:
                        combined.append(entry)
        return combined

    @contextlib.contextmanager
    def function_list_scope(self):
        """Resolve the compute registry once for the duration of the block (issue #145).

        ``_compute_functions_list`` rebuilds the registry on every call —
        access entries, vongole-admitted entries and candidate wrappers — and
        ``prep`` needs it twice per entry per row. Inside this scope ``gcf_``
        and ``gca_`` read one snapshot instead. ``run`` and ``run_all`` open
        the scope themselves; nested scopes reuse the outer snapshot.
        Functions registered while the scope is open are not seen until it
        closes.

        This also opens a ``run_scope``, so that stores read during the run have its
        date, and a warning about the clock is given once (CIP-0044).
        """
        if self.__dict__.get("_function_list_snapshot") is not None:
            yield
            return
        with run_scope(self.run_date):
            self._function_list_snapshot = self._compute_functions_list()
            try:
                yield
            finally:
                self._function_list_snapshot = None

    def _function_list(self) -> list[dict]:
        """Registry snapshot when ``function_list_scope`` is open, else a fresh build."""
        snapshot = self.__dict__.get("_function_list_snapshot")
        if snapshot is not None:
            return snapshot
        return self._compute_functions_list()
    
    def filter(self, data : "CustomDataFrame", interface : Interface) -> None:
        """
        Apply filters to the data based on the interface.
        
        This method applies filters to the data frame based on filter specifications
        in the interface. It can select or exclude rows based on column values.
        
        :param data: The data to filter.
        :type data: lynguine.assess.data.CustomDataFrame
        :param interface: The interface defining the filters.
        :type interface: lynguine.config.interface.Interface or dict
        :return: None
        :raises ValueError: If a filter operation is invalid.
        """
        
        if "filter" not in interface:
            msg = "Interface does not contain a filter section."
            self.logger.info(msg)
            return
        
        filters = interface["filter"]
        if not isinstance(filters, list):
            filters = [filters]

        filt = pd.Series(True, index=data.index)
        for filter in filters:
            # 2026-12-27_unfinished-filter-and-compute-views
            filter_prep = self.prep(filter)  # ty: ignore[missing-argument]
            fargs = filter_prep["args"]
            newfilt = filter_prep["function"](data, **fargs)
            filt = (filt & newfilt)
        # 2026-12-27_unfinished-filter-and-compute-views
        data.filter_row(filt)  # ty: ignore[missing-attribute]
            
    def load_liquid(self, interface):
        """
        Initialize the liquid template environment.
        
        Sets up the liquid template rendering environment with custom filters
        and configurations from the interface.
        
        :param interface: The interface containing liquid configuration.
        :type interface: lynguine.config.interface.Interface or dict
        :return: None
        """
        from ..util.liquid import (
            environment_settings,
            lax_environment,
            register_liquid_filters,
        )

        self._liquid_env = lax_environment()
        register_liquid_filters(self._liquid_env)
        self._standard_liquid = (
            self._liquid_env,
            environment_settings(self._liquid_env),
        )

    def _uses_standard_liquid(self) -> bool:
        """Whether this engine still has lynguine's own Liquid settings (CIP-0044).

        False if ``add_liquid_filters``, or anything else, has changed them.
        """
        from ..util.liquid import environment_settings

        env, settings = getattr(self, "_standard_liquid", (None, None))
        return (
            env is not None
            and self._liquid_env is env
            and environment_settings(env) == settings
        )

    def add_liquid_filters(self):
        """
        Add custom filters to the liquid environment.
        
        This method can be extended to add additional custom filters
        to the liquid template environment.
        
        :return: None
        """
        pass

        
    @classmethod
    def from_flow(
        cls,
        interface,
        compute_profile: str | None = None,
        *,
        candidate_paths=None,
        project_root=None,
        run_date: datetime.date | None = None,
    ):
        """
        Create a Compute instance from an interface.

        Factory method to create a Compute instance from an interface specification,
        which can be either an Interface object or a dictionary.

        :param interface: The interface to create the Compute from.
        :type interface: lynguine.config.interface.Interface or dict
        :param compute_profile: Optional profile override (CIP-0021 / CIP-0025).
        :param candidate_paths: Operator-supplied candidate paths (development only).
        :param project_root: Project root confining ``candidate_paths``.
        :param run_date: The date of the run (CIP-0044).
        :return: A new Compute instance.
        :rtype: Compute
        """
        if not isinstance(interface, (dict, Interface)):
            raise ValueError("Interface must be a dictionary or of type Interface.")
        # The scope gives the date to a subclass whose constructor does not take one.
        with run_scope(run_date):
            if candidate_paths is not None or project_root is not None:
                return cls(
                    interface,
                    compute_profile=compute_profile,
                    candidate_paths=candidate_paths,
                    project_root=project_root,
                )
            return cls(interface, compute_profile=compute_profile)
       
    # Render a string output
    def __str__(self):
        """
        Return a string representation of the Compute object.
        
        :return: String representation of the object.
        :rtype: str
        """
        return f"Compute({self._computes})"
        
    def _liquid_render(self, template, **kwargs):
        """
        Render a liquid template with the given arguments.
        
        This is a utility method used by the compute functions to render
        liquid templates.
        
        :param template: The liquid template to render.
        :type template: str
        :param kwargs: Arguments to pass to the template.
        :return: The rendered template.
        :rtype: str
        """
        try:
            from ..util.liquid import render_template

            return render_template(self._liquid_env, template, kwargs)
        except Exception as e:
            self.logger.error(f"Error rendering liquid template '{template}': {e}")
            return f"Error rendering template: {e}"
            
    def _today(self, format="%Y-%m-%d"):
        """
        Return today's date as a formatted string.
        
        :param format: The format to use for the date string, defaults to "%Y-%m-%d".
        :type format: str, optional
        :return: Today's date as a string.
        :rtype: str
        """
        return datetime.datetime.now().strftime(format)
        
    def _identity(self, value):
        """
        Return the input value unchanged.
        
        This is a utility function that simply returns its input, useful
        when you need a pass-through function.
        
        :param value: The value to return.
        :return: The same value.
        """

        return value
