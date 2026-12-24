import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class AgentToolTests(unittest.TestCase):
    def setUp(self):
        from iga_browser import agent
        self.agent = agent

    def test_arguments_must_match_the_tool_exactly(self):
        check = self.agent.checked_arguments
        self.assertEqual(check("browser_state", {}), {})
        self.assertEqual(check("browser_scroll", {"pixels": 40}), {"pixels": 40})
        for name, arguments in (
            ("browser_shell", {}),                                # not a tool
            ("browser_state", {"extra": 1}),                      # unexpected field
            ("browser_navigate", {}),                             # missing field
            ("browser_navigate", {"url": 5}),                     # wrong type
            ("browser_scroll", {"pixels": True}),                 # a boolean is not an integer here
            ("browser_scroll", {"pixels": "40"}),
            ("browser_click", ["#id"]),                           # not an object
            ("browser_type", {"selector": "#a", "text": "x", "also": "y"}),
        ):
            with self.subTest(name=name, arguments=arguments), self.assertRaises(ValueError):
                check(name, arguments)

    def test_tool_descriptions_forbid_extra_fields(self):
        described = self.agent.tool_description("browser_type", *self.agent.TOOLS["browser_type"])
        self.assertEqual(described["inputSchema"]["required"], ["selector", "text"])
        self.assertIs(described["inputSchema"]["additionalProperties"], False)

    def serve(self, *requests, token="session-token", browser=None):
        lines = "".join(item if isinstance(item, str) else json.dumps(item) + "\n" for item in requests)
        output = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(lines)), patch.object(sys, "stdout", output), \
                patch.dict(os.environ, {"IGA_AGENT_TOKEN": token}), \
                patch.object(self.agent, "call_browser", browser or (lambda *_: "done")):
            self.agent.main()
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def test_stdio_server_lists_and_calls_tools_with_the_session_token(self):
        calls = []

        def browser(token, name, arguments):
            calls.append((token, name, arguments))
            return {"title": "Example"}

        listed, called, unknown = self.serve(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "browser_navigate", "arguments": {"url": "https://example.com/"}}},
            {"jsonrpc": "2.0", "id": 3, "method": "files/read"},
            browser=browser)
        self.assertEqual({tool["name"] for tool in listed["result"]["tools"]}, set(self.agent.TOOLS))
        self.assertEqual(calls, [("session-token", "browser_navigate", {"url": "https://example.com/"})])
        self.assertEqual(json.loads(called["result"]["content"][0]["text"]), {"title": "Example"})
        self.assertEqual(unknown["error"]["code"], -32601)

    def test_stdio_server_reports_refusals_without_calling_the_browser(self):
        calls = []

        def refused(*arguments):
            calls.append(arguments)
            raise ValueError("Agent access is off or the session token is invalid.")

        invalid, wrong_token, notification_then_bad = (
            self.serve({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "browser_navigate", "arguments": {"url": 5}}}, browser=refused),
            self.serve({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "browser_state", "arguments": {}}}, browser=refused),
            self.serve({"jsonrpc": "2.0", "method": "notifications/initialized"}, "not json\n"),
        )
        self.assertTrue(invalid[0]["result"]["isError"])
        self.assertEqual(len(calls), 1, "invalid arguments must be refused before the browser is asked")
        self.assertTrue(wrong_token[0]["result"]["isError"])
        self.assertIn("session token is invalid", wrong_token[0]["result"]["content"][0]["text"])
        self.assertEqual([reply["error"]["code"] for reply in notification_then_bad], [-32600])

    def test_token_gate_and_tools_in_the_browser(self):
        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        fixture = Path(__file__).parent / "fixtures" / "agent_access.py"
        sys.path.insert(0, str(Path(__file__).parent))
        from qt_install import webengine_framework
        qt_before = webengine_framework()
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=150)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(webengine_framework(), qt_before, "the fixture changed the installed Qt")
        self.assertIn("PASS local agent access", run.stdout)


if __name__ == "__main__":
    unittest.main()
