# Qt WebEngine extension network development

The patches in this directory apply to Qt WebEngine `v6.11.0`
(`60e3a868616b7122c0f6faa605e3d1a56474b2f9`) and its pinned Chromium
submodule (`2794a524285bd7ae6eaecd9b9545eed7adf2d05d`). The same patches also
pass `git apply --check` against the Qt `v6.11.2` sources
(`a33fa2a897e5ee58e385b3f88dc247d99fca56db`) and its Chromium submodule
(`5170777d28bee1ce92cc693a0dbf2ad01492e5cf`). Both builds require runtime
validation before release.

- The extension loader indexes static Manifest V3 rulesets and stores their
  checksums for Chromium’s rules monitor. The regular profile runs Chromium’s
  WebRequest URL loader alongside Qt’s existing request interceptor.
- The Qt login delegate gives the regular profile’s extension handler a chance
  to answer a proxy authentication challenge. Qt can still prompt if the
  extension declines the challenge.
- The profile’s network contexts follow live changes to an extension-controlled
  proxy preference and return to the regular proxy configuration when it clears.
  The extension preference store attaches to regular profiles, and the proxy
  monitor rebinds when Qt replaces a profile’s preference service.
- Chromium’s permissions port reports granted permissions through `getAll` and
  `contains` and routes permission changes through `onAdded` and `onRemoved`.
  It uses the permission set of the calling extension and dispatches events to
  that extension in its own profile.
- Chromium’s proxy setting uses its existing configuration parser and
  extension preference store for `get`, `set` and `clear`. The binding
  checks the extension’s proxy permission and limits changes to its
  regular profile. The profile reports effective setting changes to its
  permitted listeners and forwards proxy errors from its network contexts.
- The WebRTC IP handling setting reaches live renderers in the same profile.
  A policy set on the command line takes precedence.
- Chrome tab and window commands use IGA's regular tab strip and native
  window. Tab messages and main-frame navigation events stay in the same
  Qt profile. Extension controls can dismiss their popup after opening a
  foreground sign-in tab.

In a clean Qt WebEngine checkout at the pinned tag, apply
`qt-6.11.0-extension-network.patch` from its root and
`qt-chromium-140-extension-apis.patch` from `src/3rdparty/chromium`.
Use `git apply --check` before applying each patch. Follow the
[Qt WebEngine build requirements](https://doc.qt.io/qt-6.11/qtwebengine-platform-notes.html)
and use a matching Qt runtime and PyQt binding in an isolated Windows build.

Optional permission requests still need an IGA consent prompt, and permission
removal needs Chromium’s permission updater. The window bridge handles
IGA's existing window. Creation of additional windows through the extension
API and NordVPN's actual account sign-in still need validation and coverage.

Before enabling either extension in a release, run the loopback checks described
in [CONTRIBUTING.md](../../CONTRIBUTING.md) and verify the unmodified vendor
packages in IGA’s ordinary tabs. Verify NordVPN sign-in, traffic egress,
disconnect and the private and Tor routing boundaries.

On Windows, `test-windows.ps1` copies the selected IGA runtime to a fresh
test directory and overlays the compiled WebEngine DLLs, helper process
and resources. Build the `WebEngineWidgets`, `WebEngineQuick`,
`WebEngineQuickDelegatesQml`, `QtWebEngineProcess`, `qtwebenginequickplugin`
and `qtwebenginequickdelegatesplugin` targets. Short source and build paths
help Windows compilers resolve Chromium’s generated includes. Use
`-QtConfiguration Release` for a
`Release` build. The scripts default to `RelWithDebInfo`. If the copied
runtime uses a different Qt patch release, pass `-QtVersion`,
`-QtWheelDirectory` and `-PipPython` with the matching Windows runtime wheels
and a Python executable with pip. It runs the Manifest V3 ruleset fixture, the unmodified
uBlock Origin Lite package and the authenticated proxy fixture through
IGA itself. Use the separate results directory for the logs and the
disposable runtime. The proxy fixture uses loopback credentials. Vendor
sign-in and egress verification are a separate release check.

With `-NordVPNPackage`, the same runner also checks the pinned vendor
extension can open a loaded Nord Account sign-in page in a regular IGA
tab. It uses a fresh profile and stops before account credentials.

After the sign-in entry check passes, use `python.exe` from the isolated
runtime to run `tests/fixtures/native_nordvpn_preflight.py <extension-directory> --live-routing`.
Sign in and connect using NordVPN's controls in IGA. The fixture checks that
NordVPN controls the regular profile’s proxy, an ordinary IGA tab changes its
public egress address, a private tab retains its original address, and
disconnect restores the ordinary tab’s route. The fixture uses ipify to
observe egress and reports the comparison results without logging addresses.
Verify the Tor route separately before release.

To build a Windows installer with a validated WebEngine build, pass
`-QtWebEngineBuild` and `-QtVersion` to `packaging/windows/build.ps1` in a fresh
packaging checkout with the IGA wheel ready. Pass `-QtConfiguration` if the
engine was built as `Release`. The installer bundles matching
Qt runtime wheels and the patched engine, and carries the source references
and patches under `runtime/qtwebengine-source`.
In an isolated Windows test environment, run `packaging/windows/test-installer.ps1`
with `-ExpectedQtVersion` and `-ExpectedWebEngineSha256` from the verified
runtime. This checks that an in-place upgrade installs the engine that passed
the vendor tests.

Keep a copy of the tested engine with `export-windows-runtime.ps1`. Supply the
Qt build directory, a new destination directory, the version and build
configuration, and the SHA-256 of the core DLL from the verified runtime. The
archive contains the binaries and resources required by IGA, plus a checksum
manifest. For later app-only releases, use that directory as `-QtWebEngineBuild`.
The packager checks the manifest before copying any engine files. Keep the
archive alongside the corresponding Qt and Chromium source revisions and patch
files. Rebuild the engine when its sources or Qt runtime version change.

## The engine that releases ship

Windows releases always contain the patched engine. `engine.json` pins one
verified export by the SHA-256 of its archive and of `Qt6WebEngineCore.dll`.
The pull-request build and the release build both run `fetch-engine.ps1`, which
downloads that archive from this repository's releases, checks it against the
pin and against the manifest inside it, and hands it to `build.ps1`. The
installer test then fails unless the installed browser loads exactly that
engine, so a build with the stock engine cannot pass.

To ship a new engine: build and validate it as described above, archive it with
`export-windows-runtime.ps1`, zip the archive directory's contents, attach the
zip to a new release tagged `qtwebengine-<Qt version>-<first 12 hex digits of
the core DLL's SHA-256>`, and update `engine.json` and, if the Qt version
changed, `packaging/windows/requirements-lock.txt` in one pull request. Keep old
engine releases: earlier tags need them to rebuild.

The engine is compiled outside GitHub Actions because a Chromium build does not
fit a hosted runner. Its source is Qt WebEngine at the revisions named at the
top of this file plus the two patches here.