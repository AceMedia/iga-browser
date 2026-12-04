"""Exercise an update whose initiating process does not exit in time."""
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from iga_browser import updates


def main():
    if sys.argv[1] == '--start':
        folder, install = map(Path, sys.argv[2:4])
        data = json.loads((folder / 'pending-update.json').read_text())
        sys.executable = str(install / 'runtime' / 'pythonw.exe')
        updates.start_install(folder, (data['tag'], data['digest'], data['size']), relaunch=False)
        time.sleep(75)
        return
    folder, install, source = map(Path, sys.argv[1:4])
    setup = folder / updates.WINDOWS_SETUP
    shutil.copyfile(source, setup)
    with setup.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (folder / 'pending-update.json').write_text(json.dumps({
        'tag': updates.CURRENT, 'digest': digest, 'size': setup.stat().st_size,
    }))
    child = subprocess.Popen([sys.executable, __file__, '--start', str(folder), str(install)])
    try:
        report, marker = folder / 'update-result.json', folder / 'applying-update'
        deadline = time.monotonic() + 65
        while time.monotonic() < deadline and (not report.exists() or marker.exists()):
            if child.poll() is not None:
                raise AssertionError('Initiating process exited before the timeout')
            time.sleep(0.2)
        result = json.loads(report.read_text(encoding='utf-8-sig'))
        if result.get('ok') or result.get('detail') != 'IGA_BROWSER_EXIT_TIMEOUT':
            raise AssertionError('The stuck browser was not identified: ' + repr(result))
        if not setup.exists() or not (folder / 'pending-update.json').exists():
            raise AssertionError('The verified update was not retained for retry')
        report.unlink()
        print('PASS: an initiating process that remains open is reported and setup is retained')
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=10)


if __name__ == '__main__':
    main()
