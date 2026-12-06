"""The desktop application's side of Qt WebEngine's extension tab bridge."""

import json
from fnmatch import fnmatchcase
from itertools import count

from PyQt6.QtCore import QEvent, QObject, QTimer, QUrl, pyqtSlot

from .extension_context_menus import ExtensionContextMenus
from .extension_downloads import NORDVPN_ID
from .extension_notifications import ExtensionNotifications


HOST_PROPERTY = "_igaExtensionBrowserHost"
TAB_ID_PROPERTY = "_igaExtensionTabId"
EVENT_PROPERTY = "_igaExtensionBrowserEvent"
AUTH_WORKER_PROPERTY = "_igaExtensionAuthWorker"
_window_ids = count(1)


def exposed_url(url):
    return url.toString() if url.scheme() in ("http", "https", "chrome-extension") else "about:blank"


def is_nord_account(url):
    return (url.scheme() == "https" and url.port() in (-1, 443) and not url.userInfo()
            and url.host().lower() in ("nordaccount.com", "auth.nordaccount.com"))


class ExtensionTabs(QObject):
    def __init__(self, window, browser, tabs, event_page, open_tab, select_tab, close_tab,
                 reload_tab, enabled, foreground_opened):
        super().__init__(browser)
        self.window = window
        self.window_id = next(_window_ids)
        self.setProperty("_igaExtensionWindowId", self.window_id)
        self.tabs = tabs
        self.event_page = event_page
        self.open_tab = open_tab
        self.select_tab = select_tab
        self.close_tab = close_tab
        self.reload_tab = reload_tab
        self.enabled = enabled
        self.foreground_opened = foreground_opened
        self.created = False
        self.notifications = ExtensionNotifications(window, self.send_extension_event)
        self.context_menus = ExtensionContextMenus(self.send_extension_event, enabled)
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.window and event.type() in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate):
            page = self.event_page()
            if page is not None:
                window_id = self.window_id if event.type() == QEvent.Type.WindowActivate else -1
                self.send_event(page, "windows.onFocusChanged", window_id)
        return super().eventFilter(watched, event)

    def window_closed(self):
        page = self.event_page()
        if page is not None:
            self.send_event(page, "windows.onRemoved", self.window_id)

    def bind(self, page, tab_id=None):
        page.setProperty(HOST_PROPERTY, self)
        if tab_id is not None:
            page.setProperty(TAB_ID_PROPERTY, tab_id)
            if not self.created:
                self.created = True
                QTimer.singleShot(0, self.window_opened)
            QTimer.singleShot(0, lambda: self.tab_opened(tab_id))

    def window_opened(self):
        page = self.event_page()
        if page is not None:
            self.send_event(page, "windows.onCreated", self.window_details(self.tabs()))

    def tab_opened(self, tab_id):
        page = self.event_page()
        tab = next((item for item in self.tabs() if item["id"] == tab_id), None)
        if page is not None and tab is not None:
            self.send_event(page, "tabs.onCreated", self.visible_details(tab, True),
                            extension=tab.get("authorization"))

    def window_details(self, tabs, populate=False):
        rect = self.window.frameGeometry()
        state = "normal"
        if self.window.isMinimized():
            state = "minimized"
        elif self.window.isMaximized():
            state = "maximized"
        elif self.window.isFullScreen():
            state = "fullscreen"
        result = {"id": self.window_id, "type": "normal", "incognito": False,
                  "focused": self.window.isActiveWindow(), "left": rect.left(), "top": rect.top(),
                  "width": rect.width(), "height": rect.height(), "state": state}
        if populate:
            result["tabs"] = tabs
        return result

    def send_event(self, engine_page, name, *arguments, extension=None):
        event = {"event": name, "arguments": arguments}
        if extension is not None:
            event["extension"] = extension
        engine_page.setProperty(EVENT_PROPERTY, json.dumps(event))
        engine_page.setProperty(EVENT_PROPERTY, None)

    def run_command(self, extension, command):
        tab = next((item for item in self.tabs() if item["active"]), None)
        if tab is None:
            return False
        return self.send_extension_event(extension, "commands.onCommand", command,
                                         self.visible_details(tab, False))

    def send_extension_event(self, extension, name, *arguments):
        page = self.event_page()
        if page is None or not self.enabled(extension):
            return False
        event = {"event": name, "extension": extension, "arguments": arguments}
        page.setProperty(EVENT_PROPERTY, json.dumps(event))
        page.setProperty(EVENT_PROPERTY, None)
        return True

    def append_context_menu(self, menu, tab_id):
        tab = next((item for item in self.tabs() if item["id"] == tab_id), None)
        if tab is not None and not tab.get("authorization"):
            self.context_menus.append(menu, dict(self.visible_details(tab, False), url=tab["url"]))

    def updated(self, engine_page, tab_id, changes):
        for tab in self.tabs():
            if tab["id"] == tab_id:
                self.send_event(engine_page, "tabs.onUpdated", tab_id, changes,
                                self.visible_details(tab, True), extension=tab.get("authorization"))
                break

    def safe_url(self, value, extension):
        if not isinstance(value, str):
            raise ValueError("The URL must be a string.")
        url = QUrl(value, QUrl.ParsingMode.StrictMode)
        if url.isValid() and url.host() and not url.userInfo():
            if url.scheme() in ("http", "https") and not url.host().casefold().rstrip(".").endswith(".onion"):
                return url
            if url.scheme() == "chrome-extension" and url.host() == extension:
                return url
        if value in ("about:blank", "chrome://newtab/"):
            return QUrl("about:blank")
        raise ValueError("This URL cannot be opened by an extension.")

    def dispatch(self, method, arguments, extension, can_read_tabs, readable_urls=None):
        tabs = [tab for tab in self.tabs() if tab.get("authorization") in (None, extension)]
        by_id = {tab["id"]: tab for tab in tabs}
        readable_urls = readable_urls or {}

        def details(tab):
            return self.visible_details(tab, can_read_tabs, readable_urls.get(str(tab["id"])))

        if method in ("windows.getCurrent", "windows.getLastFocused", "windows.getAll", "windows.get"):
            options = arguments[-1] if arguments and isinstance(arguments[-1], dict) else {}
            if method == "windows.get" and (not arguments or arguments[0] != self.window_id):
                raise ValueError("The requested window is unavailable.")
            populate = options.get("populate", False)
            window = self.window_details([details(tab) for tab in tabs] if populate else [], populate)
            if method == "windows.getAll":
                return [window] if "normal" in options.get("windowTypes", ["normal"]) else []
            return window
        if method == "windows.update":
            window_id, options = arguments
            if window_id != self.window_id or set(options) - {"focused"}:
                raise ValueError("This window update is unavailable.")
            if options.get("focused"):
                self.window.raise_()
                self.window.activateWindow()
            return self.window_details(safe_tabs)
        if method == "tabs.query":
            options = arguments[0]
            if set(options) - {"active", "currentWindow", "index", "lastFocusedWindow",
                               "pinned", "status", "title", "url", "windowId", "windowType"}:
                raise ValueError("This tab query uses an unsupported filter.")
            patterns = options.get("url", [])
            patterns = [patterns] if isinstance(patterns, str) else patterns
            if (options.get("windowId", self.window_id) not in (self.window_id, -2)
                    or options.get("windowType", "normal") != "normal"
                    or options.get("currentWindow") is False or options.get("lastFocusedWindow") is False):
                return []
            return [
                tab for tab in map(details, tabs)
                if ("active" not in options or tab["active"] == options["active"])
                and ("pinned" not in options or tab["pinned"] == options["pinned"])
                and ("status" not in options or tab["status"] == options["status"])
                and ("index" not in options or tab["index"] == options["index"])
                and (not patterns or "url" in tab and any(fnmatchcase(tab["url"], pattern) for pattern in patterns))
                and ("title" not in options or "title" in tab and fnmatchcase(tab["title"], options["title"]))
            ]
        if method == "tabs.create":
            options = arguments[0]
            if set(options) - {"active", "url", "windowId"}:
                raise ValueError("This tab creation option is unavailable.")
            if options.get("windowId", self.window_id) not in (self.window_id, -2):
                raise ValueError("The requested window is unavailable.")
            url = self.safe_url(options.get("url", "about:blank"), extension)
            authorization = extension if extension == NORDVPN_ID and is_nord_account(url) else None
            tab_id = self.open_tab(url, options.get("active", True), authorization=authorization)
            if tab_id is None:
                raise ValueError("IGA could not open another tab.")
            if options.get("active", True):
                self.foreground_opened(extension)
            return details(next(tab for tab in self.tabs() if tab["id"] == tab_id))
        if method == "tabs.remove":
            ids = arguments[0] if isinstance(arguments[0], list) else arguments[:1]
            if any(type(tab_id) is not int or tab_id not in by_id for tab_id in ids):
                raise ValueError("A requested tab is unavailable.")
            for tab_id in dict.fromkeys(ids):
                self.close_tab(tab_id)
            return None
        if method in ("tabs.get", "tabs.update", "tabs.reload"):
            tab_id = arguments[0] if arguments and type(arguments[0]) is int else None
            if tab_id is None:
                tab_id = next((tab["id"] for tab in tabs if tab["active"]), None)
            if tab_id not in by_id:
                raise ValueError("The requested tab is unavailable.")
            if method == "tabs.reload":
                options = arguments[-1] if arguments and isinstance(arguments[-1], dict) else {}
                self.reload_tab(tab_id, options.get("bypassCache") is True)
                return None
            if method == "tabs.update":
                options = arguments[-1]
                if set(options) - {"active", "url"}:
                    raise ValueError("This tab update option is unavailable.")
                url = self.safe_url(options["url"], extension) if "url" in options else None
                self.select_tab(tab_id, options.get("active", False), url)
            return details(next(tab for tab in self.tabs() if tab["id"] == tab_id))
        raise ValueError("IGA does not support this extension command.")

    def visible_details(self, tab, can_read_tabs, readable_url=None):
        result = dict(tab, windowId=self.window_id, incognito=False)
        result.pop("authorization", None)
        if not can_read_tabs:
            if not readable_url or QUrl(readable_url) != QUrl(tab["url"]):
                for field in ("url", "title", "favIconUrl"):
                    result.pop(field, None)
            result.pop("pendingUrl", None)
        return result

    @pyqtSlot(str, result=str)
    def dispatchExtensionBrowserCommand(self, encoded):
        try:
            command = json.loads(encoded)
            if not self.enabled(command["extension"]):
                raise ValueError("The extension is unavailable.")
            method = command["method"]
            arguments = command["arguments"]
            extension = command["extension"]
            if method.startswith("notifications."):
                result = self.notifications.run(method, arguments, extension, command["extensionName"])
            elif method.startswith("contextMenus."):
                result = self.context_menus.run(method, arguments, extension, command["extensionName"])
            else:
                result = self.dispatch(method, arguments, extension, command["canReadTabs"] is True,
                                       command.get("readableUrls"))
        except ValueError as error:
            return json.dumps({"error": str(error)})
        except (AttributeError, IndexError, KeyError, RuntimeError, StopIteration, TypeError):
            return json.dumps({"error": "The browser command is invalid or no longer available."})
        return json.dumps({"result": result})
