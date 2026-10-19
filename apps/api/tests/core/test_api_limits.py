"""Global per-IP request cap, and the ClamAV client that scans resume uploads."""

import socket
import struct
import threading

import pytest

from app.core.config import get_settings
from app.core.limits import api_limiter
from app.modules.candidates import resumes
from app.modules.integrations.virus_scan import (
    ClamdScanner,
    ScanError,
    ScannerNotConfiguredError,
    ThreatFoundError,
    get_scanner,
    scanner_configured,
)
from tests.modules.candidates.helpers import docx_bytes, parsed_resume, resume_text, upload
from tests.support import API, signup


def test_requests_past_the_per_minute_cap_get_429(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_rate_limit_per_minute", 3)
    api_limiter.reset()

    statuses = [client.get(f"{API}/health").status_code for _ in range(4)]

    assert 429 not in statuses[:3]
    assert statuses[3] == 429


def test_the_429_names_the_retry_window(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_rate_limit_per_minute", 1)
    api_limiter.reset()
    client.get(f"{API}/health")

    response = client.get(f"{API}/health")

    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_webhooks_are_not_capped(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_rate_limit_per_minute", 1)
    api_limiter.reset()

    statuses = [client.post(f"{API}/billing/webhook", content=b"{}").status_code for _ in range(3)]

    assert 429 not in statuses


def _fake_clamd(reply: bytes) -> tuple[int, list[bytes]]:
    """A one-shot clamd: reads an INSTREAM request, answers `reply`, and records the chunks."""
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]
    received: list[bytes] = []

    def serve() -> None:
        conn, _ = server.accept()
        with conn, server:
            assert conn.recv(10) == b"zINSTREAM\0"
            while True:
                (size,) = struct.unpack(">I", _exact(conn, 4))
                if size == 0:
                    break
                received.append(_exact(conn, size))
            conn.sendall(reply)

    threading.Thread(target=serve, daemon=True).start()
    return port, received


def _exact(conn: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        data += conn.recv(size - len(data))
    return data


def test_a_clean_file_is_sent_in_chunks_and_passes():
    port, received = _fake_clamd(b"stream: OK\0")
    payload = b"x" * (150 * 1024)

    ClamdScanner("127.0.0.1", port, timeout=5).scan(payload)

    assert b"".join(received) == payload
    assert len(received) == 3  # 64 KB chunks


def test_a_detected_signature_is_reported():
    port, _ = _fake_clamd(b"stream: Eicar-Test-Signature FOUND\0")

    with pytest.raises(ThreatFoundError) as found:
        ClamdScanner("127.0.0.1", port, timeout=5).scan(b"X5O!P%@AP")

    assert found.value.signature == "Eicar-Test-Signature"


def test_an_unreachable_scanner_is_an_error_not_a_pass():
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.close()

    with pytest.raises(ScanError):
        ClamdScanner("127.0.0.1", port, timeout=2).scan(b"data")


def test_in_development_uploads_pass_unscanned_without_a_scanner(monkeypatch):
    monkeypatch.setattr(get_settings(), "clamav_host", None)
    monkeypatch.setattr(get_settings(), "environment", "development")

    get_scanner().scan(b"anything")
    assert scanner_configured() is False


def test_outside_development_uploads_are_refused_without_a_scanner(monkeypatch):
    monkeypatch.setattr(get_settings(), "clamav_host", None)
    monkeypatch.setattr(get_settings(), "environment", "production")

    with pytest.raises(ScannerNotConfiguredError, match="CLAMAV_HOST"):
        get_scanner()


@pytest.mark.parametrize("environment", ["development", "production"])
def test_a_resume_upload_without_a_scanner_passes_only_in_development(
    client, monkeypatch, environment
):
    owner = signup(client)
    # The autouse fixture stubs the scanner for other upload tests; this one needs the real check.
    monkeypatch.setattr(resumes, "get_scanner", get_scanner)
    monkeypatch.setattr(get_settings(), "clamav_host", None)
    monkeypatch.setattr(get_settings(), "environment", environment)

    result = upload(client, owner, ("jane.docx", docx_bytes(resume_text(parsed_resume())))).json()

    if environment == "development":
        assert result["rejected"] == []
        assert len(result["resumes"]) == 1
    else:
        assert result["resumes"] == []
        assert [r["filename"] for r in result["rejected"]] == ["jane.docx"]
        assert "CLAMAV_HOST" in result["rejected"][0]["reason"]


def test_the_upload_page_is_told_when_the_scanner_is_off(client, monkeypatch):
    owner = signup(client)
    monkeypatch.setattr(get_settings(), "clamav_host", None)
    assert client.get(f"{API}/resumes/scanner", headers=owner.headers).json() == {"enabled": False}

    monkeypatch.setattr(get_settings(), "clamav_host", "clamd.internal")
    assert client.get(f"{API}/resumes/scanner", headers=owner.headers).json() == {"enabled": True}


def _scope(xff: str | None, peer: str = "10.0.0.9") -> dict:
    headers = [] if xff is None else [(b"x-forwarded-for", xff.encode())]
    return {"headers": headers, "client": (peer, 1234)}


def test_the_client_is_the_entry_the_edge_proxy_appended(monkeypatch):
    from app.core.limits import client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)

    assert client_ip(_scope("203.0.113.7")) == "203.0.113.7"
    # Two proxies: the rightmost entry is the one the nearest proxy appended (one hop).
    assert client_ip(_scope("203.0.113.7, 10.1.1.1")) == "10.1.1.1"


def test_a_spoofed_leading_entry_is_ignored(monkeypatch):
    from app.core.limits import client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)

    # The client sent "6.6.6.6"; the edge appended the address it really connected from.
    assert client_ip(_scope("6.6.6.6, 203.0.113.7")) == "203.0.113.7"


def test_without_the_header_the_socket_peer_is_used(monkeypatch):
    from app.core.limits import client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)

    assert client_ip(_scope(None, peer="192.0.2.5")) == "192.0.2.5"


def test_the_cap_separates_real_clients_and_ignores_spoofing(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_rate_limit_per_minute", 1)
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    api_limiter.reset()

    first = client.get(f"{API}/health", headers={"X-Forwarded-For": "198.51.100.1"})
    other_user = client.get(f"{API}/health", headers={"X-Forwarded-For": "198.51.100.2"})
    spoofed = client.get(
        f"{API}/health", headers={"X-Forwarded-For": "203.0.113.99, 198.51.100.1"}
    )

    assert first.status_code != 429
    assert other_user.status_code != 429
    assert spoofed.status_code == 429
