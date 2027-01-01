"""Tests for fetching one record's file (CIP-0047). Only local servers are used."""

import datetime
import ipaddress
import logging
import os
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lynguine.access import download, limited_download, remote_types
from lynguine.access.download import materialise
from lynguine.access.limited_download import (
    FetchLimits,
    check_address,
    open_limited,
    parse_hosts,
)
from lynguine.access.paths import PathEscapeError
from lynguine.assess.data import CustomDataFrame
from lynguine.config.interface import Interface

PUBLIC = "93.184.215.14"
PDF = b"%PDF-1.7 a small file"


class Site:
    """A local web server. ``pages`` maps a path to a function of the handler."""

    def __init__(self):
        self.pages = {}
        self.requests = []
        self.headers = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                site.requests.append(self.path)
                site.headers.append(dict(self.headers))
                try:
                    site.pages[self.path](self)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://localhost:{self.port}"

    def page(self, path, body=PDF, status=200, length=None, **headers):
        def send(handler):
            handler.send_response(status)
            handler.send_header(
                "Content-Length", str(len(body) if length is None else length)
            )
            for key, value in headers.items():
                handler.send_header(key, value)
            handler.end_headers()
            handler.wfile.write(body)

        self.pages[path] = send


@contextmanager
def _serve(site):
    thread = threading.Thread(target=site.server.serve_forever, args=(0.01,))
    thread.start()
    try:
        yield site
    finally:
        site.server.shutdown()
        site.server.server_close()
        thread.join()


@pytest.fixture
def site():
    with _serve(Site()) as running:
        yield running


@pytest.fixture
def names(monkeypatch):
    """Answer name lookups from a dictionary, and record each lookup.

    A list of lists gives a different answer to each lookup.
    """
    table = {}
    lookups = []

    def getaddrinfo(host, port, *args, **kwargs):
        lookups.append(host)
        answer = table.get(host)
        if answer is None:
            try:
                answer = [str(ipaddress.ip_address(host))]
            except ValueError:
                raise socket.gaierror("unknown name") from None
        elif isinstance(answer[0], list):
            answer = answer.pop(0)
        return [(0, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in answer]

    monkeypatch.setattr(limited_download.socket, "getaddrinfo", getaddrinfo)
    return table, lookups


def _connect_to(site, timeout):
    # create_connection would look the name up, which the tests replace.
    sock = socket.socket()
    sock.settimeout(timeout)
    sock.connect(("127.0.0.1", site.port))
    return sock


@pytest.fixture
def connections(monkeypatch, site):
    """Send connections for any public IP address to the local server."""
    made = []

    def open_socket(ip, port, timeout):
        made.append(ip)
        return _connect_to(site, timeout)

    monkeypatch.setattr(limited_download, "_open_socket", open_socket)
    return made


def _item(tmp_path, filename="a.pdf", **remote):
    return {
        "filename": filename,
        "directory": str(tmp_path / "files"),
        "remote": {"type": "url", "url_field": "link", **remote},
    }


def _local(tmp_path, filename="a.pdf", **remote):
    return _item(tmp_path, filename, hosts=["localhost"], **remote)


def _files(tmp_path):
    return sorted(p.name for p in tmp_path.rglob("*") if p.is_file())


# The call


def test_fetches_the_record_file_once(tmp_path, site):
    site.page("/a%20b.pdf?k=1")
    item = _local(tmp_path)
    record = {"link": f" {site.url}/a b.pdf?k=1#page=2 "}
    path = materialise(item, values=record)
    assert path == str(tmp_path / "files" / "a.pdf")
    assert (tmp_path / "files" / "a.pdf").read_bytes() == PDF
    assert materialise(item, values=record) == path
    assert site.requests == ["/a%20b.pdf?k=1"]
    assert site.headers[0]["Host"] == f"localhost:{site.port}"
    assert _files(tmp_path) == ["a.pdf"]


def test_refresh_fetches_again(tmp_path, site):
    site.page("/a")
    item = _local(tmp_path, refresh=True)
    for _ in range(2):
        materialise(item, values={"link": f"{site.url}/a"})
    assert site.requests == ["/a", "/a"]


def test_existing_file_needs_no_address_or_network(tmp_path):
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "a.pdf").write_bytes(PDF)
    assert materialise(_item(tmp_path), values={}).endswith("a.pdf")


