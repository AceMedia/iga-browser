# Contributing to IGA

Read the [Development guide](https://github.com/AceMedia/iga-browser/wiki/Development) before changing the shared widget or desktop packaging.

- Keep platform-specific launch and window code in the desktop host. Keep settings and profile behaviour compatible with the AIO adapter.
- Run the unit suite and the sandboxed loopback smoke. Report the operating system, architecture and exact package you tested.
- For an installer change, verify a fresh install, an in-place upgrade from the previous release and a normal uninstall using disposable profiles.
- Include focused reproduction steps and screenshots where they help. Remove personal browsing data before publishing anything.

By submitting a contribution, you agree to license it under the repository’s [MIT licence](LICENSE). Include the applicable licence and attribution for third-party material you add.
