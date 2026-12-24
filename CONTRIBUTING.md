# Contributing to IGA

Read the [Development guide](https://github.com/AceMedia/iga-browser/wiki/Development) before changing the shared widget or desktop packaging.

- Keep platform-specific launch and window code in the desktop host. Keep settings and profile behaviour compatible with the AIO adapter.
- Run the unit suite and the sandboxed loopback smoke. Report the operating system, architecture and exact package you tested.
- For an installer change, verify a fresh install, an in-place upgrade from the previous release and a normal uninstall using disposable profiles.
- Include focused reproduction steps and screenshots where they help. Remove personal browsing data before publishing anything.

## Feature regression suite

Run the suite with the Python of the candidate IGA build before a release. The Windows
installer test runs it in the installed runtime, so a build that fails it is never uploaded.

```text
<runtime>/python.exe tests/regression.py --installed --results build/regression-logs
```

`--installed` tests the `iga_browser` package inside that runtime. Leave it out to test this
checkout with any Python that has the patched engine. The NordVPN check is reported as
inconclusive, without failing the run, only when IGA loaded the package, opened its popup
and passed on the sign-in request but Nord's page did not load. `--strict` fails on that too.

It downloads the current uBlock Origin Lite and NordVPN packages from the Chrome Web Store
with IGA's own verified downloader, then checks extension tabs, installing and re-enabling
an extension, request rules, extension-controlled proxying, uBlock Origin Lite blocking and
its popup, the NordVPN sign-in entry, private tab cookies, onion hand-off, Tor tab routing
and split tabs. It needs the patched Qt WebEngine and access to the store and to Nord Account.
It does not sign in to NordVPN or route traffic through it.

## Native extension network checks

Use the Python environment from the candidate IGA build. These checks use separate
Qt profiles and loopback servers. They exit nonzero when the requested engine
feature is missing.

```text
python tests/fixtures/native_extension_network.py dnr
python tests/fixtures/native_extension_network.py dnr path/to/unpacked/uBlock-Origin-Lite
python tests/fixtures/native_extension_network.py proxy
```

The ruleset checks require the ad script to be blocked in the regular profile
while the extension is enabled and to load in the private profile and after
disabling the extension. The proxy check exercises a profile-scoped PAC setting
and a real authentication challenge with fixture credentials. Check the vendor
extension's sign-in and connection flow separately before claiming NordVPN
compatibility.

By submitting a contribution, you agree to license it under the repository’s [MIT licence](LICENSE). Include the applicable licence and attribution for third-party material you add.
