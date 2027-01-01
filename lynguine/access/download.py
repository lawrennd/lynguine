import json
import os
import secrets
import shutil
import subprocess
import sys
from contextlib import nullcontext
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse, urlunparse
from urllib.request import urlopen

import git

from lynguine.access.paths import PathEscapeError, confine_configured_path
from lynguine.util.misc import extract_full_filename, prompt_stdin

from ..config.context import Context
from ..config.interface import Interface
from ..log import Logger
from .limited_download import FetchLimits, check_address, open_limited, parse_hosts
from .remote_types import (  # noqa: F401 — re-exported CIP-0038 plugin API
    ReservedRemoteTypeError,
    UnknownRemoteTypeError,
    get_remote_type,
    list_known_remote_types,
    list_remote_types,
    register_remote_type,
)

ctxt = Context()
log = Logger(
    name=__name__,
    level=ctxt._data["logging"]["level"],
    filename=ctxt._data["logging"]["filename"],
)

# CIP-0009 file-producing remotes; data_resources is ods CIP-0003 catalogue expand.
SUPPORTED_REMOTE_TYPES = frozenset({"url", "github", "data_resources", "flow"})


def _interface_flag(interface, key, default=False):
    """Read a boolean flag from an Interface or mapping."""
    if interface is None:
        return default
    try:
        return bool(interface[key])
    except (KeyError, TypeError, ValueError):
        # Interface.__getitem__ raises ValueError for missing keys.
        return default


def _resolve_item_directory(item):
    """Resolve and confine the local directory for an access item."""
    if "directory" not in item or item["directory"] is None:
        raise ValueError(
            'remote: materialise requires "directory" on the data item '
            "(local cache root)."
        )
    directory = os.path.expandvars(item["directory"])
    if not os.path.isabs(directory) and "base_directory" in item:
        directory = os.path.join(item["base_directory"], directory)
    return confine_configured_path(directory, item)


def _legacy_remote_source(source):
    """True if ``source`` looks like the pre-accept CIP-0009 remote mapping."""
    return isinstance(source, dict) and source.get("type") in {"url", "github"}


# Path roots come from the Interface, never from YAML (CIP-000A).
_PATH_ROOT_KEYS = ("base_directory", "allowed_roots", "unbounded_paths")


def _materialise_catalogue(catalogue, item, interface=None, prompt=None):
    """Return the local path of a catalogue, fetching it first if needed.

    ``catalogue`` is either a path to a file already on disk, or a mapping with
    ``directory``, ``filename`` and an optional ``remote:`` block. The mapping
    is fetched as a file and never loaded as a table.
    """
    if not isinstance(catalogue, dict):
        return catalogue
    unknown = sorted(
        str(key) for key in set(catalogue) - {"directory", "filename", "remote", "type"}
    )
    if unknown:
        raise ValueError(f'Unknown keys in remote.catalogue: {", ".join(unknown)}.')
    for key in ("directory", "filename"):
        if not isinstance(catalogue.get(key), str) or not catalogue[key]:
            raise ValueError(f'remote.catalogue requires a string "{key}"')
    if catalogue.get("type", "json") != "json":
        raise ValueError('remote.catalogue only supports "type: json"')
    spec = {
        **catalogue,
        **{key: item[key] for key in _PATH_ROOT_KEYS if key in item},
    }
    remote = spec.get("remote")
    if remote is not None:
        if isinstance(remote, dict) and remote.get("type") == "data_resources":
            raise ValueError(
                "remote.catalogue cannot itself use remote.type data_resources"
            )
        materialise(spec, interface, prompt)
    return extract_full_filename(spec)


