from pathlib import Path
from PyQt6.QtCore import QLibraryInfo

versions = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.LibrariesPath)) / 'QtWebEngineCore.framework' / 'Versions'
for item in sorted(versions.iterdir()):
    print(item.name, 'symlink' if item.is_symlink() else 'directory' if item.is_dir() else 'file',
          'contains helper:', (item / 'Helpers').exists(),
          'contains framework binary:', (item / 'QtWebEngineCore').exists())
