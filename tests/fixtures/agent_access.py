"""Turn local agent access on and off in IGA and call its tools over the local connection."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # Always: enabling access copies a token to the clipboard.
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QTimer
from PyQt6.QtNetwork import QLocalSocket
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox
from iga_browser import agent, desktop

PAGE = b"""<!doctype html><title>Agent page</title>
<input id="name"><button id="go" onclick="document.querySelector('#out').textContent =
    'clicked:' + document.querySelector('#name').value">Go</button><p id="out">waiting</p>"""
SOCKET = f"iga-agent-test-{uuid4().hex}"


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_args):
        pass


errors = []
steps = []
with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, \
        TemporaryDirectory(prefix="iga-agent-", ignore_cleanup_errors=True) as folder, \
        patch.object(agent, "socket_name", lambda: SOCKET):
    Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"

    def ready(app, window):
        page = window.centralWidget()
        sockets = []

        def menu_action(text):
            for menu in app.allWidgets():
                if isinstance(menu, QMenu):
                    for action in menu.actions():
                        if action.text() == text:
                            return action
            errors.append(f"IGA has no menu action named {text!r}")
            window.close()
            return None

        def call(token, name, arguments, done):
            """Send one request the way the MCP client does and pass the reply to done."""
            socket = QLocalSocket(window)
            sockets.append(socket)
            answered = []

            def finish(reply):
                if not answered:
                    answered.append(True)
                    QTimer.singleShot(0, lambda: done(reply))

            def read():
                if socket.canReadLine():
                    finish(json.loads(bytes(socket.readLine())))

            socket.connected.connect(lambda: (socket.write(json.dumps(
                {"token": token, "name": name, "arguments": arguments}).encode() + b"\n"), socket.flush()))
            socket.readyRead.connect(read)
            socket.errorOccurred.connect(lambda _error: finish({"unreachable": True}))
            socket.disconnected.connect(lambda: finish({"closed": True}))
            socket.connectToServer(SOCKET)

        def expect(label, condition, detail):
            steps.append(label)
            if not condition:
                errors.append(f"{label}: {detail!r}")
                window.close()
            return condition

        token = ""

        def before_enabling(reply):
            nonlocal token
            if not expect("refused before access is enabled", reply == {"unreachable": True}, reply):
                return
            enable, stop = menu_action("Enable local agent access…"), menu_action("Stop local agent access")
            if enable is None or stop is None:
                return
            with patch.object(agent.dialogs, "get_item", return_value=("Claude", True)), \
                    patch.object(agent.dialogs, "question", return_value=QMessageBox.StandardButton.Yes):
                enable.trigger()
            token = QApplication.clipboard().text()
            if expect("a token is issued", len(token) >= 24 and stop.isEnabled(), len(token)):
                call("wrong-" + token, "browser_state", {}, wrong_token)

        def wrong_token(reply):
            if expect("a wrong token is refused", "token is invalid" in reply.get("error", ""), reply):
                call(token, "browser_shell", {}, unknown_tool)

        def unknown_tool(reply):
            if expect("an unknown tool is refused", reply.get("error") == "Unknown browser tool.", reply):
                call(token, "browser_navigate", {"url": "file:///C:/Windows/win.ini"}, local_file)

        def local_file(reply):
            if expect("a local file address is refused", "HTTP or HTTPS" in reply.get("error", ""), reply):
                call(token, "browser_state", {}, state)

        def state(reply):
            value = reply.get("value") or {}
            if expect("the page is read", value.get("url") == address and "waiting" in value.get("text", "")
                      and value.get("current_tab") == 1, reply):
                call(token, "browser_type", {"selector": "#name", "text": "typed"}, typed)

        def typed(reply):
            if expect("text is entered", reply.get("value") is True, reply):
                call(token, "browser_click", {"selector": "#go"}, clicked)

        def clicked(reply):
            if expect("a button is clicked", reply.get("value") is True, reply):
                call(token, "browser_state", {}, after_click)

        def after_click(reply):
            if not expect("the page changed", "clicked:typed" in (reply.get("value") or {}).get("text", ""), reply):
                return
            page.open_private_tab()
            call(token, "browser_state", {}, private_tab)

        def private_tab(reply):
            if not expect("a private tab is out of reach", "Select a web tab" in reply.get("error", ""), reply):
                return
            menu_action("Stop local agent access").trigger()
            if expect("stopping clears the token from the clipboard", QApplication.clipboard().text() != token,
                      "the token is still on the clipboard"):
                call(token, "browser_state", {}, after_stop)

        def after_stop(reply):
            expect("the old token is refused after stopping", reply == {"unreachable": True}, reply)
            window.close()

        def start():
            view = page.agent_view()
            if view is None:
                QTimer.singleShot(100, start)
                return

            def loaded(ok):
                if view.url().toString() != address:
                    return  # The start page finishing, not the test page.
                view.loadFinished.disconnect(loaded)
                if expect("the test page loads", ok, ok):
                    call("anything", "browser_state", {}, before_enabling)

            view.loadFinished.connect(loaded)
            page.agent_navigate(address)

        QTimer.singleShot(100, start)
        QTimer.singleShot(90000, lambda: (errors.append("timed out after: " + (steps[-1] if steps else "start")),
                                          window.close()))

    desktop.main([], folder=Path(folder), on_ready=ready)
    server.shutdown()

print(json.dumps({"steps": steps, "errors": errors}), flush=True)
if errors or len(steps) != 13:
    raise SystemExit("FAIL local agent access")
print("PASS local agent access: token gate, tool rules, private tabs and stopping")
