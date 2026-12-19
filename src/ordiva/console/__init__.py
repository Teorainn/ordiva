"""Interactive console for exploring an Ordiva world.

``session`` is presentation-neutral and importable without NiceGUI.  The
NiceGUI page lives in ``app`` and is imported only when the GUI is launched.
"""

from .session import DEFAULT_PRESET, PRESET_ORDER, PRESETS, WorldSession

__all__ = ["DEFAULT_PRESET", "PRESET_ORDER", "PRESETS", "WorldSession"]
