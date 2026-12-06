"""On-demand ad and proxy checks for the active regular WebEngine profile."""
from ipaddress import ip_address
from uuid import uuid4

from PyQt6.QtCore import QObject, QTimer, QUrl
from PyQt6.QtNetwork import QHostAddress, QTcpServer
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from .extension_downloads import NORDVPN_ID, UBLOCK_LITE_ID

EGRESS_URL = "https://api.ipify.org/"
AD_RESULT = "document.documentElement.dataset.control + ':' + document.documentElement.dataset.ad"
PROXY_STATE_PREFIX = "iga-proxy-check:"
PROXY_QUERY = """
(() => {
    const report = (value) => { document.title = "iga-proxy-check:" + value; };
    try {
        chrome.proxy.settings.get({incognito: false}).then(
            (settings) => report(settings.levelOfControl === "controlled_by_this_extension" &&
                ["fixed_servers", "pac_script"].includes(settings.value?.mode) ? "active" : "inactive"),
            () => report("unknown")
        );
    } catch {
        report("unknown");
    }
})()
"""


def ad_result(regular, reference):
    if reference != "yes:yes" or regular not in ("yes:yes", "yes:undefined"):
        return "Inconclusive. The local control requests did not load as expected."
    if regular == "yes:yes":
        return "The sample ad loaded with uBlock Origin Lite enabled."
    return "The sample ad was blocked with uBlock Origin Lite enabled."


def vpn_result(state, regular, reference):
    if state == "inactive":
        return "NordVPN proxy control is inactive. Connect in Open controls and check again."
    if state != "active":
        return "Inconclusive. IGA could not confirm NordVPN proxy control."
    try:
        active_ip = ip_address((regular or "").strip())
        direct_ip = ip_address((reference or "").strip())
    except ValueError:
        return "NordVPN controls the proxy. The public IP check could not complete."
    if active_ip == direct_ip:
        return "NordVPN controls the proxy. The test request used the same address as the reference."
    return "Routing confirmed. NordVPN controls the proxy and the test request used a different public IP."


class _SampleServer(QTcpServer):
    """Serve a control script and a sample EasyList path on a random loopback URL."""

    def __init__(self, parent):
        super().__init__(parent)
        self.prefix = "/" + uuid4().hex + "/"
        self.newConnection.connect(self.accept_connections)
        self.setMaxPendingConnections(8)

    def url(self):
        if self.listen(QHostAddress("127.0.0.1"), 0):
            return QUrl(f"http://127.0.0.1:{self.serverPort()}{self.prefix}index.html")
        return None

    def accept_connections(self):
        while self.hasPendingConnections():
            connection = self.nextPendingConnection()
            connection.disconnected.connect(connection.deleteLater)
            connection.readyRead.connect(lambda socket=connection: self.respond(socket))
            self.respond(connection)

    def respond(self, socket):
        if not socket.canReadLine():
            if socket.bytesAvailable() > 4096:
                socket.disconnectFromHost()
            return
        parts = bytes(socket.readLine(4096)).split()
        path = parts[1] if len(parts) == 3 and parts[0] == b"GET" else b""
        prefix = self.prefix.encode("ascii")
        if path == prefix + b"index.html":
            kind = b"text/html; charset=utf-8"
            data = (b'<!doctype html><script src="control.js"></script>'
                    b'<script src="ads/footer.js"></script>')
        elif path == prefix + b"control.js":
            kind = b"application/javascript"
            data = b'document.documentElement.dataset.control = "yes";'
        elif path == prefix + b"ads/footer.js":
            kind = b"application/javascript"
            data = b'document.documentElement.dataset.ad = "yes";'
        else:
            kind, data = b"text/plain", b""
        status = b"200 OK" if data else b"404 Not Found"
        socket.write(b"HTTP/1.1 " + status + b"\r\nContent-Type: " + kind
                     + b"\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: "
                     + str(len(data)).encode("ascii") + b"\r\n\r\n" + data)
        socket.disconnectFromHost()


class _ProbePage(QWebEnginePage):
    def __init__(self, profile, url, parent):
        super().__init__(profile, parent)
        self.expected_url = url

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        return is_main_frame and url == self.expected_url


