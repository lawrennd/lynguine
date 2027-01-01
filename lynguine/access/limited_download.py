"""Downloads from an address that came from data, not configuration (CIP-0047).

Data can come from other people, so the address is not trusted. Only public web
addresses are opened, each redirect is checked like the first address, and time
and size are limited. Addresses in the configuration do not use this module.

Messages name the site only, because an address can contain an access token.
"""

from __future__ import annotations

import http.client
import io
import ipaddress
import math
import socket
import ssl
import time
from collections.abc import Collection
from dataclasses import dataclass, fields
from urllib.parse import quote, urljoin, urlsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 10
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")


@dataclass(frozen=True)
class FetchLimits:
    """Time and size limits for one download."""

    idle_seconds: float = 30
    max_seconds: float = 300
    max_megabytes: float = 200

    @classmethod
    def from_config(cls, config) -> FetchLimits:
        """Read ``remote.limits``. A key that is not given keeps its default."""
        if config is None:
            return cls()
        if not isinstance(config, dict):
            raise ValueError("remote.limits must be a mapping")
        known = [field.name for field in fields(cls)]
        unknown = sorted(str(key) for key in set(config) - set(known))
        if unknown:
            raise ValueError(
                f'Unknown keys in remote.limits: {", ".join(unknown)}. '
                f'Supported: {", ".join(known)}.'
            )
        for key, value in config.items():
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"remote.limits.{key} must be a number above zero")
        return cls(**config)


@dataclass(frozen=True)
class WebAddress:
    """An address that has been checked, and the IP addresses it may use."""

    scheme: str
    host: str
    port: int
    path: str
    ips: tuple[str, ...]

    @property
    def site(self) -> str:
        """The host, with the port if it is not the usual one."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        if self.port == _DEFAULT_PORTS[self.scheme]:
            return host
        return f"{host}:{self.port}"

    @property
    def url(self) -> str:
        """The whole address. Do not put this in a message."""
        return f"{self.scheme}://{self.site}{self.path}"


def _normalise_host(host: str) -> str:
    """Return ``host`` in lower-case ASCII, without a trailing dot."""
    host = host.strip().strip("[]").rstrip(".")
    if not host:
        raise ValueError("empty host")
    return host.encode("idna").decode("ascii").lower()


def parse_hosts(hosts) -> frozenset[str] | None:
    """Read ``remote.hosts``. ``None`` means that any public site is allowed."""
    if hosts is None:
        return None
    if (
        not isinstance(hosts, (list, tuple))
        or not hosts
        or not all(isinstance(host, str) for host in hosts)
    ):
        raise ValueError("remote.hosts must be a list of site names")
    try:
        return frozenset(_normalise_host(host) for host in hosts)
    except ValueError as e:
        raise ValueError("remote.hosts has an entry that is not a site name") from e


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True if ``ip`` is on the public internet."""
    if isinstance(ip, ipaddress.IPv6Address):
        # These forms carry an IPv4 address, which is where the traffic goes.
        inner = ip.ipv4_mapped or ip.sixtofour
        if ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return _is_public(inner)
        if ip.teredo is not None or ip.is_site_local:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved)


def check_address(url: str, hosts: Collection[str] | None = None) -> WebAddress:
    """Check an untrusted address, and look up its IP addresses once.

    With ``hosts``, only those sites are allowed, and they may be private.
    Without it, every IP address of the site must be public.
    """
    url = url.strip()
    try:
        # urlsplit removes some control characters without reporting them.
        if any(ord(char) < 32 or ord(char) == 127 for char in url):
            raise ValueError("control character")
        parts = urlsplit(url)
        if parts.scheme not in _DEFAULT_PORTS:
            raise ValueError("scheme")
        port = parts.port
        host = _normalise_host(parts.hostname or "")
    except ValueError:
        raise ValueError(
            "The address in the data is not a web address that starts with "
            "http:// or https://"
        ) from None
    if "@" in parts.netloc:
        raise ValueError("An address in the data cannot contain a user name")
    if port is None:
        port = _DEFAULT_PORTS[parts.scheme]
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~")
    if parts.query:
        path += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=~?[]")

    if hosts is not None and host not in hosts:
        raise ValueError(f'The site "{host}" is not listed in remote.hosts')
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ValueError(f'The site "{host}" could not be found') from None
    ips = tuple(dict.fromkeys(str(entry[4][0]) for entry in found))
    if not ips:
        raise ValueError(f'The site "{host}" could not be found')
    if hosts is None and not all(_is_public(ipaddress.ip_address(ip)) for ip in ips):
        raise ValueError(
            f'The site "{host}" is on this computer or a private network. '
            "List it in remote.hosts to allow it."
        )
    return WebAddress(parts.scheme, host, port, path, ips)


class _Clock:
    """Gives each network operation the time that it may take."""

    def __init__(self, limits: FetchLimits):
        self.limits = limits
        self._end = time.monotonic() + limits.max_seconds

    def timeout(self) -> float:
        """Seconds the next operation may take."""
        left = self._end - time.monotonic()
        if left <= 0:
            raise TimeoutError
        return min(self.limits.idle_seconds, left)

    def reason(self) -> str:
        """Say which time limit was reached."""
        if time.monotonic() >= self._end:
            return f"it took longer than {self.limits.max_seconds:g} seconds"
        return f"no answer for {self.limits.idle_seconds:g} seconds"


