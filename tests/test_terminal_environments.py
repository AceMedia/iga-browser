import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from iga_browser import terminal_environments


class PythonEnvironmentTests(unittest.TestCase):
    def test_keeps_interpreter_path_inside_the_environment(self):
        with TemporaryDirectory() as root:
            directory = Path(root) / ".venv"
            executable = directory / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            executable.parent.mkdir(parents=True)
            if sys.platform == "win32":
                executable.touch()
            else:
                executable.symlink_to(sys.executable)
            with self.assertRaises(ValueError):
                terminal_environments.python_in_environment(directory)
            (directory / "pyvenv.cfg").touch()
            self.assertEqual(terminal_environments.python_in_environment(directory),
                             directory.resolve() / executable.relative_to(directory))

    def test_shell_uses_the_selected_environment_without_changing_browser_variables(self):
        directory = Path.cwd() / ".venv"
        executable = directory / "bin/python"
        variables = {"PATH": "previous", "PYTHONHOME": "home", "PYTHONPATH": "packages"}
        with patch.dict(os.environ, variables, clear=True):
            env = terminal_environments.environment_variables(directory, executable)
            self.assertEqual(os.environ["PYTHONPATH"], "packages")
            self.assertEqual(env["VIRTUAL_ENV"], str(directory))
            self.assertEqual(env["PATH"].split(os.pathsep), [str(executable.parent), "previous"])
            self.assertNotIn("PYTHONHOME", env)
            self.assertNotIn("PYTHONPATH", env)