class _Check(QObject):
    def __init__(self, profile, label_ad, label_vpn, finished, parent):
        super().__init__(parent)
        self.profile = profile
        self.reference = QWebEngineProfile()
        self.web_pages = []
        self.server = None
        self.ad_values = {}
        self.ip_values = {}
        self.proxy_state = "unknown"
        self.label_ad = label_ad
        self.label_vpn = label_vpn
        self.finished = finished
        self.waiting = set()
        self.closed = False
        self.timer = QTimer(self, interval=15000, singleShot=True)
        self.timer.timeout.connect(self.expired)

    def start(self, enabled):
        if UBLOCK_LITE_ID in enabled:
            self.waiting.add("ad")
            self.label_ad.setText("Checking a local sample ad…")
            self.server = _SampleServer(self)
            if url := self.server.url():
                self.fetch_pair(url, AD_RESULT, self.collect_ad)
            else:
                self.label_ad.setText("Inconclusive. The local ad test could not start.")
                self.waiting.remove("ad")
        else:
            self.label_ad.setText("Install or enable uBlock Origin Lite in Manage extensions to run this check.")
        if NORDVPN_ID in enabled:
            self.waiting.add("vpn")
            self.label_vpn.setText("Checking whether NordVPN controls this profile’s proxy…")
            page = self.new_page(self.profile, QUrl(f"chrome-extension://{NORDVPN_ID}/manifest.json"))
            page.titleChanged.connect(self.proxy_title)
            page.loadFinished.connect(lambda ok: self.proxy_loaded(ok, page))
            page.load(page.expected_url)
        else:
            self.label_vpn.setText("Install or enable NordVPN in Manage extensions to run this check.")
        self.timer.start()
        self.finish_if_ready()

    def new_page(self, profile, url):
        page = _ProbePage(profile, url, self)
        self.web_pages.append(page)
        return page

    def fetch_pair(self, url, expression, collect):
        def start(profile, kind):
            page = self.new_page(profile, url)

            def loaded(ok):
                if self.closed:
                    return
                if ok and page.url() == url:
                    page.runJavaScript(expression, lambda value: collect(kind, value))
                else:
                    collect(kind, None)

            page.loadFinished.connect(loaded)
            page.load(url)

        start(self.profile, "regular")
        start(self.reference, "reference")

    def collect_ad(self, kind, value):
        if self.closed:
            return
        self.ad_values[kind] = value
        if len(self.ad_values) == 2:
            self.label_ad.setText(ad_result(self.ad_values["regular"], self.ad_values["reference"]))
            self.waiting.discard("ad")
            self.finish_if_ready()

    def proxy_loaded(self, ok, page):
        if self.closed or "vpn" not in self.waiting:
            return
        if ok and page.url() == page.expected_url:
            page.runJavaScript(PROXY_QUERY)
        else:
            self.report_vpn()

    def proxy_title(self, title):
        if (self.closed or "vpn" not in self.waiting or self.proxy_state == "active"
                or not title.startswith(PROXY_STATE_PREFIX)):
            return
        self.proxy_state = title.removeprefix(PROXY_STATE_PREFIX)
        if self.proxy_state == "active":
            self.label_vpn.setText("Comparing the profile’s route with a temporary reference…")
            url = QUrl(f"{EGRESS_URL}?iga_check={uuid4().hex}")
            self.fetch_pair(url, "document.body?.innerText", self.collect_ip)
        else:
            self.report_vpn()

    def collect_ip(self, kind, value):
        if self.closed:
            return
        # Retain the values only until the comparison completes.
        self.ip_values[kind] = value if isinstance(value, str) and len(value) <= 128 else None
        if len(self.ip_values) == 2:
            self.report_vpn()

    def report_vpn(self):
        self.label_vpn.setText(vpn_result(self.proxy_state, self.ip_values.get("regular"),
                                         self.ip_values.get("reference")))
        self.ip_values.clear()
        self.waiting.discard("vpn")
        self.finish_if_ready()

    def expired(self):
        if "ad" in self.waiting:
            self.label_ad.setText("Inconclusive. The local ad test timed out.")
        if "vpn" in self.waiting:
            self.label_vpn.setText(vpn_result(self.proxy_state, None, None))
        self.waiting.clear()
        self.finish_if_ready()

    def finish_if_ready(self):
        if not self.waiting:
            self.close()
            self.finished()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        for page in self.web_pages:
            page.deleteLater()
        self.reference.deleteLater()
        self.ip_values.clear()
        if self.server is not None:
            self.server.close()
        self.deleteLater()


def show(window, profile, installed):
    dialog = QDialog(window)
    dialog.setWindowTitle("Check current tab")
    dialog.setMinimumWidth(480)
    layout = QVBoxLayout(dialog)
    scope = QLabel("These sample requests use the current tab’s browsing profile. Site exceptions can affect individual pages.")
    scope.setWordWrap(True)
    layout.addWidget(scope)
    layout.addWidget(QLabel("uBlock Origin Lite"))
    ad = QLabel()
    ad.setWordWrap(True)
    layout.addWidget(ad)
    layout.addWidget(QLabel("NordVPN"))
    vpn = QLabel()
    vpn.setWordWrap(True)
    layout.addWidget(vpn)
    note = QLabel("The NordVPN check uses ipify when NordVPN controls the proxy. IGA compares the IP addresses in memory.")
    note.setWordWrap(True)
    layout.addWidget(note)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    retry = buttons.addButton("Check again", QDialogButtonBox.ButtonRole.ActionRole)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    check = None

    def run():
        nonlocal check
        retry.setEnabled(False)
        check = _Check(profile, ad, vpn, lambda: retry.setEnabled(True), dialog)
        check.start({key for key, info in installed().items() if info.isEnabled()})

    retry.clicked.connect(run)
    QTimer.singleShot(0, run)
    try:
        dialog.exec()
    finally:
        if check is not None:
            check.close()
        dialog.deleteLater()
