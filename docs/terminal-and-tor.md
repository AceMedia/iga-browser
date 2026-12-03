# SSH and Tor tabs in IGA

## SSH terminal tabs

The desktop candidate has **New SSH tab** in the browser and Developer menus. The connection form accepts a host, port, username and optional identity file. A tab owns one connection and one terminal. Closing the tab prompts before disconnecting an active session.

Use the platform’s OpenSSH client with a native pseudoterminal. Use a PTY on Linux and macOS and ConPTY on Windows. Launch OpenSSH with a validated argument list. Let the client handle agent keys, passphrases and host-key verification. Never add options that skip host-key checks. Passwords and passphrases go to the terminal and stay out of IGA settings and logs.

Keep terminal contents separate from web profiles, history and the browser MCP tools. Test first with a disposable localhost SSH server. Cover changed host keys, interactive authentication, resizing, disconnects and tab cleanup on each supported desktop platform. Package the terminal separately so the AIO embedded web view stays small.

## Native Tor routing

IGA now has **Privacy → Enable Tor windows** and **Open Tor window** in the local desktop candidate. It starts the installed Tor daemon and opens an isolated IGA window with its own tabs. The standalone Tor Browser is not part of this flow. Mixing Tor and ordinary tabs in one window remains future work.

Use a dedicated Qt WebEngine process for Tor routing, with an in-memory profile and a SOCKS proxy configured before Chromium starts. Keep cookies, history, session data and permissions separate from ordinary tabs. Resolve destinations through Tor, disable direct fallback and fail closed if Tor cannot connect or drops out. Keep the regular IGA window, updater and SSH terminal outside that Tor process. Display proxy bootstrap, ready and failed states clearly.

Before release, verify a Tor exit address and an onion service, check for direct DNS and WebRTC traffic, and stop the daemon mid-load to prove the browser cannot fall back to a direct connection. Test redirects, downloads and new tabs as well. Use Tor's SafeSocks and TestSocks as additional checks. Tor routing and Tor Browser's anti-fingerprinting protections are separate capabilities, and the settings text should explain that distinction.

References: [Tor SOCKS leak checks](https://support.torproject.org/little-t-tor/troubleshooting/check-for-leaks/) and [Tor Project guidance on other browsers](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/).
