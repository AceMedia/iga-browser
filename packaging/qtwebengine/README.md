# Qt WebEngine extension network development

The patch in this directory applies to Qt WebEngine `v6.11.0`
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

In a clean Qt WebEngine checkout at the pinned tag, run
`git apply --check PATH_TO_PATCH` before `git apply PATH_TO_PATCH`. Follow the
[Qt WebEngine build requirements](https://doc.qt.io/qt-6.11/qtwebengine-platform-notes.html)
and use a matching Qt runtime and PyQt binding in an isolated Windows build.

The API work still includes exposing the permissions functions and events used
by uBlock Origin Lite, and wiring the proxy, privacy and window APIs used by
NordVPN to the IGA profile and window model. This patch supplies the underlying
network integration points.

Before enabling either extension in a release, run the loopback checks described
in [CONTRIBUTING.md](../../CONTRIBUTING.md) and verify the unmodified vendor
packages in IGA’s ordinary tabs. Verify NordVPN sign-in, traffic egress,
disconnect and the private and Tor routing boundaries.
