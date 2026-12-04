"""Test the same managed-bundle code the desktop Settings modal uses."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from iga_browser import tor_browser, tor_install

with TemporaryDirectory(prefix="iga-managed-tor-ci-") as directory:
    root = Path(directory) / "tor"
    version, executable = tor_install.stage(root)
    assert tor_install.installed(root) == (version, executable)
    subprocess.run([executable, "--version"], env=tor_browser.daemon_environment(executable),
                   timeout=20, check=True)
    try:
        tor_install.stage(root)
    except FileExistsError:
        assert tor_install.installed(root) == (version, executable)
    else:
        raise AssertionError("The installed signed bundle was unexpectedly replaced")
    print(f"PASS: verified and launched managed Tor bundle {version} on {sys.platform}")
