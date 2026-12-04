"""User-authorised local browser tools and a newline-delimited MCP stdio client."""
import hashlib
import hmac
import json
import secrets
import sys
from pathlib import Path

from .browser import external_address

LIMIT = 65536
ACTIVITY_HOLD_MS = 2000
TOOLS = {
    "browser_state": ("List tabs and read the current page title, address and visible text.", {}),
    "browser_elements": ("Find visible controls and their CSS selectors on the current page.", {}),
    "browser_screenshot": ("Capture the visible web panel of the current tab as a PNG.", {}),
    "browser_navigate": ("Open an HTTP or HTTPS address in the current tab.", {"url": "string"}),
    "browser_click": ("Click a visible element using its CSS selector.", {"selector": "string"}),
    "browser_type": ("Set text in a visible editable input or textarea.", {"selector": "string", "text": "string"}),
    "browser_scroll": ("Scroll the page vertically by this many pixels.", {"pixels": "integer"}),
    "browser_new_tab": ("Open a new tab.", {}),
    "browser_select_tab": ("Select a tab by its one-based position.", {"number": "integer"}),
    "browser_close_tab": ("Close a tab by its one-based position.", {"number": "integer"}),
    "browser_back": ("Go back in the current tab.", {}),
    "browser_forward": ("Go forward in the current tab.", {}),
}


def socket_name():
    identity = hashlib.sha256(str(Path.home()).encode()).hexdigest()[:16]
    return f"iga-agent-{identity}"


def tool_description(name, description, fields):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": {key: {"type": kind} for key, kind in fields.items()},
        "required": list(fields), "additionalProperties": False,
    }}


def checked_arguments(name, args):
    if name not in TOOLS:
        raise ValueError("Unknown browser tool.")
    fields = TOOLS[name][1]
    kinds = {"string": str, "integer": int}
    if (not isinstance(args, dict) or args.keys() != fields.keys()
            or any(type(args[key]) is not kinds[kind] for key, kind in fields.items())):
        raise ValueError("Invalid browser tool arguments.")
    return args


