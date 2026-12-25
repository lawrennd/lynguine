import copy
from itertools import chain
import os
import numpy as np

import yaml

from . import context
from ..access.paths import DEFAULT_ROOTS, PathEscapeError, effective_roots
from ..log import Logger


ctxt = context.Context()
log = Logger(
    name=__name__,
    level=ctxt._data["logging"]["level"],
    filename=ctxt._data["logging"]["filename"],
)

_MARKDOWN_CONFIG_EXTS = {".md", ".markdown", ".mmd"}


def _frontmatter_yaml_block(text: str) -> str:
    """Return the YAML block from a markdown-frontmatter file."""
    if text.startswith("---\r\n"):
        rest = text[5:]
    elif text.startswith("---\n"):
        rest = text[4:]
    else:
        return text
    idx = rest.find("\n---")
    if idx < 0:
        return rest
    # Strip a dangling CR when the closing fence was ``\r\n---``.
    return rest[:idx].rstrip("\r")


def load_yaml_mapping(fname) -> dict:
    """Load a YAML mapping, taking frontmatter from markdown files."""
    with open(fname, "r", encoding="utf-8") as stream:
        text = stream.read()
    if os.path.splitext(str(fname))[1].lower() in _MARKDOWN_CONFIG_EXTS:
        text = _frontmatter_yaml_block(text)
    if not text.strip():
        return {}
    data = yaml.safe_load(text)
    return data if isinstance(data, dict) else {}


class _HConfig(context._Config):
    """
    Base class for a hierachical configuration which can inherit from other configurations.

    This is a base class for a hierachical configuration which can inherit from other configurations.
    """

    def __init__(self):
        raise NotImplementedError(
            "The base object _HConfig is designed to be inherited"
        )

    def __getitem__(self, key):
        """
        Return the value of the key.

        :param key: The key to be returned.
        :type key: str
        :return: The value of the key.
        :rtype: object
        """
        if key in self._data or self._parent is None:
            return self._data[key]
        else:
            return self._parent[key]

    def __setitem__(self, key, value):
        """
        Set the value of the key.

        :param key: The key to be set.
        :type key: str
        :param value: The value to be set.
        :type value: object
        :return: None
        """
        if key in self._data or self._parent is None:
            self._data[key] = value
            if self._parent is not None:
                if key in self._parent:
                    del self._parent[key]
        else:
            self._parent[key] = value

    def __delitem__(self, key):
        """
        Delete the key.

        :param key: The key to be deleted.
        :type key: str
        :return: None
        """
        if key not in self.keys():
            raise KeyError(f"Key {key} not found in object.")
        
        if key in self._data:
            del self._data[key]
        if self._parent is not None and key in self._parent:
            del self._parent[key]

    def __iter__(self):
        """
        Return an iterator over the keys.

        :return: An iterator over the keys.
        """
        # If there is no parent, just return the keys
        if self._parent is None:
            return iter(self._data)
        # Otherwise, create a set of the keys in the data
        set1 = set(iter(self._data))
        # Filter out elements from the second iterable that are in the set
        filtered_parent = filter(lambda x: x not in set1, iter(self._parent))
        # Chain them together
        return chain(iter(self._data), filtered_parent)

    def __len__(self):
        """
        Return the number of keys.

        :return: The number of keys.
        :rtype: int
        """
        return len(self.keys())

    def __contains__(self, key):
        """
        Check if the key is in the object.

        :param key: The key to be checked.
        :type key: str
        :return: True if the key is in the object, False otherwise.
        :rtype: bool
        """
        return key in self.keys()

    def keys(self):
        """
        Return the keys.

        :return: The keys.
        :rtype: list
        """
        if self._parent is None:
            return self._data.keys()
        else:
            tmp_dict = {}
            for key in self._data:
                tmp_dict[key] = None
            for key in self._parent:
                if key not in tmp_dict:
                    tmp_dict[key] = None
            return tmp_dict.keys()

    def items(self):
        """
        Return the items.

        :return: The items.
        :rtype: list
        """
        for key in self.keys():
            yield (key, self[key])

    def values(self):
        """
        Return the values.

        :return: The values.
        :rtype: list
        """
        if self._parent is None:
            return self._data.values()
        else:
            tmp_dict = {}
            for key in self.keys():
                tmp_dict[key] = self[key]
            return tmp_dict.values()
                
    def get(self, key, default=None):
        """
        Return the value of the key providing a default if the key is not found.

        :param key: The key to be returned.
        :type key: str
        :param default: The default value to be returned if the key is not found.
        :type default: object
        :return: The value of the key.
        :rtype: object
        """
        if key in self.keys():
            return self.__getitem__(key)
        else:
            return default

    def update(self, *args, **kwargs):
        """
        Update the object with the values from another object.

        :param args: The object to be updated with.
        :type args: object
        :param kwargs: The object to be updated with.
        :type kwargs: object
        :return: None
        """
        self._data.update(*args, **kwargs)

    def __str__(self):
        """
        Return a string representation of the object.

        :return: A string representation of the object.
        :rtype: str
        """
        # Create a string representation similar to a regular dictionary
        items_str = ', '.join([f"{repr(key)}: {repr(self[key])}" for key in self])
        return f"{{{items_str}}}"

    def __repr__(self):
        """
        Return a string representation of the object.

        :return: A string representation of the object.
        """
        # More formal representation, typically used for debugging
        class_name = self.__class__.__name__
        items_repr = ', '.join([f"{repr(key)}: {repr(self[key])}" for key in self])
        return f"{class_name}({{{items_repr}}})"

    def __iter__(self):
        """
        Return an iterator over the keys.

        :return: An iterator over the keys.
        """
        # First yield keys from the current interface
        for key in self._data.keys():
            yield key
            
        # Then, if a parent exists, yield keys from the parent
        # that are not already in the current interface
        if self._parent is not None:
            for key in self._parent:
                if key not in self._data:
                    yield key


