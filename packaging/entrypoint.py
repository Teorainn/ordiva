"""Entry point for the standalone Windows release executable."""

from __future__ import annotations

import sys

from ordiva.cli import main


def arguments(argv: list[str] | None = None) -> list[str]:
    """Return explicit CLI arguments, or the safe local-GUI defaults."""

    supplied = sys.argv[1:] if argv is None else list(argv)
    return supplied or ["gui", "--host", "127.0.0.1"]


def run(argv: list[str] | None = None) -> int:
    # Double-clicking the release EXE starts a loopback-only Host and opens the
    # browser. Explicit CLI arguments, including "gui" or "colony", pass
    # through unchanged. Loopback avoids an unnecessary LAN firewall prompt
    # for the local tutorial; LAN hosting remains available via "gui --host".
    return main(arguments(argv))


if __name__ == "__main__":
    raise SystemExit(run())
