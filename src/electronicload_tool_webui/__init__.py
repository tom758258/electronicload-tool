"""Local browser adapter for Electronic Load Tool."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("electronicload-tool")
except PackageNotFoundError:
    __version__ = "unknown"
