"""Brain access layer: the interface agents use, and its providers."""

from factory.brain.providers.filesystem import FilesystemBrainProvider

__all__ = ["FilesystemBrainProvider"]