def test_list_and_specifications_use_the_record(tmp_path, site):
    site.page("/a")
    record = {"link": f"{site.url}/a"}
    items = [
        _local(tmp_path, "a.pdf"),
        {"specifications": [_local(tmp_path, "b.pdf")]},
    ]
    materialise(items, values=record)
    assert _files(tmp_path) == ["a.pdf", "b.pdf"]


@pytest.mark.parametrize("value", [None, float("nan"), "", "  ", 3])
def test_record_without_an_address(tmp_path, value):
    with pytest.raises(ValueError, match='no address in "link"'):
        materialise(_item(tmp_path), values={"link": value})


def test_record_without_the_column(tmp_path):
    with pytest.raises(ValueError, match='no column "link"'):
        materialise(_item(tmp_path), values={"other": "x"})


@pytest.mark.parametrize(
    "remote, message",
    [
        ({"url": "https://example.org"}, "not both"),
        ({"credential": "key"}, "credential"),
        ({"type": "github"}, "cannot use remote.url_field"),
        ({"type": "data_resources"}, "cannot use remote.url_field"),
        ({"type": "flow"}, "cannot use remote.url_field"),
        ({"url_field": ""}, "name of a column"),
        ({"url_field": ["link"]}, "name of a column"),
        ({"hosts": "example.org"}, "list of site names"),
        ({"hosts": []}, "list of site names"),
        ({"hosts": [""]}, "not a site name"),
        ({"limits": 3}, "must be a mapping"),
        ({"limits": {"max_mb": 3}}, "max_mb"),
        ({"limits": {"max_seconds": 0}}, "above zero"),
        ({"limits": {"max_seconds": True}}, "above zero"),
        ({"limits": {"max_megabytes": float("inf")}}, "above zero"),
    ],
)
def test_wrong_settings(tmp_path, remote, message):
    with pytest.raises(ValueError, match=message):
        materialise(_item(tmp_path, **remote), values={"link": "https://example.org"})


def test_url_type_needs_a_filename(tmp_path):
    with pytest.raises(ValueError, match="filename"):
        materialise(_item(tmp_path, None), values={"link": "https://example.org"})


@pytest.mark.parametrize("key, value", [("hosts", ["a.org"]), ("limits", {})])
def test_hosts_and_limits_need_url_field(tmp_path, key, value):
    item = _item(tmp_path)
    item["remote"] = {"type": "url", "url": "https://example.org", key: value}
    with pytest.raises(ValueError, match=f"remote.{key} can only be used"):
        materialise(item)


@pytest.mark.parametrize("slot", ["input", "cache"])
def test_flow_cannot_use_url_field(tmp_path, monkeypatch, slot):
    def boom(*args, **kwargs):
        raise AssertionError("nothing may be fetched")

    monkeypatch.setattr(download, "open_limited", boom)
    monkeypatch.setattr(download, "urlopen", boom)
    (tmp_path / "in.csv").write_text("Name,link\nA,https://example.org/a\n")
    data = {
        "input": {
            "type": "csv",
            "filename": "in.csv",
            "directory": str(tmp_path),
            "index": "Name",
        }
    }
    data.setdefault(slot, {"type": "csv", "filename": "c.csv", "index": "Name",
                           "directory": str(tmp_path), "columns": ["x"]})
    data[slot]["remote"] = {"type": "url", "url_field": "link"}
    interface = Interface(data=data, directory=str(tmp_path), user_file="_x.yml")
    with pytest.raises(ValueError, match="a flow loads"):
        CustomDataFrame.from_flow(interface)


# Which addresses are allowed


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/hosts",
        "ftp://example.org/a",
        "example.org/a",
        "https://",
        "https://example.org:port/a",
        "https://[::1/a",
        "https://example.org/a\r\nX: y",
    ],
)
def test_only_web_addresses(tmp_path, names, url):
    names[0]["example.org"] = [PUBLIC]
    with pytest.raises(ValueError, match="not a web address"):
        materialise(_item(tmp_path), values={"link": url})
    assert names[1] == []


def test_user_name_in_address_is_refused(names):
    names[0]["example.org"] = [PUBLIC]
    with pytest.raises(ValueError, match="user name") as error:
        check_address("https://me:secret@example.org/a")
    assert "secret" not in str(error.value)


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "240.0.0.1",
        "::1",
        "::",
        "fc00::1",
        "fe80::1",
        "fe80::1%1",
        "fec0::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "::127.0.0.1",
        "2002:7f00:1::",
        "64:ff9b::7f00:1",
        "64:ff9b:1::1",
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",
    ],
)
def test_private_addresses_are_refused(names, ip):
    # One private answer among public ones is enough.
    names[0]["example.org"] = [PUBLIC, ip]
    with pytest.raises(ValueError, match="private network"):
        check_address("https://example.org/a")
    # A site that is listed may be private.
    assert ip in check_address("https://example.org/a", {"example.org"}).ips


