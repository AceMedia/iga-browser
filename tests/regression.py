"""Run the browser feature regression suite with the Python of a candidate IGA build.

    <runtime>/python.exe tests/regression.py --results <directory>

The suite needs the patched Qt WebEngine. It downloads the current uBlock Origin Lite
and NordVPN packages from the Chrome Web Store with IGA's own verified downloader, so
the checks use the same packages that a user installs. Every check runs in its own
process with a disposable profile. The exit status is nonzero when any check fails.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT))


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
    import json
    version = json.loads((target / "manifest.json").read_text(encoding="utf-8")).get("version")
    print(f"Downloaded and verified {name} {version}.", flush=True)
    return target, None


def checks(ublock, nordvpn):
    network = FIXTURES / "native_extension_network.py"
    return [
        # Extension tabs, the tabs the extension must not reach, and settings kept across off and on.
        ("extension-tabs-install-restart-and-toggle", [FIXTURES / "native_extensions_smoke.py"], 180, None),
        ("extension-sign-in-callback", [FIXTURES / "native_extension_auth.py"], 90, None),
        ("extension-request-rules", [network, "dnr"], 180, None),
        ("extension-controlled-proxy", [network, "proxy"], 180, None),
        ("ublock-origin-lite-blocking", [network, "dnr", ublock[0]], 180, ublock[1]),
        ("ublock-origin-lite-popup", [FIXTURES / "native_ublock_popup.py", ublock[0]], 90, ublock[1]),
        ("nordvpn-sign-in-entry", [FIXTURES / "native_nordvpn_preflight.py", nordvpn[0]], 120, nordvpn[1], True),
        ("private-tab-cookies", [FIXTURES / "private_cookies.py"], 90, None),
        ("private-tab-cookies-tracking-allowed", [FIXTURES / "private_cookies.py", "--allow"], 90, None),
        ("onion-handoff", [FIXTURES / "onion_safety.py"], 60, None),
        ("onion-handoff-tracking-allowed", [FIXTURES / "onion_safety.py", "--tracking-allowed"], 60, None),
        ("tor-tab-routing-and-cleanup", [FIXTURES / "tor_tab_controls.py"], 150, None),
        ("pages-and-split-tabs", [FIXTURES / "native_pages_and_split.py", ROOT], 150, None),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, required=True, help="Directory for one log per check")
    parser.add_argument("--ublock", type=Path, help="Use this unpacked uBlock Origin Lite package")
    parser.add_argument("--nordvpn", type=Path, help="Use this unpacked NordVPN package")
    parser.add_argument("--strict", action="store_true",
                        help="Also fail when a check that needs a vendor's live service fails")
    parser.add_argument("--only", action="append", help="Run only the named check; repeat for several")
    args = parser.parse_args()
    args.results.mkdir(parents=True, exist_ok=True)

    from PyQt6.QtCore import qVersion
    from iga_browser import extension_downloads, updates

    print(f"IGA {updates.CURRENT}, Python {sys.version.split()[0]}, Qt {qVersion()}", flush=True)
    environment = os.environ.copy()
    environment["PYTHONFAULTHANDLER"] = "1"
    if sys.platform.startswith("linux"):
        environment["QTWEBENGINE_DISABLE_SANDBOX"] = "1"

    failed = []
    warned = []
    with TemporaryDirectory(prefix="iga-regression-", ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        ublock = ((args.ublock.resolve(), None) if args.ublock
                  else store_package(extension_downloads.UBLOCK_LITE_ID, folder))
        nordvpn = ((args.nordvpn.resolve(), None) if args.nordvpn
                   else store_package(extension_downloads.NORDVPN_ID, folder))
        for name, command, limit, unavailable, *vendor_service in checks(ublock, nordvpn):
            if args.only and name not in args.only:
                continue
            log = args.results / f"{name}.log"
            started = monotonic()
            if unavailable:
                log.write_text(unavailable + "\n", encoding="utf-8")
                status = "FAIL"
            else:
                with log.open("w", encoding="utf-8", errors="replace") as output:
                    try:
                        code = subprocess.run([sys.executable, *map(str, command)], cwd=ROOT, env=environment,
                                              stdout=output, stderr=subprocess.STDOUT, timeout=limit).returncode
                    except subprocess.TimeoutExpired:
                        code = f"no result after {limit} seconds"
                status = "PASS" if code == 0 else "FAIL"
                if code != 0:
                    with log.open("a", encoding="utf-8") as output:
                        output.write(f"\nregression.py: exit status {code}\n")
            blocking = args.strict or not vendor_service
            note = "" if status == "PASS" or blocking else ", needs the vendor's live service, not blocking"
            print(f"{status} {name} ({monotonic() - started:.0f}s{note})", flush=True)
            if status == "FAIL":
                (failed if blocking else warned).append(name)
                if not blocking and os.environ.get("GITHUB_ACTIONS"):
                    print(f"::warning title=IGA regression suite::{name} failed. See the regression logs.",
                          flush=True)
                lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in [line for line in lines if "gpu_channel_manager" not in line][-12:]:
                    print("    " + line, flush=True)
    if failed:
        print(f"{len(failed)} regression checks failed: {', '.join(failed)}", flush=True)
        return 1
    if warned:
        print(f"Blocking checks passed. Failed without blocking: {', '.join(warned)}", flush=True)
    else:
        print("All regression checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
