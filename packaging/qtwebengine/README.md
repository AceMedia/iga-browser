# Qt WebEngine extension network development

The patches in this directory apply to Qt WebEngine `v6.11.0`
(`60e3a868616b7122c0f6faa605e3d1a56474b2f9`) and its pinned Chromium
submodule (`2794a524285bd7ae6eaecd9b9545eed7adf2d05d`). It is a source
candidate awaiting compilation and runtime validation.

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
and resources. It runs the Manifest V3 ruleset fixture, the unmodified
uBlock Origin Lite package and the authenticated proxy fixture through
IGA itself. Use the separate results directory for the logs and the
disposable runtime. The proxy fixture uses loopback credentials. Vendor
sign-in and egress verification are a separate release check.

With `-NordVPNPackage`, the same runner also checks the pinned vendor
extension can open a loaded Nord Account sign-in page in a regular IGA
tab. It uses a fresh profile and stops before account credentials.
