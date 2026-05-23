"""Minimal synchronous Source RCON client.

Used from ``app/inhouse/server_lifecycle.py`` to push
``matchzy_loadmatch_url`` to the cs2-server, and from
``app/services/inhouse_service.py`` for an admin-cancel abandon. We
deliberately use stdlib ``socket`` (not an aiohttp / asyncio wrapper) —
the calls are short, called from a worker thread via ``anyio.to_thread``,
and adding a dependency for a 50-line protocol would be overkill.

Protocol summary (Source RCON, Valve):

    int32 packet_size       (everything after this field, excluding self)
    int32 id                (arbitrary; echoed by server)
    int32 type              (SERVERDATA_AUTH=3, SERVERDATA_EXECCOMMAND=2,
                             SERVERDATA_RESPONSE_VALUE=0,
                             SERVERDATA_AUTH_RESPONSE=2)
    string body             (null-terminated ASCII)
    string empty            (null-terminated empty string padding)

Reference: https://developer.valvesoftware.com/wiki/Source_RCON_Protocol
"""

from __future__ import annotations

import socket
import struct
from types import TracebackType
from typing import Self


SERVERDATA_AUTH = 3
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_RESPONSE_VALUE = 0

DEFAULT_TIMEOUT_SECONDS = 5.0


class RconError(Exception):
    """RCON-level error (auth failure, protocol-malformed response, etc)."""


class RconClient:
    """Synchronous RCON client. Open with ``with RconClient(...) as c:``.

    Not safe for concurrent use — one client per (caller, command).
    """

    def __init__(self, host: str, port: int, password: str, *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._host = host
        self._port = port
        self._password = password
        self._timeout = timeout
        self._sock: socket.socket | None = None
        self._next_id = 1

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def connect(self) -> None:
        if self._sock is not None:
            return
        s = socket.create_connection((self._host, self._port), timeout=self._timeout)
        self._sock = s
        try:
            auth_id = self._send_packet(SERVERDATA_AUTH, self._password)
            resp_id, resp_type, _resp_body = self._recv_packet()
            # CS2 may send an empty SERVERDATA_RESPONSE_VALUE before the
            # AUTH_RESPONSE — drain one extra packet if so.
            if resp_type == SERVERDATA_RESPONSE_VALUE:
                resp_id, resp_type, _ = self._recv_packet()
            if resp_type != SERVERDATA_AUTH_RESPONSE:
                raise RconError(f"unexpected auth response type {resp_type}")
            if resp_id == -1 or resp_id != auth_id:
                raise RconError("rcon auth failed")
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def exec(self, command: str) -> str:
        """Send a command and return the concatenated response body."""
        if self._sock is None:
            raise RconError("not connected")
        cmd_id = self._send_packet(SERVERDATA_EXECCOMMAND, command)
        # Some commands return multi-packet responses; we use the classic
        # "send an empty trailing exec and read until we see its echo"
        # technique to bound the read loop without a per-command timeout.
        sentinel_id = self._send_packet(SERVERDATA_EXECCOMMAND, "")
        out: list[str] = []
        while True:
            pkt_id, pkt_type, pkt_body = self._recv_packet()
            if pkt_id == sentinel_id:
                break
            if pkt_id != cmd_id:
                # Out-of-order or unsolicited packet — surface for debugging.
                raise RconError(f"unexpected packet id {pkt_id} (expected {cmd_id})")
            if pkt_type != SERVERDATA_RESPONSE_VALUE:
                raise RconError(f"unexpected packet type {pkt_type}")
            out.append(pkt_body)
        return "".join(out)

    def _send_packet(self, ptype: int, body: str) -> int:
        if self._sock is None:
            raise RconError("not connected")
        pid = self._next_id
        self._next_id += 1
        body_bytes = body.encode("utf-8") + b"\x00\x00"  # body NUL + trailing empty NUL
        size = 4 + 4 + len(body_bytes)  # id + type + body
        packet = struct.pack("<iii", size, pid, ptype) + body_bytes
        self._sock.sendall(packet)
        return pid

    def _recv_packet(self) -> tuple[int, int, str]:
        size_bytes = self._recv_exact(4)
        (size,) = struct.unpack("<i", size_bytes)
        if size < 10:
            raise RconError(f"packet too small: {size}")
        payload = self._recv_exact(size)
        pid, ptype = struct.unpack("<ii", payload[:8])
        body = payload[8:].rstrip(b"\x00").decode("utf-8", errors="replace")
        return pid, ptype, body

    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        buf = bytearray()
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf))
            if not chunk:
                raise RconError("rcon connection closed")
            buf.extend(chunk)
        return bytes(buf)


__all__ = ["RconClient", "RconError", "DEFAULT_TIMEOUT_SECONDS"]
