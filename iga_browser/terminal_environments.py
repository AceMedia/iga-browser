"""Opt-in Python environment and WSL commands for IGA terminal tabs."""
import os
from pathlib import Path
from shutil import which
import sys

from . import dialogs, terminal, wsl


WSL_GUIDE = "https://learn.microsoft.com/en-us/windows/wsl/install"
PYTHON_GUIDE = "https://www.python.org/downloads/"
ENVIRONMENT_SETTING = "terminal_python_environment"


def python_in_environment(directory):
    directory = Path(directory).resolve()
    relative = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
    executable = directory / relative
    if not (directory / "pyvenv.cfg").is_file() or not executable.is_file():
        raise ValueError("Choose a Python virtual environment containing pyvenv.cfg and its Python executable.")
    # Keep the virtual environment path even if its interpreter is a symlink.
    return executable


def environment_variables(directory, executable):
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    env["VIRTUAL_ENV"] = str(directory)
    env["PYTHONNOUSERSITE"] = "1"
    env["PATH"] = os.pathsep.join(filter(None, (str(executable.parent), env.get("PATH"))))
    return env


def native_shell():
    if sys.platform == "win32":
        system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        return [str(system / "System32" / "cmd.exe"), "/d"]
    return terminal.local_shell()[0][:1]


def add_menu(window, developer_menu, settings, open_terminal, open_page):
    from PyQt6.QtWidgets import QFileDialog, QMessageBox

    menu = developer_menu.addMenu("Terminal environments")

    def select_environment():
        start = settings.value(ENVIRONMENT_SETTING, "", type=str)
        selected = QFileDialog.getExistingDirectory(window, "Choose a Python virtual environment", start)
        if not selected:
            return None
        directory = Path(selected).resolve()
        try:
            executable = python_in_environment(directory)
        except (OSError, ValueError) as error:
            dialogs.warning(window, "Python environment", str(error))
            return None
        settings.setValue(ENVIRONMENT_SETTING, str(directory))
        return directory, executable

    def create_environment():
        project = QFileDialog.getExistingDirectory(window, "Choose a Python project folder")
        if not project:
            return
        destination = Path(project).resolve() / ".venv"
        if destination.exists() or destination.is_symlink():
            dialogs.information(window, "Python environment", "This project already has a .venv folder. Open it from the terminal environments menu.")
            return
        launch = which("python.exe" if sys.platform == "win32" else "python3") or ""
        executable, _ = QFileDialog.getOpenFileName(window, "Choose an installed Python interpreter", launch)
        if not executable:
            return
        python = Path(executable).absolute()
        if any(python.parent.glob("python*._pth")):
            dialogs.warning(window, "Python environment", "Choose a full Python installation to create a virtual environment.")
            return
        open_terminal([str(python), "-I", "-m", "venv", str(destination)], "Create Python environment",
                      cwd=str(destination.parent))

    def open_environment():
        selected = select_environment()
        if selected is None:
            return
        directory, executable = selected
        open_terminal(native_shell(), "Python environment", cwd=str(directory.parent),
                      environment=environment_variables(directory, executable))

    def run_file(*, wheel):
        description, extension = ("Python wheel", ".whl") if wheel else ("Python script", ".py")
        filename, _ = QFileDialog.getOpenFileName(window, f"Choose a local {description}", "",
                                                 f"{description} (*{extension})")
        if not filename:
            return
        path = Path(filename).resolve()
        if path.suffix.casefold() != extension or not path.is_file():
            dialogs.warning(window, description, f"Choose a local {extension} file.")
            return
        selected = select_environment()
        if selected is None:
            return
        directory, executable = selected
        action = "Install wheel" if wheel else "Run script"
        answer = dialogs.question(window, action, f"Use {path.name} in this Python environment?\n{directory}",
                                  accept=action, origin=str(path))
        if answer != QMessageBox.StandardButton.Yes:
            return
        args = [str(executable)]
        if wheel:
            args += ["-I", "-m", "pip", "--isolated", "install", "--no-index", "--no-deps", "--"]
        args.append(str(path))
        open_terminal(args, action, cwd=str(path.parent), environment=environment_variables(directory, executable))

    menu.addAction("Create Python environment…", create_environment)
    menu.addAction("Open Python environment…", open_environment)
    menu.addAction("Run local Python script…", lambda: run_file(wheel=False))
    menu.addAction("Install local Python wheel…", lambda: run_file(wheel=True))
    menu.addAction("Get Python…", lambda: open_page(PYTHON_GUIDE))

    if sys.platform == "win32":
        menu.addSeparator()
        menu.addAction("Open Windows command prompt", lambda: open_terminal(native_shell(), "Command Prompt"))
        wsl_menu = menu.addMenu("Windows Subsystem for Linux")
        executable = wsl.executable_path()
        if executable is not None:
            for distribution in wsl.installed_distributions():
                label = distribution.replace("&", "&&")
                wsl_menu.addAction(f"Open {label} terminal", lambda _checked=False, name=distribution:
                                   open_terminal([str(executable), "--distribution", name], f"WSL · {name}"))

        def wsl_setup():
            answer = dialogs.question(window, "Set up WSL",
                                      "Run wsl --install in an administrator PowerShell to install WSL and Ubuntu. "
                                      "Windows may ask you to restart. Microsoft’s guide covers other distributions and existing installations.",
                                      accept="Open Microsoft guide", decline="Close")
            if answer == QMessageBox.StandardButton.Yes:
                open_page(WSL_GUIDE)

        wsl_menu.addAction("Set up WSL…", wsl_setup)
