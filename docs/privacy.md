# Privacy

> **Draft for the owner to review.** It describes what the IGA source does at
> the time of writing. Check each statement, add a contact address, and publish
> it at a stable address before relying on it.

Ace IGA Browser has no accounts, no analytics and no crash reporting. Ace Media
does not receive your browsing history, bookmarks, passwords or search terms.
They stay on your computer.

## Connections IGA makes on its own

**Update check.** When IGA starts it asks whether a newer release exists. On
Windows it reads `https://iga.acemedia.ninja/updates.json`. On macOS and Linux it
reads the public release list at `api.github.com`. The request carries no
identifier. Like any web request, it shows your IP address and the time to the
server that answers: Ace Media's web host on Windows, GitHub elsewhere. On
Windows, a new installer is downloaded from GitHub. Turn the check off with
**Help → Check for updates automatically**.

That is the only connection IGA makes without you asking for something.

## Connections IGA makes when you ask

- **Web pages.** A site you open, and the search engine you chose, receive what
  any browser sends them. IGA takes address-bar suggestions from your local
  history only and sends nothing to a search engine as you type.
- **Tor tabs.** The first time you open a Tor tab, IGA downloads the Tor
  Project's expert bundle from `dist.torproject.org`, along with its signing key
  and signed checksums, and verifies the download. The Tor Project's servers see
  that request. Traffic in a Tor tab then goes through the Tor network.
- **Extensions.** When you choose an extension in **Manage extensions**, IGA
  downloads it from the Chrome Web Store (`clients2.google.com`). An extension
  you install follows its own publisher's privacy policy.
- **NordVPN check.** If you run the NordVPN check, IGA asks `api.ipify.org` for
  your public IP address, compares the answers in memory and discards them.

## What stays on your computer

History, bookmarks, cookies, site data and settings are stored in your user
profile. Saved passwords are stored in your operating system's credential store.
A private tab keeps its site data only until it closes. Update diagnostics, if
you turn them on in the Help menu, are written to a local log file and are not
sent anywhere.

## Third-party components

IGA is built on Qt WebEngine, which is based on Chromium. TODO (owner): confirm
by observation that the bundled engine makes no background connections of its
own, such as Safe Browsing or spell-check downloads, and state the result here.

## Contact

TODO (owner): contact address. Questions can also be raised at
<https://github.com/AceMedia/iga-browser/issues>.