def load_data_resources_catalogue(catalogue_path, item=None):
    """Load a pods-style data-resources catalogue from a local JSON path.

    Accepts either a dict keyed by dataset name (``data_resources.json``) or
    a mapping with a top-level ``datasets`` list of entries that each include
    ``name``.
    """
    if not catalogue_path or not isinstance(catalogue_path, str):
        raise ValueError(
            'remote.type "data_resources" requires string remote.catalogue '
            "(local path to data_resources.json), or a mapping that says where "
            "to fetch it"
        )
    path = os.path.expandvars(os.path.expanduser(catalogue_path))
    if not os.path.isabs(path) and isinstance(item, dict) and item.get(
        "base_directory"
    ):
        path = os.path.join(item["base_directory"], path)
    if isinstance(item, dict) and (
        "allowed_roots" in item or "base_directory" in item
    ):
        # Confine the catalogue file path the same way as other access paths.
        path_item = dict(item)
        # Already applied above; joining it again would double a relative base.
        path_item.pop("base_directory", None)
        path_item["directory"] = os.path.dirname(path) or "."
        path_item["filename"] = os.path.basename(path)
        path = extract_full_filename(path_item)
    if not os.path.isfile(path):
        raise ValueError(
            f'remote.type "data_resources" catalogue not found at "{path}". '
            "Give remote.catalogue as a mapping with its own remote: block to "
            "fetch it (remote.type: url)."
        )
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    if isinstance(raw, dict) and "datasets" in raw and isinstance(
        raw["datasets"], list
    ):
        catalogue = {}
        for entry in raw["datasets"]:
            if not isinstance(entry, dict) or "name" not in entry:
                raise ValueError(
                    f'Catalogue "{path}" datasets list entries need a name'
                )
            name = entry["name"]
            catalogue[name] = {k: v for k, v in entry.items() if k != "name"}
        return catalogue
    if isinstance(raw, dict):
        return raw
    raise ValueError(
        f'Catalogue "{path}" must be a JSON object keyed by dataset name'
    )


def _join_dataset_url(base_url, relative_path):
    """Append a catalogue file path to its base URL, as pods does.

    The base URL is always treated as a directory, with or without a trailing
    slash (``urljoin`` would drop its last segment). Characters that are not
    legal in a URL path, such as spaces, are percent-encoded. ``%`` is left
    alone so names that are already encoded are not encoded twice.
    """
    base = base_url.replace(" ", "%20").rstrip("/")
    path = quote(relative_path.lstrip("/"), safe="/%:@!$&'()*+,;=~")
    return f"{base}/{path}"


def _dataset_file_jobs(entry):
    """Yield ``(url, relative_path)`` jobs from a catalogue entry (pods layout)."""
    urls = entry.get("urls") or []
    files = entry.get("files") or []
    if not urls or not files:
        raise ValueError(
            "data_resources entry requires non-empty urls and files lists"
        )
    if "suffices" in entry:
        for url, filenames, suffices in zip(urls, files, entry["suffices"]):
            for filename, suffix in zip(filenames, suffices):
                yield _join_dataset_url(url, filename), filename, suffix
    elif "dirs" in entry:
        for url, dirnames, filenames in zip(urls, entry["dirs"], files):
            for filename, dirname in zip(filenames, dirnames):
                if dirname in (".", ""):
                    rel = url_path = filename
                else:
                    rel = os.path.join(dirname, filename)
                    url_path = f"{dirname.rstrip('/')}/{filename}"
                yield _join_dataset_url(url, url_path), rel, ""
    else:
        for url, filenames in zip(urls, files):
            for filename in filenames:
                yield _join_dataset_url(url, filename), filename, ""


def _check_dataset_path(name, dest_root, relative_path, item):
    """Reject a catalogue path that would be written outside the cache directory.

    Catalogues can be downloaded, so their file names are untrusted.
    """
    parts = relative_path.replace("\\", "/").split("/")
    if os.path.isabs(relative_path) or parts[0] == "" or ".." in parts:
        raise ValueError(
            f'Catalogue entry "{name}" has a file path outside its cache '
            f'directory: "{relative_path}"'
        )
    confine_configured_path(os.path.join(dest_root, relative_path), item)


