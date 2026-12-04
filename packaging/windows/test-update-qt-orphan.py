"""Exercise cautious cleanup of an orphaned packaged Qt helper."""
import ctypes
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
    with tempfile.TemporaryDirectory(prefix='iga-qt-orphan-', ignore_cleanup_errors=True) as scratch:
        root = Path(scratch)
        folder, install = root / 'profile', root / 'install'
        folder.mkdir()
        helper = make_helper(source_runtime, install / 'runtime' / 'packages' / 'PyQt6' / 'Qt6' / 'bin')
        decoy = make_helper(source_runtime, root / 'unrelated-qt')
        setup = folder / updates.WINDOWS_SETUP
        shutil.copyfile(Path(os.environ['SystemRoot']) / 'System32' / 'where.exe', setup)
        with setup.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        (folder / 'pending-update.json').write_text(json.dumps({
            'tag': updates.CURRENT, 'digest': digest, 'size': setup.stat().st_size,
        }))
        code = ("import subprocess,sys; p=subprocess.Popen([sys.argv[1],'-c',"
                "'import time; time.sleep(180)'],creationflags=subprocess.CREATE_NO_WINDOW,"
                "close_fds=True); print(p.pid,flush=True)")
        pid = int(subprocess.check_output([sys.executable, '-c', code, str(helper)], text=True).strip())
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        kernel.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        handle = kernel.OpenProcess(0x100001, False, pid)
        if not handle:
            raise OSError('Could not open the disposable orphan')
        unrelated = subprocess.Popen([str(decoy), '-c', 'import time; time.sleep(180)'],
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            print('Waiting for the disposable Qt orphan to reach the real 120-second threshold.', flush=True)
            time.sleep(124)
            if kernel.WaitForSingleObject(handle, 0) != 258 or unrelated.poll() is not None:
                raise AssertionError('A disposable helper exited before the check')
            subprocess.run([sys.executable, __file__, '--start', str(folder), str(install)], check=True)
            report, marker = folder / 'update-result.json', folder / 'applying-update'
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline and (not report.exists() or marker.exists()):
                time.sleep(0.2)
            result = json.loads(report.read_text(encoding='utf-8-sig'))
            if kernel.WaitForSingleObject(handle, 0) != 0:
                subprocess.run(['powershell', '-NoProfile', '-Command',
                    f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}'; "
                    "$parent = if ($p) { Get-CimInstance Win32_Process -Filter ('ProcessId = ' + $p.ParentProcessId) }; "
                    "$children = if ($p) { @(Get-CimInstance Win32_Process -Filter ('ParentProcessId = ' + $p.ProcessId)) }; "
                    "$gui = if ($p) { Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue }; "
                    "$p | Select-Object ProcessId,ParentProcessId,CreationDate,ExecutablePath,CommandLine | Format-List; "
                    "$parent | Select-Object ProcessId,CreationDate,ExecutablePath | Format-List; "
                    "'Children: ' + @($children).Count; 'Window: ' + $gui.MainWindowHandle"], check=False)
                raise AssertionError('The verified stale Qt helper was not closed: ' + repr(result))
            if unrelated.poll() is not None:
                raise AssertionError('An unrelated Qt helper was terminated')
            if not str(result.get('detail', '')).startswith('IGA_SETUP_EXIT_'):
                raise AssertionError('The updater did not reach the harmless setup: ' + repr(result))
            print('PASS: stale IGA Qt helper closed; unrelated Qt helper remained running', flush=True)
        finally:
            if kernel.WaitForSingleObject(handle, 0) == 258:
                kernel.TerminateProcess(handle, 1)
            kernel.CloseHandle(handle)
            if unrelated.poll() is None:
                unrelated.terminate()
            unrelated.wait(timeout=10)


if __name__ == '__main__':
    main()