@pytest.mark.parametrize(
    "ip",
    [PUBLIC, "2606:4700:4700::1111", f"::ffff:{PUBLIC}", "64:ff9b::5db8:d70e"],
)
def test_public_addresses_are_allowed(names, ip):
    names[0]["example.org"] = [ip]
    assert check_address("https://example.org/a").ips == (ip,)


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "127.1", "2130706433"])
def test_ways_to_write_this_computer(tmp_path, host):
    # The system's own lookup is used here. It understands the short forms.
    with pytest.raises(ValueError, match="private network|could not be found"):
        materialise(_item(tmp_path), values={"link": f"http://{host}/a"})


def test_site_that_is_not_found(names):
    with pytest.raises(ValueError, match="could not be found"):
        check_address("https://nowhere.example/a")


def test_empty_lookup(monkeypatch):
    monkeypatch.setattr(limited_download.socket, "getaddrinfo", lambda *a, **k: [])
    with pytest.raises(ValueError, match="could not be found"):
        check_address("https://example.org/a")


def test_hosts_are_compared_by_name(names):
    hosts = parse_hosts(["Archive.Example.org.", "bücher.example", "[::1]"])
    names[0].update({"archive.example.org": [PUBLIC], "xn--bcher-kva.example": [PUBLIC]})
    assert check_address("https://ARCHIVE.example.org./a", hosts).site == (
        "archive.example.org"
    )
    assert check_address("https://bücher.example:8443/", hosts).site == (
        "xn--bcher-kva.example:8443"
    )
    assert check_address("http://[::1]:81/a", hosts).url == "http://[::1]:81/a"
    for other in ("evil-archive.example.org", "archive.example.org.evil.org"):
        with pytest.raises(ValueError, match="not listed"):
            check_address(f"https://{other}/a", hosts)


def test_connection_uses_the_checked_address(tmp_path, site, names, connections):
    site.page("/a")
    # A second lookup would give this computer.
    names[0]["example.org"] = [[PUBLIC], ["127.0.0.1"]]
    materialise(_item(tmp_path), values={"link": "http://example.org/a"})
    assert names[1] == ["example.org"]
    assert connections == [PUBLIC]


def test_open_socket_connects_to_the_given_address(monkeypatch):
    seen = []
    monkeypatch.setattr(
        limited_download.socket,
        "create_connection",
        lambda address, timeout: seen.append((address, timeout)),
    )
    limited_download._open_socket(PUBLIC, 443, 3)
    assert seen == [((PUBLIC, 443), 3)]


def test_next_ip_address_is_tried(tmp_path, site, names, monkeypatch):
    site.page("/a")
    names[0]["example.org"] = ["2606:4700:4700::1111", PUBLIC]
    tried = []

    def open_socket(ip, port, timeout):
        tried.append(ip)
        if ":" in ip:
            raise OSError("no IPv6")
        return _connect_to(site, timeout)

    monkeypatch.setattr(limited_download, "_open_socket", open_socket)
    with open_limited("http://example.org/a") as response:
        assert response.read(100) == PDF
    assert tried == ["2606:4700:4700::1111", PUBLIC]


# Redirects


def test_redirect_is_followed(tmp_path, site):
    site.page("/a", b"", 302, Location="/b")
    site.page("/b")
    materialise(_local(tmp_path), values={"link": f"{site.url}/a"})
    assert site.requests == ["/a", "/b"]


@pytest.mark.parametrize(
    "target, message",
    [
        ("http://127.0.0.1/b", "private network"),
        ("http://inside.example/b", "private network"),
        ("file:///etc/hosts", "not a web address"),
    ],
)
def test_redirect_is_checked(tmp_path, site, names, connections, target, message):
    names[0].update({"example.org": [PUBLIC], "inside.example": ["10.0.0.1"]})
    site.page("/a", b"", 302, Location=target)
    with pytest.raises(ValueError, match=message):
        materialise(_item(tmp_path), values={"link": "http://example.org/a"})
    assert connections == [PUBLIC]
    assert _files(tmp_path) == []


