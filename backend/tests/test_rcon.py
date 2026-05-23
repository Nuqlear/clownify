"""Source RCON client unit tests.

Drives the client against a fake socket so the protocol-level behavior
(sentinel handling, multi-packet response, post-sentinel drain) is
testable without standing up a real CS2 server. Empirical probes
against CS2 + matchzy 0.8.15 show the server sends exactly ONE echo
per EXECCOMMAND sentinel — there is no documented Valve "double
packet" behavior in CS2's RCON impl. What CAN leak into the next
``exec()`` is a late async log packet from the previous command
(``bot_add`` fires ClientPutInServer over a couple of ticks, so its
console output trails the cmd response). The client handles this
with a short post-sentinel drain window.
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

    Models CS2's empirically-observed behavior: one echo per
    EXECCOMMAND sentinel (no double-echo). Tests can additionally
    queue "trailing" packets that arrive AFTER the sentinel — used to
    simulate the late-log-packet leak that the drain swallows.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[int, int, int, str]] = []  # (size, id, type, body)
        self._rx_buf = bytearray()
        self._script: list = []
        self._trailing_for_next_sentinel: list[tuple[int, int, str]] = []
        self._timeout: float | None = None

    def queue_auth_ok(self) -> None:
        # CS2 sends an empty RESPONSE_VALUE before AUTH_RESPONSE.
        self._script.append(("auth_pre", None))
        self._script.append(("auth_ok", None))

    def queue_exec_response(self, body_chunks: list[str]) -> None:
        """Queue a server response for one exec(): N body chunks attributed
        to cmd_id, then one sentinel echo (matching CS2 behavior).
        """
        self._script.append(("exec", body_chunks))

    def queue_trailing_packet(self, pid: int, ptype: int, body: str) -> None:
        """Schedule a packet to arrive AFTER the next sentinel echo —
        simulates a late async log packet that the drain should swallow.
        """
        self._trailing_for_next_sentinel.append((pid, ptype, body))

    def settimeout(self, t: float | None) -> None:
        self._timeout = t

    def gettimeout(self) -> float | None:
        return self._timeout

    def sendall(self, packet: bytes) -> None:
        size, pid, ptype = struct.unpack("<iii", packet[:12])
        body = packet[12:].rstrip(b"\x00").decode("utf-8", errors="replace")
        self.sent.append((size, pid, ptype, body))

        if ptype == SERVERDATA_AUTH:
            if self._script and self._script[0][0] == "auth_pre":
                self._script.pop(0)
                self._rx_buf.extend(self._build_packet(0, SERVERDATA_RESPONSE_VALUE, ""))
            if self._script and self._script[0][0] == "auth_ok":
                self._script.pop(0)
                self._rx_buf.extend(self._build_packet(pid, SERVERDATA_AUTH_RESPONSE, ""))
        elif ptype == SERVERDATA_EXECCOMMAND:
            # exec() sends two EXECCOMMAND packets: first the real command,
            # then an empty sentinel. We track them by script state.
            if self._script and self._script[0][0] == "exec":
                _, chunks = self._script[0]
                for chunk in chunks:
                    self._rx_buf.extend(
                        self._build_packet(pid, SERVERDATA_RESPONSE_VALUE, chunk)
                    )
                self._script[0] = ("sentinel_pending", None)
            elif self._script and self._script[0][0] == "sentinel_pending":
                self._script.pop(0)
                self._rx_buf.extend(
                    self._build_packet(pid, SERVERDATA_RESPONSE_VALUE, "")
                )
                # Any test-queued trailing packets land after the sentinel.
                for tpid, tptype, tbody in self._trailing_for_next_sentinel:
                    self._rx_buf.extend(self._build_packet(tpid, tptype, tbody))
                self._trailing_for_next_sentinel = []
            else:
                raise AssertionError(
                    "fake socket received an unexpected EXECCOMMAND with no scripted response"
                )
        else:
            raise AssertionError(f"unexpected client packet type {ptype}")

    def recv(self, n: int) -> bytes:
        if not self._rx_buf:
            # Empty buffer + caller has set a (short) timeout: emulate
            # socket timeout. This is what the drain loop hits when
            # there are no trailing packets.
            if self._timeout is not None and self._timeout < 1.0:
                raise TimeoutError("fake socket: no data within timeout")
            raise BlockingIOError("fake socket: no data (no timeout set)")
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
        lambda addr, timeout: fake,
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


def test_back_to_back_execs_stay_in_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rapid-fire 15 execs in a row return their own responses cleanly.

    Pre-fix smoke: with the bot-add use case (14+ sequential commands on
    one connection), id tracking must stay coherent across every call.
    """
    c, fake = _make_client_with_fake(monkeypatch)
    for i in range(15):
        fake.queue_exec_response([f"reply-{i}"])

    for i in range(15):
        out = c.exec(f"cmd-{i}")
        assert out == f"reply-{i}", f"exec #{i} returned {out!r}"


def test_post_sentinel_drain_swallows_late_log_packet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: a packet emitted by the server AFTER the sentinel echo —
    e.g. ``bot_add``'s ClientPutInServer log firing a tick or two after the
    cmd response — would otherwise leak into the next exec() and trip the
    id check ("unexpected packet id 13 (expected 14)" was the original
    field report). The post-sentinel drain catches it.
    """
    c, fake = _make_client_with_fake(monkeypatch)

    # First exec gets a normal response + a late trailing packet tagged
    # with the prior cmd_id (a "ClientPutInServer" log echo).
    fake.queue_exec_response(["main response"])
    # The trailing packet's id must match what the FIRST exec's cmd send
    # used. With the auth packet consuming pid=1, the first exec uses
    # cmd_id=2 / sentinel_id=3. The drain doesn't verify ids — it just
    # eats anything queued — but using cmd_id=2 makes the simulation
    # match real-CS2 behavior.
    fake.queue_trailing_packet(2, SERVERDATA_RESPONSE_VALUE, "late log line")

    out1 = c.exec("first")
    assert out1 == "main response"

    # Second exec must succeed without seeing the trailing packet from #1.
    fake.queue_exec_response(["second response"])
    out2 = c.exec("second")
    assert out2 == "second response"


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
