"""Ordiva v1.2: a persistent T1–T4 strategy world.

The package intentionally sits beside the older ``sim`` Credit Colony.  Both use
the same deterministic core ideas, while this package is the primary product
described by ``ordiva-prompt-v1.2.md``.
"""

from .engine import WorldEngine, create_world, load_world, save_world

__all__ = ["WorldEngine", "create_world", "load_world", "save_world"]
