# IGA Browser

IGA is a small, private-by-default Chromium browser from AceMedia. It runs as an independent desktop app and
provides the same browser widget to AIO on the uConsole. It starts locally, caps open pages at four, and asks
for a download destination. Saved site logins and history are opt-in.

## Run from source

Use Python 3.11 or later in a virtual environment and run these commands from the checkout.

```sh
python -m pip install .
python -m iga_browser
```

Pass an HTTP or HTTPS URL after `python -m iga_browser` to open it on startup.
To run the unit tests and a sandboxed WebEngine smoke against a local page:

```sh
python -m unittest discover -s tests
python launcher.py --smoke-test
```

## Development builds

[Desktop CI](https://github.com/AceMedia/iga-browser/actions) runs the same unit tests and real browser smoke
on Linux x64, Windows x64, Apple Silicon and Intel macOS. Linux and macOS CI bundles are development builds. The macOS app is ad-hoc signed by the build and has no notarisation.
On Windows x64, run `IGA-Setup-windows-x64.exe` from the CI artifact. This per-user installer includes the
runtime, creates a Start menu shortcut and supports uninstalling from Windows Settings. Development installers
are unsigned. No separate Python installation is needed.

When Windows has a registered WSL 2 distribution, the **WSL** menu can open Linux IGA in it. This needs WSLg
and Linux IGA in that distribution. IGA looks on the distro’s PATH and then in `~/.local/bin`. The Windows and Linux editions use separate
profiles. IGA never installs or starts a distribution automatically. See [Microsoft’s WSLg setup](https://learn.microsoft.com/en-us/windows/wsl/tutorials/gui-apps).


## AIO and Ace OS

AIO imports the shared widget from a pinned source snapshot so offline archives and the Debian installer
can run without fetching Python dependencies or a second Git repository. Its Linux adapter owns settings,
uConsole navigation and profile locking. Consumers that only need the desktop browser can build the wheel
and use its `iga-browser` entry point.

## Licence and dependencies

IGA source retains the original MIT licence. Qt, PyQt and Chromium retain their own licences and notices.
PyQt and PyQt-WebEngine are available under GPL v3 or Riverbank's commercial licence. See
[Riverbank licensing](https://www.riverbankcomputing.com/software/pyqtwebengine/intro) and
[Qt WebEngine licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html) before redistributing binaries.

### Developer tools

Open **Developer → Developer Tools** or press **Ctrl+Shift+I** to inspect the current tab in a separate
window using Qt WebEngine’s bundled Chromium DevTools. It attaches locally inside the application.
