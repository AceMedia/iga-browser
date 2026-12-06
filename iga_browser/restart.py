"""Restart the same IGA installation after the previous browser exits."""
import os
from pathlib import Path
import subprocess
import sys
import time


PARENT_ENV = "IGA_SETTINGS_RESTART_PID"
EXTENSIONS_ENV = "IGA_RESTART_OPEN_EXTENSIONS"


def command():
    executable = Path(sys.executable)
    launcher = executable.parent.parent / "IGA.exe"
    if sys.platform == "win32" and launcher.is_file():
        return [str(launcher)]
    if getattr(sys, "frozen", False):
        return [str(executable)]
    return [str(executable), "-m", "iga_browser"]


def launch(*, open_extensions=False):
    environment = {**os.environ, PARENT_ENV: str(os.getpid())}
    environment.pop("IGA_UPDATE_RESTART_TAG", None)
    environment.pop(EXTENSIONS_ENV, None)
    if open_extensions:
        environment[EXTENSIONS_ENV] = "1"
    if getattr(sys, "frozen", False):
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(command(), env=environment)


def previous_process():
    value = os.environ.pop(PARENT_ENV, "")
    if value.isascii() and value.isdecimal() and len(value) <= 10:
        pid = int(value)
        if 0 < pid <= 0xFFFFFFFF:
            return pid
    return 0


def wait_for_exit(pid, timeout=45):
    if pid <= 0 or pid == os.getpid():
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() == 87  # ERROR_INVALID_PARAMETER: the PID is gone
        try:
            return kernel.WaitForSingleObject(handle, int(timeout * 1000)) == 0
        finally:
            kernel.CloseHandle(handle)

    deadline = time.monotonic() + timeout
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except (OSError, OverflowError):
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
