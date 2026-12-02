"""Optional bridge from the Windows app to a separately installed Linux IGA."""
import os
import sys
from pathlib import Path


def installed_distributions():
    """Read WSL 2 registrations without starting a distribution."""
    if sys.platform != "win32":
        return ()
    import winreg

    found = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Lxss") as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, i)) as distro:
                        name, _ = winreg.QueryValueEx(distro, "DistributionName")
                        version, _ = winreg.QueryValueEx(distro, "Version")
                        if version == 2 and isinstance(name, str) and name:
                            found.add(name)
                except OSError:
                    continue
    except OSError:
        return ()
    return tuple(sorted(found, key=str.casefold))


def add_menu(window, menu_bar):
    distributions = installed_distributions()
    system = os.environ.get("SystemRoot")
    if not distributions or not system:
        return
    executable = Path(system) / "System32" / "wsl.exe"
    if not executable.is_file():
        return

    from PyQt6.QtCore import QProcess, Qt
    from PyQt6.QtWidgets import QMessageBox

    menu = menu_bar.addMenu("WSL")

    def launch(name):
        if getattr(window, "_iga_wsl_process", None) is not None:
            window.say("A WSL launch is already running.")
            return
        process = QProcess(window)
        window._iga_wsl_process = process

        def finished(ok):
            if window._iga_wsl_process is not process:
                return
            window._iga_wsl_process = None
            process.deleteLater()
            if not ok:
                detail = QMessageBox(window)
                detail.setWindowTitle("IGA in WSL")
                detail.setTextFormat(Qt.TextFormat.PlainText)
                detail.setText(f"Could not run Linux IGA in {name}. Check that WSLg is available and "
                               "Linux IGA is installed in that distribution.")
                detail.exec()

        process.finished.connect(
            lambda code, status: finished(code == 0 and status == QProcess.ExitStatus.NormalExit))
        process.errorOccurred.connect(
            lambda error: finished(False) if error == QProcess.ProcessError.FailedToStart else None
        )
        # wsl.exe --exec does not read the user's login profile.
        launch_linux = 'if command -v iga-browser >/dev/null 2>&1; then exec iga-browser; fi; exec "$HOME/.local/bin/iga-browser"'
        process.start(str(executable), ["--distribution", name, "--exec", "/bin/sh", "-c", launch_linux])

    for name in distributions:
        action = menu.addAction(name.replace("&", "&&"))
        action.triggered.connect(lambda _checked, name=name: launch(name))
