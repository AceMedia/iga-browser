import os
import unittest
from unittest.mock import patch

from iga_browser import restart


class SettingsRestartTests(unittest.TestCase):
    def test_launch_marks_the_old_process_and_requested_manager(self):
        with (patch.dict(os.environ, {"IGA_UPDATE_RESTART_TAG": "an old update"}),
              patch.object(restart, "command", return_value=["iga"]),
              patch.object(restart.subprocess, "Popen") as spawn):
            restart.launch(open_extensions=True)
            args, options = spawn.call_args
            self.assertEqual(args, (["iga"],))
            self.assertEqual(options["env"][restart.PARENT_ENV], str(os.getpid()))
            self.assertEqual(options["env"][restart.EXTENSIONS_ENV], "1")
            self.assertNotIn("IGA_UPDATE_RESTART_TAG", options["env"])

    def test_the_previous_process_marker_is_one_shot(self):
        with patch.dict(os.environ, {restart.PARENT_ENV: "1234"}):
            self.assertEqual(restart.previous_process(), 1234)
            self.assertEqual(restart.previous_process(), 0)
        self.assertFalse(restart.wait_for_exit(os.getpid()))
