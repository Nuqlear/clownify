"""Highlight presentation helpers.

The browser is what actually launches CS2 — the server's job is just to
produce the correctly-escaped ``steam://`` URI that the link's ``href``
points at. Clicking the link hands off to the user's local Steam client;
the server never sees the click.
"""

from __future__ import annotations

import shlex
from urllib.parse import quote


def build_play_demo_uri(demo_path: str, tick: int) -> str:
    """Construct ``steam://rungameid/730//+playdemo "<path>" +demo_goto <tick>``.

    Steam parses the URL fragment after ``730//`` as a Source-style command
    line. We percent-escape it on top of shell-quoting the path so that
    paths containing spaces, quotes, or unicode survive both the URL
    transport AND Steam's commandline parser.
    """
    quoted_path = shlex.quote(demo_path)
    cmd = f'+playdemo {quoted_path} +demo_goto {tick}'
    # quote() with no safe-set escapes everything except unreserved chars,
    # which is what Steam's URI handler wants here.
    return f"steam://rungameid/730//{quote(cmd, safe='')}"


__all__ = ["build_play_demo_uri"]
