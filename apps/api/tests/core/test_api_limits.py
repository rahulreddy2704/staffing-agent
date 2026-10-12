"""Global per-IP request cap, and the ClamAV client that scans resume uploads."""

import socket
import struct
import threading

import pytest

from app.core.config import get_settings
from app.core.limits import api_limiter
from app.modules.integrations.virus_scan import (
    ClamdScanner,
    ScanError,
    ThreatFoundError,
    get_scanner,
)
from tests.support import API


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


def test_without_a_scanner_configured_uploads_pass(monkeypatch):
    monkeypatch.setattr(get_settings(), "clamav_host", None)

    get_scanner().scan(b"anything")
