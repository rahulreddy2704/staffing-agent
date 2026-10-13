"""Scan uploaded files for malware before they are stored or parsed.

ClamAV's clamd speaks a small TCP protocol: `zINSTREAM\\0`, then length-prefixed chunks, then a
zero-length chunk; it answers `stream: OK` or `stream: <name> FOUND`. Without CLAMAV_HOST no
scanner is configured and uploads pass unscanned, which is the development default. Production
sets it (the compose file runs a clamd sidecar).
"""

import socket
import struct
from typing import Protocol

from app.core.config import get_settings

CHUNK_BYTES = 64 * 1024


class ScanError(Exception):
    """The scanner could not give a verdict. Callers refuse the file: unscanned is not safe."""


class ThreatFoundError(Exception):
    def __init__(self, signature: str) -> None:
        super().__init__(signature)
        self.signature = signature


class Scanner(Protocol):
    def scan(self, data: bytes) -> None:
        """Return normally when clean; raise ThreatFoundError or ScanError otherwise."""


class ClamdScanner:
    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def scan(self, data: bytes) -> None:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(b"zINSTREAM\0")
                for start in range(0, len(data), CHUNK_BYTES):
                    chunk = data[start : start + CHUNK_BYTES]
                    sock.sendall(struct.pack(">I", len(chunk)) + chunk)
                sock.sendall(struct.pack(">I", 0))
                reply = _read_reply(sock)
        except OSError as exc:
            raise ScanError("virus scanner unreachable") from exc
        if reply.endswith("OK"):
            return
        if reply.endswith("FOUND"):
            raise ThreatFoundError(reply.removeprefix("stream: ").removesuffix(" FOUND"))
        raise ScanError(f"unexpected scanner reply: {reply[:80]!r}")


def _read_reply(sock: socket.socket) -> str:
    buffer = b""
    while not buffer.endswith(b"\0"):
        part = sock.recv(256)
        if not part:
            raise ScanError("scanner closed the connection")
        buffer += part
        if len(buffer) > 4096:
            raise ScanError("scanner reply too long")
    return buffer.rstrip(b"\0").decode(errors="replace").strip()


class _NoScanner:
    def scan(self, data: bytes) -> None:
        return None


def get_scanner() -> Scanner:
    settings = get_settings()
    if not settings.clamav_host:
        return _NoScanner()
    return ClamdScanner(settings.clamav_host, settings.clamav_port, settings.clamav_timeout_seconds)