def materialise_data_resources(item, remote, interface=None, prompt=None):
    """Expand a named pods catalogue entry into cached files (ods CIP-0003)."""
    name = remote.get("name")
    if not name or not isinstance(name, str):
        raise ValueError(
            'remote.type "data_resources" requires string remote.name '
            "(dataset key in the catalogue)"
        )
    catalogue_path = _materialise_catalogue(
        remote.get("catalogue"), item, interface=interface, prompt=prompt
    )
    catalogue = load_data_resources_catalogue(catalogue_path, item=item)
    if name not in catalogue:
        raise ValueError(
            f'Dataset "{name}" not found in catalogue "{catalogue_path}"'
        )
    entry = catalogue[name]
    if not isinstance(entry, dict):
        raise ValueError(f'Catalogue entry "{name}" must be a mapping')

    dest_root = _resolve_item_directory(item)
    refresh = bool(remote.get("refresh", False))

    auth_remote = {
        "details": remote.get("details", entry.get("details")),
        "citation": remote.get("citation", entry.get("citation")),
        "license": remote.get("license", entry.get("license")),
    }
    jobs = list(_dataset_file_jobs(entry))
    for _url, rel, _suffix in jobs:
        _check_dataset_path(name, dest_root, rel, item)
    missing_or_refresh = [
        (url, rel, suffix)
        for url, rel, suffix in jobs
        if refresh or not os.path.exists(os.path.join(dest_root, rel))
    ]
    if not missing_or_refresh:
        log.debug(
            f'Skipping data_resources "{name}"; all files present under "{dest_root}"'
        )
    else:
        if not authorize_remote(
            auth_remote, interface, label=name, prompt=prompt
        ):
            raise ValueError(
                f'Permission denied for remote.type "data_resources" name "{name}"'
            )
        for url, rel, suffix in missing_or_refresh:
            dest = os.path.join(dest_root, rel)
            try:
                download_url_to(url, dest, suffix=suffix)
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(
                    f'Failed data_resources fetch for "{name}" file "{rel}" '
                    f"from {url}: {e}"
                ) from e

    if "filename" in item and item["filename"] is not None:
        return extract_full_filename(item)
    return dest_root


def authorize_remote(remote, interface=None, *, label="remote", prompt=None):
    """Prompt for licence acknowledgement before a remote materialise.

    Honours ``overide_manual_authorize`` on the interface for
    non-interactive runs (CIP-0009).
    """
    if prompt is None:
        prompt = prompt_stdin

    details = remote.get("details")
    if details:
        print(f"Acquiring resource: {label}\n")
        print("Details of data: ")
        print(details)
    if remote.get("citation"):
        print("\nPlease cite:\n" + remote["citation"])

    if _interface_flag(interface, "overide_manual_authorize", default=False):
        if remote.get("license"):
            print(
                "You have agreed to the following license:\n" + remote["license"]
            )
        return True

    if remote.get("license"):
        print(
            "You must also agree to the following license:\n" + remote["license"]
        )
        return prompt("Do you wish to proceed with the download? [yes/no] ")
    # No licence text and interactive mode: still confirm once.
    if details or remote.get("citation"):
        return prompt("Do you wish to proceed with the download? [yes/no] ")
    return True


def _progress_bar(total):
    """Context manager giving a tqdm bar, or None if unavailable or no size."""
    try:
        from tqdm import tqdm
    except ImportError:
        return nullcontext()
    if not total:
        return nullcontext()
    return tqdm(total=total, unit="B", unit_scale=True)


