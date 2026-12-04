"""Check the production stale-session rule using only a disposable runtime."""
import ctypes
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
    setup = folder / updates.WINDOWS_SETUP
    shutil.copyfile(source, setup)
    with setup.open('rb') as data:
        digest = hashlib.file_digest(data, 'sha256').hexdigest()
    (folder / 'pending-update.json').write_text(json.dumps({
        'tag': updates.CURRENT, 'digest': digest, 'size': setup.stat().st_size,
    }))
    code = ("import subprocess,sys; p=subprocess.Popen([sys.argv[1],'-c',"
            "'import time; time.sleep(180)','--tor'],creationflags=subprocess.CREATE_NO_WINDOW,"
            "close_fds=True); print(p.pid,flush=True)")
    pid = int(subprocess.check_output([sys.executable, '-c', code,
        str(install / 'runtime' / 'pythonw.exe')], text=True).strip())
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    kernel.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(0x100001, False, pid)
    if not handle:
        raise OSError('Could not open the fixture process')
    try:
        print('Waiting for the disposable orphan to reach the real 120-second threshold.', flush=True)
        time.sleep(124)
        if kernel.WaitForSingleObject(handle, 0) != 258:
            raise AssertionError('The orphan fixture exited before the update')
        subprocess.run([sys.executable, __file__, '--start', str(folder), str(install)], check=True)
        report, marker = folder / 'update-result.json', folder / 'applying-update'
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and (not report.exists() or marker.exists()):
            time.sleep(0.2)
        result = json.loads(report.read_text(encoding='utf-8-sig'))
        if kernel.WaitForSingleObject(handle, 0) != 0:
            raise AssertionError('The verified stale Tor fixture was not closed: ' + repr(result))
        if not str(result.get('detail', '')).startswith('IGA_SETUP_EXIT_'):
            raise AssertionError('The helper did not reach the harmless mock setup: ' + repr(result))
        if not setup.exists() or not (folder / 'pending-update.json').exists():
            raise AssertionError('A failed setup discarded the verified download')
        report.unlink()
        print('PASS: stale windowless Tor fixture was closed and the update proceeded to setup', flush=True)
    finally:
        if kernel.WaitForSingleObject(handle, 0) == 258:
            kernel.TerminateProcess(handle, 1)
        kernel.CloseHandle(handle)


if __name__ == '__main__':
    main()