def attach(window, menu, browser):
    from PyQt6.QtCore import QBuffer, QEvent, QIODevice, QObject, Qt, QTimer
    from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
    from PyQt6.QtNetwork import QLocalServer
    from PyQt6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QWidget

    from .pixelicon import bitmap_image

    colours = ("#ff586d", "#ffb24d", "#ecec70", "#66e3a4", "#65cfff", "#b697ff")
    marks = {
        "Claude": ("...##...", ".#....#.", "..#..#..", "##.##.##", "##.##.##", "..#..#..", ".#....#.", "...##..."),
        "OpenAI": ("..####..", ".##..##.", "##.##.##", ".###.##.", ".##.###.", "##.##.##", ".##..##.", "..####.."),
        "Other agent": ("..####..", ".##..##.", "##....##", "##....##", "########", "##....##", "##....##", "##....##"),
    }

    class Border(QWidget):
        def paintEvent(self, event):
            painter = QPainter(self)
            gradient = QLinearGradient(0, 0, self.width(), self.height())
            for index, colour in enumerate(colours):
                gradient.setColorAt(index / (len(colours) - 1), QColor(colour))
            painter.setPen(QPen(gradient, 1))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Resize:
                self.setGeometry(window.rect())
            return False

    border = Border(window)
    border.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    border.hide()
    window.installEventFilter(border)
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    clients = set()
    token = ""
    agent_label = ""
    active_requests = 0
    globe = window.caption_globe
    activity_timer = QTimer(window)
    activity_timer.setSingleShot(True)
    activity_timer.setInterval(ACTIVITY_HOLD_MS)
    session_menu = QMenu(globe)
    session_status = session_menu.addAction("")
    session_status.setEnabled(False)
    session_menu.addSeparator()
    session_menu.addAction("Copy temporary token", lambda: QApplication.clipboard().setText(token))
    session_menu.addAction("Stop agent access", lambda: stop())

    class SessionMenuFilter(QObject):
        def eventFilter(self, watched, event):
            if token and (
                event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                or event.type() == QEvent.Type.KeyPress and event.key() in
                (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
            ):
                session_menu.popup(globe.mapToGlobal(globe.rect().bottomLeft()))
                return True
            return False

    globe.agent_menu_filter = SessionMenuFilter(globe)
    globe.installEventFilter(globe.agent_menu_filter)

    def dispatch(name, args, finish):
        args = checked_arguments(name, args)
        if window.active_terminal() >= 0 or browser.agent_is_private():
            raise ValueError("Select a web tab to use browser tools.")
        web_titles, web_index = window.web_caption_state()
        details = browser.caption_details()
        regular = [index for index, (_icon, private) in enumerate(details) if not private]
        view = browser.agent_view()
        if view is None:
            raise ValueError("The browser is still starting.")
        if name == "browser_navigate":
            url = external_address(args["url"])
            if url is None:
                raise ValueError("Enter an HTTP or HTTPS address without credentials.")
            browser.agent_navigate(url)
            return finish("Navigation requested.")
        if name in ("browser_select_tab", "browser_close_tab"):
            index = args["number"] - 1
            if not 0 <= index < len(regular):
                raise ValueError("No tab at that position.")
            index = regular[index]
            if name == "browser_close_tab":
                browser.close_caption_tab(index)
                return finish("Tab closed.")
            browser.select_caption_tab(index)
            return finish("Tab selected.")
        commands = {"browser_new_tab": "new", "browser_back": "back", "browser_forward": "forward"}
        if name in commands:
            browser.key_act(commands[name])
            return finish("Browser command requested.")
        web = external_address(view.url().toString()) is not None
        if name == "browser_state":
            state = {"tabs": [web_titles[index] for index in regular], "current_tab": regular.index(web_index) + 1}
            if not web:
                return finish(state)
            script = "({title:document.title,url:location.href,text:document.body?.innerText.slice(0,12000) || ''})"
            view.page().runJavaScript(script, lambda value: finish({**state, **(value or {})}))
            return
        if not web:
            raise ValueError("Page tools are available on HTTP and HTTPS pages.")
        if name == "browser_screenshot":
            image = view.grab()
            if image.isNull():
                raise ValueError("The web panel could not be captured.")
            if image.width() > 960 or image.height() > 960:
                image = image.scaled(960, 960, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if not image.save(buffer, "PNG"):
                raise ValueError("The web panel could not be encoded.")
            return finish({"type": "image", "mimeType": "image/png",
                           "data": bytes(buffer.data().toBase64()).decode("ascii")})
        if name == "browser_scroll":
            pixels = max(-4000, min(4000, args["pixels"]))
            script = f"(window.scrollBy(0,{pixels}), true)"
        elif name == "browser_elements":
            script = """(() => {
                function selector(element) {
                    if (element.id) {
                        const id = '#' + CSS.escape(element.id);
                        if (document.querySelectorAll(id).length === 1) return id;
                    }
                    const path = [];
                    for (let node = element; node?.parentElement; node = node.parentElement) {
                        const siblings = [...node.parentElement.children].filter(peer => peer.localName === node.localName);
                        path.unshift(CSS.escape(node.localName) + ':nth-of-type(' + (siblings.indexOf(node) + 1) + ')');
                    }
                    return 'html > ' + path.join(' > ');
                }
                const controls = [];
                for (const element of document.querySelectorAll('a[href],button,input,textarea,[role="button"]')) {
                    if (!element.getClientRects().length || element.disabled) continue;
                    controls.push({selector: selector(element), kind: element.type || element.localName,
                        label: (element.getAttribute('aria-label') || element.labels?.[0]?.innerText ||
                            element.innerText || element.getAttribute('placeholder') || '').trim().slice(0, 160)});
                    if (controls.length === 80) break;
                }
                return controls;
            })()"""
        else:
            script = """(() => {
                const element = document.querySelector(%s);
                if (!element || !element.getClientRects().length || element.disabled) return false;
                %s
                return true;
            })()"""
            if name == "browser_click":
                operation = "element.scrollIntoView({block:'nearest'}); element.click();"
            else:
                operation = """
                    if (!(element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement)
                        || element.readOnly || (element instanceof HTMLInputElement
                            && !['text','search','email','url','tel','number','password'].includes(element.type))) return false;
                    element.focus();
                    const type = element instanceof HTMLInputElement ? HTMLInputElement : HTMLTextAreaElement;
                    Object.getOwnPropertyDescriptor(type.prototype, 'value').set.call(element, %s);
                    element.dispatchEvent(new Event('input', {bubbles:true}));
                """ % json.dumps(args["text"])
            script %= json.dumps(args["selector"]), operation
        view.page().runJavaScript(script, finish)

    def show_idle():
        window.iga_agent_active = False
        border.hide()
        globe.setAccessibleName("IGA · agent access enabled" if token else "IGA")
        globe.setToolTip(f"{agent_label} · access enabled; waiting for commands" if token else "")
        window.refresh_caption()

    def begin_activity(client):
        nonlocal active_requests
        activity_timer.stop()
        if not client.property("iga_active"):
            client.setProperty("iga_active", True)
            active_requests += 1
        window.iga_agent_active = True
        icon = bitmap_image(marks[agent_label], QColor("white"))
        for y, row in enumerate(marks[agent_label]):
            for x, cell in enumerate(row):
                if cell == "#":
                    icon.setPixelColor(x, y, QColor(colours[(x + y) % len(colours)]))
        globe.setPixmap(QPixmap.fromImage(icon).scaled(16, 16, transformMode=Qt.TransformationMode.FastTransformation))
        globe.setAccessibleName(f"Agent active · {agent_label}")
        globe.setToolTip(f"{agent_label} · using IGA")
        border.setGeometry(window.rect())
        border.show()
        border.raise_()

    def end_activity(client):
        nonlocal active_requests
        if client.property("iga_active"):
            client.setProperty("iga_active", False)
            active_requests = max(0, active_requests - 1)
            if active_requests == 0:
                activity_timer.start()

    activity_timer.timeout.connect(show_idle)

    def accept():
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.setReadBufferSize(LIMIT + 1)
            clients.add(connection)

            def disconnected(client=connection):
                end_activity(client)
                clients.discard(client)
                client.deleteLater()

            def request(client=connection):
                if client.bytesAvailable() > LIMIT:
                    client.abort()
                    return
                if not client.canReadLine() or client.property("handled"):
                    return
                client.setProperty("handled", True)

                def reply(value=None, error=None):
                    if client not in clients:
                        return
                    end_activity(client)
                    result = {"error": error} if error else {"value": value}
                    client.write(json.dumps(result).encode() + b"\n")
                    client.disconnectFromServer()
                try:
                    message = json.loads(bytes(client.readLine()))
                    provided = message.get("token")
                    if (not token or not isinstance(provided, str) or not provided.isascii()
                            or not hmac.compare_digest(provided, token)):
                        raise ValueError("Agent access is off or the session token is invalid.")
                    name = message.get("name")
                    arguments = checked_arguments(name, message.get("arguments", {}))
                    begin_activity(client)
                    session_status.setText("Last action · " + TOOLS[name][0].rstrip("."))
                    dispatch(name, arguments, reply)
                except (ValueError, TypeError, AttributeError, OverflowError) as error:
                    reply(error=str(error))

            connection.disconnected.connect(disconnected)
            connection.readyRead.connect(request)
            request()

    server.newConnection.connect(accept)

    def stop():
        nonlocal token, active_requests, agent_label
        clipboard = QApplication.clipboard()
        if token and clipboard.text() == token:
            clipboard.clear()
        token = ""
        activity_timer.stop()
        session_menu.hide()
        server.close()
        for client in tuple(clients):
            client.setProperty("iga_active", False)
            client.abort()
        active_requests = 0
        agent_label = ""
        show_idle()
        globe.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        globe.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        globe.unsetCursor()
        window.refresh_caption()
        start_action.setEnabled(True)
        stop_action.setEnabled(False)

    def start():
        nonlocal token, agent_label
        label, selected = QInputDialog.getItem(window, "Agent access", "Agent controlling this browser:",
                                               tuple(marks), editable=False)
        if not selected:
            return
        answer = QMessageBox.question(
            window, "Allow browser control?",
            "The agent can read and interact with signed-in pages in this window. "
            "Only share the temporary token with a client you trust. Access stays enabled until you stop it or close IGA.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not server.listen(socket_name()):
            QMessageBox.warning(window, "Agent access", "Could not open the local agent connection.")
            return
        token = secrets.token_urlsafe(24)
        agent_label = label
        globe.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        globe.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        globe.setCursor(Qt.CursorShape.PointingHandCursor)
        session_status.setText(f"{label} · waiting for commands")
        show_idle()
        start_action.setEnabled(False)
        stop_action.setEnabled(True)
        QApplication.clipboard().setText(token)
        window.say("Temporary agent token copied. Set IGA_AGENT_TOKEN in your MCP client.")

    start_action = menu.addAction("Enable local agent access…", start)
    stop_action = menu.addAction("Stop local agent access", stop)
    stop_action.setEnabled(False)
    QApplication.instance().aboutToQuit.connect(stop)


def call_browser(token, name, arguments):
    from PyQt6.QtCore import QCoreApplication
    from PyQt6.QtNetwork import QLocalSocket

    app = QCoreApplication.instance() or QCoreApplication([])
    socket = QLocalSocket()
    socket.connectToServer(socket_name())
    if not socket.waitForConnected(2000):
        raise ValueError("Enable local agent access in IGA first.")
    packet = json.dumps({"token": token, "name": name, "arguments": arguments}).encode() + b"\n"
    if len(packet) > LIMIT:
        raise ValueError("Browser request too large.")
    socket.write(packet)
    socket.flush()
    while not socket.canReadLine():
        if not socket.waitForReadyRead(5000):
            raise ValueError("IGA did not return a browser response.")
    result = json.loads(bytes(socket.readLine()))
    if "error" in result:
        raise ValueError(result["error"])
    return result["value"]


def main():
    """Serve standard MCP tools over stdio. The browser endpoint remains local."""
    import os

    token = os.environ.get("IGA_AGENT_TOKEN", "")
    for line in sys.stdin:
        try:
            request = json.loads(line)
            method = request.get("method")
            if "id" not in request:
                continue
            response = {"jsonrpc": "2.0", "id": request["id"]}
            params = request.get("params", {})
            if method == "initialize":
                response["result"] = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                                      "serverInfo": {"name": "iga-browser", "version": "0.1.0"}}
            elif method == "ping":
                response["result"] = {}
            elif method == "tools/list":
                response["result"] = {"tools": [tool_description(name, *spec) for name, spec in TOOLS.items()]}
            elif method == "tools/call":
                name = params.get("name")
                try:
                    value = call_browser(token, name, checked_arguments(name, params.get("arguments", {})))
                    if value is False or value is None:
                        raise ValueError("No matching interactive element, or the page changed.")
                    content = value if isinstance(value, dict) and value.get("type") == "image" else {
                        "type": "text", "text": json.dumps(value, ensure_ascii=False)}
                    response["result"] = {"content": [content]}
                except ValueError as error:
                    response["result"] = {"isError": True, "content": [{"type": "text", "text": str(error)}]}
            else:
                response["error"] = {"code": -32601, "message": "Method not found"}
            print(json.dumps(response), flush=True)
        except (AttributeError, TypeError, ValueError):
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32600, "message": "Invalid request"}}), flush=True)


if __name__ == "__main__":
    main()
