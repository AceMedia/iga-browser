"""First launch setup, the setup wizard's choices, and the browser tour.

Runs itself once per stage so that each stage is a fresh start of IGA:
  first   a real first launch offers setup once; choosing private browsing is saved and applied
  second  the next launch of that profile does not offer setup again
  wizard  each choice in the wizard saves the settings it describes; "Keep my settings" changes none
  tour    the tour opens from Help, points at a visible control on every step, and ends
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
if sys.platform.startswith("linux"):
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

KEYS = ("iga_keep_site_data", "iga_clear_on_close", "iga_history", "restore_tabs", "iga_allow_tracking")


def saved(profile):
    from PyQt6.QtCore import QSettings
    settings = QSettings(str(Path(profile) / "settings.ini"), QSettings.Format.IniFormat)
    values = {key: (settings.value(key, type=bool) if settings.contains(key) else None) for key in KEYS}
    values["iga_search"] = settings.value("iga_search") if settings.contains("iga_search") else None
    values["seen"] = settings.value("browser_setup_seen", False, type=bool)
    return values


def drive(app, plan, problems):
    """Answer the next setup wizard that opens: choose `mode`, then follow `plan`."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QCheckBox, QComboBox, QLabel, QRadioButton, QWizard

    def act(attempts=100):
        wizard = next((item for item in app.topLevelWidgets() if isinstance(item, QWizard) and item.isVisible()), None)
        if wizard is None:
            if attempts:
                QTimer.singleShot(50, lambda: act(attempts - 1))
            else:
                problems.append("the setup wizard did not open")
            return
        try:
            seen = {"title": wizard.windowTitle(),
                    "choices": [button.text() for button in wizard.findChildren(QRadioButton)],
                    "default": next(button.text() for button in wizard.findChildren(QRadioButton) if button.isChecked())}
            plan["seen"] = seen
            if plan["mode"] is None:
                wizard.button(QWizard.WizardButton.CancelButton).click()
                return
            next(button for button in wizard.findChildren(QRadioButton) if button.text() == plan["mode"]).setChecked(True)
            wizard.button(QWizard.WizardButton.NextButton).click()
            page = wizard.currentPage()
            seen["second_page"] = page.title()
            seen["summary"] = next((label.text() for label in page.findChildren(QLabel)
                                    if label.isVisible() and label.wordWrap()), "")
            boxes = {box.text(): box for box in page.findChildren(QCheckBox)}
            seen["boxes_shown"] = sorted(text for text, box in boxes.items() if box.isVisible())
            for text, value in plan.get("boxes", {}).items():
                boxes[text].setChecked(value)
            if plan.get("search"):
                wizard.button(QWizard.WizardButton.NextButton).click()
                engine = wizard.currentPage().findChild(QComboBox)
                seen["engines"] = [engine.itemData(index) for index in range(engine.count())]
                engine.setCurrentIndex(engine.findData(plan["search"]))
            wizard.button(QWizard.WizardButton.FinishButton).click()
        except Exception as error:  # A slot must not raise: report it and let the wizard close.
            problems.append(f"driving the wizard: {error!r}")
            wizard.reject()

    QTimer.singleShot(50, act)


def launch(stage, profile, report):
    """A real launch, as a person starts IGA: no test hook into the window."""
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from iga_browser import desktop, onboarding, updates

    result = {"offered": 0, "problems": []}
    plan = {"mode": "Private-focused browsing"}
    real_setup, real_menu = onboarding.open_setup, updates.add_menu

    def setup(parent, settings):
        result["offered"] += 1
        drive(QApplication.instance(), plan, result["problems"])
        return real_setup(parent, settings)

    def menu(window, *args, **kwargs):
        kwargs["enabled"] = False  # This check must not ask the update server anything.

        def finish():
            result["wizard"] = plan.get("seen")
            result["applied"] = {key: bool(window.settings.get(key)) for key in KEYS if key in window.settings}
            result["tour_opened"] = getattr(window, "iga_tour", None) is not None
            view = window.centralWidget().agent_view()
            result["temporary_site_data"] = None if view is None else view.page().profile().isOffTheRecord()
            Path(report).write_text(json.dumps(result), encoding="utf-8")
            window.close()

        def when_shown():
            # Count from when the window is on screen: IGA times the tour from there too.
            QTimer.singleShot(3500, finish) if window.isVisible() else QTimer.singleShot(50, when_shown)

        QTimer.singleShot(0, when_shown)
        return real_menu(window, *args, **kwargs)

    onboarding.open_setup, updates.add_menu = setup, menu
    updates.release_notice = lambda *args, **kwargs: None
    return desktop.main([], folder=Path(profile))