def _save_response_to_file(response, save_path, check=None):
    """Write an HTTP response body to ``save_path`` (optional progress bar).

    The body goes to a temporary file that is renamed when complete, so an
    interrupted download is never mistaken for a cached file. ``check`` is given
    the temporary path, and the file is kept only if it returns true.
    """
    try:
        file_size = int(response.info().get("Content-Length"))
    except (TypeError, ValueError):
        file_size = None

    parent = os.path.dirname(save_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    # A name of its own, as the same file can be downloaded twice at once.
    partial_path = f"{save_path}.{secrets.token_hex(4)}.part"
    try:
        with open(partial_path, "xb") as f, _progress_bar(file_size) as bar:
            for buff in iter(lambda: response.read(65536), b""):
                f.write(buff)
                if bar is not None:
                    bar.update(len(buff))
        if check is not None and not check(partial_path):
            raise ValueError(
                f'The file downloaded for "{os.path.basename(save_path)}" is not '
                "the kind of file that was wanted, so it was not kept"
            )
        os.replace(partial_path, save_path)
    finally:
        if os.path.exists(partial_path):
            os.remove(partial_path)


def download_url_to(url, save_path, *, suffix="", check=None):
    """HTTP(S) GET ``url`` and write the body to ``save_path``."""
    try:
        response = urlopen(url + suffix)
    except HTTPError as e:
        raise ValueError(
            f'HTTP error {e.code} when accessing remote.type "url" at {url}'
        ) from e
    except URLError as e:
        raise ValueError(
            f'URL error {e.reason} when accessing remote.type "url" at {url}'
        ) from e
    _save_response_to_file(response, save_path, check)
    return save_path


class _Git(git.Git):
    """Runs Git without forking this process on macOS.

    Once a process has fetched an ``http://`` URL with ``urllib``, macOS can crash
    any fork of it before Git starts (exit code -11). GitPython always forks,
    because it sets ``cwd``. Python uses ``posix_spawn`` instead if it is given a
    full path to the program, no ``cwd``, and ``close_fds=False``.
    """

    def execute(
        self,
        command,
        *args,
        as_process=False,
        with_extended_output=False,
        with_exceptions=True,
        universal_newlines=False,
        env=None,
        **kwargs,
    ):
        """Run ``command`` as GitPython does. Output is always text on macOS."""
        program = shutil.which(command[0]) if sys.platform == "darwin" else None
        # Leave other systems, a missing Git and less common options to GitPython.
        if program is None or args or kwargs:
            return super().execute(
                command,
                *args,
                as_process=as_process,
                with_extended_output=with_extended_output,
                with_exceptions=with_exceptions,
                universal_newlines=universal_newlines,
                env=env,
                **kwargs,
            )
        process = subprocess.Popen(
            [os.path.abspath(program), "-C", self.working_dir or ".", *command[1:]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            close_fds=False,
            encoding="utf-8",
            errors="surrogateescape",
            env={
                **os.environ,
                "LANGUAGE": "C",
                "LC_ALL": "C",
                **self.environment(),
                **(env or {}),
            },
        )
        if as_process:
            return self.AutoInterrupt(process, command)
        stdout, stderr = (text.removesuffix("\n") for text in process.communicate())
        if with_exceptions and process.returncode != 0:
            raise git.GitCommandError(command, process.returncode, stderr, stdout)
        if with_extended_output:
            return process.returncode, stdout, stderr
        return stdout


class _Repo(git.Repo):
    """A repository whose commands are run by ``_Git``."""

    GitCommandWrapperType = _Git


def clone_or_pull_repo(git_url, repo_path):
    """Clone ``git_url`` into ``repo_path``, or pull if a ``.git`` dir exists."""
    if not os.path.exists(repo_path):
        os.makedirs(repo_path)

    git_dir = os.path.join(repo_path, ".git")
    if os.path.isdir(git_dir):
        try:
            repo = _Repo(repo_path)
            repo.git.pull()
        except Exception as e:
            raise ValueError(
                f'Error pulling remote.type "github" repository at {git_url}: {e}'
            ) from e
    else:
        try:
            _Repo.clone_from(git_url, repo_path)
        except Exception as e:
            raise ValueError(
                f'Error cloning remote.type "github" repository at {git_url}: {e}'
            ) from e
    return repo_path


def _credential_secret(remote):
    """Resolve optional ``remote.credential`` via CIP-0005 (no logging of values)."""
    key = remote.get("credential")
    if not key:
        return None
    if not isinstance(key, str) or not key.strip():
        raise ValueError('remote.credential must be a non-empty credential key name')
    from ..security.credentials import get_credential_manager

    credential = get_credential_manager().get_credential(key.strip())
    if isinstance(credential, dict) and "value" in credential:
        return credential["value"]
    return credential


def _github_url_with_token(url, secret):
    """Embed a token in an https Git URL without returning it to callers' logs."""
    if not secret:
        return url
    token = secret if isinstance(secret, str) else str(secret)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return url
    # netloc may already include userinfo; replace with token as username.
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    netloc = f"{token}@{host}"
    return urlunparse(
        (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
    )


def _cannot_ask(_question):
    """Stands in for the terminal when an application fetches for a record."""
    raise ValueError(
        "This download needs agreement to its terms, and there is nobody to ask. "
        "Pass prompt, or set overide_manual_authorize on the interface."
    )


def _check_record_settings(remote, values):
    """Raise if the settings for an address in the data are used wrongly."""
    rtype = remote.get("type")
    if "url_field" not in remote:
        # A plugin may have settings of its own with these names.
        for key in ("hosts", "limits"):
            if key in remote and rtype in SUPPORTED_REMOTE_TYPES:
                raise ValueError(f"remote.{key} can only be used with remote.url_field")
        return
    if not isinstance(remote["url_field"], str) or not remote["url_field"]:
        raise ValueError("remote.url_field must be the name of a column")
    if "url" in remote:
        raise ValueError("Give remote.url or remote.url_field, not both")
    if "credential" in remote:
        raise ValueError(
            "remote.credential cannot be used with remote.url_field, because the "
            "data would decide which site receives it"
        )
    if rtype in SUPPORTED_REMOTE_TYPES and rtype != "url":
        raise ValueError(f'remote.type "{rtype}" cannot use remote.url_field')
    if values is None:
        raise ValueError(
            "remote.url_field takes the address from one record, so it cannot be "
            "used on data that a flow loads"
        )


def _record_url(remote, values):
    """Return the address held in the record's ``url_field`` column."""
    column = remote["url_field"]
    try:
        url = values[column]
    except KeyError:
        raise ValueError(f'The record has no column "{column}"') from None
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f'The record has no address in "{column}"')
    return url.strip()


def _confine_to_directory(path, directory):
    """Raise unless ``path`` is inside ``directory``, and not the directory."""
    root = os.path.realpath(directory)
    if not os.path.realpath(path).startswith(os.path.join(root, "")):
        raise PathEscapeError(path, [directory])


def _materialise_record_url(item, remote, interface, prompt, values, check):
    """Fetch the file of one record from an address in that record (CIP-0047)."""
    hosts = parse_hosts(remote.get("hosts"))
    limits = FetchLimits.from_config(remote.get("limits"))
    directory = _resolve_item_directory(item)
    dest = None
    if item.get("filename") is not None:
        dest = extract_full_filename(item)
        _confine_to_directory(dest, directory)
        if os.path.exists(dest) and not remote.get("refresh", False):
            log.debug(f'Skipping remote fetch; cache present at "{dest}"')
            return dest

    url = _record_url(remote, values)
    if remote["type"] != "url":
        check_address(url, hosts)
        # The plugin is given the address as if the configuration held it.
        remote = {key: value for key, value in remote.items() if key != "url_field"}
        remote["url"] = url
        path = _materialise_plugin(
            {**item, "remote": remote}, remote, interface, prompt, check
        )
        if path is not None:
            _confine_to_directory(path, directory)
        return path

    if dest is None:
        raise ValueError('remote.type "url" requires "filename" on the data item')
    label = os.path.basename(dest)
    if not authorize_remote(remote, interface, label=label, prompt=prompt):
        raise ValueError(f'Permission denied for remote.type "url" for "{label}"')
    with open_limited(url, hosts, limits) as response:
        _save_response_to_file(response, dest, check)
    return dest


def _materialise_plugin(item, remote, interface, prompt, check):
    """Materialise through a registered plugin type (CIP-0038)."""
    from .io_types import load_plugins, plugins_from_mapping
    from .remote_types import (
        try_materialise_registered_remote,
        unknown_remote_type_message,
    )

    load_plugins(plugins_from_mapping(item))
    if interface is not None:
        load_plugins(plugins_from_mapping(interface))
    dest = None
    if check is not None and item.get("filename") is not None:
        dest = extract_full_filename(item)
    was_there = dest is not None and os.path.exists(dest)
    handled, path = try_materialise_registered_remote(
        item, remote, interface=interface, prompt=prompt
    )
    if not handled:
        raise ValueError(unknown_remote_type_message(remote.get("type")))
    if check is not None and not was_there and path and os.path.isfile(path):
        if not check(path):
            # Only a file at the name that was free before is known to be new.
            if dest is not None and os.path.realpath(path) == os.path.realpath(dest):
                os.remove(path)
            raise ValueError(
                f'The file fetched for "{os.path.basename(path)}" is not the kind '
                "of file that was wanted"
            )
    return path


def materialise(item, interface=None, prompt=None, *, values=None, check=None):
    """Materialise a ``remote:`` artefact before the local ``type:`` read.

    When ``item`` has no ``remote`` key, returns ``None`` (no-op), unless
    ``source`` is a legacy remote mapping (``type: url|github``), which
    raises a migration error pointing at ``remote:``.

    :param item: Access-stage data item (may be a list of items).
    :param interface: Optional Interface for authorize overrides.
    :param prompt: Optional yes/no prompt callable.
    :param values: One record, as a mapping from column names to values, for
        ``remote.url_field`` (CIP-0047). Without a ``prompt``, a download that
        needs agreement to its terms then fails, and nothing is asked.
    :param check: Optional function given the path of a newly downloaded file.
        The file is kept only if it returns true. For ``url`` and plugin types.
    :return: Local path materialised or confirmed, a list of paths for
        list items, or ``None`` when there is nothing to materialise.
    """
    if values is not None and prompt is None:
        prompt = _cannot_ask

    if isinstance(item, list):
        return [
            materialise(entry, interface, prompt, values=values, check=check)
            for entry in item
        ]

    if not isinstance(item, dict):
        return None

    spec_results = None
    specifications = item.get("specifications")
    if isinstance(specifications, list):
        spec_results = [
            materialise(entry, interface, prompt, values=values, check=check)
            for entry in specifications
        ]

    if "remote" not in item:
        if "source" in item and _legacy_remote_source(item["source"]):
            raise ValueError(
                'Remote materialise uses key "remote:", not "source:". '
                "Directory discovery keeps source: lists (CIP-000F). "
                "Rename this block to remote: {type: url|github, url: ...}."
            )
        return spec_results

    remote = item["remote"]
    if not isinstance(remote, dict):
        raise ValueError(
            'remote: must be a mapping with "type" '
            f"(got {type(remote).__name__})"
        )

    rtype = remote.get("type")
    _check_record_settings(remote, values)
    if check is not None and rtype in SUPPORTED_REMOTE_TYPES and rtype != "url":
        raise ValueError(f'check cannot be used with remote.type "{rtype}"')
    if "url_field" in remote:
        return _materialise_record_url(item, remote, interface, prompt, values, check)

    if rtype == "flow":
        from lynguine.flow.registry import resolve_flow_item

        resolve_flow_item(item, interface=interface)
        return spec_results

    if rtype not in SUPPORTED_REMOTE_TYPES:
        return _materialise_plugin(item, remote, interface, prompt, check)

    if rtype == "data_resources":
        return materialise_data_resources(
            item, remote, interface=interface, prompt=prompt
        )

    url = remote.get("url")
    if not url or not isinstance(url, str):
        raise ValueError(f'remote.type "{rtype}" requires a string remote.url')

    refresh = bool(remote.get("refresh", False))
    secret = _credential_secret(remote)

    if rtype == "url":
        if "filename" not in item or item["filename"] is None:
            raise ValueError(
                'remote.type "url" requires "filename" on the data item'
            )
        dest = extract_full_filename(item)
        if os.path.exists(dest) and not refresh:
            log.debug(f'Skipping remote url fetch; cache present at "{dest}"')
            return dest
        if not authorize_remote(remote, interface, label=url, prompt=prompt):
            raise ValueError(
                f'Permission denied for remote.type "url" at {url}'
            )
        try:
            download_url_to(url, dest, check=check)
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(
                f'Failed remote.type "url" fetch for {url}: {e}'
            ) from e
        return dest

    # github
    repo_path = _resolve_item_directory(item)
    git_dir = os.path.join(repo_path, ".git")
    if os.path.isdir(git_dir) and not refresh:
        log.debug(
            f'Skipping remote github fetch; clone present at "{repo_path}"'
        )
        return repo_path
    if not authorize_remote(remote, interface, label=url, prompt=prompt):
        raise ValueError(
            f'Permission denied for remote.type "github" at {url}'
        )
    fetch_url = _github_url_with_token(url, secret)
    try:
        clone_or_pull_repo(fetch_url, repo_path)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(
            f'Failed remote.type "github" fetch for {url}: {e}'
        ) from e
    return repo_path


class FileDownloader:
    """
    A class for downloading data files from a url.
    """

    def __init__(self, interface, data_resources, data_name):
        """
        Initialize the FileDownloader class.
        :param data_resources: The data resources dictionary.
        :param data_name: The name of the data to download.
        """
        self.interface = interface
        self.data_resources = data_resources
        self.data_name = data_name
        if self.data_name not in self.data_resources:
            raise ValueError(f'Data "{self.data_name}" not found.')
        self._dr = self.data_resources[self.data_name]

    @property
    def interface(self):
        """
        Return the interface object.
        :return: The interface object.
        """
        return self._interface

    @interface.setter
    def interface(self, value):
        """
        Set the interface object.
        :param value: The interface object.
        :return: None
        """
        if not isinstance(value, Interface):
            raise TypeError("interface must be of type Interface.")
        self._interface = value

    @property
    def data_name(self):
        """
        Return the name of the data to download.
        :return: The name of the data to download.
        """
        return self._data_name

    @data_name.setter
    def data_name(self, value):
        """
        Set the name of the data to download.
        :param value: The name of the data to download.
        :return: None
        """
        self._data_name = value

    @property
    def data_resources(self):
        """
        Return the data resources dictionary.
        :return: The data resources dictionary.
        """
        return self._data_resources

    @data_resources.setter
    def data_resources(self, value):
        """
        Set the data resources dictionary.
        :param value: The data resources dictionary.
        :return: None
        """
        self._data_resources = value

    def _authorize_download(self, prompt=None):
        """
        Check with the user that they agree to terms and conditions for the data.
        :param data_name: The name of the data to download.
        :param prompt: A function that takes a string and returns a boolean.
        :return: True if the user agrees to the terms and conditions.
        :raises: ValueError if the data is not found.
        """

        if prompt is None:
            prompt = prompt_stdin

        print(f"Acquiring resource: {self.data_name}\n")
        print("Details of data: ")
        print(self._dr.get("details", "No details available."))

        if self._dr.get("citation"):
            print("\nPlease cite:\n" + self._dr["citation"])
        if self._dr.get("size"):
            print(
                f"\nAfter downloading, the data will take up {self._dr['size']} bytes of space."
            )

        storage_path = os.path.join(self.interface["default_cache_path"], self.data_name)
        print(f"\nData will be stored in {storage_path}.\n")

        if self.interface["overide_manual_authorize"]:
            if self._dr.get("license"):
                print(
                    "You have agreed to the following license:\n" + self._dr["license"]
                )
            return True
        else:
            if self._dr.get("license"):
                print(
                    "You must also agree to the following license:\n"
                    + self._dr["license"]
                )
            return prompt("Do you wish to proceed with the download? [yes/no] ")

    def _download_url(
        self,
        url,
        dir_name=".",
        save_name=None,
        store_directory=None,
        messages=True,
        suffix="",
    ):
        """
        Download a file from a url and save it to disk.

        :param url: The url to download from.
        :param dir_name: The directory to save the file to.
        :param save_name: The name to save the file as.
        :param store_directory: The directory to store the file in.
        :param messages: Whether to print messages to the console.
        :param suffix: The suffix to add to the url.
        :return: None
        """
        file_name = os.path.basename(url)
        if store_directory is not None:
            dir_name = os.path.join(dir_name, store_directory)
        if save_name is None:
            save_name = file_name
        save_path = os.path.join(dir_name, save_name)

        if not os.path.exists(dir_name):
            os.makedirs(dir_name)

        try:
            response = urlopen(url + suffix)
        except HTTPError as e:
            raise ValueError(f"HTTP error {e.code} when accessing {url}") from e
        except URLError as e:
            raise ValueError(f"URL error {e.reason} when accessing {url}") from e

        self._save_file(response, save_path)

    def _save_file(self, response, save_path):
        """
        Save the file with progress bar.

        :param response: The response object from urlopen.
        :param save_path: The path to save the file to.
        :return: None
        """
        _save_response_to_file(response, save_path)

    def download_data(self, prompt=prompt_stdin):
        """
        Check with the user that they are happy with terms and conditions for the data, then download it.
        :param prompt: A function that takes a string and returns a boolean.
        :return: None
        :raises: ValueError if the data is not found.
        """
        if not self._authorize_download(prompt):
            raise Exception("Permission to download data denied.")

        self._process_data()

    def _process_data(self):
        """
        Process the data for downloading based on its configuration.

        :return: None
        """
        if "suffices" in self._dr:
            self._download_suffices()
        elif "dirs" in self._dr:
            self._download_dirs()
        else:
            self._download_simple()

    def _download_suffices(self):
        """
        Download a data with a suffices.

        :return: None
        """
        for url, filenames, suffices in zip(
            self._dr["urls"], self._dr["files"], self._dr["suffices"]
        ):
            for filename, suffix in zip(filenames, suffices):
                self._download_file(url, filename, suffix=suffix)

    def _download_dirs(self):
        """
        Download a data with directories.

        :return: None
        """
        for url, dirnames, filenames in zip(
            self._dr["urls"], self._dr["dirs"], self._dr["files"]
        ):
            for filename, dirname in zip(filenames, dirnames):
                self._download_file(url, filename, dirname=dirname)

    def _download_simple(self):
        """
        Download the data.

        :return: None
        """
        for url, filenames in zip(self._dr["urls"], self._dr["files"]):
            for filename in filenames:
                self._download_file(url, filename)

    def _download_file(self, url, filename, dirname=None, suffix=""):
        """
        Download a file from a url and save it to disk.

        :param url: The url to download from.
        :param filename: The name to save the file as.
        :param dirname: The directory to store the file in.
        :param suffix: The suffix to add to the url.
        :return: None
        """

        full_url = os.path.join(url, dirname if dirname else "", filename).replace(
            " ", "%20"
        )
        save_name = filename if not suffix else filename + suffix
        self._download_url(
            url=full_url,
            store_directory=self.interface["default_cache_path"],
            save_name=save_name,
        )


class GitDownloader(FileDownloader):
    def __init__(self, interface, data_resources, data_name, git_url):
        super().__init__(interface, data_resources, data_name)
        self._git_url = git_url
        self._repo_path = self.interface["default_cache_path"]

    def _process_data(self):
        """
        Process the data for downloading based on its configuration.

        :return: None
        """
        self._clone_or_pull_repo()
        
    def _clone_or_pull_repo(self):
        """
        Clone the repository or pull updates if it already exists.

        :return: None
        """
        clone_or_pull_repo(self._git_url, self._repo_path)
