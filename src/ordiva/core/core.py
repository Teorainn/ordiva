"""Compatibility package marker.

The experimental kernel lives in :mod:`ordiva.kernel`.  This module is kept
only so the original package layout remains importable.
"""

from ordiva.kernel import Runtime, build_runtime

__all__ = ["Runtime", "build_runtime"]
