"""Steam deep-link URI helper unit tests.

The helper has a small but tricky surface: shell-quoting an arbitrary
demo path, then percent-escaping the result so it survives both URL
transport and Steam's command-line parser. Sanity-check the round trip.
"""

from __future__ import annotations

from urllib.parse import unquote

from app.services.highlights import build_play_demo_uri


def test_basic_uri_shape() -> None:
    uri = build_play_demo_uri("/demos/match.dem", 12345)
    assert uri.startswith("steam://rungameid/730//")
    # Decode back and check the command structure.
    decoded = unquote(uri[len("steam://rungameid/730//") :])
    assert "+playdemo" in decoded
    assert "+demo_goto 12345" in decoded
    assert "/demos/match.dem" in decoded


def test_path_with_spaces_is_quoted() -> None:
    """A path containing a space must be quoted so Steam parses it as one arg."""
    uri = build_play_demo_uri("/var/lib/clownify demos/match.dem", 100)
    decoded = unquote(uri[len("steam://rungameid/730//") :])
    # shlex.quote wraps the path in single quotes when it has special chars.
    assert "'/var/lib/clownify demos/match.dem'" in decoded


def test_path_with_quote_is_escaped() -> None:
    """A path with an embedded apostrophe survives shell quoting."""
    uri = build_play_demo_uri("/demos/ad'am/match.dem", 1)
    # Decoded form should not have an unescaped naked apostrophe in the path.
    decoded = unquote(uri[len("steam://rungameid/730//") :])
    # Path is quoted with the inner apostrophe split out the shlex way.
    assert "ad" in decoded and "am/match.dem" in decoded
    # No literal `+playdemo /demos/ad'am/match.dem` (would break parsing).
    assert "/demos/ad'am/match.dem" not in decoded.split(" +demo_goto")[0].replace(
        "'", "X"
    ).replace("X", "'", 1)


def test_zero_tick_is_valid() -> None:
    uri = build_play_demo_uri("/d.dem", 0)
    assert "+demo_goto 0" in unquote(uri)


def test_url_reserved_chars_in_path_are_percent_encoded() -> None:
    """Special URL chars ('?', '&', '#', '/') in the path must be percent-encoded."""
    uri = build_play_demo_uri("/demos/match?id=1#x.dem", 5)
    # The literal '?' and '#' must NOT appear unescaped in the URI body —
    # they'd terminate the URL path otherwise.
    body = uri[len("steam://rungameid/730//") :]
    assert "?" not in body
    assert "#" not in body
