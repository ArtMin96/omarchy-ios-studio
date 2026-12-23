"""Where a call is heard: the two words of `sound`, in the protocol and in the saved settings. A module of their own,
so that the helper's `calls` commands (settings.py) don't load the listener's model for two words."""
from __future__ import annotations

COMPUTER, IPHONE = "computer", "iphone"