def test_redirect_to_a_site_that_is_not_listed(tmp_path, site):
    site.page("/a", b"", 302, Location="http://example.org/b")
    with pytest.raises(ValueError, match="not listed"):
        materialise(_local(tmp_path), values={"link": f"{site.url}/a"})


def test_endless_redirect(tmp_path, site):
    site.page("/a", b"", 302, Location="/a")
    with pytest.raises(ValueError, match="too many times"):
        materialise(_local(tmp_path), values={"link": f"{site.url}/a"})
    assert len(site.requests) == 11


# Time, size and failures


def _fails(tmp_path, site, message, **limits):
    item = _local(tmp_path, limits=limits)
    start = time.monotonic()
    with pytest.raises(ValueError, match=message):
        materialise(item, values={"link": f"{site.url}/a"})
    assert _files(tmp_path) == []
    return time.monotonic() - start


def test_default_limits():
    assert FetchLimits.from_config(None) == FetchLimits(30, 300, 200)
    assert FetchLimits.from_config({"max_seconds": 5}) == FetchLimits(30, 5, 200)


def test_no_answer(tmp_path, site):
    done = threading.Event()
    site.pages["/a"] = lambda handler: done.wait(10)
    try:
        taken = _fails(tmp_path, site, "no answer for 0.2 seconds", idle_seconds=0.2)
    finally:
        done.set()
    assert taken < 5


@pytest.mark.parametrize("part", ["headers", "body"])
def test_slow_answer(tmp_path, site, part):
    def drip(handler):
        if part == "body":
            handler.send_response(200)
            handler.end_headers()
        else:
            handler.wfile.write(b"HTTP/1.0 200 OK\r\nX: ")
        for _ in range(200):
            handler.wfile.write(b"a")
            handler.wfile.flush()
            time.sleep(0.05)

    site.pages["/a"] = drip
    taken = _fails(tmp_path, site, "longer than 0.5 seconds", max_seconds=0.5)
    assert taken < 5


@pytest.mark.parametrize("declared", [True, False])
def test_too_large(tmp_path, site, declared):
    body = b"x" * 200_000
    # A size that is declared is refused before any of the file arrives.
    site.page("/a", b"", length=len(body))
    if not declared:

        def send(handler):
            handler.send_response(200)
            handler.end_headers()
            handler.wfile.write(body)

        site.pages["/a"] = send
    _fails(tmp_path, site, "larger than 0.1 MB", max_megabytes=0.1)


def test_download_that_stops_part_way(tmp_path, site):
    site.page("/a", length=1000)
    _fails(tmp_path, site, "stopped part way")


def test_chunked_download_that_stops_part_way(tmp_path, site):
    def send(handler):
        handler.wfile.write(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nabcde\r\n9\r\nab"
        )

    site.pages["/a"] = send
    _fails(tmp_path, site, "IncompleteRead")


def test_http_error(tmp_path, site):
    site.page("/a", status=403)
    _fails(tmp_path, site, "HTTP status 403")


def test_answer_that_is_not_http(tmp_path, site):
    site.pages["/a"] = lambda handler: handler.wfile.write(b"hello\r\n\r\n")
    _fails(tmp_path, site, "BadStatusLine")


