"""Source RCON client unit tests.

Drives the client against a fake socket so the protocol-level behavior
(packet ordering, sentinel handling, multi-packet drain) is testable
without standing up a real CS2 server. The regression that motivated
this file: when ``exec()`` is called back-to-back, the server emits a
two-packet response for our SERVERDATA_RESPONSE_VALUE sentinel — an
empty echo and an "invalid request" marker. An older impl read only
the first echo and left the marker in the socket buffer, causing the
next ``exec()`` to fail with ``"unexpected packet id N (expected
N+2)"``. This test reproduces the back-to-back pattern + asserts the
drain works.
"""

from __future__ import annotations

import struct

import pytest

from app.inhouse.rcon import (
    SERVERDATA_AUTH,
    SERVERDATA_AUTH_RESPONSE,
    SERVERDATA_EXECCOMMAND,
    SERVERDATA_RESPONSE_VALUE,
    RconClient,
    RconError,
)


class FakeSocket:
    """In-memory replacement for a CS2 server socket.

    ``script`` is a list of (kind, payload) pairs describing what the
    server will produce in response to each successive client send. For
    auth: one (auth_response, id). For exec: any number of
    (response_value, body) packets attributed to the cmd_id, then TWO
    (response_value, body) packets attributed to the sentinel_id —
    matching Valve's documented double-packet trick. The fake tracks
    the IDs the client used and substitutes them into the responses so
    the test doesn't have to predict the client's id counter.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[int, int, str]] = []  # (size, id, type, body)
        self._rx_buf = bytearray()
        self._script: list = []

    def queue_auth_ok(self) -> None:
        # CS2 sends an empty RESPONSE_VALUE before AUTH_RESPONSE.
        self._script.append(("auth_pre", None))
        self._script.append(("auth_ok", None))

    def queue_exec_response(self, body_chunks: list[str]) -> None:
        """Queue a server response for one exec(): N body chunks attributed
        to cmd_id, then two sentinel echoes (empty + invalid-request marker).
        """
        self._script.append(("exec", body_chunks))

    def sendall(self, packet: bytes) -> None:
        size, pid, ptype = struct.unpack("<iii", packet[:12])
        body = packet[12:].rstrip(b"\x00").decode("utf-8", errors="replace")
        self.sent.append((size, pid, ptype, body))  # type: ignore[arg-type]

        # Drive the script forward based on what the client just sent.
        if ptype == SERVERDATA_AUTH:
            # AUTH command — emit the queued auth packets.
            if self._script and self._script[0][0] == "auth_pre":
                self._script.pop(0)
                self._rx_buf.extend(self._build_packet(0, SERVERDATA_RESPONSE_VALUE, ""))
            if self._script and self._script[0][0] == "auth_ok":
                self._script.pop(0)
                self._rx_buf.extend(self._build_packet(pid, SERVERDATA_AUTH_RESPONSE, ""))
        elif ptype == SERVERDATA_EXECCOMMAND:
            # First send of a pair (the actual command). Buffer its body
            # response; sentinel echoes come on the next sendall.
            if self._script and self._script[0][0] == "exec":
                _, chunks = self._script[0]
                for chunk in chunks:
                    self._rx_buf.extend(
                        self._build_packet(pid, SERVERDATA_RESPONSE_VALUE, chunk)
                    )
                # Stash the cmd_id so we know to emit sentinel echoes on the
                # *next* sendall (the sentinel packet itself).
                self._script[0] = ("sentinel_pending", None)
            else:
                raise AssertionError(
                    "fake socket received an unexpected EXECCOMMAND with no scripted response"
                )
        elif ptype == SERVERDATA_RESPONSE_VALUE:
            # The sentinel send. Emit the canonical two-packet response.
            if self._script and self._script[0][0] == "sentinel_pending":
                self._script.pop(0)
                self._rx_buf.extend(
                    self._build_packet(pid, SERVERDATA_RESPONSE_VALUE, "")
                )
                # The "invalid request" marker: per Valve docs the second
                # echo carries body bytes 0x00 0x01 0x00 0x00. The exact
                # body content doesn't matter to the client — only the id.
                self._rx_buf.extend(
                    self._build_packet(pid, SERVERDATA_RESPONSE_VALUE, "\x00\x01")
                )
            else:
                raise AssertionError(
                    "fake socket received a sentinel with no pending exec to drain"
                )
        else:
            raise AssertionError(f"unexpected client packet type {ptype}")

    def recv(self, n: int) -> bytes:
        out = bytes(self._rx_buf[:n])
        del self._rx_buf[: len(out)]
        return out

    def close(self) -> None:  # noqa: D401
        pass

    @staticmethod
    def _build_packet(pid: int, ptype: int, body: str) -> bytes:
        body_bytes = body.encode("utf-8") + b"\x00\x00"
        size = 4 + 4 + len(body_bytes)
        return struct.pack("<iii", size, pid, ptype) + body_bytes


def _make_client_with_fake(monkeypatch: pytest.MonkeyPatch) -> tuple[RconClient, FakeSocket]:
    """Build an RconClient whose socket is a pre-scripted FakeSocket."""
    fake = FakeSocket()
    fake.queue_auth_ok()
    monkeypatch.setattr(
        "app.inhouse.rcon.socket.create_connection",
        lambda addr, timeout: fake,  # type: ignore[arg-type]
    )
    c = RconClient("host", 27015, "pw")
    c.connect()
    return c, fake


def test_exec_returns_concatenated_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """Single exec with a one-chunk body returns the body verbatim."""
    c, fake = _make_client_with_fake(monkeypatch)
    fake.queue_exec_response(["hello world"])

    out = c.exec("echo hello world")

    assert out == "hello world"


def test_exec_concatenates_multi_chunk_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """A response split across multiple RESPONSE_VALUE packets is joined."""
    c, fake = _make_client_with_fake(monkeypatch)
    fake.queue_exec_response(["chunk-1 ", "chunk-2 ", "chunk-3"])

    out = c.exec("status")

    assert out == "chunk-1 chunk-2 chunk-3"


def test_back_to_back_execs_drain_sentinel_echoes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: server emits TWO packets for the RESPONSE_VALUE sentinel
    (empty echo + invalid-request marker). An older impl only consumed the
    first one and the second leaked into the next exec(), failing with
    "unexpected packet id N (expected N+2)". This test rapid-fires 15
    execs to verify the second echo is correctly drained each time.
    """
    c, fake = _make_client_with_fake(monkeypatch)
    for i in range(15):
        fake.queue_exec_response([f"reply-{i}"])

    for i in range(15):
        out = c.exec(f"cmd-{i}")
        assert out == f"reply-{i}", f"exec #{i} returned {out!r}"


def test_exec_raises_on_unexpected_packet_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sanity: if the server sends a body packet whose id matches NEITHER
    the cmd nor the sentinel, the client raises RconError. Anything else
    would mask a real protocol break."""
    c, fake = _make_client_with_fake(monkeypatch)

    # Manually inject a rogue packet into the rx buffer before the real
    # response — emulates a server bug or shared-socket interference.
    rogue = FakeSocket._build_packet(9999, SERVERDATA_RESPONSE_VALUE, "rogue")
    fake._rx_buf.extend(rogue)
    fake.queue_exec_response(["legit"])

    with pytest.raises(RconError, match="unexpected packet id"):
        c.exec("anything")
