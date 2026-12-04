"""Exercise packaged Qt helper detection without touching any real application."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from iga_browser import updates


def make_helper(source_runtime, directory):
    directory.mkdir(parents=True)
    for pattern in ('python*.dll', 'python*.zip', 'python*._pth', 'vcruntime*.dll'):
        for source in source_runtime.glob(pattern):
            shutil.copyfile(source, directory / source.name)
    executable = directory / 'QtWebEngineProcess.exe'
    shutil.copyfile(source_runtime / 'pythonw.exe', executable)
    return executable


def main():
    if sys.argv[1] == '--start':
        folder, install = map(Path, sys.argv[2:4])
        data = json.loads((folder / 'pending-update.json').read_text())
        sys.executable = str(install / 'runtime' / 'pythonw.exe')
        updates.start_install(folder, (data['tag'], data['digest'], data['size']), relaunch=False)
        return
    source_runtime = Path(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix='iga-qt-blocker-', ignore_cleanup_errors=True) as scratch:
        root = Path(scratch)
        folder, install = root / 'profile', root / 'install'
        folder.mkdir()
        runtime = install / 'runtime'
        qt_path = runtime / 'packages' / 'PyQt6' / 'Qt6' / 'bin'
        owned = make_helper(source_runtime, qt_path)
        decoy = make_helper(source_runtime, root / 'unrelated-qt')
        setup = folder / updates.WINDOWS_SETUP
        shutil.copyfile(Path(os.environ['SystemRoot']) / 'System32' / 'where.exe', setup)
        with setup.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        (folder / 'pending-update.json').write_text(json.dumps({
            'tag': updates.CURRENT, 'digest': digest, 'size': setup.stat().st_size,
        }))
        processes = [subprocess.Popen([str(exe), '-c', 'import time; time.sleep(90)'],
                                      creationflags=subprocess.CREATE_NO_WINDOW) for exe in (owned, decoy)]
        try:
            time.sleep(0.5)
            if any(process.poll() is not None for process in processes):
                raise AssertionError('A disposable Qt helper fixture exited early')
            report, marker = folder / 'update-result.json', folder / 'applying-update'

            def run_helper():
                subprocess.run([sys.executable, __file__, '--start', str(folder), str(install)], check=True)
                deadline = time.monotonic() + 40
                while time.monotonic() < deadline and (not report.exists() or marker.exists()):
                    time.sleep(0.2)
                result = json.loads(report.read_text(encoding='utf-8-sig'))
                report.unlink()
                return result

            blocked = run_helper()
            if blocked.get('detail') != 'IGA_OTHER_INSTANCES' or blocked.get('ok'):
                print('Expected Qt helper:', owned, flush=True)
                print('Resolved install path:', install.resolve(), flush=True)
                print('Updates module:', updates.__file__, flush=True)
                subprocess.run(['powershell', '-NoProfile', '-Command',
                    "Get-CimInstance Win32_Process -Filter \"Name = 'QtWebEngineProcess.exe'\" | Select-Object ProcessId,ExecutablePath,CommandLine | Format-List"], check=False)
                raise AssertionError('The IGA Qt helper was not identified: ' + repr(blocked))
            if any(process.poll() is not None for process in processes):
                raise AssertionError('An active helper was terminated')
            if not setup.exists() or not (folder / 'pending-update.json').exists():
                raise AssertionError('The blocked update did not remain staged')
            processes[0].terminate()
            processes[0].wait(timeout=10)
            result = run_helper()
            if not str(result.get('detail', '')).startswith('IGA_SETUP_EXIT_'):
                raise AssertionError('An unrelated Qt helper blocked setup: ' + repr(result))
            if processes[1].poll() is not None:
                raise AssertionError('The unrelated Qt helper was terminated')
            print('PASS: IGA Qt blocker identified; unrelated Qt helper left running')
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=10)


if __name__ == '__main__':
    main()
