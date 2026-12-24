<div align="center">

<a href="https://iga.acemedia.ninja/">
<picture>
<source media="(prefers-color-scheme: light)" srcset="docs/img/iga-banner-light.png">
<img alt="Ace IGA Browser. A small Chromium browser, private by default." src="docs/img/iga-banner-dark.png" width="100%">
</picture>
</a>

# IGA Browser

[![Latest preview](https://img.shields.io/github/v/release/AceMedia/iga-browser?include_prereleases&filter=v*&style=flat-square&label=Latest%20preview&color=ff799e&labelColor=20151f)](https://github.com/AceMedia/iga-browser/releases)
[![Desktop builds](https://github.com/AceMedia/iga-browser/actions/workflows/build.yml/badge.svg)](https://github.com/AceMedia/iga-browser/actions/workflows/build.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-ff799e?style=flat-square&labelColor=20151f)](LICENSE)

**[Download](https://iga.acemedia.ninja/#builds)** · **[Features](https://iga.acemedia.ninja/features/)** · **[Manual](https://github.com/AceMedia/iga-browser/wiki)** · **[Troubleshooting](https://github.com/AceMedia/iga-browser/wiki/Troubleshooting)** · **[Website](https://iga.acemedia.ninja/)**

</div>

---

I built IGA so I could open a manual or follow a link on my uConsole while I had AIO running. It grew into a small Chromium browser I could also use on a desktop. It starts on a local page and only opens a website when you ask it to.

## What you get

Browse the complete [Features](https://iga.acemedia.ninja/features/) page, or jump into a guide.

- [Everyday browsing](https://iga.acemedia.ninja/blog/everyday-browsing-in-iga/)
- [Python and terminal workspaces](https://iga.acemedia.ninja/blog/python-and-terminal-workspaces/)
- [Developer tools and diagnostics](https://iga.acemedia.ninja/blog/develop-and-diagnose-in-iga/)
- [Chrome extension tabs](https://iga.acemedia.ninja/blog/extension-tabs/)

| Feature | How it works |
| --- | --- |
| Privacy and logins | Choose regular, private-focused or custom browsing. IGA blocks third-party storage and requests to known tracking hosts by default. The shield opens a private tab with temporary site data. |
| Compact browsing | Up to 12 desktop web tabs, keyboard shortcuts, a download destination chooser and an option to turn page images off. |
| Appearance | The desktop app has light, dark and system modes, with a choice of accent colours. |
| Developer Tools | Open the Developer menu or press **Ctrl+Shift+I** to inspect the current desktop page with Chromium DevTools. |
| Chrome extensions | Windows Preview 50 runs compatible Manifest V3 extensions in dedicated extension tabs. [Extension guide](https://github.com/AceMedia/iga-browser/wiki/Chrome-extensions) |
| Shared runtime | The same browser widget powers the standalone desktop app and the optional uConsole Ops tab. |

![IGA Preview 35 with a private tab open](https://iga.acemedia.ninja/assets/preview35/preview35-private-tab.png)

[Private-tab walkthrough (GIF)](https://iga.acemedia.ninja/assets/preview35/preview35-private-tab.gif) · [Centred window resizing (GIF)](https://iga.acemedia.ninja/assets/preview35/preview35-alt-resize.gif)

## Install

| Platform | Where to start |
| --- | --- |
| Windows x64 | Download the [Windows setup](https://iga.acemedia.ninja/#builds). It includes its runtime and installs per user. The preview is unsigned and Windows may show a warning. |
| Linux x64 and macOS | Choose your architecture in the [current downloads](https://iga.acemedia.ninja/#builds). macOS builds are ad-hoc signed and await notarisation. |
| WSL 2 | Install Linux IGA inside Ubuntu with WSLg. The native Windows app can then open it from its **WSL** menu. [WSL guide](https://github.com/AceMedia/iga-browser/wiki/Windows-and-WSL) |
| uConsole and Ace OS | Enable the optional Browser feature in AIO or use the optional Ace OS package where available. [Integration guide](https://github.com/AceMedia/iga-browser/wiki/AIO-and-Ace-OS) |

### Choose a browsing setup

The setup wizard appears on the first launch of a fresh profile and after an
update for profiles that have yet to run it. **Regular browsing** keeps site logins
and enables local history suggestions. **Private-focused browsing** uses temporary
site data and turns off history and tab restoration. **Custom setup** lets you
choose how IGA handles site data, history, tracking and searches.
**Settings → Browser setup** reopens the wizard. Both launch paths use the active IGA theme. [Setup walkthrough (GIF)](https://iga.acemedia.ninja/assets/preview36/setup.gif)

### First launch on macOS

Choose the Apple Silicon or Intel archive for your Mac. Compare its SHA-256 hash
with the matching entry in `SHA256SUMS` on the release page before extracting it.
Move IGA to Applications and try opening it. If macOS says it cannot check IGA
for malicious software, go to **System Settings → Privacy & Security → Open
Anyway** and confirm. [Apple’s first-launch guidance](https://support.apple.com/en-us/102445)

### Windows updates

Choose **Help → Check for updates** at any time. Once you accept a download,
IGA shows its progress on the one-pixel line above the address bar and verifies
the installer in the background. The line follows **Settings → Appearance →
Accent colour**, and also shows ordinary file downloads. Choose **Restart to
update** to apply the verified full installer quietly over the existing app and
reopen IGA, or keep browsing and let it apply after you close the app. Browser
settings and site data are stored separately from the installed application.
Setup stages and checks the new runtime before activating it. An interrupted
activation leaves the previous runtime available. If another IGA process is
still active, the verified download remains ready for a retry.
After a successful upgrade, IGA opens its changelog in a new tab. Automatic
checks can be turned off in Help. **Help → Update log** keeps the last 40 update
entries locally, including setup, browser startup and changelog loading.

### Browser diagnostics

Open **Settings → Diagnostics** and turn on **Record local diagnostics** to
capture browser load failures, renderer exits, media playback and the state of
updates and Tor connections. This starts off. The last 250 events are stored
locally, and **Save log** exports a JSON file for you to review and share.
The export excludes URLs, page and media titles, site data, and activity inside
private or Tor pages. Known media services are identified only by service name.
Media diagnostics include seek position, buffering and frame progression
when the player exposes them. Separate Chromium DevTools and Windows Setup
logs do not enter this export.

### Reopen tabs and browse privately

Enable **Settings → Reopen tabs on startup** to save regular web addresses on
this device. It is off by default. On launch, including after an update or
restart, IGA tells you how many regular tabs it saved and asks whether to reopen
them. When you reopen a session, background tabs load when selected. Turning the
setting off deletes the saved list. Ctrl+Shift+T (Cmd+Shift+T on Mac) reopens a closed tab
in the current session. The shield beside the accent-coloured new-tab icon opens a private tab
in the same window, with temporary site data excluded from session restore.
Use **Ctrl+Alt+T** on Windows, **Option+Command+T** on macOS, or **Ctrl+Shift+P**
on Linux to open one. The Privacy menu also offers a separate private window.

### Downloads, history and passwords

Open the address-bar menu to see active and completed downloads, filter or
remove history entries, and manage saved passwords. History remains opt-in.
Downloads with matching filenames receive separate numbered names. A completed
download stays ready to save if the selected folder is unavailable.

If a page renderer stops, the tab offers **Reload page** and keeps the current
address.
The password manager stores passwords in the operating system’s vault and
lets you add and copy them manually. It needs Windows Credential Manager, macOS
Keychain or an available Secret Service on Linux.

### Address bar and window resizing

Search from the address bar or select a search engine in Settings. When saved
history is enabled, typed addresses can suggest previous visits. IGA can
complete `youtube.com` as you type. If a Google verification page cannot be
displayed, IGA explains the response and offers DuckDuckGo as an option.
Hold **Alt** while dragging a window edge or corner to resize from the centre.

### Tab layout and SSH

Right-click the title bar or use **Settings → Tabs and menus** to put tabs at
the top or in either sidebar, show the bookmarks bar or use a compact menu.
Desktop IGA supports up to 12 web tabs. **Pause inactive tabs when idle** is
optional and suspends only eligible inactive pages without tracked activity.
Drag web tabs to reorder them in the title bar or sidebar. Private tabs use
temporary site data and a purple marker. Closing the last
private tab ends that temporary session.

Choose **New SSH tab** from the browser menu to connect with the system’s
OpenSSH client. IGA uses a native pseudoterminal, and OpenSSH handles host-key
verification and authentication. SSH tabs stay separate from browser history,
session restoration and browser MCP tools.

**New terminal tab** opens your local shell on Linux or macOS, or the default
installed WSL distribution on Windows. Windows without a WSL distribution uses
the SSH connection form. **Settings → Terminal appearance** controls the colour
scheme, monospace font, size and background opacity. The terminal starts at
50% background opacity and supports ANSI colours, truecolour and full-screen
terminal applications.

Full-screen programs such as `btm` use a solid background by default. Adjust this in **Settings → Terminal appearance**. Closing the program restores the saved shell opacity. [Preview 38 terminal walkthrough](https://iga.acemedia.ninja/blog/terminal-grid-and-saved-appearance/)

**Developer → Terminal environments** can create a project’s `.venv` with a
Python installation you select, open a local shell in that environment, run a
local `.py` file, or install a compatible local `.whl` file. Installing a wheel
from the menu uses the selected environment and works offline. Use its terminal
to install any dependencies separately. Python setup is optional and starts only
when you choose a menu action.

On Windows, the same menu offers Command Prompt, terminals for individual
installed WSL 2 distributions, and setup guidance. Windows handles WSL
installation and any required restart.

### Browse through Tor

Choose **Settings → Tor** to install the verified Tor bundle where offered,
or use a Tor daemon on PATH. Open a **Tor tab** in the main window or a separate
Tor window from the Privacy menu. An onion address opens in Tor when it is
available. IGA shows setup guidance if Tor is unavailable.
IGA routes traffic through Tor. It does not provide Tor Browser’s
anti-fingerprinting protections. [Tor Project guidance](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/)

## Run from source

Use Python 3.11 or later in a virtual environment.

```sh
python -m pip install .
python -m iga_browser
```

Pass one HTTP or HTTPS address after `python -m iga_browser` to open it on startup. See the [Development guide](https://github.com/AceMedia/iga-browser/wiki/Development) for tests and packaging.

## Local agent access

In the desktop browser, choose **Developer → Enable local agent access**, select the agent label and confirm access. IGA copies a temporary token and shows a single-pixel rainbow border and an indicator in place of the globe. The label identifies the session you selected.

Configure an MCP stdio client to run `python -m iga_browser.agent` using the Python environment where IGA is installed. On Windows, use `python.exe` in the runtime folder named by `active-runtime.txt` inside the IGA installation. Older installers use `runtime`. For a Linux bundle or macOS app, run the bundle executable with `--mcp`. Pass the copied token in the client's `IGA_AGENT_TOKEN` environment variable. Start a new MCP process if you enable another session. The client can inspect visible text and controls, navigate, scroll, click and type by CSS selector, and manage tabs. It can act on pages where you're signed in.

Click the rainbow agent icon to see the last action, copy the temporary token again or stop access. Agents can also request a screenshot of the current web panel. Stopping access revokes the token immediately. The session ends when IGA closes or after 15 minutes without an authorised command. Browser access uses a same-user local socket and starts off for each launch. [Model Context Protocol documentation](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)

## Report a problem

Include your operating system and architecture, how you installed IGA, the release tag or commit, and the steps that reproduce it. Remove any private links, account names and browsing data from screenshots and logs. [Open an issue](https://github.com/AceMedia/iga-browser/issues/new/choose)

## Licence

IGA’s source keeps its original MIT licence and copyright notice. The bundled typefaces and browser dependencies retain their own terms. The Windows installer includes PyQt, Qt and Chromium components, so binary distribution has separate obligations. See the [MIT licence](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).

The installers and app bundles include PyQt, which is licensed under GPL-3.0, so those binaries are distributed under the GNU GPL version 3. The IGA source in this repository stays MIT. The complete source for a release is this repository at the release's tag, plus the patches in `packaging/qtwebengine` for a build that uses them.

IGA has no analytics or accounts. See the draft [privacy policy](docs/privacy.md).

Releases are not code-signed yet. The draft [code signing policy](docs/code-signing-policy.md) describes how they will be.

### Browser graphics

Open **Developer → Browser graphics** to check WebGL 1, WebGL 2 and WebGPU locally.
The WebGL tests link a shader, draw it and read back a pixel. Results include the
renderer and draw time.

On Windows, **Settings → Graphics → Use Vulkan for WebGL** lets you try a
different hardware renderer for a 3D site that stalls during shader warm-up.
Restart IGA after changing the setting. [Preview 36 walkthrough](https://iga.acemedia.ninja/blog/themed-setup-and-vulkan/)

## Browser pages and split tabs

Type `iga:about` to see the installed browser and engine versions, check for
updates, or open Browser graphics. Type `iga:settings` to search browser
settings. Both pages are also available from the browser menus.

Right-click a second browser tab and choose **Split to the right of the active
tab**. Drag the divider to resize the panes, click a pane to use its address bar,
or swap the panes from their tab menu. Hover over a browser tab to see its host,
page status and renderer process ID when available.

Preview 40 guides first-time Tor setup. Enter an onion address, or choose
**New Tor tab** from the privacy menu. If the Tor Project bundle is missing,
choose **Install Tor and open tab**. IGA verifies the download and opens the
address in an isolated IGA tab.

Update and website dialogs follow the IGA theme. Website prompts show the
requesting origin. [Preview 40 guide](https://iga.acemedia.ninja/blog/tor-setup-and-browser-dialogs/)

## Chrome extensions on Windows

Windows Preview 50 runs compatible Manifest V3 extensions in dedicated extension tabs.

1. Turn on **Keep site data** in your browsing setup.
2. Open **Settings → Chrome extensions → Manage extensions**. If the extension profile is off, choose **Restart now**. IGA restarts and reopens the manager automatically.
3. Open **Manage extensions** and choose **Get uBlock Origin Lite…** or **Get NordVPN…**. IGA downloads and verifies the Chrome Web Store package. Review the permissions and choose **Install and enable**.
4. Choose **Settings → Chrome extensions → New extension tab**, or right-click **+** and choose **New extension tab**. **Open controls** from the manager also opens or selects an extension tab. Use **Install unpacked…** for a local folder.

Extension tabs share their own site logins and storage. To pause extensions, turn off **Enable extension tabs** and confirm **Restart now**. IGA keeps installed extensions, their enabled states and their configuration for the next time you turn the feature on. Regular, Private and Tor tabs each continue to use their usual profiles.

uBlock Origin Lite and NordVPN run in IGA. On Windows Preview 50, use an extension tab for ad blocking or NordVPN routing.

![uBlock Origin Lite selected and enabled in the IGA extension manager](https://iga.acemedia.ninja/assets/preview42/extensions-installed.png)

[Install optional extensions (GIF)](https://iga.acemedia.ninja/assets/preview42/download-extensions.gif) · [Preview 42 guide](https://iga.acemedia.ninja/blog/install-optional-extensions/)

[Automatic restart walkthrough](https://iga.acemedia.ninja/blog/restart-for-extension-profile/)

### Use the extension toolbar

When an extension tab is active, enabled extensions have square buttons beside Bookmarks. Click a button to open its controls. Right-click for extension options, management or disabling. To sign in to NordVPN, start a fresh sign-in from its toolbar button. IGA keeps the extension available through Nord Account sign-in and blocks the desktop-app handoff from that sign-in tab.

![NordVPN and uBlock Origin Lite beside Bookmarks](https://iga.acemedia.ninja/assets/preview45/extension-toolbar.png)

[Extension toolbar and sign-in walkthrough (GIF)](https://iga.acemedia.ninja/assets/preview45/extension-toolbar.gif) · [Preview 45 guide](https://iga.acemedia.ninja/blog/extensions-on-the-toolbar/)

### Check the current tab

From an extension tab, open **Settings → Chrome extensions → Check current tab…**. IGA compares a local sample ad with a control request.

For NordVPN, sign in and connect from **Open controls**, then choose **Check again**. IGA verifies proxy control and compares the public IP of a sample request with a temporary reference. The dialog shows the result without listing either IP. Individual pages can have bypass rules.

In Preview 46, choose **Copy routing details** to share the proxy-control result, the state of each sample request and whether the addresses matched. The copied report excludes the addresses themselves. IGA also records these outcomes in **Settings → Diagnostics** when local recording is enabled.

[Preview 43 verification guide and GIF](https://iga.acemedia.ninja/blog/check-ad-blocking-and-nordvpn/)
