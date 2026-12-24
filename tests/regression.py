"""Run the browser feature regression suite with the Python of a candidate IGA build.

    <runtime>/python.exe tests/regression.py --installed --results <directory>

The suite needs the patched Qt WebEngine. It downloads the current uBlock Origin Lite
and NordVPN packages from the Chrome Web Store with IGA's own verified downloader, so
the checks use the same packages that a user installs. Every check runs in its own
process with a disposable profile. The exit status is nonzero when any check fails.

With --installed the fixtures run from a copy that has no iga_browser beside it, so they
import the package installed in the runtime. Without it they import this checkout.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
# A vendor check exits with this status, and prints this field in its result line, when
# everything IGA controls worked and only the vendor's own service did not answer.
VENDOR_SERVICE_UNAVAILABLE = 75
VENDOR_VERDICT = '"vendor_service_unavailable": true'
UBLOCK = "uBlock Origin Lite"
NORDVPN = "NordVPN"


def store_package(extension_id, folder):
    """Return an unpacked store package, or the reason it could not be fetched."""
    from PyQt6.QtWebEngineCore import qWebEngineChromiumVersion
    from iga_browser import extension_downloads

    name = extension_downloads.EXTENSIONS[extension_id]
    target = folder / extension_id
    target.mkdir()
    try:
        extension_downloads.download(extension_id, qWebEngineChromiumVersion(), target)
    except Exception as error:  # Report every download failure as a failed check.
        return None, f"Could not download {name} from the Chrome Web Store: {error}"
    version = json.loads((target / "manifest.json").read_text(encoding="utf-8")).get("version")
    print(f"Downloaded and verified {name} {version}.", flush=True)
    return target, None


def checks(source):
    """Name, fixture arguments, time limit, store package and whether a vendor service is needed."""
    fixtures = source / "tests" / "fixtures"
    network = fixtures / "native_extension_network.py"
    return [
        # Extension tabs, the tabs the extension must not reach, and settings kept across off and on.
        ("extension-tabs-install-restart-and-toggle", [fixtures / "native_extensions_smoke.py"], 400, None, False),
        ("extension-sign-in-callback", [fixtures / "native_extension_auth.py"], 90, None, False),
        ("extension-request-rules", [network, "dnr"], 180, None, False),
        ("extension-controlled-proxy", [network, "proxy"], 180, None, False),
        ("ublock-origin-lite-blocking", [network, "dnr"], 180, UBLOCK, False),
        ("ublock-origin-lite-popup", [fixtures / "native_ublock_popup.py"], 90, UBLOCK, False),
        ("nordvpn-sign-in-entry", [fixtures / "native_nordvpn_preflight.py"], 120, NORDVPN, True),
        ("private-tab-cookies", [fixtures / "private_cookies.py"], 90, None, False),
        ("private-tab-cookies-tracking-allowed", [fixtures / "private_cookies.py", "--allow"], 90, None, False),
        ("onion-handoff", [fixtures / "onion_safety.py"], 60, None, False),
        ("onion-handoff-tracking-allowed", [fixtures / "onion_safety.py", "--tracking-allowed"], 60, None, False),
        ("tor-tab-routing-and-cleanup", [fixtures / "tor_tab_controls.py"], 150, None, False),
        ("pages-and-split-tabs", [fixtures / "native_pages_and_split.py", source], 150, None, False),
        ("bookmarks", [fixtures / "bookmarks_smoke.py"], 150, None, False),
        ("site-permission-requests-refused", [fixtures / "permission_denial.py"], 120, None, False),
        ("local-agent-access", [fixtures / "agent_access.py"], 150, None, False),
        ("page-full-screen", [fixtures / "page_fullscreen.py"], 150, None, False),
        ("find-zoom-and-page-shortcuts", [fixtures / "find_and_zoom.py"], 150, None, False),
        ("extension-install-options-disable-remove", [fixtures / "native_extension_manage.py"], 150, None, False),
        ("download-save-and-cancel", [fixtures / "download_smoke.py"], 150, None, False),
        ("session-save-reopen-and-decline", [fixtures / "session_restore.py"], 360, None, False),
        ("first-launch-setup-and-tour", [fixtures / "onboarding_and_tour.py"], 480, None, False),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, required=True, help="Directory for one log per check")
    parser.add_argument("--installed", action="store_true",
                        help="Test the iga_browser package installed in this Python, not this checkout")
    parser.add_argument("--ublock", type=Path, help="Use this unpacked uBlock Origin Lite package")
    parser.add_argument("--nordvpn", type=Path, help="Use this unpacked NordVPN package")
    parser.add_argument("--strict", action="store_true",
                        help="Also fail when only a vendor's live service did not answer")
    parser.add_argument("--only", action="append", help="Run only the named check; repeat for several")
    args = parser.parse_args()
    args.results.mkdir(parents=True, exist_ok=True)
    if not args.installed:
        sys.path.insert(0, str(ROOT))

    from PyQt6.QtCore import qVersion
    import iga_browser
    from iga_browser import extension_downloads, updates

    package = Path(iga_browser.__file__).resolve().parent
    if args.installed and ROOT in package.parents:
        parser.error(f"--installed needs iga_browser installed in this Python, but it resolves to {package}")
    print(f"IGA {updates.CURRENT}, Python {sys.version.split()[0]}, Qt {qVersion()}", flush=True)
    print(f"Testing iga_browser from {package}", flush=True)
    environment = os.environ.copy()
    environment["PYTHONFAULTHANDLER"] = "1"
    if sys.platform.startswith("linux"):
        environment["QTWEBENGINE_DISABLE_SANDBOX"] = "1"

    failed = []
    inconclusive = []
    with TemporaryDirectory(prefix="iga-regression-", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        source = ROOT
        if args.installed:
            # Fixtures put their checkout first on the import path. This copy has no iga_browser there.
            source = folder / "source"
            shutil.copytree(ROOT / "tests", source / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        selected = checks(source)
        if args.only:
            unknown = sorted(set(args.only) - {check[0] for check in selected})
            if unknown:
                parser.error(f"Unknown checks: {', '.join(unknown)}")
            selected = [check for check in selected if check[0] in args.only]
        packages = {}
        supplied = {UBLOCK: args.ublock, NORDVPN: args.nordvpn}
        identifiers = {UBLOCK: extension_downloads.UBLOCK_LITE_ID, NORDVPN: extension_downloads.NORDVPN_ID}
        for needed in dict.fromkeys(check[3] for check in selected if check[3]):
            packages[needed] = ((supplied[needed].resolve(), None) if supplied[needed]
                                else store_package(identifiers[needed], folder))

        for name, command, limit, needed, vendor_service in selected:
            log = args.results / f"{name}.log"
            started = monotonic()
            addon, unavailable = packages.get(needed, (None, None))
            if unavailable:
                log.write_text(unavailable + "\n", encoding="utf-8")
                code = "the store package is unavailable"
            else:
                command = [*command, *([addon] if addon else [])]
                with log.open("w", encoding="utf-8", errors="replace") as output:
                    try:
                        code = subprocess.run([sys.executable, *map(str, command)], cwd=source, env=environment,
                                              stdout=output, stderr=subprocess.STDOUT, timeout=limit).returncode
                    except subprocess.TimeoutExpired:
                        code = f"no result after {limit} seconds"
                if code != 0:
                    with log.open("a", encoding="utf-8") as output:
                        output.write(f"\nregression.py: exit status {code}\n")
            vendor_only = (vendor_service and code == VENDOR_SERVICE_UNAVAILABLE and not args.strict
                           and VENDOR_VERDICT in log.read_text(encoding="utf-8", errors="replace"))
            status = "PASS" if code == 0 else "INCONCLUSIVE" if vendor_only else "FAIL"
            note = ", IGA's part passed but the vendor's service did not answer" if vendor_only else ""
            print(f"{status} {name} ({monotonic() - started:.0f}s{note})", flush=True)
            if status == "PASS":
                continue
            (inconclusive if vendor_only else failed).append(name)
            if vendor_only and os.environ.get("GITHUB_ACTIONS"):
                print(f"::warning title=IGA regression suite::{name} is inconclusive: the vendor's service "
                      "did not answer. Check it by hand before a release.", flush=True)
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in [line for line in lines if "gpu_channel_manager" not in line][-12:]:
                print("    " + line[:600], flush=True)
    if failed:
        print(f"{len(failed)} regression checks failed: {', '.join(failed)}", flush=True)
        return 1
    if inconclusive:
        print(f"Every check of IGA passed. Inconclusive because a vendor's service did not answer: "
              f"{', '.join(inconclusive)}", flush=True)
    else:
        print("All regression checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
