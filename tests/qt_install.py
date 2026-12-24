"""A browser fixture must leave the installed Qt as it found it: the macOS bundle is built from it afterwards."""
import importlib.util
from pathlib import Path


def webengine_framework():
    """What sits beside the Qt WebEngine framework's versions on macOS; empty elsewhere."""
    spec = importlib.util.find_spec("PyQt6")
    if spec is None or not spec.submodule_search_locations:
        return []
    versions = Path(list(spec.submodule_search_locations)[0]) / "Qt6" / "lib" / "QtWebEngineCore.framework" / "Versions"
    if not versions.is_dir():
        return []
    return sorted(f"{entry.name}{' -> ' + str(entry.readlink()) if entry.is_symlink() else ''}"
                  for entry in versions.iterdir())
