"""Exercise a blocked in-place update in the disposable Windows CI installation."""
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
        return
    folder, install, source = map(Path, sys.argv[1:4])
    expected_baseline = sys.argv[4]
    setup = folder / updates.WINDOWS_SETUP
    shutil.copyfile(source, setup)
    with setup.open('rb') as data:
        digest = hashlib.file_digest(data, 'sha256').hexdigest()
    (folder / 'pending-update.json').write_text(json.dumps({
        'tag': updates.CURRENT, 'digest': digest, 'size': setup.stat().st_size,
    }))
    blocker = subprocess.Popen([str(install / 'runtime' / 'pythonw.exe'), '-c',
                                'import time; time.sleep(90)'], creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        time.sleep(0.5)
        if blocker.poll() is not None:
            raise RuntimeError('The blocker fixture exited early')
        subprocess.run([sys.executable, __file__, '--start', str(folder), str(install)], check=True)
        report, marker = folder / 'update-result.json', folder / 'applying-update'
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and (not report.exists() or marker.exists()):
            time.sleep(0.2)
        result = json.loads(report.read_text(encoding='utf-8-sig'))
        if result.get('ok') or result.get('detail') != 'IGA_OTHER_INSTANCES':
            raise AssertionError('The other running IGA process was not identified')
        if not setup.exists() or not (folder / 'pending-update.json').exists():
            raise AssertionError('The verified update was not retained for retry')
        installed = subprocess.check_output([str(install / 'runtime' / 'python.exe'), '-c',
            'from iga_browser.updates import CURRENT; print(CURRENT)'], text=True).strip()
        if installed != expected_baseline:
            raise AssertionError(f'Blocked update expected {expected_baseline}, found {installed}')
        report.unlink()
    finally:
        blocker.terminate()
        blocker.wait(timeout=10)
    print('PASS: an open IGA process blocks setup and the verified update remains ready')


if __name__ == '__main__':
    main()
