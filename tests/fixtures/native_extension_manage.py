"""Install an extension through Manage extensions, open its options page, disable it, and remove it.

Needs IGA's extension engine (Windows builds).
"""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtCore import QSettings, QStandardPaths, QTimer
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QFileDialog, QListWidget, QMessageBox, QPushButton

from iga_browser import desktop, dialogs, extensions

NAME = "IGA manage test"
steps = []
errors = []
asked = []

with TemporaryDirectory(prefix="iga-extension-manage-", ignore_cleanup_errors=True) as root:
    root = Path(root)
    addon = root / "addon"
    addon.mkdir()
    (addon / "manifest.json").write_text(json.dumps({
        "manifest_version": 3, "name": NAME, "version": "1.0", "permissions": ["storage"],
        "action": {"default_popup": "controls.html"}, "options_ui": {"page": "options.html"},
    }), encoding="utf-8")
    (addon / "controls.html").write_text("<title>Controls</title>", encoding="utf-8")
    (addon / "options.html").write_text("<title>Options page</title><p>Options</p>", encoding="utf-8")
    profile = root / "profile"
    profile.mkdir()
    prefs = QSettings(str(profile / "settings.ini"), QSettings.Format.IniFormat)
    prefs.setValue(extensions.PROFILE_SETTING, True)
    prefs.sync()
    QStandardPaths.setTestModeEnabled(True)

    def question(_parent, title, message, *_args, **options):
        asked.append([title, message, options.get("accept")])
        return QMessageBox.StandardButton.Yes

    def ready(app, window):
        page = window.centralWidget()
        timer = QTimer(window)
        plan = {"act": None}

        def fail(message):
            errors.append(f"after {steps[-1] if steps else 'start'}: {message}")
            dialog = app.activeModalWidget()
            if dialog is not None:
                dialog.reject()
            QTimer.singleShot(0, window.close)

        def manage(act):
            """Open Manage extensions and call act(dialog, buttons, listing) every 50 ms until it closes it."""
            plan.update(act=act, ticks=0)
            action = next(action for item in window.iga_settings_menu.actions() if item.text() == "Chrome extensions"
                          for action in item.menu().actions() if action.text() == "Manage extensions…")
            timer.start(50)
            with (patch.object(QFileDialog, "getExistingDirectory", return_value=str(addon)),
                  patch.object(dialogs, "question", question)):
                action.trigger()  # Returns when the window closes.
            timer.stop()

        def tick():
            dialog = app.activeModalWidget()
            if dialog is None or dialog.windowTitle() != "Chrome extensions":
                return
            plan["ticks"] += 1
            if plan["ticks"] > 600:
                fail(f"Manage extensions did not get there: {state(dialog)}")
                return
            try:
                plan["act"](dialog, {button.text().replace("&", ""): button for button in dialog.findChildren(QPushButton)},
                            dialog.findChild(QListWidget))
            except Exception as error:
                fail(repr(error))

        def state(dialog):
            listing = dialog.findChild(QListWidget)
            return {"rows": [listing.item(row).text() for row in range(listing.count())],
                    "enabled": sorted(button.text().replace("&", "") for button in dialog.findChildren(QPushButton)
                                      if button.isEnabled())}

        timer.timeout.connect(tick)
        controller = None

        def install(dialog, buttons, listing):
            if not getattr(dialog, "asked_install", False):
                dialog.asked_install = True
                if listing.count() or buttons["Remove"].isEnabled() or buttons["Extension options"].isEnabled():
                    raise AssertionError(f"a new profile already lists something: {state(dialog)}")
                buttons["Install unpacked…"].click()
            elif listing.count() == 1 and not getattr(dialog, "enabled_it", False):
                listing.setCurrentRow(0)
                if listing.item(0).text() != f"{NAME} · Disabled":
                    raise AssertionError(f"a newly installed extension is not listed as disabled: {state(dialog)}")
                steps.append("an installed extension is listed, disabled")
                if buttons["Extension options"].isEnabled() or buttons["Open controls"].isEnabled():
                    raise AssertionError("a disabled extension offers its options or controls")
                buttons["Enable"].click()
                dialog.enabled_it = True
            elif getattr(dialog, "enabled_it", False) and listing.item(0).text() == f"{NAME} · Enabled" \
                    and buttons["Extension options"].isEnabled() and "Disable" in buttons:
                steps.append("enabling it offers its options page")
                buttons["Extension options"].click()  # Closes this window and opens the options page.

        def remembered():
            return [str(item) for item in QSettings(str(profile / "settings.ini"), QSettings.Format.IniFormat)
                    .value(extensions.ENABLED_SETTING, [], type=list)]

        def options_open(attempts=400):
            info = next(iter(controller.installed().values()), None)
            dialog = controller.control_dialogs.get((info.id(), "options")) if info is not None else None
            view = dialog.findChild(QWebEngineView) if dialog is not None and dialog.isVisible() else None
            if view is not None and remembered() != [info.id()]:
                fail(f"enabling did not save the extension in the profile settings: {remembered()}")
            elif view is not None and view.title() == "Options page" \
                    and view.url().toString() == f"chrome-extension://{info.id()}/options.html":
                steps.append("the options page opens from the extension itself")
                QTimer.singleShot(0, lambda: (manage(disable), after_disable(info.id())))
            elif attempts:
                QTimer.singleShot(100, lambda: options_open(attempts - 1))
            else:
                fail(f"options page: {view.title() if view else None}, {view.url().toString() if view else None}")

        def disable(dialog, buttons, listing):
            if "Disable" not in buttons and not getattr(dialog, "disabled_it", False):
                listing.setCurrentRow(0)  # The button reads Disable once the enabled extension is selected.
            elif not getattr(dialog, "disabled_it", False):
                buttons["Disable"].click()
                dialog.disabled_it = True
            elif listing.item(0).text() == f"{NAME} · Disabled" and not buttons["Extension options"].isEnabled():
                dialog.reject()

        def after_disable(extension_id, attempts=60):
            if errors:
                return
            dialog = controller.control_dialogs.get((extension_id, "options"))
            if dialog is None or not dialog.isVisible():
                steps.append("disabling it closes its options page")
                QTimer.singleShot(0, lambda: (manage(remove), after_remove(extension_id)))
            elif attempts:
                QTimer.singleShot(100, lambda: after_disable(extension_id, attempts - 1))
            else:
                fail("the options page of a disabled extension stayed open")

        def remove(dialog, buttons, listing):
            if not buttons["Remove"].isEnabled() and not getattr(dialog, "removed_it", False):
                listing.setCurrentRow(0)
            elif not getattr(dialog, "removed_it", False):
                buttons["Remove"].click()
                dialog.removed_it = True
            elif listing.count() == 0 and not buttons["Remove"].isEnabled() and buttons["Install unpacked…"].isEnabled():
                dialog.reject()

        def after_remove(extension_id):
            if errors:
                return
            if controller.installed() or remembered():
                fail(f"after removal: installed {list(controller.installed())}, remembered {remembered()}")
                return
            steps.append("removing it takes it out of the profile")
            window.close()

        def start():
            nonlocal controller
            if not page.session_ready():
                QTimer.singleShot(50, start)
                return
            controller = page.chrome_extensions
            if controller is None:
                fail("this build has no extension engine")
                return
            manage(install)
            if not errors:
                options_open()

        QTimer.singleShot(100, start)
        QTimer.singleShot(110000, lambda: fail("timed out"))

    desktop.main([], folder=profile, on_ready=ready)

expected_questions = [["Install Chrome extension?", f"{NAME}\n\nDeclared permissions\nstorage", "Install extension"],
                      ["Remove Chrome extension?", f"Remove {NAME} from this IGA profile?", "Remove extension"]]
if not errors and asked != expected_questions:
    errors.append(f"IGA asked {asked}")
print(json.dumps({"steps": steps, "asked": asked, "errors": errors}), flush=True)
if errors or len(steps) != 5:
    raise SystemExit("FAIL extension management")
print("PASS extension management: install, enable, options page, disable, remove")
