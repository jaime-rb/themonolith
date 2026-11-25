"""Runtime adapters.

An adapter translates the common contract to one framework. They are imported
here so `runtime.py` has one place to look; a real adapter added later registers
itself in the same mapping.
"""

from factory.agents.adapters.base import BaseAdapter
from factory.agents.adapters.mock import MockAdapter

__all__ = ["BaseAdapter", "MockAdapter"]
