"""Exercise live onion routing from a packaged, isolated Tor tab."""

import re
import tempfile
import time
from pathlib import Path

from . import desktop

ONION = "http://xmrhfasfg5suueegrnc4gsgyi2tyclcy5oz7f5drnrodmdtob6t2ioyd.onion/"
# The exit status when IGA did its part but the Tor network did not: Tor was running and had begun to connect,
# and did not finish in time. A caller may treat that as inconclusive. Anything else that goes wrong is a failure.
TOR_NETWORK_UNAVAILABLE = 75


def run():
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtGui import QColor, QIcon
    from PyQt6.QtWidgets import QPushButton
    from .tor_tab import TorTab

    outcome = []
    with tempfile.TemporaryDirectory(prefix="iga-tor-tab-smoke-", ignore_cleanup_errors=True) as directory:
        folder = Path(directory)
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        settings.setValue("tor_windows", True)
        settings.setValue("restore_tabs", True)
        settings.sync()

        def ready(app, window):
            regular = window.centralWidget()
            pane = None
            process = None
            closed = False
            timed_out = QTimer(window, interval=170000, singleShot=True)
            asked = 0
            asked_at = None

            def finish(result):
                poll.stop()
                timed_out.stop()
                outcome.append(result)
                window.close()

            def give_up():
                if pane is None or closed:
                    return finish("Timed out before the Tor tab opened" if pane is None
                                  else "Timed out waiting for the isolated worker to exit")
                status = pane.connection_status()
                progress = re.fullmatch(r"Tor is connecting: (\d+)%\.", status)
                if (not pane.ready and not pane.closed.is_set() and process.poll() is None
                        and progress and int(progress.group(1)) > 0):
                    return finish(f"NETWORK {status}")
                finish(f"Timed out loading the Tor Project onion service ({status} Address shown: "
                       f"{pane.frame_address or 'nothing'}; title: {pane.tab_title or 'none'}; asked again {asked} times)")

            timed_out.timeout.connect(give_up)
            timed_out.start()

            def check():
                nonlocal pane, process, closed, asked, asked_at
                if pane is None:
                    if regular.agent_view() is None:
                        return
                    window.open_onion(ONION)
                    if window.active_auxiliary() < 0:
                        return finish("IGA did not open a Tor tab")
                    pane = window.centralWidget().currentWidget()
                    if not isinstance(pane, TorTab):
                        return finish("The onion address did not open in the isolated view")
                    if window.caption_tabs.count() != 2 or window.caption_tabs.tabData(1) != "tor":
                        return finish("The Tor tab is not in the regular browser window")
                    process = pane.process
                    regular_back = next(button for button in regular.findChildren(QPushButton, "igaNavigationButton")
                                        if button.accessibleName() == "Back (Alt+Left)")
                    tor_back = pane.navigation_buttons["back"]
                    icon_size = regular_back.iconSize()
                    if (tor_back.size() != regular_back.size() or tor_back.isEnabled()
                            or tor_back.icon().pixmap(icon_size, QIcon.Mode.Disabled).toImage()
                            != regular_back.icon().pixmap(icon_size, QIcon.Mode.Disabled).toImage()):
                        return finish("The Tor toolbar doesn't match the regular navigation controls")
                    panel = pane.address.parentWidget()
                    for focus in (False, True):
                        if focus:
                            pane.focus_address()
                        background = panel.grab().toImage()
                        sample = background.pixelColor(background.width() // 2, background.height() - 5)
                        if sample != QColor(pane.colours["tor_address"]):
                            return finish("The Tor address bar is transparent or changes colour on focus")
                    pane.canvas.setFocus()
                    return
                if closed:
                    if process.poll() is not None:
                        if process.returncode or window.private_window_open():
                            return finish("The isolated worker did not exit cleanly")
                        finish("PASS")
                    return
                if pane.closed.is_set():
                    return finish(pane.connection_status())
                if pane.frame_address != ONION or "Tor Project" not in pane.tab_title or pane.canvas.image.isNull():
                    # An onion service is sometimes not found on the first try: Tor is connected and IGA shows its
                    # own "Page unavailable". Ask again, as a person would, up to three more times.
                    if pane.ready and asked_at is None:
                        asked_at = time.monotonic()
                    waited = time.monotonic() - asked_at if asked_at is not None else 0
                    if asked < 3 and (waited > 30 or (waited > 5 and pane.tab_title == "Page unavailable")):
                        asked += 1
                        asked_at = time.monotonic()
                        pane.navigate(ONION)
                    return
                if regular.agent_view().url().host().endswith(".onion") or not window.private_window_open():
                    return finish("The Tor session is not separated from the regular browser")
                window.close_auxiliary(window.active_auxiliary())
                if window.centralWidget().currentWidget() is not regular:
                    return finish("Closing the Tor tab did not return to the normal page")
                closed = True

            poll = QTimer(window, interval=100)
            poll.timeout.connect(check)
            poll.start()

        desktop.main([], folder=folder, on_ready=ready)
    if outcome and outcome[0].startswith("NETWORK "):
        print(f"INCONCLUSIVE: the Tor tab opened in the regular IGA window with its own controls, and Tor was "
              f"running, but it did not finish connecting to the Tor network in time. {outcome[0][8:]}", flush=True)
        return TOR_NETWORK_UNAVAILABLE
    if outcome != ["PASS"]:
        raise RuntimeError("Tor tab smoke failed: " + (outcome[0] if outcome else "no result"))
    print("PASS: live Tor Project onion service rendered inside the regular IGA window and closed cleanly.", flush=True)
    return 0