def test_connection_refused(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with pytest.raises(ValueError, match="Could not fetch"):
        materialise(_local(tmp_path), values={"link": f"http://localhost:{port}/a"})


def test_time_is_checked_between_steps():
    clock = limited_download._Clock(FetchLimits(max_seconds=0.001))
    time.sleep(0.01)
    with pytest.raises(TimeoutError):
        clock.timeout()


# The certificate


@pytest.fixture
def secure(tmp_path, site, monkeypatch):
    """Put a certificate for example.org on the server, and trust it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.datetime.now(datetime.UTC)
    day = datetime.timedelta(days=1)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - day)
        .not_valid_after(now + day)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("example.org")]), False
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    cert_path = tmp_path / "cert.pem"
    key_path = tmp_path / "key.pem"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_path, key_path)
    site.server.socket = context.wrap_socket(site.server.socket, server_side=True)
    site.server.handle_error = lambda *args: None
    trusted = ssl.create_default_context(cafile=str(cert_path))
    monkeypatch.setattr(
        limited_download.ssl, "create_default_context", lambda: trusted
    )
    return site


def test_certificate_must_be_for_the_site(secure, names, connections):
    secure.page("/a")
    names[0].update({"example.org": [PUBLIC], "other.example": [PUBLIC]})
    with open_limited("https://example.org/a") as response:
        assert response.read(100) == PDF
    assert secure.headers[0]["Host"] == "example.org"
    with pytest.raises(ValueError, match="certificate"):
        open_limited("https://other.example/a")
    assert len(secure.requests) == 1


# The file


@pytest.mark.parametrize("unbounded", [True, False])
@pytest.mark.parametrize("filename", ["../b.pdf", "x/../../b.pdf", "/tmp/b.pdf", "."])
def test_file_stays_in_its_directory(tmp_path, filename, unbounded):
    item = _item(tmp_path, filename)
    # Allowed roots can be wider than the directory, or switched off.
    item.update(allowed_roots=[str(tmp_path), "/tmp"], unbounded_paths=unbounded)
    with pytest.raises(PathEscapeError):
        materialise(item, values={"link": "https://example.org"})


def test_link_out_of_the_directory(tmp_path):
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "a.pdf").symlink_to(tmp_path / "other.pdf")
    with pytest.raises(PathEscapeError):
        materialise(_item(tmp_path), values={"link": "https://example.org"})


def _is_pdf(path):
    with open(path, "rb") as f:
        return f.read(5) == b"%PDF-"


def test_check_refuses_a_file(tmp_path, site):
    site.page("/a", b"<html>Please sign in</html>")
    record = {"link": f"{site.url}/a"}
    with pytest.raises(ValueError, match="not the kind of file"):
        materialise(_local(tmp_path), values=record, check=_is_pdf)
    assert _files(tmp_path) == []
    site.page("/a")
    materialise(_local(tmp_path), values=record, check=_is_pdf)
    assert _files(tmp_path) == ["a.pdf"]


def test_refused_refresh_keeps_the_old_file(tmp_path, site):
    site.page("/a")
    record = {"link": f"{site.url}/a"}
    materialise(_local(tmp_path), values=record)
    site.page("/a", b"<html>")
    with pytest.raises(ValueError, match="not the kind of file"):
        materialise(_local(tmp_path, refresh=True), values=record, check=_is_pdf)
    assert _is_pdf(tmp_path / "files" / "a.pdf")


def test_check_works_with_an_address_in_the_configuration(tmp_path, site):
    site.page("/a", b"<html>")
    item = _item(tmp_path)
    item["remote"] = {"type": "url", "url": f"{site.url}/a"}
    with pytest.raises(ValueError, match="not the kind of file"):
        materialise(item, check=_is_pdf)
    assert _files(tmp_path) == []


def test_check_needs_a_type_with_one_file(tmp_path):
    item = _item(tmp_path)
    item["remote"] = {"type": "github", "url": "https://example.org/a.git"}
    with pytest.raises(ValueError, match="check cannot be used"):
        materialise(item, check=_is_pdf)


def test_same_file_twice_at_once(tmp_path, site):
    both = threading.Barrier(2, timeout=10)
    bodies = iter([b"a" * 100_000, b"b" * 100_000])

    def send(handler):
        body = next(bodies)
        handler.send_response(200)
        handler.end_headers()
        handler.wfile.write(body[:50_000])
        handler.wfile.flush()
        both.wait()
        handler.wfile.write(body[50_000:])

    site.pages["/a"] = send
    errors = []

    def fetch():
        try:
            materialise(_local(tmp_path), values={"link": f"{site.url}/a"})
        except Exception as e:  # reported below
            errors.append(e)

    threads = [threading.Thread(target=fetch) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert _files(tmp_path) == ["a.pdf"]
    content = (tmp_path / "files" / "a.pdf").read_bytes()
    assert len(content) == 100_000
    assert len(set(content)) == 1


# Questions and messages


def test_terms_are_not_asked_in_the_terminal(tmp_path, site, monkeypatch):
    def boom(*args):
        raise AssertionError("asked in the terminal")

    monkeypatch.setattr(download, "prompt_stdin", boom)
    site.page("/a")
    item = _local(tmp_path, license="Some terms")
    record = {"link": f"{site.url}/a"}
    with pytest.raises(ValueError, match="nobody to ask"):
        materialise(item, values=record)
    with pytest.raises(ValueError, match="Permission denied"):
        materialise(item, values=record, prompt=lambda question: False)
    assert site.requests == []
    materialise(item, values=record, prompt=lambda question: True)
    materialise(
        _local(tmp_path, "b.pdf", license="Some terms"),
        {"overide_manual_authorize": True},
        values=record,
    )
    assert _files(tmp_path) == ["a.pdf", "b.pdf"]


def test_messages_do_not_hold_the_address(tmp_path, site, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    site.page("/SECRET", status=403)
    site.page("/SECRET2", b"", 302, Location="http://10.0.0.1/SECRET")
    site.page("/SECRET3", length=1000)
    site.page("/SECRET4", b"<html>")
    item = _local(tmp_path, details="A paper")
    shown = []
    for link in (
        f"{site.url}/SECRET",
        f"{site.url}/SECRET2",
        f"{site.url}/SECRET3",
        f"{site.url}/SECRET4",
        "file:///SECRET",
        "http://localhost:SECRET/",
        "http://elsewhere.example/SECRET",
    ):
        with pytest.raises(ValueError) as error:
            materialise(
                item, values={"link": link}, prompt=lambda q: True, check=_is_pdf
            )
        # Check what a traceback would show as well as the message.
        shown.append(str(error.value))
        assert error.value.__cause__ is None
        assert error.value.__context__ is None or error.value.__suppress_context__
    output = capsys.readouterr()
    assert "SECRET" not in "".join([*shown, caplog.text, output.out, output.err])


# Plugin types


@pytest.fixture
def plugin(monkeypatch):
    """Register a type that writes its address to the file it is asked for."""
    monkeypatch.setattr(remote_types, "_REGISTRY", {})
    calls = []

    def fetch(item, remote, interface=None, prompt=None):
        calls.append((item, remote, prompt))
        path = os.path.join(item["directory"], item.get("filename") or "named.txt")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(remote["url"])
        return remote.get("answer", path)

    remote_types.register_remote_type("search", materialise=fetch)
    return calls


def test_plugin_is_given_the_address(tmp_path, names, plugin):
    names[0]["example.org"] = [PUBLIC]
    item = _item(tmp_path, type="search", depth=2)
    path = materialise(item, values={"link": "https://example.org/a"})
    assert path == str(tmp_path / "files" / "a.pdf")
    given_item, given_remote, prompt = plugin[0]
    expected = {"type": "search", "depth": 2, "url": "https://example.org/a"}
    assert given_remote == given_item["remote"] == expected
    # The configuration itself does not change.
    assert item["remote"]["url_field"] == "link"
    with pytest.raises(ValueError, match="nobody to ask"):
        prompt("Agree?")
    materialise(item, values={"link": "https://example.org/a"})
    assert len(plugin) == 1


def test_plugin_address_is_checked(tmp_path, names, plugin):
    names[0]["example.org"] = ["10.0.0.1"]
    record = {"link": "https://example.org/a"}
    with pytest.raises(ValueError, match="private network"):
        materialise(_item(tmp_path, type="search"), values=record)
    with pytest.raises(ValueError, match="not listed"):
        materialise(_item(tmp_path, type="search", hosts=["a.org"]), values=record)
    assert plugin == []


def test_plugin_file_is_checked(tmp_path, names, plugin):
    names[0]["example.org"] = [PUBLIC]
    record = {"link": "https://example.org/a"}
    with pytest.raises(ValueError, match="not the kind"):
        materialise(_item(tmp_path, type="search"), values=record, check=_is_pdf)
    assert _files(tmp_path) == []
    # With no filename, the file may have been there already, so it is kept.
    item = _item(tmp_path, None, type="search")
    with pytest.raises(ValueError, match="not the kind"):
        materialise(item, values=record, check=_is_pdf)
    assert _files(tmp_path) == ["named.txt"]
    assert materialise(item, values=record, check=os.path.isfile)


def test_plugin_file_must_be_in_the_directory(tmp_path, names, plugin):
    names[0]["example.org"] = [PUBLIC]
    item = _item(tmp_path, type="search", answer=str(tmp_path / "other"))
    with pytest.raises(PathEscapeError):
        materialise(item, values={"link": "https://example.org/a"})


def test_unknown_type(tmp_path, names, plugin):
    names[0]["example.org"] = [PUBLIC]
    with pytest.raises(ValueError, match="Unknown remote.type"):
        materialise(
            _item(tmp_path, type="nothing"), values={"link": "https://example.org"}
        )


def test_plugin_keeps_its_own_settings(tmp_path, plugin):
    item = _item(tmp_path)
    item["remote"] = {"type": "search", "url": "x", "hosts": "mine", "limits": 3}
    materialise(item)
    assert plugin[0][1]["hosts"] == "mine"