def wizard_choices(report):
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication
    from iga_browser import onboarding

    app = QApplication([sys.argv[0]])
    results, problems = {}, []
    cases = {
        "regular": {"mode": "Regular browsing"},
        "private": {"mode": "Private-focused browsing"},
        "custom": {"mode": "Custom setup", "search": "duckduckgo",
                   "boxes": {"Keep site logins and data": True,
                             "Save regular browsing history for suggestions": True,
                             "Remember regular tabs for the next launch": True,
                             "Allow third-party cookies and known trackers": False}},
        "custom-temporary": {"mode": "Custom setup", "search": "duckduckgo",
                             "boxes": {"Keep site logins and data": False,
                                       "Save regular browsing history for suggestions": False,
                                       "Remember regular tabs for the next launch": False,
                                       "Allow third-party cookies and known trackers": True}},
        "kept": {"mode": None},
    }
    with tempfile.TemporaryDirectory(prefix="iga-setup-wizard-", ignore_cleanup_errors=True) as directory:
        for name, plan in cases.items():
            profile = Path(directory) / name
            profile.mkdir()
            settings = QSettings(str(profile / "settings.ini"), QSettings.Format.IniFormat)
            # Start from the opposite of what each choice should save, so an unchanged value shows.
            before = {"iga_keep_site_data": name in ("private", "custom-temporary"), "iga_clear_on_close": True,
                      "iga_history": name in ("private", "custom-temporary"),
                      "restore_tabs": name != "custom", "iga_allow_tracking": name != "custom-temporary"}
            for key, value in before.items():
                settings.setValue(key, value)
            settings.sync()
            drive(app, plan, problems)
            accepted = onboarding.open_setup(None, settings)
            del settings
            results[name] = {"accepted": accepted, "before": before, "after": saved(profile), "seen": plan.get("seen")}
    Path(report).write_text(json.dumps({"cases": results, "problems": problems}), encoding="utf-8")
    return 0


def tour_steps(report):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QMenu
    from iga_browser import desktop, tour

    result = {"steps": [], "problems": []}
    with tempfile.TemporaryDirectory(prefix="iga-tour-", ignore_cleanup_errors=True) as directory:
        def ready(app, window):
            page = window.centralWidget()

            def finish():
                Path(report).write_text(json.dumps(result), encoding="utf-8")
                window.close()

            def walk():
                try:
                    action = next(action for menu in app.allWidgets() if isinstance(menu, QMenu)
                                  for action in menu.actions() if action.text() == "Browser tour")
                    action.trigger()
                    overlay = window.iga_tour
                    result["covers_window"] = overlay.isVisible() and overlay.geometry() == window.rect()
                    result["back_at_start"] = overlay.back.isEnabled()
                    action.trigger()
                    result["second_open_reuses"] = window.iga_tour is overlay
                    for index in range(len(tour.STEPS)):
                        target = overlay.target(tour.STEPS[index][2])
                        result["steps"].append({
                            "counter": overlay.counter.text(), "heading": overlay.heading.text(),
                            "button": overlay.next.text(),
                            "points_at": None if target is None or not target.isVisible() else
                            (target.accessibleName() or target.objectName() or type(target).__name__),
                            "spotlight": overlay.target_rect is not None,
                            "card_inside": overlay.rect().contains(overlay.card.geometry())})
                        if index == 1:  # Back returns to the step before, then Next comes forward again.
                            overlay.back.click()
                            result["back_goes_back"] = overlay.counter.text()
                            overlay.next.click()
                        overlay.next.click()
                    result["done_ends"] = window.iga_tour is None and not overlay.isVisible()
                    action.trigger()
                    again = window.iga_tour
                    result["replay_starts_at"] = again.counter.text()
                    again.skip.click()
                    result["skip_ends"] = window.iga_tour is None
                    action.trigger()
                    window.iga_tour.shortcut.activated.emit()
                    result["escape_ends"] = window.iga_tour is None
                except Exception as error:
                    result["problems"].append(repr(error))
                finish()

            def wait(attempts=150):
                if page.agent_view() is not None and page.session_ready():
                    QTimer.singleShot(300, walk)
                elif attempts:
                    QTimer.singleShot(100, lambda: wait(attempts - 1))
                else:
                    result["problems"].append("IGA did not finish starting")
                    finish()

            wait()

        desktop.main([], folder=Path(directory), on_ready=ready)
    return 0