class _TimedReader(io.RawIOBase):
    """Reads a socket, setting the time allowed before every read.

    A plain socket timeout starts again with each byte, so a slow answer could
    go on for ever.
    """

    def __init__(self, sock: socket.socket, clock: _Clock):
        self._sock = sock
        self._clock = clock

    def readable(self) -> bool:
        return True

    def readinto(self, buffer, /) -> int:
        self._sock.settimeout(self._clock.timeout())
        return self._sock.recv_into(buffer)


class _TimedSocket:
    """The parts of a socket that ``http.client`` uses, with time limits."""

    def __init__(self, sock: socket.socket, clock: _Clock):
        self._sock = sock
        self._clock = clock

    def sendall(self, data) -> None:
        self._sock.settimeout(self._clock.timeout())
        self._sock.sendall(data)

    def makefile(self, *_args, **_kwargs) -> io.BufferedReader:
        return io.BufferedReader(_TimedReader(self._sock, self._clock))

    def close(self) -> None:
        """Do nothing: http.client closes before the body has been read."""


def _open_socket(ip: str, port: int, timeout: float) -> socket.socket:
    """Connect to an IP address. No name is looked up here."""
    return socket.create_connection((ip, port), timeout=timeout)


def _connect(address: WebAddress, clock: _Clock) -> socket.socket:
    """Connect to one of the IP addresses that were checked."""
    error: OSError | None = None
    for ip in address.ips:
        try:
            sock = _open_socket(ip, address.port, clock.timeout())
            break
        except OSError as e:
            error = e
    else:
        raise error or OSError("no address")
    if address.scheme == "http":
        return sock
    try:
        sock.settimeout(clock.timeout())
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        # The certificate must be for the site's name, not for the IP address.
        return context.wrap_socket(sock, server_hostname=address.host)
    except BaseException:
        sock.close()
        raise


class LimitedResponse:
    """The body of an answer, with ``read`` and ``info`` as ``urlopen`` gives."""

    def __init__(self, site, sock, response, clock: _Clock):
        self.site = site
        self._sock = sock
        self._response = response
        self._clock = clock
        self._expected = response.length
        self._received = 0
        self._max_bytes = clock.limits.max_megabytes * 1_000_000
        if self._expected is not None and self._expected > self._max_bytes:
            raise self._too_large()

    def _too_large(self) -> ValueError:
        return ValueError(
            f'The file from "{self.site}" is larger than '
            f"{self._clock.limits.max_megabytes:g} MB"
        )

    def info(self) -> dict:
        """No headers, so that no progress bar is drawn in a server's log."""
        return {}

    def read(self, size: int) -> bytes:
        """Read up to ``size`` bytes. Too large or cut short is an error."""
        try:
            data = self._response.read(size)
        except (OSError, http.client.HTTPException) as e:
            raise _failure(self.site, e, self._clock) from None
        self._received += len(data)
        if self._received > self._max_bytes:
            raise self._too_large()
        # http.client does not report a body shorter than it was said to be.
        if not data and self._expected is not None and self._received < self._expected:
            raise ValueError(f'The download from "{self.site}" stopped part way')
        return data

    def __enter__(self) -> LimitedResponse:
        return self

    def __exit__(self, *_exc) -> None:
        self._sock.close()


def _failure(site: str, error: Exception, clock: _Clock) -> ValueError:
    """Describe a failed connection without the address that was asked for."""
    if isinstance(error, TimeoutError):
        reason = clock.reason()
    elif isinstance(error, OSError):
        reason = str(error)
    else:
        # The text of an HTTPException can contain the address.
        reason = type(error).__name__
    return ValueError(f'Could not fetch the file from "{site}": {reason}')


def open_limited(
    url: str,
    hosts: Collection[str] | None = None,
    limits: FetchLimits | None = None,
) -> LimitedResponse:
    """Open an untrusted address. Use the result in a ``with`` statement."""
    clock = _Clock(limits or FetchLimits())
    for _ in range(_MAX_REDIRECTS + 1):
        address = check_address(url, hosts)
        sock = None
        try:
            sock = _connect(address, clock)
            connection = http.client.HTTPConnection(address.host, address.port)
            connection.sock = _TimedSocket(sock, clock)
            connection.request(
                "GET",
                address.path,
                headers={
                    "Host": address.site,
                    "User-Agent": "lynguine",
                    "Accept": "*/*",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            location = response.getheader("Location")
            if response.status in _REDIRECTS and location:
                url = urljoin(address.url, location)
                sock.close()
                continue
            if response.status != 200:
                raise ValueError(
                    f'The site "{address.site}" answered with HTTP status '
                    f"{response.status}"
                )
            return LimitedResponse(address.site, sock, response, clock)
        except BaseException as e:
            if sock is not None:
                sock.close()
            if isinstance(e, (OSError, http.client.HTTPException)):
                raise _failure(address.site, e, clock) from None
            raise
    raise ValueError("The address in the data redirects too many times")