class Interface(_HConfig):
    """A hierarchical interface configuration for data-oriented architecture.
    
    The Interface class manages configuration for data flows within the lynguine 
    data-oriented architecture. It provides a mechanism for defining inputs, outputs,
    computations, parameters, and other components of a data processing pipeline.
    
    Key features:

    - Hierarchical inheritance: An interface can inherit from a parent interface,
      allowing for composition and reuse of configurations.
    - Input/output management: Defines how data is read from and written to various sources.
    - Computation specification: Defines computations to be performed on the data.
    - Parameter handling: Manages configuration parameters that control processing.
    
    The interface can be loaded from YAML files, with support for environment variable
    expansion and directory-relative paths. When inheriting from another interface,
    the child can specify which elements to ignore or append from the parent.
    
    Inheritance is particularly useful when outputs from a parent interface are used
    as inputs to the child interface, creating a processing pipeline.
    """
    @classmethod
    def default_config_file(cls):
        """
        Return the default configuration file name
        """
        return "_linguine.yml"

    @classmethod
    def _extract_mapping_columns(self, data):
        """
        Extract mapping and columns from data.

        :param data: The data to be processed.
        :type data: dict
        :return: The mapping and columns.
        :rtype: tuple
        """
        mapping = {}
        columns = []
        if "mapping" in data:
            mapping = data["mapping"].copy()
            del data["mapping"]
        if "columns" in data:
            columns = data["columns"].copy()
            del data["columns"]
        return mapping, columns
                
    
    def __init__(self, data : dict=None, directory : str=None, user_file : str=None, allowed_roots=DEFAULT_ROOTS, unbounded_paths : bool=False, cwd_sandbox : bool=False) -> None:
        """
        Initialize a new Interface instance with the provided configuration data.
        
        This constructor sets up the interface configuration, processes inheritance if specified,
        and expands environment variables in the configuration values.
        
        The initialization process:
        1. Validates required arguments (directory and user_file)
        2. Stores configuration data, directory, and filename
        3. Sets up parent interface if inheritance is specified
        4. Processes parent interface (resolving inheritance relationships)
        5. Expands environment variables in configuration values
        
        When inheritance is specified, the parent interface is loaded using the directory 
        and filename provided in the "inherit" section of the configuration. The parent's
        attributes can be selectively ignored or appended to the child interface using
        the "ignore" and "append" lists in the "inherit" section.
        
        :param data: Dictionary containing the configuration for the interface
        :type data: dict or None
        :param directory: Directory where the configuration file was loaded from 
                         (used for resolving relative paths)
        :type directory: str
        :param user_file: Filename of the configuration file
        :type user_file: str
        :param allowed_roots: Directories that later configured paths must sit under.
            Omit to use ``directory``. Pass ``None`` to opt out of confinement.
        :param unbounded_paths: If True, do not confine configured paths (explicit opt-out).
        :type unbounded_paths: bool
        :param cwd_sandbox: If True, this interface was loaded under process cwd
            (``from_cwd_file``). Parent inherit must use ``from_cwd_file`` so
            HTTP taint never enters ``from_file`` (CIP-000D).
        :type cwd_sandbox: bool
        :return: None
        :raises ValueError: If required arguments are missing or if inheritance configuration is invalid
        """

        # Add base_directory and user_file to data if not already present.
        if directory is not None:
            if "base_directory" not in data:
                data["base_directory"] = directory
        if user_file is not None:
            if "user_file" not in data:
                data["user_file"] = user_file

        log.debug(f"Initialising lynguine.assess.Interface object.")
        if data is None:
            data = {}
        self._data = data

        if directory is None:
            errmsg = f"A directory must be provided when initialising an Interface object."
            log.error(errmsg)
            raise ValueError(errmsg)

        if user_file is None:
            errmsg = f"A user_file must be provided when initialising an Interface object."
            log.error(errmsg)
            raise ValueError(errmsg)

        self.directory = directory
        self.user_file = user_file
        self.allowed_roots, self.unbounded_paths = effective_roots(
            directory, allowed_roots, unbounded_paths
        )
        self.cwd_sandbox = bool(cwd_sandbox)
        
        self._parent = None
        self._input = []
        self._output = []
        self._parameters = []
        self._writable = True
        self._inherited = False

        if "inherit" in self._data:
            log.debug(f"Inheriting another Interface.")
            if "directory" not in self._data["inherit"]:
                raise ValueError(
                    f"Inherit specified in interface file {self._user_file} in directory {directory} but no directory to inherit from is specified."
                )

            inherit_directory = os.path.expandvars(self._data["inherit"]["directory"])
            if not os.path.isabs(inherit_directory):
                inherit_directory = os.path.join(self.directory, inherit_directory)

            if "filename" not in self._data["inherit"]:
                # assume default file name
                filename = self.__class__.default_config_file()
                log.debug(f"No filename specified in inherit section of interface file. Using default file name \"{filename}\"")

            else:
                filename = self._data["inherit"]["filename"]

            log.debug(f"Inheriting parent Interface \"{filename}\" from directory \"{inherit_directory}\".")

            # TK Establish if path is relative from current directory and set it to relative location.
            
            # Load parent under an extended jail that includes the inherit
            # directory (sibling/ancestor configs are the normal case).
            # HTTP/cwd-sandbox interfaces must not call from_file: that
            # taints every exists/open there for CodeQL py/path-injection
            # (CIP-000D). cwd_sandbox still refuses paths outside CWD.
            if self.unbounded_paths:
                self._parent = self.__class__.from_file(
                    user_file=filename,
                    directory=inherit_directory,
                    unbounded_paths=True,
                )
            elif self.cwd_sandbox:
                self._parent = self.__class__.from_cwd_file(
                    user_file=filename,
                    directory=inherit_directory,
                )
            else:
                inherit_root = os.path.realpath(
                    os.path.expanduser(inherit_directory)
                )
                parent_roots = list(self.allowed_roots or [])
                if inherit_root not in parent_roots:
                    parent_roots.append(inherit_root)
                self._parent = self.__class__.from_file(
                    user_file=filename,
                    directory=inherit_directory,
                    allowed_roots=parent_roots,
                    unbounded_paths=False,
                )
                # Keep parent roots so inherited data paths remain readable.
                if self._parent.allowed_roots:
                    for root in self._parent.allowed_roots:
                        if root not in (self.allowed_roots or []):
                            self.allowed_roots.append(root)

            # Inherited data specs with a missing or relative directory live
            # in inherit.directory. from_flow would otherwise join them with
            # the child's base_directory and miss (or PathEscape) parent files.
            self._parent._bind_data_directories(inherit_directory)
            
            # Set it not to be writable (convert output to input,
            # series to input, parameters to constants))
            self._parent._writable = False
            if "writable" in self._data and self._data["inherit"]["writable"]:
                self._parent._writable = True

            
            if "ignore" not in self._data["inherit"]:
                self._data["inherit"]["ignore"] = []
            if "append" not in self._data["inherit"]:
                self._data["inherit"]["append"] = []

            self._process_parent()
        self._expand_vars()

    _inherited_data_keys = (
        "input",
        "output",
        "pack",
        "cache",
        "parameters",
        "constants",
        "compute",
        "series",
    )

    _WRITE_ONLY_RESHAPE_KEYS = (
        "explode",
        "pack",
        "also_materialize",
        "omit_nested_keys",
    )

    _NON_INHERITED_WRITABLE_KEYS = (
        "pack",
        "cache",
        "series_cache",
        "parameter_cache",
        "global_cache",
        "writedata",
        "writeseries",
    )

    def _bind_data_directories(self, inherit_directory):
        """Resolve relative inherited data directories against inherit.directory.

        Absolute directories are left unchanged and remain confined at access.
        Path-allocating specs (``glob``, or ``filename`` together with ``type``)
        are rewritten (CIP-0018). ``store_fields`` uses ``filename`` as a
        column name and is not a path spec.
        """
        inherit_directory = os.path.expandvars(inherit_directory)
        for key in self._inherited_data_keys:
            if key in self._data:
                self._bind_spec_directory(self._data[key], inherit_directory)

    @staticmethod
    def _bind_spec_directory(spec, inherit_directory):
        if isinstance(spec, list):
            for item in spec:
                Interface._bind_spec_directory(item, inherit_directory)
            return
        if not isinstance(spec, dict):
            return
        is_path_spec = "glob" in spec or ("filename" in spec and "type" in spec)
        if is_path_spec:
            directory = spec.get("directory")
            if directory is None or directory == "":
                spec["directory"] = inherit_directory
            else:
                expanded = os.path.expandvars(str(directory))
                if not os.path.isabs(expanded):
                    spec["directory"] = os.path.normpath(
                        os.path.join(inherit_directory, expanded)
                    )
        if spec.get("type") == "data_resources" and "catalogue" in spec:
            # The catalogue is a path, or a directory + filename mapping.
            catalogue = spec["catalogue"]
            holder, field = (
                (catalogue, "directory")
                if isinstance(catalogue, dict)
                else (spec, "catalogue")
            )
            if isinstance(holder.get(field), str):
                expanded = os.path.expanduser(os.path.expandvars(holder[field]))
                if not os.path.isabs(expanded):
                    holder[field] = os.path.normpath(
                        os.path.join(inherit_directory, expanded)
                    )
        for value in spec.values():
            if isinstance(value, (dict, list)):
                Interface._bind_spec_directory(value, inherit_directory)

    def __getitem__(self, key):
        """
        Get an item from the interface. If an item is not found,
        search the parent. If an item is specified in "inherit",
        "ignore" then ignore it in the parent. If an item is specified
        in "inherit:append" then append it to the parent values.

        :param key: The key to be returned.
        :type str:
        :return value: The value of the key.
        :rtype: object

        """

        if self._parent is None:
            if key in self._data:
                return self._data[key]
            else:
                raise ValueError(
                    f"Key {key} not found in Interface object. Available keys are \"{', '.join(self._data.keys())}\""
                )
        else:
            if key == "input":
                if "input" not in self._parent:
                    return self._data["input"]
                elif "input" not in self._data:
                    return self._parent["input"]

                self._validate_child_input_grain(
                    self._parent["input"], self._data["input"]
                )
                log.debug(f"Appending contents of parent input to input.")
                # stack the input horizontally.
                mapping = {}
                if "mapping" in self._parent["input"]:
                    mapping.update(self._parent["input"]["mapping"])
                if "mapping" in self._data["input"]:
                    mapping.update(self._data["input"]["mapping"])
                grain = {"index": self._parent["input"]["index"]}
                if "on_duplicate_index" in self._parent["input"]:
                    grain["on_duplicate_index"] = self._parent["input"]["on_duplicate_index"]
                if self._parent["input"]["type"] == "hstack" and "projection_checks" in self._parent["input"]:
                    # CIP-0033: the flattened hstack replaces the parent root.
                    grain["projection_checks"] = self._parent["input"]["projection_checks"]
                if self._parent["input"]["type"] == "hstack" and self._data["input"]["type"] == "hstack":
                    

                    return {
                        "type" : "hstack",
                        **grain,
                        "mapping" : mapping,
                        "specifications" : self._parent["input"]["specifications"] + self._data["input"]["specifications"]
                    }
                elif self._parent["input"]["type"] == "hstack":
                    return {
                        "type" : "hstack",
                        **grain,
                        "mapping" : mapping,
                        "specifications" : self._parent["input"]["specifications"] + [self._data["input"]]
                    }
                elif self._data["input"]["type"] == "hstack":
                    return {
                        "type" : "hstack",
                        **grain,
                        "mapping" : mapping,
                        "specifications" : [self._parent["input"]] + self._data["input"]["specifications"]
                    }
                else:
                    return {
                        "type" : "hstack",
                        **grain,
                        "mapping" : mapping,
                        "specifications" : [
                            self._parent["input"],
                            self._data["input"],
                        ]
                    }

            elif key == "constants":
                if "constants" not in self._parent:
                    return self._data["constants"]
                elif "constants" not in self._data:
                    return self._parent["constants"]
                
                log.debug(f"Appending contents of parent constants to constants.")
                # stack the constants horizontally.
                parent_constants = self._parent["constants"]
                child_constants = self._data["constants"]
                merged = {"type" : "hstack"}
                # Carry the index through (as for input) so the stacked frame
                # can be finalised. Parent takes precedence, then child.
                for source in (parent_constants, child_constants):
                    if "index" in source:
                        merged["index"] = source["index"]
                        break
                merged["specifications"] = (
                    parent_constants["specifications"] if parent_constants["type"] == "hstack" else [parent_constants]
                ) + (
                    child_constants["specifications"] if child_constants["type"] == "hstack" else [child_constants]
                )
                return merged

            if key in self._data:
                # Check if key is also in parent and is listed as an append key.
                if key in self._parent and key in self._data["inherit"]["append"]:
                    log.debug(f"Appending contents of parent key \"{key}\" to child.")
                    # Key should be appended to parent values
                    val = self._data[key]
                    par_val = self._parent[key]
                    if isinstance(par_val, dict):
                        tmp = par_val.copy()
                        tmp.update(val)
                        return tmp
                    elif isinstance(par_val, list):
                        return par_val + val
                    else:
                        errmsg = f"Key {key} specified in inherit:append list, but entry is not of type \"dict\" or type \"list\" so appending doesn't make sense. Type of entry is \"{type(val)}\"."
                        log.error(errmsg)
                        raise ValueError(errmsg)
                else:
                    return self._data[key]
            elif key in self._parent: # key not in data, but is in parent.
                if key in self._data["inherit"]["ignore"]:
                    errmsg = f"Key \"{key}\" is not in current data and is specified in the inherit:ignore list."
                    log.error(errmsg)
                    raise KeyError(errmsg)
                else:
                    return self._parent[key]
            else:
                # Key is not in parent or data.
                errmsg = f"Key {key} is not found in the Interface or its parents. Available keys are \"{', '.join(self.keys())}. The following keys are explicitly ignored in inherited Interfaces \"{', '.join(self._data['inherit']['ignore'])}\"."
                log.error(errmsg)
                raise KeyError(errmsg)       

    @property
    def user_file(self):
        """
        Return the user file.

        :return: The user file.
        :rtype: str
        """
        return self._user_file

    @user_file.setter
    def user_file(self, value):
        """
        Set the user file.

        :param value: The user file.
        :type value: str
        :return: None
        """
        self._user_file = value

    @property
    def directory(self):
        """
        Return the directory.

        :return: The directory.
        :rtype: str
        """
        return self._directory

    @directory.setter
    def directory(self, value):
        """
        Set the directory.

        :param value: The directory.
        :type value: str
        :return: None
        """
        self._directory = value
        
    def get_output_columns(self):
        """
        Return the output columns.

        :return: The output columns.
        :rtype: list
        """
        if "output" in self._data and "columns" in self._data["output"]:
            return self._data["output"]["columns"]
        else:
            columns = []
            if "compute" in self._data:
                for comp in self._data["compute"]:
                    if "field" in comp and comp["field"][0] != "_":
                        columns.append(comp["field"])
            if "review" in self._data:
                for rev in self._data["review"]:
                    if "field" in rev and rev["field"][0] != "_":
                        columns.append(rev["field"])
        if len(columns) > 0:
            return columns
        else:
            log.warning(
                f'No output columns specified in interface file.'
            )
            return []

    def get_cache_columns(self):
        """
        Return the cache columns.

        :return: The cache columns.
        :rtype: list
        """
        if "cache" in self._data and "columns" in self._data["cache"]:
            return self._data["cache"]["columns"]
        else:
            columns = []
            if "compute" in self._data:
                for comp in self._data["compute"]:
                    if "field" in comp and comp["field"][0] == "_":
                        columns.append(comp["field"])
                    elif "cache" in comp:
                        columns.append(comp["cache"])
        if len(columns) > 0:
            return columns
        else:
            log.warning(
                f'No cache columns specified in interface file.'
            )
            return []
    
    def _expand_vars(self):
        """
c        Expand the environment variables in the configuration.

        :return: None
        """
        for key, item in self._data.items():
            if isinstance(item, str):
                self._data[key] = os.path.expandvars(item)


    @staticmethod
    def _effective_spec_index(spec):
        """Return the effective index column name of a read or write data spec."""
        if not isinstance(spec, dict):
            return None
        idx = spec.get("index")
        if isinstance(idx, dict) and "type" in idx:
            # Lazy import: access.io imports Interface.
            from ..access.io import row_number_index_name

            return row_number_index_name(spec)
        if isinstance(idx, str) and idx.strip():
            return idx
        explode = spec.get("explode")
        if isinstance(explode, dict):
            exp_idx = explode.get("index")
            if isinstance(exp_idx, str) and exp_idx.strip():
                return exp_idx
        pack = spec.get("pack")
        if isinstance(pack, dict):
            pack_idx = pack.get("index")
            if isinstance(pack_idx, str) and pack_idx.strip():
                return pack_idx
        return None

    @classmethod
    def _clean_read_spec(cls, spec, *, strip_select=False):
        """Copy ``spec`` with write-time reshape directives removed (CIP-0028)."""
        clean = copy.deepcopy(spec)
        if not isinstance(clean, dict):
            return clean
        eff_idx = cls._effective_spec_index(clean)
        if "index" not in clean and eff_idx is not None:
            clean["index"] = eff_idx
        for reshape_key in cls._WRITE_ONLY_RESHAPE_KEYS:
            clean.pop(reshape_key, None)
        if strip_select:
            clean.pop("select", None)
        return clean

    @staticmethod
    def _detach_key_from_chain(cfg, key):
        """Remove ``key`` from ``cfg`` and every ancestor ``_data`` dictionary."""
        cur = cfg
        while cur is not None:
            if isinstance(getattr(cur, "_data", None), dict):
                cur._data.pop(key, None)
            cur = getattr(cur, "_parent", None)

    @staticmethod
    def _merge_mapping_columns(target, mapping, columns):
        """Merge extracted ``mapping`` and ``columns`` onto ``target`` spec."""
        if mapping:
            if "mapping" in target and isinstance(target["mapping"], dict):
                target["mapping"].update(mapping)
            else:
                target["mapping"] = dict(mapping)
        elif "mapping" not in target:
            target["mapping"] = {}
        if columns:
            if "columns" in target and isinstance(target["columns"], list):
                for col in columns:
                    if col not in target["columns"]:
                        target["columns"].append(col)
            else:
                target["columns"] = list(columns)

    @classmethod
    def _hstack_append_spec(cls, base_spec, extra_spec, *, mapping=None, columns=None, carry_index=True):
        """Append ``extra_spec`` onto ``base_spec`` (creating ``hstack`` if needed)."""
        if base_spec is None:
            out = copy.deepcopy(extra_spec)
            cls._merge_mapping_columns(out, mapping, columns)
            return out
        out = copy.deepcopy(base_spec)
        extra = copy.deepcopy(extra_spec)
        if out.get("type") == "hstack":
            out["specifications"].append(extra)
            if carry_index and "index" not in out and "index" in extra:
                out["index"] = extra["index"]
        else:
            stacked = {
                "type": "hstack",
                "specifications": [out, extra],
            }
            if carry_index:
                for source in (out, extra):
                    if "index" in source:
                        stacked["index"] = source["index"]
                        break
            if "on_duplicate_index" in out:
                stacked["on_duplicate_index"] = out["on_duplicate_index"]
            if "mapping" in out and isinstance(out["mapping"], dict):
                stacked["mapping"] = dict(out["mapping"])
            if "columns" in out and isinstance(out["columns"], list):
                stacked["columns"] = list(out["columns"])
            out = stacked
        cls._merge_mapping_columns(out, mapping, columns)
        return out

    @classmethod
    def _validate_child_input_grain(cls, parent_input, child_input):
        """Raise ValueError when a child input stacks onto a mismatched parent grain."""
        if not isinstance(parent_input, dict) or not isinstance(child_input, dict):
            return
        parent_idx = cls._effective_spec_index(parent_input)
        parent_singleton = "select" in parent_input
        if child_input.get("type") == "hstack":
            child_idx = cls._effective_spec_index(child_input)
            specs = child_input.get("specifications") or []
            all_foreign = bool(specs) and all(
                isinstance(s, dict) and s.get("on", "index") != "index"
                for s in specs
            )
            if (
                not all_foreign
                and parent_idx is not None
                and child_idx is not None
                and child_idx != parent_idx
            ):
                raise ValueError(
                    f"Child interface 'input' grain (index={child_idx!r}) does not "
                    f"match inherited parent 'input' grain (index={parent_idx!r}). "
                    "Add 'input' to 'inherit.ignore' to replace parent input, use "
                    "'inherit.along', or set 'on: <foreign_key>' on child 'input'."
                )
            return
        if child_input.get("on", "index") != "index":
            return
        child_idx = cls._effective_spec_index(child_input)
        child_singleton = "select" in child_input
        idx_mismatch = (
            parent_idx is not None
            and child_idx is not None
            and child_idx != parent_idx
        )
        singleton_mismatch = parent_singleton != child_singleton and (
            parent_idx is not None or child_idx is not None
        )
        if idx_mismatch or singleton_mismatch:
            raise ValueError(
                f"Child interface 'input' grain (index={child_idx!r}"
                f"{', select' if child_singleton else ''}) does not match inherited "
                f"parent 'input' grain (index={parent_idx!r}"
                f"{', select' if parent_singleton else ''}). Add 'input' to "
                "'inherit.ignore' to replace parent input, use 'inherit.along', "
                "or set 'on: <foreign_key>' on child 'input'."
            )

    _COMPOSITE_SPEC_TYPES = ("hstack", "vstack", "stack", "series")

    def _inherit_edge_label(self):
        return f"the inherit block of {os.path.join(self.directory, self.user_file)}"

    def _inherit_projection(self):
        """Validated ``inherit.select_columns`` / ``inherit.ignore_columns`` (CIP-0033).

        :return: ``(key, names)`` or None when neither key is declared.
        """
        inherit = self._data["inherit"]
        declared = [key for key in ("select_columns", "ignore_columns") if inherit.get(key) is not None]
        if not declared:
            return None
        edge = self._inherit_edge_label()
        if len(declared) == 2:
            raise ValueError(
                f"inherit.select_columns and inherit.ignore_columns are mutually "
                f"exclusive; {edge} declares both."
            )
        key = declared[0]
        names = inherit[key]
        if (
            not isinstance(names, list)
            or not names
            or not all(isinstance(name, str) and name.strip() for name in names)
        ):
            raise ValueError(
                f"inherit.{key} in {edge} must be a non-empty list of column names, "
                f"got {names!r}."
            )
        if len(set(names)) != len(names):
            raise ValueError(f"inherit.{key} in {edge} repeats a column name: {names!r}.")
        if inherit.get("writable"):
            raise ValueError(
                f"inherit.{key} cannot be combined with inherit.writable: true in "
                f"{edge}: projecting a store that is saved would drop columns from it."
            )
        return key, list(names)

    @classmethod
    def _spec_nodes(cls, spec):
        """Every specification dict in ``spec``, composites before their parts."""
        if isinstance(spec, list):
            for item in spec:
                yield from cls._spec_nodes(item)
            return
        if not isinstance(spec, dict):
            return
        yield spec
        if spec.get("type") in cls._COMPOSITE_SPEC_TYPES and "specifications" in spec:
            yield from cls._spec_nodes(spec["specifications"])

    @classmethod
    def _is_leaf_spec(cls, spec):
        return not (spec.get("type") in cls._COMPOSITE_SPEC_TYPES and "specifications" in spec)

    @staticmethod
    def _projection_keys(nodes):
        """Join keys of a composed input: every ``index`` and non-index ``on``."""
        keys = []

        def add(name):
            if isinstance(name, str) and name and name not in keys:
                keys.append(name)

        for node in nodes:
            index = node.get("index")
            add(index.get("name") if isinstance(index, dict) else index)
            on = node.get("on")
            for name in on if isinstance(on, list) else [on]:
                if name != "index":
                    add(name)
        return keys

    @staticmethod
    def _compute_entries(spec):
        compute = spec.get("compute")
        if compute is None:
            return []
        return [entry for entry in (compute if isinstance(compute, list) else [compute]) if isinstance(entry, dict)]

    @staticmethod
    def _leaf_can_supply(leaf, name):
        select = leaf.get("select_columns")
        ignore = leaf.get("ignore_columns")
        if isinstance(select, list) and name not in select:
            return False
        if isinstance(ignore, list) and name in ignore:
            return False
        return True

    def _upstream_exclusions(self, names):
        """Map each name to the upstream inherit blocks whose lists exclude it."""
        upstream = {}
        hop = self._parent
        while hop is not None:
            inherit = hop._data.get("inherit") if isinstance(hop._data, dict) else None
            if isinstance(inherit, dict):
                select = inherit.get("select_columns")
                ignore = inherit.get("ignore_columns")
                for name in names:
                    if (isinstance(select, list) and name not in select) or (
                        isinstance(ignore, list) and name in ignore
                    ):
                        upstream.setdefault(name, []).append(hop._inherit_edge_label())
            hop = hop._parent
        return upstream

    def _push_down_projection(self, composed_input, projection):
        """Narrow every leaf of ``composed_input`` to this edge's projection (CIP-0033).

        Each leaf gets the edge's list plus the join keys, marked
        ``projection: partial`` so a leaf without a name drops it silently. A
        leaf's own ``select_columns`` is intersected, its ``ignore_columns``
        extended. Declared ``columns`` / ``add_columns`` are filtered the same
        way so the projected frame equals the full frame restricted. Checks
        that need the read (a name no source has) are recorded on the root as
        ``projection_checks``; checks from earlier edges are hoisted there and
        narrowed to what this edge still reads. No file is opened here.
        """
        key, names = projection
        edge = self._inherit_edge_label()
        nodes = list(self._spec_nodes(composed_input))
        leaves = [node for node in nodes if self._is_leaf_spec(node)]
        keys = self._projection_keys(nodes)
        selecting = key == "select_columns"

        if not selecting:
            excluded_keys = [name for name in names if name in keys]
            if excluded_keys:
                raise ValueError(
                    f"inherit.ignore_columns in {edge} names join key(s) "
                    f"{excluded_keys}; excluding a key would change the rows joined."
                )

        compute_fields = []
        for leaf in leaves:
            for entry in self._compute_entries(leaf):
                if isinstance(entry.get("field"), str):
                    compute_fields.append(entry["field"])

        def wanted(name):
            if name in keys:
                return True
            return name in names if selecting else name not in names

        declared = list(compute_fields)
        for node in nodes:
            for list_key in ("columns", "add_columns"):
                if isinstance(node.get(list_key), list):
                    node[list_key] = [name for name in node[list_key] if wanted(name)]
                    declared.extend(node[list_key])

        upstream = self._upstream_exclusions(names) if selecting else {}
        if selecting:
            for name in names:
                if name in keys or name in declared:
                    continue
                if not any(self._leaf_can_supply(leaf, name) for leaf in leaves):
                    hops = upstream.get(name)
                    where = f" by {', '.join(hops)}" if hops else " by a parent's select_columns"
                    raise ValueError(
                        f'inherit.select_columns in {edge} requests "{name}", which is '
                        f"projected out{where}. A hop's list is a ceiling for its "
                        "children: add the column there."
                    )

        checks = []
        for node in nodes:
            checks.extend(node.pop("projection_checks", None) or [])
        for check in checks:
            if "select_columns" in check:
                check["select_columns"] = [n for n in check["select_columns"] if wanted(n)]

        for leaf in leaves:
            if selecting:
                request = names + [k for k in keys if k not in names]
                for entry in self._compute_entries(leaf):
                    row_args = entry.get("row_args")
                    if isinstance(row_args, dict):
                        request += [v for v in row_args.values() if isinstance(v, str) and v not in request]
                own = leaf.get("select_columns")
                if isinstance(own, list):
                    request = [name for name in request if name in own or name in keys]
                leaf["select_columns"] = request
            else:
                own = leaf.get("ignore_columns")
                own = list(own) if isinstance(own, list) else []
                leaf["ignore_columns"] = own + [name for name in names if name not in own]
            leaf["projection"] = "partial"

        suffixes = sorted({leaf.get("rsuffix", "_right") for leaf in leaves} | {"_right"})
        checks.append(
            {
                "edge": edge,
                key: list(names),
                "declared": sorted(set(declared)),
                "upstream": upstream,
                "suffixes": suffixes,
            }
        )
        composed_input["projection_checks"] = checks
        return keys

    _COLUMN_LIST_KEYS = ("columns", "add_columns", "select_columns")
    _COLUMN_ARG_KINDS = ("row_args", "column_args")

    def _declared_column_names(self, data):
        """Column names ``data`` declares: spec lists, renames, compute and review fields."""
        names = set()
        for key in ("input", "output", "series", "cache"):
            for node in self._spec_nodes(data.get(key)):
                for list_key in self._COLUMN_LIST_KEYS:
                    if isinstance(node.get(list_key), list):
                        names.update(n for n in node[list_key] if isinstance(n, str))
                if isinstance(node.get("rename_columns"), dict):
                    names.update(v for v in node["rename_columns"].values() if isinstance(v, str))
        names.update(
            entry["field"] for entry in self._compute_entries(data) if isinstance(entry.get("field"), str)
        )
        if "review" in data:
            names.update(self._extract_fields(data["review"]))
        return names

    def _upstream_declared_names(self):
        names = set()
        hop = self._parent
        while hop is not None:
            if isinstance(hop._data, dict):
                names |= self._declared_column_names(hop._data)
            hop = hop._parent
        return names

    def _column_references(self):
        """``(name, entry)`` for each column the child's compute and review use."""
        refs = []
        for i, entry in enumerate(self._compute_entries(self._data)):
            label = f"compute[{i}]" + (f" (field {entry['field']!r})" if isinstance(entry.get("field"), str) else "")
            for kind in self._COLUMN_ARG_KINDS + ("args",):
                values = entry.get(kind)
                if isinstance(values, dict):
                    refs.extend(
                        (value, f"{label} {kind}.{arg}", kind)
                        for arg, value in values.items()
                        if isinstance(value, str)
                    )
        if "review" in self._data:
            refs.extend((field, "review", "review") for field in self._extract_fields(self._data["review"]))
        return refs

    def _warn_projected_references(self, projection, keys, upstream_names):
        """Warn for each column the child uses that its inherit projection removes.

        Static and incomplete by design (CIP-0033 *What the child must list*):
        Liquid templates can name any column, so this never raises. A name
        is reported only when it is identifiably inherited: declared by an
        ancestor, named in this child's ``ignore_columns``, or a compute
        ``row_args`` / ``column_args`` column in a child with no ``input`` of
        its own. Names the child defines (its own spec columns, compute
        fields) are never reported.
        """
        key, names = projection
        selecting = key == "select_columns"
        own = {k: v for k, v in self._data.items() if k != "review"}
        child_defined = self._declared_column_names(own)
        has_own_input = "input" in self._data
        reported = set()
        for name, entry, kind in self._column_references():
            if name in keys or name in child_defined or (name, entry) in reported:
                continue
            if selecting:
                removed = name not in names
                inherited = name in upstream_names or (
                    kind in self._COLUMN_ARG_KINDS and not has_own_input
                )
            else:
                removed = inherited = name in names
            if removed and inherited:
                reported.add((name, entry))
                fix = "add it to the list" if selecting else "remove it from the list"
                log.warning(
                    f'Column "{name}" used by {entry} is removed by inherit.{key} in '
                    f"{self._inherit_edge_label()}; {fix} if it is inherited."
                )

    def _process_parent(self):
        """
        Process the parent interface to establish inheritance relationships.

        Implements key morphisms across ``inherit`` edges (CIP-0028):

        * ``along`` omitted: identity morphism ($K_{\\text{out}} = K_{\\text{in}}$);
          raises ``ValueError`` when parent ``output`` changes grain via
          ``explode``, ``pack``, ``select``, or a mismatched ``index``.
        * ``along: output``: promote only parent ``output`` at $K_{\\text{out}}$.
        * ``along: {key: <fk>}``: promote parent ``output`` at $K_{\\text{out}}$
          and left-join parent ``input`` along foreign key ``<fk>``.
        * ``along: input``: keep parent ``input`` at $K_{\\text{in}}$ and
          promote singleton parent ``output`` (``select:``) into ``constants``.
        * ``along: pack``: promote legacy parent ``pack`` store as ``input``.

        :return: None
        """
        ignore_keys = list(self._data["inherit"].get("ignore", []))
        along = self._data["inherit"].get("along")
        projection = self._inherit_projection()
        upstream_names = self._upstream_declared_names() if projection is not None else set()

        # Snapshot multi-hop inherited input and constants BEFORE mutating parent chain.
        parent_input = None
        if "input" in self._parent and "input" not in ignore_keys:
            parent_input = copy.deepcopy(self._parent["input"])

        parent_constants = None
        if "constants" in self._parent and "constants" not in ignore_keys:
            parent_constants = copy.deepcopy(self._parent["constants"])

        has_parent_output = (
            not self._parent._writable
            and "output" in self._parent._data
            and "output" not in ignore_keys
        )
        raw_parent_output = (
            copy.deepcopy(self._parent._data["output"]) if has_parent_output else None
        )
        has_parent_pack = (
            not self._parent._writable
            and "pack" in self._parent._data
            and "pack" not in ignore_keys
        )
        raw_parent_pack = (
            copy.deepcopy(self._parent._data["pack"]) if has_parent_pack else None
        )

        delete_from_parent = [k for k in ignore_keys if k in self._parent]
        if not self._parent._writable:
            for writable_key in self._NON_INHERITED_WRITABLE_KEYS:
                if writable_key not in delete_from_parent:
                    delete_from_parent.append(writable_key)
            append_keys = set(self._data["inherit"].get("append") or [])
            raw_reuse = self._data["inherit"].get("reuse")
            reuse_keys = (
                {raw_reuse}
                if isinstance(raw_reuse, str)
                else set(raw_reuse or [])
            )
            if (
                (along is not None or "output" in ignore_keys)
                and "compute" not in (append_keys | reuse_keys)
                and "compute" not in delete_from_parent
            ):
                delete_from_parent.append("compute")

        composed_input = copy.deepcopy(parent_input)
        extra_constants_specs = []
        include_parent_series = True

        if along is None:
            if has_parent_output:
                in_idx = self._effective_spec_index(parent_input)
                out_idx = self._effective_spec_index(raw_parent_output)
                has_explode = isinstance(raw_parent_output, dict) and "explode" in raw_parent_output
                has_pack = isinstance(raw_parent_output, dict) and "pack" in raw_parent_output
                has_singleton_reduce = (
                    isinstance(raw_parent_output, dict)
                    and "select" in raw_parent_output
                    and not (isinstance(parent_input, dict) and "select" in parent_input)
                )
                idx_mismatch = (
                    in_idx is not None and out_idx is not None and out_idx != in_idx
                )
                if has_explode or has_pack or has_singleton_reduce or idx_mismatch:
                    reasons = []
                    if has_explode:
                        reasons.append("explode")
                    if has_pack:
                        reasons.append("pack")
                    if has_singleton_reduce:
                        reasons.append(f"select={raw_parent_output.get('select')!r}")
                    if idx_mismatch:
                        reasons.append(f"index {in_idx!r} -> {out_idx!r}")
                    detail = ", ".join(reasons)
                    raise ValueError(
                        f"Parent interface output changes grain ({detail}) relative to "
                        f"parent input (index={in_idx!r} -> output index={out_idx!r}). "
                        "Specify explicit 'inherit.along' ('output', {'key': '<foreign_key>'}, "
                        "'input', or 'pack'), or add 'output' to 'inherit.ignore'."
                    )
                clean_out = self._clean_read_spec(raw_parent_output)
                mapping, columns = self._extract_mapping_columns(clean_out)
                log.debug("Inheriting parent output as input (identity key morphism).")
                composed_input = self._hstack_append_spec(
                    composed_input, clean_out, mapping=mapping, columns=columns
                )
                delete_from_parent.append("output")
                if has_parent_pack:
                    delete_from_parent.append("pack")

        elif along == "output":
            if not has_parent_output:
                raise ValueError(
                    "inherit.along='output' requires the parent interface to define "
                    "a non-ignored 'output' specification."
                )
            clean_out = self._clean_read_spec(raw_parent_output, strip_select=True)
            mapping, columns = self._extract_mapping_columns(clean_out)
            self._merge_mapping_columns(clean_out, mapping, columns)
            log.debug("Inheriting parent output alone via inherit.along='output'.")
            composed_input = clean_out
            include_parent_series = False
            delete_from_parent.append("output")
            if has_parent_pack:
                delete_from_parent.append("pack")

        elif isinstance(along, dict) and "key" in along:
            fk = along.get("key")
            if not isinstance(fk, str) or not fk.strip():
                raise ValueError(
                    "inherit.along.key must be a non-empty foreign-key column name."
                )
            from_slot = along.get("from", "output")
            if from_slot != "output":
                raise ValueError(
                    f"Unsupported inherit.along.from={from_slot!r}; expected 'output'."
                )
            if not has_parent_output:
                raise ValueError(
                    f"inherit.along={{'key': {fk!r}}} requires parent 'output'."
                )
            if parent_input is None:
                raise ValueError(
                    f"inherit.along={{'key': {fk!r}}} requires parent 'input' to pull back."
                )
            clean_out = self._clean_read_spec(raw_parent_output, strip_select=True)
            out_idx = self._effective_spec_index(clean_out)
            if out_idx is None:
                raise ValueError(
                    f"Parent 'output' must define 'index' for inherit.along={{'key': {fk!r}}}."
                )
            out_mapping, out_columns = self._extract_mapping_columns(clean_out)
            right_spec = copy.deepcopy(parent_input)
            in_mapping, in_columns = self._extract_mapping_columns(right_spec)
            right_spec["on"] = fk
            right_spec["how"] = "left"
            right_spec["validate"] = along.get("validate", "many_to_one")
            if "normalize" in along and along["normalize"] is not None:
                right_spec["normalize"] = along["normalize"]

            merged_mapping = {}
            merged_mapping.update(in_mapping)
            merged_mapping.update(out_mapping)
            merged_columns = []
            for col in list(out_columns) + list(in_columns):
                if col not in merged_columns:
                    merged_columns.append(col)

            composed_input = {
                "type": "hstack",
                "index": out_idx,
                "specifications": [clean_out, right_spec],
            }
            self._merge_mapping_columns(composed_input, merged_mapping, merged_columns)
            include_parent_series = False
            delete_from_parent.append("output")
            if has_parent_pack:
                delete_from_parent.append("pack")

        elif along == "input":
            if not has_parent_output or not (
                isinstance(raw_parent_output, dict) and "select" in raw_parent_output
            ):
                raise ValueError(
                    "inherit.along='input' requires parent 'output' to be a singleton "
                    "store declaring 'select:'."
                )
            if parent_input is None:
                raise ValueError(
                    "inherit.along='input' requires parent 'input' to exist."
                )
            clean_singleton = self._clean_read_spec(
                raw_parent_output, strip_select=False
            )
            extra_constants_specs.append(clean_singleton)
            delete_from_parent.append("output")
            if has_parent_pack:
                delete_from_parent.append("pack")

        elif along == "pack":
            if not has_parent_pack:
                raise ValueError(
                    "inherit.along='pack' requires the parent interface to define 'pack'."
                )
            clean_pack = self._clean_read_spec(raw_parent_pack, strip_select=True)
            mapping, columns = self._extract_mapping_columns(clean_pack)
            self._merge_mapping_columns(clean_pack, mapping, columns)
            composed_input = clean_pack
            include_parent_series = False
            delete_from_parent.append("pack")
            if has_parent_output:
                delete_from_parent.append("output")

        else:
            raise ValueError(
                f"Unrecognised inherit.along={along!r}. Expected 'output', "
                "{'key': '<foreign_key>'}, 'input', or 'pack'."
            )

        # Series from parents should be converted to type series and added to input
        # when inheriting along the parent's input grain.
        if (
            include_parent_series
            and "series" in self._parent._data
            and "series" not in ignore_keys
        ):
            series_copy = copy.deepcopy(self._parent._data["series"])
            mapping, columns = self._extract_mapping_columns(series_copy)
            series = {
                "type": "series",
                "index": series_copy["index"],
                "specifications": series_copy,
            }
            composed_input = self._hstack_append_spec(
                composed_input, series, mapping=mapping, columns=columns
            )
            delete_from_parent.append("series")
        elif not include_parent_series and "series" in self._parent:
            delete_from_parent.append("series")

        # Parameters from parents shouldn't be modified; they become constants.
        composed_constants = copy.deepcopy(parent_constants)
        if "parameters" in self._parent and "parameters" not in ignore_keys:
            raw_params = copy.deepcopy(self._parent["parameters"])
            mapping, columns = self._extract_mapping_columns(raw_params)
            log.debug("Inheriting parent parameters as constants.")
            composed_constants = self._hstack_append_spec(
                composed_constants,
                raw_params,
                mapping=mapping,
                columns=columns,
            )
            delete_from_parent.append("parameters")

        for singleton_spec in extra_constants_specs:
            spec_copy = copy.deepcopy(singleton_spec)
            mapping, columns = self._extract_mapping_columns(spec_copy)
            log.debug("Promoting singleton parent output into constants via inherit.along='input'.")
            composed_constants = self._hstack_append_spec(
                composed_constants,
                spec_copy,
                mapping=mapping,
                columns=columns,
            )

        if projection is not None:
            if composed_input is None or "input" in ignore_keys:
                raise ValueError(
                    f"inherit.{projection[0]} in {self._inherit_edge_label()} has no "
                    "inherited input to project."
                )
            keys = self._push_down_projection(composed_input, projection)
            self._warn_projected_references(projection, keys, upstream_names)

        # Materialise composed_input and composed_constants directly on self._parent._data
        # after detaching ancestor copies so multi-hop chains do not re-stack stale grains.
        self._detach_key_from_chain(self._parent, "input")
        if composed_input is not None and "input" not in ignore_keys:
            self._parent._data["input"] = composed_input

        self._detach_key_from_chain(self._parent, "constants")
        if composed_constants is not None and "constants" not in ignore_keys:
            self._parent._data["constants"] = composed_constants

        for key in delete_from_parent:
            self._detach_key_from_chain(self._parent, key)

        if "input" in self._data and "input" in self._parent:
            self._validate_child_input_grain(
                self._parent["input"], self._data["input"]
            )

    def _extract_review_write_fields(self, data=None):
        """
        Extract fields from the "review" entry that need to be written to in the output file.

        :return: The fields that need to be written to in the output file.
        :rtype: list

        """
        if data is None:
            if self._data is not None:
                data = self._data
            else:
                errmsg = "No data provided to extract fields from."
                log.error(errmsg)
                raise ValueError(errmsg)
        if "review" in data:
            return self._extract_fields(data["review"])
        else:
            return []


    def _extract_fields(self, entries):
        """
        Extract fields from the entries.

        :param entries: The entries to extract fields from.
        :type entries: list
        :return: The fields.
        :rtype: list
        """
        fields = []
        if not isinstance(entries, list):
            entries = [entries]
        for rev in entries:
            if "field" in rev:
                field = rev["field"]
                if field not in fields:
                    fields.append(field)
            elif "entries" in rev:                
                new_fields = self._extract_fields(rev["entries"])
                for field in new_fields:
                    if field not in fields:
                        fields.append(field)
        return fields

    @classmethod
    def default_config_file(cls):
        """
        Default name of the interface configuration file.
        """
        return "_lynguine.yml"
    
    @classmethod
    def from_file(cls, user_file=None, directory=".", field=None, raise_error_if_not_found=True, allowed_roots=DEFAULT_ROOTS, unbounded_paths=False):
        """
        Construct an Interface instance by loading configuration from a YAML file.
        
        This factory method creates an Interface object by reading a YAML configuration file.
        It handles file path resolution, YAML parsing, and hierarchical interface loading if 
        inheritance is specified in the configuration.
        
        The configuration file should be in YAML format and can include interface specifications
        for inputs, outputs, computations, and other configuration.
        
        :param user_file: The name of the configuration file to load, or a list of filenames 
                         to try in order (first existing file will be used). If None, the 
                         default config filename will be used.
        :type user_file: str or list[str] or None
        :param directory: The directory to look for the configuration file in, defaults to current directory.
        :type directory: str
        :param field: Optional specific field to extract from the loaded YAML (for when the interface
                     is nested within a larger configuration file).
        :type field: str or None
        :param raise_error_if_not_found: Whether to raise an error if the file is not found or empty,
                                        defaults to True. If False, an empty interface will be created.
        :type raise_error_if_not_found: bool
        :param allowed_roots: Directories the config file, and the data paths it
            configures (``input``, ``constants`` and so on), must sit under. Omit to use
            ``directory``. Pass ``None`` to opt out of confinement. To read data from a
            shared directory outside ``directory`` (for example a common ``constants``
            directory), the caller lists that directory here explicitly; YAML cannot
            enlarge the jail. ``inherit.directory`` is added automatically.
        :param unbounded_paths: If True, do not confine the config path (explicit opt-out).
        :type unbounded_paths: bool
        :return: A new Interface instance loaded from the specified file.
        :rtype: Interface
        :raises ValueError: If the file is not found or empty (and raise_error_if_not_found is True),
                           or if the YAML cannot be parsed, or if a specified field is not found.
        :raises lynguine.access.paths.PathEscapeError: If the config path is outside allowed roots.
        """
        
        if user_file is None:
            ufile = cls.default_config_file()
        else:
            ufile = user_file
            
        expanded_directory = os.path.expandvars(directory)
        roots, unbounded = effective_roots(
            expanded_directory, allowed_roots, unbounded_paths
        )

        names = user_file if type(user_file) is list else [ufile]
        if unbounded:
            fname = None
            for ufile in names:
                candidate = os.path.join(expanded_directory, ufile)
                if os.path.exists(candidate):
                    fname = candidate
                    break
            if fname is None:
                ufile = names[-1] if names else cls.default_config_file()
                fname = os.path.join(expanded_directory, ufile)
            data = cls._read_yaml_or_empty(fname, field, raise_error_if_not_found)
            return cls(
                data,
                directory=expanded_directory,
                user_file=ufile,
                allowed_roots=roots,
                unbounded_paths=True,
            )

        # Confine before every exists/open. This branch is separate from the
        # unbounded early-return so request-controlled paths cannot skip the
        # prefix check and still reach a shared open().
        fname = None
        for ufile in names:
            candidate = os.path.normpath(
                os.path.realpath(
                    os.path.expanduser(os.path.join(expanded_directory, ufile))
                )
            )
            confined = False
            for root in roots:
                base_path = os.path.normpath(os.path.realpath(root))
                if candidate == base_path or candidate.startswith(base_path + os.sep):
                    confined = True
                    break
            if not confined:
                raise PathEscapeError(ufile, list(roots))
            if os.path.exists(candidate):
                fname = candidate
                break
        if fname is None:
            ufile = names[-1] if names else cls.default_config_file()
            fname = os.path.normpath(
                os.path.realpath(
                    os.path.expanduser(os.path.join(expanded_directory, ufile))
                )
            )
            confined = False
            for root in roots:
                base_path = os.path.normpath(os.path.realpath(root))
                if fname == base_path or fname.startswith(base_path + os.sep):
                    confined = True
                    break
            if not confined:
                raise PathEscapeError(ufile, list(roots))

        data = {}
        log.debug(f"Attempting to open file \"{fname}\".")
        if os.path.exists(fname):
            try:
                log.debug(f'Reading yaml file "{fname}"')
                data = load_yaml_mapping(fname)
            except yaml.YAMLError as exc:
                errmsg = f'Error reading yaml file "{fname}", error: {exc}'
                log.error(errmsg)
                raise ValueError(errmsg)
            if field is not None:
                if field in data:
                    data = data[field]
                else:
                    raise ValueError(
                        f'Field "{field}" specified but not found in file "{fname}"'
                    )
        else:
            errmsg = f'No configuration file found at "{fname}".'
            if raise_error_if_not_found:
                log.error(errmsg)
                raise ValueError(errmsg)
            else:
                log.info(f'{errmsg} creating empty interface.')
        
        if data == {} and raise_error_if_not_found:
            errmsg = f'No data found in "{fname}".'
            log.error(errmsg)
            raise ValueError(errmsg)

        return cls(
            data,
            directory=expanded_directory,
            user_file=ufile,
            allowed_roots=roots,
            unbounded_paths=False,
        )

    @classmethod
    def from_cwd_file(
        cls,
        user_file=None,
        directory=".",
        field=None,
        raise_error_if_not_found=True,
    ):
        """Load YAML from a path confined to the process working directory.

        Server and session entry points use this instead of ``from_file`` so
        request-controlled names are joined to ``os.getcwd()`` (an untainted
        prefix) rather than to the request ``directory``. GitHub CodeQL's
        ``py/path-injection`` sanitizer recognizes ``normpath``/``realpath``
        plus ``startswith`` only when that prefix is local to this function.
        """
        if user_file is None:
            names = [cls.default_config_file()]
        elif type(user_file) is list:
            names = user_file
        else:
            names = [user_file]

        # Untainted jail: process cwd, not a caller-supplied directory.
        base_path = os.path.realpath(os.getcwd())
        rel_dir = os.path.expanduser(os.path.expandvars(directory))
        joined_dir = os.path.normpath(os.path.join(base_path, rel_dir))
        joined_dir = os.path.realpath(joined_dir)
        # startswith(base_path) is the CodeQL sanitizer; the os.sep check
        # blocks the "/cwd" vs "/cwd-evil" prefix bypass.
        if not joined_dir.startswith(base_path):
            raise PathEscapeError(directory, [base_path])
        if joined_dir != base_path and not joined_dir.startswith(base_path + os.sep):
            raise PathEscapeError(directory, [base_path])

        fname = None
        ufile = names[-1]
        for ufile in names:
            # Join to the untainted prefix, not to a request-derived directory.
            fullpath = os.path.normpath(os.path.join(base_path, rel_dir, ufile))
            fullpath = os.path.realpath(fullpath)
            if not fullpath.startswith(base_path):
                raise PathEscapeError(ufile, [base_path])
            if fullpath != base_path and not fullpath.startswith(base_path + os.sep):
                raise PathEscapeError(ufile, [base_path])
            if os.path.exists(fullpath):
                fname = fullpath
                break
        if fname is None:
            fname = os.path.normpath(os.path.join(base_path, rel_dir, ufile))
            fname = os.path.realpath(fname)
            if not fname.startswith(base_path):
                raise PathEscapeError(ufile, [base_path])
            if fname != base_path and not fname.startswith(base_path + os.sep):
                raise PathEscapeError(ufile, [base_path])

        data = {}
        log.debug(f"Attempting to open file \"{fname}\".")
        if os.path.exists(fname):
            try:
                log.debug(f'Reading yaml file "{fname}"')
                data = load_yaml_mapping(fname)
            except yaml.YAMLError as exc:
                errmsg = f'Error reading yaml file "{fname}", error: {exc}'
                log.error(errmsg)
                raise ValueError(errmsg)
            if field is not None:
                if field in data:
                    data = data[field]
                else:
                    raise ValueError(
                        f'Field "{field}" specified but not found in file "{fname}"'
                    )
        else:
            errmsg = f'No configuration file found at "{fname}".'
            if raise_error_if_not_found:
                log.error(errmsg)
                raise ValueError(errmsg)
            else:
                log.info(f'{errmsg} creating empty interface.')

        if data == {} and raise_error_if_not_found:
            errmsg = f'No data found in "{fname}".'
            log.error(errmsg)
            raise ValueError(errmsg)

        return cls(
            data,
            directory=joined_dir,
            user_file=ufile,
            allowed_roots=[base_path],
            unbounded_paths=False,
            cwd_sandbox=True,
        )

    @classmethod
    def _read_yaml_or_empty(cls, fname, field, raise_error_if_not_found):
        """Read YAML from an already-resolved path, or return empty data."""
        data = {}
        log.debug(f"Attempting to open file \"{fname}\".")
        if os.path.exists(fname):
            try:
                log.debug(f'Reading yaml file "{fname}"')
                data = load_yaml_mapping(fname)
            except yaml.YAMLError as exc:
                errmsg = f'Error reading yaml file "{fname}", error: {exc}'
                log.error(errmsg)
                raise ValueError(errmsg)
            if field is not None:
                if field in data:
                    data = data[field]
                else:
                    raise ValueError(
                        f'Field "{field}" specified but not found in file "{fname}"'
                    )
        else:
            errmsg = f'No configuration file found at "{fname}".'
            if raise_error_if_not_found:
                log.error(errmsg)
                raise ValueError(errmsg)
            else:
                log.info(f'{errmsg} creating empty interface.')
        
        if data == {} and raise_error_if_not_found:
            errmsg = f'No data found in "{fname}".'
            log.error(errmsg)
            raise ValueError(errmsg)
        return data

        
    @classmethod
    def from_yaml(cls, text : str) -> "Interface":
        """
        Read an interface from yaml text.

        :param text: yaml text of interface.
        :type text: str
        :return: A lynguine.config.interface.Interface object.
        """
        input_dict = yaml.safe_load(text)
        return cls(input_dict, directory=".", user_file=cls.default_config_file())

    def to_yaml(self) -> str:
        """
        Write the interface to yaml text.

        :return: yaml text of interface.
        :rtype: str
        """
        return yaml.dump(self._data)