def stage(name, *arguments, timeout=120):
    with tempfile.TemporaryDirectory(prefix="iga-setup-report-", ignore_cleanup_errors=True) as directory:
        report = Path(directory) / "report.json"
        run = subprocess.run([sys.executable, __file__, name, *map(str, arguments), str(report)],
                             capture_output=True, text=True, timeout=timeout)
        if run.returncode or not report.exists():
            raise SystemExit(f"FAIL {name}: exit {run.returncode}\n{run.stdout[-1500:]}\n{run.stderr[-3000:]}")
        return json.loads(report.read_text(encoding="utf-8"))


def expect(condition, message, failures):
    if not condition:
        failures.append(message)


def main():
    failures = []
    private = {"iga_keep_site_data": False, "iga_clear_on_close": False, "iga_history": False,
               "restore_tabs": False, "iga_allow_tracking": False}
    with tempfile.TemporaryDirectory(prefix="iga-first-launch-", ignore_cleanup_errors=True) as directory:
        profile = Path(directory) / "profile"  # It must not exist yet: that is what makes a launch the first.
        first = stage("first", profile)
        first_saved = saved(profile)
        second = stage("second", profile)
        second_saved = saved(profile)
        # A profile from before setup existed: the folder is there, every choice is on, and it was never asked.
        from PyQt6.QtCore import QSettings
        older = Path(directory) / "older"
        older.mkdir()
        settings = QSettings(str(older / "settings.ini"), QSettings.Format.IniFormat)
        for key in KEYS:
            settings.setValue(key, True)
        settings.sync()
        del settings
        existing = stage("first", older)
        existing_saved = saved(older)
    expect(existing["offered"] == 1 and not existing["problems"],
           f"an existing profile that was never asked was offered setup {existing['offered']} times", failures)
    expect({key: existing_saved[key] for key in KEYS} == private and existing_saved["seen"],
           f"choosing private browsing on an existing profile saved {existing_saved}", failures)
    expect(first["offered"] == 1, f"a first launch offered setup {first['offered']} times", failures)
    expect(not first["problems"], f"first launch: {first['problems']}", failures)
    expect((first.get("wizard") or {}).get("default") == "Custom setup",
           f"setup did not open on Custom setup: {first.get('wizard')}", failures)
    expect({key: first_saved[key] for key in KEYS} == private and first_saved["seen"],
           f"choosing private browsing at first launch saved {first_saved}", failures)
    applied = first.get("applied") or {}
    expect(len(applied) >= 4 and all(private[key] == value for key, value in applied.items())
           and first.get("temporary_site_data") is True,
           f"the window opened at first launch did not use the private choice: {applied}, "
           f"temporary site data {first.get('temporary_site_data')}", failures)
    expect(second.get("temporary_site_data") is True, "the second launch did not keep site data temporary", failures)
    expect(second["offered"] == 0, "the second launch offered setup again", failures)
    expect(first.get("tour_opened") is True, "the tour did not open after setup on a first launch", failures)
    expect(second.get("tour_opened") is False, "the tour opened again on the second launch", failures)
    expect(existing.get("tour_opened") is False, "the tour opened on a profile that already existed", failures)
    expect(second_saved == first_saved, f"the second launch changed the saved setup: {second_saved}", failures)

    wizard = stage("wizard")
    cases = wizard["cases"]
    expect(not wizard["problems"], f"wizard: {wizard['problems']}", failures)
    wanted = {
        "regular": {"iga_keep_site_data": True, "iga_clear_on_close": False, "iga_history": True,
                    "restore_tabs": True, "iga_allow_tracking": True},  # the last two are left as they were
        "private": private,
        "custom": {"iga_keep_site_data": True, "iga_clear_on_close": False, "iga_history": True,
                   "restore_tabs": True, "iga_allow_tracking": False},
        "custom-temporary": {"iga_keep_site_data": False, "iga_clear_on_close": True, "iga_history": False,
                             "restore_tabs": False, "iga_allow_tracking": True},
    }
    for name, values in wanted.items():
        after = cases[name]["after"]
        expect(cases[name]["accepted"] and {key: after[key] for key in KEYS} == values and after["seen"],
               f"{name} setup saved {after}, wanted {values}", failures)
    for name in ("custom", "custom-temporary"):
        expect(cases[name]["after"]["iga_search"] == "duckduckgo",
               f"{name} setup saved search {cases[name]['after']['iga_search']}", failures)
        expect(len(cases[name]["seen"]["boxes_shown"]) == 4 and "custom" not in cases[name]["seen"]["engines"],
               f"{name} setup showed {cases[name]['seen']}", failures)
    for name in ("regular", "private"):
        seen = cases[name]["seen"]
        expect(seen["second_page"] == "Confirm your setup" and not seen["boxes_shown"] and seen["summary"],
               f"{name} setup did not show a plain confirmation: {seen}", failures)
        expect(cases[name]["after"]["iga_search"] is None, f"{name} setup changed the search service", failures)
    expect("temporary site data" in cases["private"]["seen"]["summary"]
           and "keep site logins" in cases["regular"]["seen"]["summary"],
           "the confirmation text does not describe the choice made", failures)
    kept = cases["kept"]
    expect(not kept["accepted"] and {key: kept["after"][key] for key in KEYS} == kept["before"] and kept["after"]["seen"],
           f"\"Keep my settings\" changed them or will ask again: {kept}", failures)

    tour = stage("tour")
    steps = tour["steps"]
    expect(not tour["problems"], f"tour: {tour['problems']}", failures)
    expect(len(steps) == 9 and [step["counter"] for step in steps] == [f"{n} / 9" for n in range(1, 10)],
           f"the tour did not walk nine steps: {[step['counter'] for step in steps]}", failures)
    wanted_targets = ("Back", "IGA's open pages", "Open pages", "New tab", "New private tab", "Bookmark",
                      "Settings", "Developer", "Help")
    wrong = [(step["heading"], step["points_at"]) for step, name in zip(steps, wanted_targets)
             if not (step["points_at"] or "").startswith(name)]
    expect(not wrong, f"tour steps that point at the wrong control: {wrong}", failures)
    lost = [step["heading"] for step in steps if not step["spotlight"] or not step["points_at"]]
    expect(not lost, f"tour steps that point at nothing: {lost}", failures)
    expect(all(step["card_inside"] for step in steps), "a tour card is outside the window", failures)
    expect([step["button"] for step in steps] == ["Next"] * 8 + ["Done"], "the last step does not offer Done", failures)
    for key, value in (("covers_window", True), ("back_at_start", False), ("second_open_reuses", True),
                       ("back_goes_back", "1 / 9"), ("done_ends", True), ("replay_starts_at", "1 / 9"),
                       ("skip_ends", True), ("escape_ends", True)):
        expect(tour.get(key) == value, f"tour: {key} is {tour.get(key)!r}", failures)

    print(json.dumps({"first_launch": first, "second_launch": second,
                      "tour_points_at": [step["points_at"] for step in steps], "failures": failures}))
    if failures:
        raise SystemExit("FAIL " + "; ".join(failures))
    print("PASS setup and tour: first launch, each setup choice, keep my settings, and the nine tour steps")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("first", "second"):
        raise SystemExit(launch(sys.argv[1], sys.argv[2], sys.argv[3]))
    if len(sys.argv) > 1 and sys.argv[1] == "wizard":
        raise SystemExit(wizard_choices(sys.argv[2]))
    if len(sys.argv) > 1 and sys.argv[1] == "tour":
        raise SystemExit(tour_steps(sys.argv[2]))
    main()
