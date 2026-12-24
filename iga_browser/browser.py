"""Shared IGA browser engine and Qt widget. Host integrations supply their own appearance and storage."""
import html
import ipaddress
import json
import os
import re
import shutil
from tempfile import mkdtemp
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit

from . import dialogs, internal_pages
from .tab_groups import TabStrip

TAB = "IGA"
START = "iga:start"                     # the address bar's name for the app's own start page
MOST_PAGES = 4
DESKTOP_PAGES = 12
DISK_CACHE_BYTES = 16 * 1024 * 1024
HISTORY_MOST = 500
NOT_ADDRESS = "That is not an address. Choose a search engine in Settings > IGA to search from the address bar."
TOO_MANY = "Four pages is the most IGA keeps open, to save memory. Close one first."
SENDS = ("IGA loads only the pages you ask for, and sends nothing of its own: no usage reports, no start page "
         "from the internet, no spelling or translation service. What you type in the address bar goes to a "
         "the selected search engine when you submit a search. The sites you visit can still do what web sites do.")
GOOGLE = "https://www.google.com/search?q=%s"
DUCKDUCKGO = "https://duckduckgo.com/?q=%s"
SEARCH_CHOICES = (("google", "Google"), ("none", "No search (addresses only)"), ("duckduckgo", "DuckDuckGo"), ("custom", "Custom"))
# Keys in the app's settings file (data.load_settings) and what each is when it has never been set.
DEFAULTS = {"iga_search": "google", "iga_search_custom": "", "iga_history": False, "iga_clear_on_close": False,
            "iga_status_bar": False, "iga_open_links": False,
            "iga_keep_site_data": False, "iga_load_images": True, "iga_allow_tracking": False}
ZOOMS = (0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)


# ---- settings
def settings_from(saved):
    """The IGA settings from the app's settings, each one checked, with the defaults for anything missing or odd."""
    saved = saved if isinstance(saved, dict) else {}
    out = dict(DEFAULTS)
    if saved.get("iga_search") in dict(SEARCH_CHOICES):
        out["iga_search"] = saved["iga_search"]
    if isinstance(saved.get("iga_search_custom"), str):
        out["iga_search_custom"] = saved["iga_search_custom"].strip()
    for key in ("iga_history", "iga_clear_on_close", "iga_status_bar", "iga_open_links", "iga_allow_tracking"):
        out[key] = saved.get(key) is True
    out["iga_keep_site_data"] = saved.get("iga_keep_site_data") is True
    out["iga_load_images"] = saved.get("iga_load_images") is not False
    return out


def use_disk_profile(prefs):
    return prefs["iga_keep_site_data"] and not prefs["iga_clear_on_close"]


# Dedicated analytics and advertising hosts. Avoid blocking multipurpose CDN or sign-in hosts.
TRACKER_DOMAINS = (
    "analytics.google.com", "google-analytics.com", "doubleclick.net",
    "clarity.ms", "hotjar.com", "hotjar.io", "scorecardresearch.com",
)


def block_tracker(host, first_party_host):
    """Block requests to known tracking hosts from another site."""
    if not first_party_host:
        return False
    return any((host == domain or host.endswith("." + domain))
               and first_party_host != domain and not first_party_host.endswith("." + domain)
               for domain in TRACKER_DOMAINS)


def setting_to_save(saved, key, value, opening=False):
    """(key, value) to write to the settings file, or None. Opening the page writes nothing, and nor does a value
    that is what the setting already is (saved, or its default): only a change the person makes is saved."""
    if opening or key not in DEFAULTS:
        return None
    return None if settings_from(saved)[key] == value else (key, value)


def good_template(template):
    """True for a custom search address: http or https, a host, and %s where the words go."""
    if not isinstance(template, str) or "%s" not in template or any(c.isspace() for c in template):
        return False
    parts = urlsplit(template.replace("%s", "x"))
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def search_template(choice, custom=""):
    """The search address for a choice, with %s for the words, or None when there is no search."""
    if choice == "google":
        return GOOGLE
    if choice == "duckduckgo":
        return DUCKDUCKGO
    if choice == "custom" and good_template(custom):
        return custom
    return None


# ---- the address bar
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
_HOST = re.compile(r"^(?P<host>[^/\s:?#\[\]@]+)(?::(?P<port>\d{1,5}))?(?P<rest>[/?#]\S*)?$")
_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def _ip(host):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _is_hostname(host):
    labels = host.split(".")
    return len(labels) >= 2 and all(_LABEL.match(l) for l in labels) and labels[-1].isalpha()


def private_host(host):
    """True for localhost, a .local name and addresses on the local network, which are opened with http://."""
    host = host.lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return True
    ip = _ip(host)
    return bool(ip and (ip.is_private or ip.is_loopback or ip.is_link_local))


def to_url(text, search=None):
    """What the address bar's text means: ('url', address), ('search', address), ('refuse', reason), or None for
    an empty box. `search` is the search address with %s, or None when no search engine is chosen."""
    text = (text or "").strip()
    if not text:
        return None
    lower = text.lower()
    if lower in ("about:blank", START):
        return "url", lower
    own_address = internal_pages.address(text)
    if own_address:
        return "url", own_address
    if lower.startswith(("http://", "https://")):
        if not urlsplit(text).netloc:
            return "refuse", "That address has no site name after the //."
        return "url", text.replace(" ", "%20")
    if not any(c.isspace() for c in text) and not _SCHEME.match(text):
        candidate = "http://" + text
        try:
            candidate_host = unquote(urlsplit(candidate).hostname or "").rstrip(".")
        except ValueError:
            candidate_host = ""
        if "." in candidate_host and is_onion_address(candidate):
            return "url", candidate
    m = _HOST.match(text)
    if m and not any(c.isspace() for c in text):
        host, port = m.group("host"), m.group("port")
        if port is not None and not 0 < int(port) < 65536:
            return "refuse", "That port number is out of range."
        if unquote(host).lower().rstrip(".").endswith(".onion"):
            return "url", f"http://{text}"
        if host.lower() == "localhost" or _ip(host) is not None or _is_hostname(host):
            scheme = "http" if private_host(host) or host.lower().endswith(".onion") else "https"
            return "url", f"{scheme}://{text}"
    s = _SCHEME.match(text)
    if s and not any(c.isspace() for c in text):
        scheme = s.group(1).lower()
        if scheme == "file":
            return "refuse", "IGA does not open files on this device from the address bar."
        return "refuse", f"IGA does not open '{scheme}:' addresses from the address bar, only web addresses."
    if search:
        return "search", search.replace("%s", quote_plus(text))
    return "refuse", NOT_ADDRESS


def is_onion_address(text):
    """Detect onion hosts without sending their names to a normal resolver."""
    try:
        host = unquote(urlsplit(text).hostname or "").lower().rstrip(".")
    except (TypeError, ValueError):
        return False
    return host == "onion" or host.endswith(".onion")


def external_address(text):
    """Validate the web address supplied by a launcher, never as a search or a file."""
    if not text or len(text.encode("utf-8")) > 4096 or any(char.isspace() or ord(char) < 32 for char in text):
        return None
    try:
        parsed = urlsplit(text)
        port = parsed.port
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None and port != 0:
            return text
    except ValueError:
        pass
    return None


def shown_address(url):
    """What the address bar shows for a page: the start page by its own name, everything else as it is."""
    if not url or url in ("about:blank",):
        return url or ""
    if url.startswith("data:") or url.startswith("iga-internal:"):
        return START
    return url


def security_mark(url):
    """The small words beside the address bar."""
    url = url or ""
    if url == START or url in internal_pages.PAGES or url.startswith("iga-internal:") or url.startswith("data:"):
        return "this app's own page"
    if url.startswith("https://"):
        return "secure connection"
    if url.startswith("http://"):
        return "not secure"
    return ""


def page_label(title, url, most=18):
    """What a page's tab in the strip shows: its title, else its site, else 'New page', cut to `most`."""
    url = url or ""
    if url in internal_pages.PAGES:
        words = internal_pages.PAGES[url]
    elif security_mark(url) == "this app's own page":
        words = "Start"
    else:
        words = " ".join((title or "").split())
        if not words or words == url:
            host = (urlsplit(url).hostname or "") if _web(url) else ""
            words = host[4:] if host.startswith("www.") else host
        words = words or "New page"
    return words if len(words) <= most else words[:most - 1].rstrip() + "…"


def escape_step(finding, loading, where, panel=False, editing=False, fullscreen=0):
    """What one Escape does on the IGA tab. `where` is 'page' (a web page has the keyboard), 'address' (the address
    field or any other IGA control has it) or anything else (the row of tabs, say). In order: 'panel' (close the
    open panel), 'collapse' (fold the address field back into the current page's tab), 'find' (close find),
    'stop' (stop loading), 'fullscreen' (one full-screen state back), 'address' (out of the page to the address
    field), 'tabs' (to the app's row of tabs, IGA still selected), or None: Escape is then the app's own next step
    (focusnav.back_step), as on any tab."""
    if panel:
        return "panel"
    if editing:
        return "collapse"
    if finding:
        return "find"
    if where == "page" and loading:
        return "stop"
    if fullscreen:
        return "fullscreen"
    if where == "page":
        return "address"
    if where == "address":
        return "tabs"
    return None


def key_owner(iga_showing, where, key, ctrl=False, shift=False, alt=False):
    """Who a key press belongs to while the app runs. `where` is where the keyboard is: 'page' (inside a web page),
    'address' (IGA's address field), 'iga' (another IGA control), 'app_tabs' (the app's row of tabs), 'corner'
    (one of the window's corner buttons) or anything else. With the IGA tab showing, IGA's own keys (Ctrl or Alt
    ones, key_action: Ctrl+L, Ctrl+T, Ctrl+Tab...) are IGA's wherever the keyboard is in the window; a plain Tab
    inside a web page is the page's ('page'); everything else (plain Tab and the numbers on the row of tabs, say)
    is the app's (None). On any other tab nothing is IGA's."""
    if not iga_showing:
        return None
    what = key_action(key, ctrl, shift, alt)
    if what:
        return what
    if key in ("Tab", "Backtab") and not (ctrl or alt) and where == "page":
        return "page"
    return None


def tab_key_owner(iga_showing, where, key, ctrl, shift):
    """The Tab keys' part of key_owner: 'next', 'previous', 'page' or None."""
    if key not in ("Tab", "Backtab"):
        return None
    return key_owner(iga_showing, where, key, ctrl, shift)


def key_name(code, keys):
    """The name key_action() uses for a Qt key code, or ''. `keys` is Qt.Key (passed in, so this stays plain)."""
    names = {int(keys.Key_Tab): "Tab", int(keys.Key_Backtab): "Backtab", int(keys.Key_Left): "Left",
             int(keys.Key_Right): "Right", int(keys.Key_Plus): "+", int(keys.Key_Equal): "=", int(keys.Key_Minus): "-"}
    code = int(code)
    if code in names:
        return names[code]
    if int(keys.Key_A) <= code <= int(keys.Key_Z) or int(keys.Key_0) <= code <= int(keys.Key_9):
        return chr(code)
    return ""


def arrival_focus(own, url):
    """Where the keyboard goes when the IGA tab is shown or a page is opened: 'field' (the address field, open and
    ready to type) for the start page or an empty page, otherwise 'page' (the web page)."""
    return "field" if own == "start" or not url or url == "about:blank" else "page"


def page_keeps(escape, function_key, ctrl, alt, meta):
    """Whether a key pressed while a web page has the keyboard belongs to the page rather than to one of the
    app's own shortcuts: letters, numbers and Tab do; Escape, F-keys and Ctrl or Alt combinations do not."""
    return not (escape or function_key or ctrl or alt or meta)


# IGA's own keys. Every one has Ctrl or Alt, so none clashes with the main window's shortcuts (single letters,
# Shift+letter, the numbers, F1 to F6, F11, Escape and Tab).
SHORTCUTS = (("Ctrl+L", "address"), ("Ctrl+T", "new"), ("Ctrl+W", "close"),
             ("Ctrl+Shift+T", "reopen"), ("Ctrl+Tab", "next"),
             ("Ctrl+Shift+Tab", "previous"), ("Ctrl+R", "reload"), ("Ctrl+F", "find"), ("Ctrl++", "zoom_in"),
             ("Ctrl+=", "zoom_in"), ("Ctrl+-", "zoom_out"), ("Ctrl+0", "zoom_reset"), ("Alt+Left", "back"),
             ("Alt+Right", "forward"))


def key_action(key, ctrl=False, shift=False, alt=False):
    """Which IGA action a key press is, or None. `key` is the key's name: a letter, a digit, '+', '=', '-',
    'Tab', 'Backtab', 'Left' or 'Right'. Used for a key that reaches the IGA tab without its shortcut firing."""
    if alt and not ctrl:
        return {"Left": "back", "Right": "forward"}.get(key)
    if not ctrl or alt:
        return None
    if key == "Backtab" or (key == "Tab" and shift):
        return "previous"
    if key == "Tab":
        return "next"
    if shift and key.upper() == "T":
        return "reopen"
    return {"L": "address", "T": "new", "W": "close", "R": "reload", "F": "find", "+": "zoom_in", "=": "zoom_in",
            "-": "zoom_out", "0": "zoom_reset"}.get(key.upper() if len(key) == 1 else key)


def zoom_step(current, direction):
    """The next zoom level up (+1) or down (-1), or 1.0 for 0."""
    if direction == 0:
        return 1.0
    if direction > 0:
        return next((z for z in ZOOMS if z > current + 1e-6), ZOOMS[-1])
    return next((z for z in reversed(ZOOMS) if z < current - 1e-6), ZOOMS[0])


# ---- the open pages
class Pages:
    """The open pages, by number, in the order of the strip, and which is current. At most MOST_PAGES; closing the
    last one leaves one blank page. The tab starts with none (open_first=False) and opens its first page itself,
    so that every page in the model has a view and a place in the strip."""

    def __init__(self, open_first=True, limit=MOST_PAGES):
        self.limit = limit
        self.order, self.current, self._next = [], None, 1
        if open_first:
            self.open()

    def open(self, extra=False):
        """Open a page after the current one and make it current. Returns (its number, '') or (None, why not)."""
        if len(self.order) >= self.limit + int(extra):
            return None, TOO_MANY if self.limit == MOST_PAGES else f"IGA is at its {self.limit}-tab limit. Close a tab first."
        pid, self._next = self._next, self._next + 1
        at = self.order.index(self.current) + 1 if self.current in self.order else len(self.order)
        self.order.insert(at, pid)
        self.current = pid
        return pid, ""

    def close(self, pid):
        """Close a page. Returns the number of a page opened in its place when it was the last one, else None."""
        if pid not in self.order:
            return None
        at = self.order.index(pid)
        self.order.remove(pid)
        if not self.order:
            self.current = None
            return self.open()[0]
        if self.current == pid:
            self.current = self.order[min(at, len(self.order) - 1)]
        return None

    def move(self, pid, to):
        if pid in self.order:
            self.order.remove(pid)
            self.order.insert(max(0, min(to, len(self.order))), pid)

    def select(self, pid):
        if pid in self.order:
            self.current = pid

    def step(self, d):
        """The page d along from the current one, going round; it becomes current."""
        at = self.order.index(self.current)
        self.current = self.order[(at + d) % len(self.order)]
        return self.current

    def index(self, pid):
        return self.order.index(pid)


# ---- files kept on the device
def _private_folder(folder):
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)


def _write_private(path, value):
    """Write JSON so that only the user can read it: folder 0700, file 0600, replaced in one step."""
    _private_folder(os.path.dirname(path))
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(value, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _read_list(path):
    """(the list in a JSON file, True) or ([], False) when it is there but cannot be read as one; ([], True) when
    there is no file yet."""
    try:
        with open(path) as f:
            value = json.load(f)
    except FileNotFoundError:
        return [], True
    except (OSError, ValueError):
        return [], False
    return (value, True) if isinstance(value, list) else ([], False)


def _web(url):
    return isinstance(url, str) and url.startswith(("http://", "https://"))


# ---- bookmarks
def bookmarks_path(folder):
    return os.path.join(folder, "bookmarks.json")


def load_bookmarks(folder):
    """[{'title', 'url'}] in the order they were added. A file that cannot be read counts as empty."""
    items, _ = _read_list(bookmarks_path(folder))
    return [{"title": str(b.get("title") or b["url"]), "url": b["url"]}
            for b in items if isinstance(b, dict) and _web(b.get("url"))]


def add_bookmark(folder, title, url):
    """Add a page (or rename it, when it is already there). Returns False for an address that cannot be kept.
    A corrupt file is replaced only here, when the person adds one."""
    if not _web(url):
        return False
    items = load_bookmarks(folder)
    title = " ".join((title or "").split()) or url
    for b in items:
        if b["url"] == url:
            b["title"] = title
            break
    else:
        items.append({"title": title, "url": url})
    _write_private(bookmarks_path(folder), items)
    return True


def remove_bookmark(folder, url):
    items, ok = _read_list(bookmarks_path(folder))
    if not ok:
        return False
    kept = [b for b in load_bookmarks(folder) if b["url"] != url]
    if len(kept) == len(load_bookmarks(folder)):
        return False
    _write_private(bookmarks_path(folder), kept)
    return True


def rename_bookmark(folder, url, title):
    items, ok = _read_list(bookmarks_path(folder))
    title = " ".join((title or "").split())
    if not ok or not title:
        return False
    marks = load_bookmarks(folder)
    if not any(b["url"] == url for b in marks):
        return False
    for b in marks:
        if b["url"] == url:
            b["title"] = title
    _write_private(bookmarks_path(folder), marks)
    return True


# ---- history: only when 'Remember visited pages' is on
def history_path(folder):
    return os.path.join(folder, "history.json")


def load_history(folder):
    items, _ = _read_list(history_path(folder))
    return [h for h in items if isinstance(h, dict) and _web(h.get("url"))]


def youtube_address_suffix(text):
    """Complete a familiar address locally, even before its first visit."""
    address = "youtube.com"
    return address[len(text):] if len(text) >= 3 and address.startswith(text.casefold()) else ""


def history_suggestions(query, rows, limit=8):
    """Match only local regular-session visits; never request remote search suggestions."""
    query = " ".join((query or "").split()).casefold()
    if not query:
        return []
    suggestions, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or not _web(row.get("url")):
            continue
        url = row["url"]
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
        except ValueError:
            continue
        terms = parse_qs(parts.query).get("q", []) if (host == "google.com" or host.endswith(".google.com")) and parts.path == "/search" else []
        value = terms[0] if terms else url
        title = row.get("title") if isinstance(row.get("title"), str) else ""
        if query not in (value + " " + title).casefold() or value.casefold() in seen:
            continue
        seen.add(value.casefold())
        suggestions.append(value)
        if len(suggestions) >= limit:
            break
    return suggestions


def add_visit(folder, url, title, when, remember, most=HISTORY_MOST):
    """Note a visited page, newest first, at most `most`. Does nothing unless `remember` is on."""
    if not remember or not _web(url):
        return False
    items = [h for h in load_history(folder) if h["url"] != url]
    items.insert(0, {"url": url, "title": " ".join((title or "").split()), "time": int(when)})
    _write_private(history_path(folder), items[:most])
    return True


def clear_history(folder):
    try:
        os.remove(history_path(folder))
    except FileNotFoundError:
        pass


# ---- downloads
def downloads_folder(home=None):
    return os.path.join(home or os.path.expanduser("~"), "Downloads")


def safe_name(suggested, folder, exists=os.path.exists):
    """A file name for a download: no folders, no leading dot, nothing unprintable, never empty, and a counter
    when a file of that name is already there."""
    name = (suggested or "").replace("\\", "/").split("/")[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '<>:"|?*').strip().lstrip(".").strip()
    if not name or name in (".", ".."):
        name = "download"
    name = name[:200].rstrip(" .") or "download"
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", name.split(".", 1)[0].rstrip(), re.I):
        name = "_" + name
    stem, dot, ext = name.rpartition(".")
    if not stem:
        stem, dot, ext = name, "", ""
    candidate, n = name, 2
    while exists(os.path.join(folder, candidate)):
        candidate = f"{stem} ({n}){dot}{ext}"
        n += 1
    return candidate


def save_download_file(source, folder, name):
    """Publish a completed download without replacing an existing destination."""
    while True:
        target = os.path.join(folder, safe_name(name, folder, os.path.lexists))
        try:
            try:
                os.link(source, target)
            except FileExistsError:
                raise
            except OSError:
                with open(source, "rb") as incoming:
                    outgoing = open(target, "xb")
                    try:
                        with outgoing:
                            shutil.copyfileobj(incoming, outgoing)
                    except OSError:
                        try:
                            os.unlink(target)
                        except OSError:
                            pass
                        raise
        except FileExistsError:
            continue
        return target


def download_line(name, received, total, state):
    """One line of the Downloads list."""
    def mb(n):
        return f"{n / 1e6:.1f} MB"
    if state == "done":
        return f"{name}: saved ({mb(received)})"
    if state == "failed":
        return f"{name}: failed"
    if state == "cancelled":
        return f"{name}: cancelled"
    return f"{name}: {mb(received)} of {mb(total)}" if total and total > 0 else f"{name}: {mb(received)}"


# ---- the app's own pages: the start page and notices. Their colours are the app's.
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_COLOUR_KEYS = ("bg", "card", "text", "muted", "border", "accent")
_FALLBACK = {"bg": "#0f1114", "card": "#1f2329", "text": "#e6e8eb", "muted": "#8b93a1", "border": "#2f343c",
             "accent": "#d70a53"}


def page_colours(tokens):
    """The colours for the app's own pages, from the app's tokens for the current theme (style.TOKENS[mode],
    which already carries the contrast setting and the feature colour). Anything not a plain #rrggbb falls back."""
    tokens = tokens if isinstance(tokens, dict) else {}
    return {k: tokens[k] if isinstance(tokens.get(k), str) and _HEX.match(tokens[k]) else _FALLBACK[k]
            for k in _COLOUR_KEYS}


def _page(title, body, colours, extra_style=""):
    c = page_colours(colours)
    return ("<!doctype html><html><head><meta charset='utf-8'>"
            "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:\">"
            f"<title>{html.escape(title)}</title><style>"
            f"body{{background:{c['bg']};color:{c['text']};font-family:'Spleen 8x16',monospace;font-size:16px;"
            f"margin:24px;}}h1{{font-size:24px;color:{c['text']};border-bottom:2px solid {c['accent']};"
            f"padding-bottom:6px;}}a{{color:{c['text']};text-decoration:none;}}a:focus,a:hover{{color:{c['accent']};"
            f"}}li{{background:{c['card']};border:1px solid {c['border']};margin:4px 0;padding:6px 10px;"
            f"list-style:none;}}ul{{padding:0;}}.muted{{color:{c['muted']};}}.addr{{color:{c['muted']};"
            f"font-size:16px;}}{extra_style}</style></head><body>{body}</body></html>")


def start_page(bookmarks, colours, icons=None, *, desktop=False):
    """The start page: the bookmarks as links, each with its site's favicon where one was seen this session
    (`icons`: host to a PNG data: address), and a line about IGA. Every word in it is escaped."""
    icons = icons if isinstance(icons, dict) else {}
    rows = []
    for b in bookmarks or ():
        url = b.get("url") if isinstance(b, dict) else None
        if not _web(url):
            continue
        title = b.get("title") or url
        icon = icons.get(site_key(url))
        img = f"<img src=\"{icon}\" width='16' height='16' alt=''> " if favicon_ok(icon) else ""
        rows.append(f"<li>{img}<a href=\"{html.escape(url, quote=True)}\">{html.escape(title)}</a><br>"
                    f"<span class='addr'>{html.escape(url)}</span></li>")
    marks = f"<ul>{''.join(rows)}</ul>" if rows else \
        "<p class='muted'>No bookmarks yet. Open a page and press Bookmark to keep it here.</p>"
    body = (f"<h1>IGA</h1>{marks}<p class='muted'>IGA loads only what you ask "
            f"for. Click the current page's tab, or press Ctrl+L, to type an address. Escape goes back one step at a "
            f"time: from a page to the address, from the address to the browser controls.</p>")
    if desktop:
        c = page_colours(colours)
        body = ("<main><header><h1>IGA</h1><p><kbd>Ctrl</kbd> + <kbd>L</kbd> to type an address</p></header>"
                f"<section aria-label='Bookmarks'><h2>Bookmarks</h2>{marks}</section></main>")
        styling = f"""
          body{{margin:0;font:14px system-ui,sans-serif}}
          main{{width:min(620px,calc(100% - 40px));margin:clamp(24px,9vh,90px) auto}}
          header{{padding:20px 24px 25px;background:
              repeating-linear-gradient(135deg,transparent 0 18px,{c['border']} 18px 20px,transparent 20px 34px)
              right center/34% 100% no-repeat,{c['card']};
              border:1px solid {c['border']};border-bottom:3px solid {c['accent']};}}
          header h1{{font-family:'Press Start 2P',monospace;font-size:24px;border:none;margin:0 0 14px;padding:0}}
          header p{{margin:0;color:{c['muted']}}}
          kbd{{border:1px solid {c['border']};border-bottom-width:2px;padding:2px 5px}}
          h2{{font-size:15px;margin-top:26px}}
          ul{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px}}
          li{{margin:0;padding:12px;overflow-wrap:anywhere;border-bottom-width:3px}}
          .addr{{font-size:12px}}
        """
        return _page("Start", body, colours, styling)
    return _page("Start", body, colours)


def google_verification_terms(address):
    """Return a search query only from Google's own verification redirect."""
    try:
        url = urlsplit(address)
        if (url.scheme != "https" or url.hostname not in ("google.com", "www.google.com")
                or url.username or url.password or url.path not in ("/sorry", "/sorry/", "/sorry/index")):
            return None
        destination = urlsplit(parse_qs(url.query).get("continue", [""])[0])
        if (destination.scheme == "https" and destination.hostname in ("google.com", "www.google.com")
                and not (destination.username or destination.password) and destination.path == "/search"):
            return parse_qs(destination.query).get("q", [""])[0][:512]
        return ""
    except ValueError:
        return None


def google_verification_notice(address, colours):
    title = "Google asked for verification"
    body = (f"<h1>{title}</h1><p>Google returned a verification response for this search. "
            "Its verification page could not be displayed.</p>")
    terms = google_verification_terms(address)
    if terms:
        fallback = html.escape(DUCKDUCKGO % quote_plus(terms), quote=True)
        body += f"<p><a href='{fallback}'>Search for the same words with DuckDuckGo</a></p>"
    body += "<p><a href='https://support.google.com/websearch/answer/86640'>Why does Google ask for verification?</a></p>"
    return _page(title, body, colours)


def notice_page(title, text, colours, address=""):
    """A plain page of the app's own: an address that was refused, or a page that could not be loaded."""
    body = f"<h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>"
    if address:
        body += f"<p class='addr'>{html.escape(address)}</p>"
    return _page(title, body, colours)


def load_error_text(code_name):
    """Plain words for why a page did not load."""
    return {"dns": "The site's name could not be found. Check the address, or whether this device is online.",
            "refused": "The site refused the connection.",
            "timeout": "The site took too long to answer.",
            "certificate": "The site's certificate could not be trusted, so IGA did not open it.",
            }.get(code_name, "The page could not be loaded. Check the address, or whether this device is online.")



def disabled_icon_colour(background, foreground):
    from PyQt6.QtGui import QColor

    return QColor(*(round(bg * 0.68 + fg * 0.32)
                    for bg, fg in zip(background.getRgb()[:3], foreground.getRgb()[:3])))


def paint_address_inset(widget, border=None):
    from PyQt6.QtGui import QColor, QPainter

    painter = QPainter(widget)
    painter.fillRect(0, 0, widget.width(), 1, QColor(0, 0, 0, 45))
    painter.fillRect(0, 1, widget.width(), 1, QColor(0, 0, 0, 18))
    if border:
        painter.fillRect(widget.width() - 1, 0, 1, widget.height(), QColor(border))


def paint_address_scheme(field, colours=None, background=None):
    """Fade HTTPS while leaving the selection and native caret visible."""
    from PyQt6.QtGui import QColor, QFontMetrics, QPainter

    text = field.text()
    cursor = field.cursorPosition()
    selection = field.selectionStart()
    if text[:8].lower() != "https://" or cursor < 8 or 0 <= selection < 8:
        return
    metrics = QFontMetrics(field.font())
    caret = field.cursorRect()
    start = caret.x() + caret.width() // 2 - metrics.horizontalAdvance(text[:cursor])
    width = metrics.horizontalAdvance(text[:8])
    overlay = QColor(background) if background else field.palette().base().color()
    alpha = 120
    if colours:
        foreground, muted = QColor(colours["text"]), QColor(colours["muted"])
        channels = zip(foreground.getRgb()[:3], muted.getRgb()[:3], overlay.getRgb()[:3])
        ratios = [(fg - dim) / (fg - bg) for fg, dim, bg in channels if fg != bg]
        if ratios:
            alpha = round(255 * sum(ratios) / len(ratios))
    overlay.setAlpha(max(0, min(alpha, 255)))
    painter = QPainter(field)
    painter.setClipRect(field.contentsRect())
    painter.fillRect(start, 0, width, field.height(), overlay)


# ---- the slim top row, drawn as the app's own folder tabs
# One row 28 pixels high: three icon buttons, the strip of pages (folder tabs, the current one the address), three
# icon buttons, with ROW_GAP between those seven items and none between the tabs, which overlap as folder tabs do.

ROW_HEIGHT = 36                 # the one number to change: everything below is worked out from it
CHROME_ICON_SIZE = 16
CHROME_CONTROL_SIZE = (ROW_HEIGHT, ROW_HEIGHT)
INACTIVE_TOP = 4                # a tab that is not open is this much shorter, bottom aligned (style: margin-top 4px)
STRIPE = 3                      # the accent stripe along the top of the open tab (skin.TAB_ON)
BUTTON_WIDTH = ROW_HEIGHT       # the icon buttons are squares of the row's height
GLYPH = 16                      # the row's pixel icons are drawn on a 16 by 16 grid
ICON_SCALE = max(1, (ROW_HEIGHT - 4) // GLYPH)          # whole numbers only: 2 at 36 pixels, a 32 pixel glyph
FAVICON = 20 if ROW_HEIGHT - INACTIVE_TOP - 8 >= 20 else 16
FONT_PX = 24 if ROW_HEIGHT - INACTIVE_TOP - 8 >= 24 else 16     # a size the app's pixel font has (style)
ROW_GAP = 4
ROW_INSET = 2                   # the row stops this far from each side of the screen
ROW_BUTTONS = ("back", "forward", "reload", "new", "bookmark", "menu")
TAB_OVERLAP = 4                 # how far a tab's foot lies over its right-hand neighbour (style: margin-right -4px)
TAB_WALL = 2                    # the folder outline's side wall (skin.BORDER)
TAB_FOOT = 7                    # the flared foot at the bottom right of every tab (skin.tab_art)
PAD = 8                         # the clear space inside a tab's visible walls, on both sides
ICON_GAP, TEXT_GAP = 4, 6
ICON_TAB = TAB_OVERLAP + 2 * TAB_WALL + 2 * PAD + FAVICON + TAB_FOOT - TAB_OVERLAP   # a favicon-only tab: 47
ICON_TAB += ICON_TAB % 2        # an even width: 48
TITLE_TAB_MIN, TITLE_TAB_MAX = 150, 220
ADDRESS_MIN = 420               # the current page's tab always keeps this much for its address


def row_geometry(width):
    """Where each part of the row sits, as (x, y, w, h) in the tab's pixels: {'left' (Back, Forward, Reload),
    'strip' (the pages), 'right' (New page, Bookmark, Menu), 'row', 'page_top'}. Everything is ROW_HEIGHT high with
    its bottom on the row's bottom; the page starts right under the row."""
    width = max(0, int(width))
    group = 3 * BUTTON_WIDTH + 2 * ROW_GAP
    left = (ROW_INSET, 0, group, ROW_HEIGHT)
    strip_x = ROW_INSET + group + ROW_GAP
    strip = (strip_x, 0, strip_width(width), ROW_HEIGHT)
    right = (strip_x + strip[2] + ROW_GAP, 0, group, ROW_HEIGHT)
    return {"row": (0, 0, width, ROW_HEIGHT), "left": left, "strip": strip, "right": right,
            "page_top": ROW_HEIGHT}


def strip_width(width):
    """What is left of a row `width` wide for the tabs, after the insets at each side, the six buttons and the six
    gaps round the strip."""
    return max(0, int(width) - 2 * ROW_INSET - len(ROW_BUTTONS) * BUTTON_WIDTH - len(ROW_BUTTONS) * ROW_GAP)


def row_layout(width, count, current):
    """How the strip shares out among `count` pages, `current` being the index of the current one: [{'mode':
    'address' | 'title' | 'icon', 'width'}] in page order. Widths are each tab's advance along the strip (the
    overlap is inside them) and add up to the strip exactly. The other pages show favicon and title while each can
    have TITLE_TAB_MIN after the address has ADDRESS_MIN, otherwise favicon only; the current page takes the rest."""
    count = max(1, int(count))
    current = min(max(0, int(current)), count - 1)
    strip = strip_width(width)
    others = count - 1
    if others and (strip - ADDRESS_MIN) // others >= TITLE_TAB_MIN:
        mode, each = "title", min(TITLE_TAB_MAX, (strip - ADDRESS_MIN) // others)
    else:
        mode, each = "icon", ICON_TAB
    rest = max(0, strip - others * each)
    return [{"mode": "address", "width": rest} if i == current else {"mode": mode, "width": each}
            for i in range(count)]


def tab_body(selected):
    """(top, height) of a tab's visible body in the row: the open tab is the whole row; the others start lower."""
    return (0, ROW_HEIGHT) if selected else (INACTIVE_TOP, ROW_HEIGHT - INACTIVE_TOP)


def centre_line(selected):
    """Where icons and words are centred, down from the row's top: the middle of the tab's body below its top
    edge (the stripe on the open tab, the wall on the others)."""
    top, height = tab_body(selected)
    edge = STRIPE if selected else TAB_WALL
    return top + edge + (height - edge) // 2


def visible_box(width, first=False, last=False, selected=False, overlap=TAB_OVERLAP):
    """(left, right) of the part of a tab that can be seen, inside its walls, in the tab's own pixels (0 is its
    left edge, `width` its advance along the strip). The folder shape is not symmetrical: its foot flares out to the
    right, `overlap` pixels past its advance (none for the last tab), and the tab before it lays its own foot over
    this tab's first `overlap` pixels, unless this one is the open tab, which is drawn on top, or the first."""
    covered = 0 if first or selected else overlap
    reach = width + (0 if last else overlap)                 # where its outline ends on the right
    left = covered + TAB_WALL
    right = reach - TAB_FOOT - TAB_WALL                       # the upright wall before the foot flares
    return left, max(left, right)


def icon_slot(width, first=False, last=False, selected=False):
    """(x, y, w, h) of the favicon in a favicon-only tab: in the middle of the visible box, across and down."""
    left, right = visible_box(width, first, last, selected)
    y = centre_line(selected) - FAVICON // 2
    return (left + right - FAVICON) // 2, y, FAVICON, FAVICON


def title_slots(width, first=False, last=False):
    """Where the favicon and title sit inside a tab that is not open: {'favicon', 'text'} as (x, y, w, h). The
    favicon is PAD inside the left wall and the words end PAD inside the right one; both on one centre line."""
    left, right = visible_box(width, first, last, False)
    c = centre_line(False)
    favicon = (left + PAD, c - FAVICON // 2, FAVICON, FAVICON)
    x = favicon[0] + FAVICON + TEXT_GAP
    return {"favicon": favicon, "text": (x, c - FONT_PX // 2, max(0, right - PAD - x), FONT_PX)}


def address_slots(width, editing=False, first=False, last=False):
    """Place the favicon, security mark and text on the same centre line."""
    left, right = visible_box(width, first, last, True)
    c = centre_line(True)
    first_icon = (left + PAD, c - FAVICON // 2, FAVICON, FAVICON)
    favicon = None if editing else first_icon
    mark = first_icon if editing else (first_icon[0] + FAVICON + ICON_GAP, *first_icon[1:])
    x = mark[0] + FAVICON + TEXT_GAP
    return {"mark": mark, "favicon": favicon, "text": (x, c - FONT_PX // 2, max(0, right - PAD - x), FONT_PX)}


def inside(box, selected):
    """True when a box (x, y, w, h) lies wholly inside a tab's visible body, top to bottom."""
    top, height = tab_body(selected)
    return box[1] >= top and box[1] + box[3] <= top + height


def editor_box(width, first=True, last=True):
    """The typing box inside the opened tab: where the words go while typing, a little taller than the words."""
    x, _, w, _ = address_slots(width, False, first, last)["text"]
    h = min(FONT_PX + 8, ROW_HEIGHT - STRIPE - 1)
    return x, centre_line(True) - h // 2, w, h



def address_runs(url):
    """The address shown in the current page's tab as (scheme, host, rest)."""
    url = url or ""
    if not _web(url):
        return "", "", url
    parts = urlsplit(url)
    lead = parts.scheme + "://"
    head = parts.scheme + "://" + parts.netloc
    return lead, parts.netloc, url[len(head):]


def elide_address(lead, host, rest, fits):
    """Cut the address to fit: the path goes first, from its end; the whole host is kept as long as it can be.
    `fits(text)` says whether a text fits (the font's own measure, in the tab)."""
    if fits(lead + host + rest):
        return lead, host, rest
    for k in range(len(rest) - 1, -1, -1):
        cut = rest[:k] + "…"
        if fits(lead + host + cut):
            return lead, host, cut
    for k in range(len(host) - 1, -1, -1):
        cut = host[:k] + "…"
        if fits(lead + cut):
            return lead, cut, ""
    return "", "…", ""


def address_label(lead, host, rest, colours, mute_rest=True):
    """The address as one line: the site in the app's text colour, the rest in its muted colour, all escaped."""
    c = page_colours(colours)
    lead_colour = c['muted'] if lead.lower() == "https://" else c['text']
    rest_colour = c['muted'] if mute_rest else c['text']
    return (f"<span style=\"color:{lead_colour}\">{html.escape(lead)}</span>"
            f"<span style=\"color:{c['text']}\">{html.escape(host)}</span>"
            f"<span style=\"color:{rest_colour}\">{html.escape(rest)}</span>")


def mark_icon(url, own=False):
    """Which small icon sits at the left of the current page's tab: 'lock', 'unlock', 'app' or None. Its words
    (security_mark) are the tooltip and the accessible name."""
    if own:
        return "app"
    word = security_mark(url)
    return {"secure connection": "lock", "not secure": "unlock", "this app's own page": "app"}.get(word)


def mark_words(url, own=False):
    """The tooltip for the mark: what the connection is, without promising the site can be trusted."""
    kind = mark_icon(url, own)
    return {"lock": "Secure connection (https): what you send is encrypted on the way. It does not vouch for the "
                    "site.",
            "unlock": "Not secure (http): what you send can be read on the way.",
            "app": "This app's own page."}.get(kind, "")


# ---- the app's pixel icons for IGA's buttons: one 16 by 16 grid, strokes two pixels wide, ink centred
def _art(rows):
    rows = [r.ljust(16, ".")[:16] for r in rows]
    return rows + ["." * 16] * (16 - len(rows))


_BACK = _art(["", "", ".........###", "........###", ".......###", "......###", ".....###", "....###",
              "....###", ".....###", "......###", ".......###", "........###", ".........###"])
_BODY = ["..############", "..############", "..#####..#####", "..#####..#####", "..#####..#####", "..############",
         "..############", "..############"]
ICONS = {
    "back": _BACK,
    "forward": [r[::-1] for r in _BACK],
    "reload": _art(["", "......#####...##", "....########..##", "...###....###.##",
                    "..##.......#####", ".##........#####", ".##.......######", ".##",
                    ".##", ".##", "..##.........##", "..###.......###", "...###.....###",
                    "....#########", "......#####"]),
    "stop": _art(["", "", "..##........##", "..###......###", "...###....###", "....###..###", ".....######",
                  "......####", "......####", ".....######", "....###..###", "...###....###", "..###......###",
                  "..##........##"]),
    "new": _art(["", ""] + [".......##"] * 5 + ["..############"] * 2 + [".......##"] * 5),
    "menu": _art(["", "", "", "..############", "..############", "", "", "..############", "..############", "",
                  "", "..############", "..############"]),
    "bookmark": _art(["", "", "...##########", "...##########"] + ["...##......##"] * 7 +
                     ["...##..##..##", "...##.####.##", "...####..####"]),
    "lock": _art(["", "", ".....######", "....##....##", "....##....##", "....##....##"] + _BODY),
    "unlock": _art(["", "", ".......######", "......##....##", "......##....##", "......##"] + _BODY),
    "app": _art(["", "", "..############", "..############", "..##........##", "..##........##",
                 "..##..####..##", "..##..####..##", "..##..####..##", "..##..####..##", "..##........##",
                 "..##........##", "..############", "..############"]),
    "page": _art(["", "", ".....######", "...###....###", "..##........##", "..##........##", ".##..........##",
                  ".##############", ".##############", ".##..........##", "..##........##", "..##........##",
                  "...###....###", ".....######"]),
}
ICON_WORDS = {"back": "Back (Alt+Left)", "forward": "Forward (Alt+Right)", "reload": "Reload (Ctrl+R)",
              "stop": "Stop loading (Escape)", "new": "New page (Ctrl+T)", "bookmark": "Bookmark this page",
              "menu": "IGA menu: pages, bookmarks, downloads, find, zoom, clear data"}


# ---- panels: IGA's own, non-modal, dropping under the row in place of stock dialogs and menus
MENU_ITEMS = (("new", "New page  Ctrl+T"), ("close_page", "Close page  Ctrl+W"),
              ("reopen", "Reopen last page  Ctrl+Shift+T"), ("start", "Start page"),
              ("bookmarks", "Bookmarks"), ("downloads", "Downloads"), ("find", "Find in page  Ctrl+F"),
              ("zoom_in", "Zoom in  Ctrl++"), ("zoom_out", "Zoom out  Ctrl+-"), ("zoom_reset", "Zoom reset  Ctrl+0"),
              ("clear", "Clear data now"), ("close", "Close menu"))


def panel_spec(kind, **kw):
    """What a panel shows: {'kind', 'text', 'field' (text or None), 'list' (lines or None), 'buttons' [(id,
    words)]}. Its words are plain text, never markup."""
    def spec(text, buttons, field=None, items=None):
        return {"kind": kind, "text": text, "field": field, "list": items, "buttons": list(buttons)}
    if kind == "message":
        return spec(kw.get("text", ""), [("ok", "OK")])
    if kind == "menu":
        return spec("", MENU_ITEMS)
    if kind == "bookmark":
        return spec("Name for this bookmark:", [("save", "Save"), ("cancel", "Cancel")], field=kw.get("title", ""))
    if kind == "rename":
        return spec("New name:", [("save", "Save"), ("cancel", "Cancel")], field=kw.get("title", ""))
    if kind == "bookmarks":
        items = [f"{b['title']}  ({b['url']})" for b in kw.get("bookmarks", ())]
        if not items:
            return spec("No bookmarks yet. Open a page and press Bookmark to keep it.", [("ok", "OK")])
        return spec("Bookmarks:", [("open", "Open"), ("rename", "Rename"), ("remove", "Remove"),
                                   ("close", "Close")], items=items)
    if kind == "remove":
        return spec(f"Remove the bookmark '{kw.get('title', '')}'?", [("remove", "Remove"), ("cancel", "Cancel")])
    if kind == "clear":
        return spec("Clear IGA's cookies, cache and history now? You will be signed out of sites. "
                    "Bookmarks are kept.", [("clear", "Clear"), ("cancel", "Cancel")])
    if kind == "downloads":
        lines = list(kw.get("lines", ()))
        return spec("Downloads:" if lines else "Nothing downloaded since the app started.", [("close", "Close")],
                    items=lines or None)
    if kind == "download":
        return spec(f"Save {kw.get('name', 'the file')} to {kw.get('folder', 'Downloads')}?",
                    [("save", "Save"), ("choose", "Choose folder"), ("cancel", "Cancel")])
    if kind == "folders":
        return spec(f"Save {kw.get('name', 'the file')} in {kw.get('folder', '')}:",
                    [("open", "Open folder"), ("here", "Save here"), ("cancel", "Cancel")],
                    items=[label for label, _ in kw.get("entries", ())])
    if kind == "find":
        return spec("Find in page:", [("next", "Next"), ("previous", "Previous"), ("close", "Close")],
                    field=kw.get("text", ""))
    raise ValueError(kind)


def folder_entries(path, names, isdir):
    """The rows of the folder chooser: up one level (unless at /), then the folders in `path` that are not hidden,
    by name. [(words, path)]."""
    out = []
    parent = os.path.dirname(path.rstrip("/")) or "/"
    if path.rstrip("/"):
        out.append((".. (up one folder)", parent))
    for name in sorted((n for n in names if not n.startswith(".")), key=str.lower):
        full = os.path.join(path, name)
        if isdir(full):
            out.append((name + "/", full))
    return out


def download_next(state, target, moved):
    """What to do with a download now: 'move' (finished and you chose where: move it there), 'delete' (it was
    cancelled or failed: remove what was written), 'wait' (still going, or still waiting for your choice), or None
    (nothing more)."""
    if moved:
        return None
    if state in ("cancelled", "failed"):
        return "delete"
    if state == "done" and target:
        return "move"
    return "wait"


# ---- full screen in three states while the IGA tab shows
# 0 normal; 1 browser full screen (window full screen, the app's tabs and status bar hidden); 2 page full screen
# (IGA's row hidden too).
def next_fullscreen(state, action, before=0):
    """The next state. 'toggle' (the full-screen button, f, the gamepad's Y): 0 to 1 to 2 and back to 0. 'back'
    (F11 in state 1 or 2, or Escape): one state back. 'leave': straight to 0. 'page_on' (a page asked for full
    screen, a video say): 2. 'page_off': back to `before`, the state it was in when the page asked."""
    state = state if state in (0, 1, 2) else 0
    if action == "toggle":
        return (state + 1) % 3
    if action == "back":
        return max(0, state - 1)
    if action == "leave":
        return 0
    if action == "page_on":
        return 2
    if action == "page_off":
        return before if before in (0, 1) else 0
    return state


def chrome_view(iga_showing, state=0, status_bar=False):
    """What of the app's chrome shows, in one place so the states cannot contradict each other:
    {'window_full', 'app_tabs' (the app's row of tabs and its corner buttons), 'status_bar', 'iga_row',
    'edge_to_edge' (no window margins and no pane frame: the page runs to the sides and the bottom)}.
    IGA not showing: everything as the app always has it. IGA showing: edge to edge, no status bar, and then
    state 0 keeps the app's tabs, state 1 (browser full screen) hides them too, state 2 (page full screen) hides
    IGA's own row as well. `status_bar` is the setting "Show the app's status bar on the IGA tab" (off by
    default): it keeps the status bar in state 0 only. 'window_full' is None when IGA does not decide it."""
    if not iga_showing:
        return {"window_full": None, "app_tabs": True, "status_bar": True, "iga_row": True, "edge_to_edge": False}
    state = state if state in (0, 1, 2) else 0
    return {"window_full": state > 0, "app_tabs": state == 0, "status_bar": state == 0 and status_bar is True,
            "iga_row": state < 2,
            "edge_to_edge": True}


def f11_action(state):
    """F11 on the IGA tab: back one state when in full screen, otherwise the same as the full-screen button."""
    return "back" if state > 0 else "toggle"


def top_peek_step(shown, count, y, inside=True, edge=2, rest=2, leave=60):
    """In states 1 and 2, resting the pointer on the top edge brings the small strip into view at the top right;
    moving away from it takes it away. Returns (shown, count, 'show' | 'hide' | None). `count` counts the ticks
    the pointer has rested on the edge."""
    if not shown:
        if inside and y <= edge:
            count += 1
            if count >= rest:
                return True, 0, "show"
            return False, count, None
        return False, 0, None
    if not inside or y > leave:
        return False, 0, "hide"
    return True, 0, None


def favicon_ok(uri):
    """True for a favicon kept for the start page: a PNG as a data: address, nothing else, not too big."""
    return isinstance(uri, str) and len(uri) < 20000 and re.fullmatch(r"data:image/png;base64,[A-Za-z0-9+/=]+", uri)\
        is not None


def site_key(url):
    """The host a favicon is remembered by."""
    return (urlsplit(url).hostname or "").lower() if _web(url) else ""


# ---- the engine: loaded only when the tab is first shown
# Settings of QWebEngineSettings.WebAttribute set on IGA's profile: nothing is fetched ahead of the person, no
# plugins, local pages cannot reach the network or files, WebRTC does not give away local addresses. Each is set
# only if this Qt has it, so an older or newer Qt does not stop the tab.
ENGINE_SETTINGS = (
    ("DnsPrefetchEnabled", False),
    ("PluginsEnabled", False),
    ("LocalContentCanAccessRemoteUrls", False),
    ("LocalContentCanAccessFileUrls", False),
    ("ScreenCaptureEnabled", False),
    ("WebRTCPublicInterfacesOnly", True),
    ("PlaybackRequiresUserGesture", True),
    ("FullScreenSupportEnabled", True),     # a page (a video) may ask for full screen: IGA's state 2
    ("ErrorPageEnabled", False),            # IGA shows its own page, in the app's colours, when a page fails
    ("JavascriptCanAccessClipboard", False),
)
QUIET_FLAG = "--disable-background-networking"


def chromium_flags(existing):
    """QTWEBENGINE_CHROMIUM_FLAGS with Chromium's background networking switched off. Whatever was there already is
    kept as it is; nothing that weakens the sandbox or web security is ever added."""
    words = (existing or "").split()
    if QUIET_FLAG not in words:
        words.append(QUIET_FLAG)
    features = next((i for i, word in enumerate(words) if word.startswith("--enable-features=")), None)
    if features is None:
        words.append("--enable-features=OverlayScrollbar")
    elif "OverlayScrollbar" not in words[features].split("=", 1)[1].split(","):
        words[features] += ",OverlayScrollbar"
    return " ".join(words)


def vulkan_graphics_flags(existing):
    """Use hardware Vulkan for WebGL with the Qt widget's software compositor path."""
    flags = (existing or "").split()
    overrides = {"--use-gl", "--use-angle", "--disable-gpu", "--disable-webgl"}
    if any(flag.partition("=")[0] in overrides for flag in flags):
        return existing
    flags.append("--use-angle=vulkan")
    if "--disable-gpu-compositing" not in flags:
        flags.append("--disable-gpu-compositing")
    return " ".join(flags)


def error_kind(code):
    """A Chromium network error number in IGA's words: 'dns', 'refused', 'timeout', 'certificate', 'other', or None
    for a load the person stopped or left (which needs no page)."""
    if code in (None, 0, -3):                  # -3: aborted, by Stop or by going somewhere else
        return None
    if code in (-105, -137):
        return "dns"
    if code in (-102, -104):
        return "refused"
    if code in (-7, -118):
        return "timeout"
    if -299 <= code <= -200:
        return "certificate"
    return "other"


def prepare_app():
    """Called before the QApplication is made, only when the feature is on. Qt WebEngine can only be loaded after
    the application exists when OpenGL contexts are shared from the start; this sets that and loads nothing."""
    from PyQt6.QtCore import QCoreApplication, Qt
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


def load_engine():
    """Import Qt WebEngine: the one place IGA does it. Tests replace this. Returns (QtWebEngineWidgets,
    QtWebEngineCore) or raises."""
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = chromium_flags(os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS"))
    from PyQt6 import QtWebEngineCore, QtWebEngineWidgets
    return QtWebEngineWidgets, QtWebEngineCore


def build(win, host, initial_url=None, restore_urls=()):
    """The IGA tab. It holds a light placeholder until it is first shown; only then is Qt WebEngine loaded. Every
    control is an ordinary widget of the app (icon buttons like the window's own top-bar buttons, the app's
    buttons, line edits, list and card frames), so it takes the app's style sheet, theme, contrast, feature colour
    and fonts; only the web page itself is styled by the site. Every decision is a plain function above."""
    import shutil
    import time
    from pathlib import Path
    from . import diagnostics, media
    from .navigation import ReloadButton
    from PyQt6.QtCore import QCoreApplication, QEvent, QObject, QRect, QSignalBlocker, QSize, QStringListModel, Qt, QTimer, QUrl, pyqtSignal
    from PyQt6.QtGui import QColor, QFontMetrics, QIcon, QKeySequence, QPainter, QShortcut
    from PyQt6.QtWidgets import (QApplication, QCompleter, QDialog, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
                                 QMenu, QProgressBar, QPushButton, QSizePolicy, QSplitter, QStackedWidget,
                                 QToolButton, QToolTip, QVBoxLayout, QWidget)
    folder = host.folder
    graphics_url = QUrl.fromLocalFile(str(Path(__file__).with_name("pages").joinpath("graphics.html").resolve()))
    browser_profile = os.path.join(folder, "profile")
    pending = os.path.join(folder, "pending")
    compact = getattr(host, "compact_navigation", False)

    def colours():
        return page_colours(host.tokens())

    def prefs():
        return settings_from(getattr(win, "settings", None) or host.load_settings())

    chrome_icons = {}

    def pixel_icon(name, scale=1):
        t = colours()
        ink = host.chrome_ink() if getattr(win, "uses_caption_tabs", False) else t["text"]
        background = QColor(t["bg"])
        foreground = QColor(ink)
        disabled = disabled_icon_colour(background, foreground)
        key = name, scale, ink, disabled.name()
        if key not in chrome_icons:
            chrome_icons[key] = host.bitmap_icon(ICONS[name], foreground, scale, disabled)
        return chrome_icons[key]

    class Page(QWidget):
        caption_tabs_changed = pyqtSignal(tuple, int)
        session_restored = pyqtSignal(int)
        session_changed = pyqtSignal()
        caption_details_changed = pyqtSignal()
        media_details_changed = pyqtSignal()
        media_levels_changed = pyqtSignal()
        media_frames_changed = pyqtSignal()

        def keyPressEvent(self, event):
            """A key with Ctrl or Alt that no child used comes up to here: if it is one of IGA's, do it."""
            mods = event.modifiers()
            name = key_name(event.key(), Qt.Key)
            what = key_action(name, bool(mods & Qt.KeyboardModifier.ControlModifier),
                              bool(mods & Qt.KeyboardModifier.ShiftModifier),
                              bool(mods & Qt.KeyboardModifier.AltModifier))
            if what and what in st["actions"]:
                st["actions"][what]()
                event.accept()
                return
            super().keyPressEvent(event)

        def showEvent(self, event):
            super().showEvent(event)
            if not st["started"]:
                st["started"] = True
                QTimer.singleShot(0, start)

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if st["ready"]:
                QTimer.singleShot(0, st["relayout"])

    page = Page()
    page.caption_media = lambda: ()
    page.caption_media_art = lambda: ()
    page.toggle_caption_media = lambda _index: None
    page.open_devtools = lambda: None
    page.place_devtools = lambda _placement: None
    page.open_graphics = lambda: None
    page.select_caption_tab = lambda _index: None
    page.close_caption_tab = lambda _index: None
    page.move_caption_tab = lambda _source, _destination: False
    page.caption_tab_ids = lambda: ()
    page.caption_tab_actions = lambda _index: ()
    page.agent_view = lambda: None
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)                # edge to edge: the page gets every pixel
    outer.setSpacing(0)
    waiting = QLabel("IGA starts when this tab is first opened.")
    waiting.setWordWrap(True)
    waiting.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    waiting.setStyleSheet("font-size: 13pt;")
    outer.addWidget(waiting, 1, Qt.AlignmentFlag.AlignTop)
    st = {"started": False, "ready": False, "views": {}, "info": {}, "downloads": [], "finding": False,
          "actions": {}, "panel": None, "editing": False, "row_hidden": False, "favicons": {}, "asks": [],
          "relayout": lambda: None, "peek": (False, 0),
          # Helpers that Qt callbacks reach through st, so a callback firing while the tab is still being put
          # together (a resize, a layout pass) finds a harmless stand-in instead of a name not yet defined.
          "place": lambda: None, "expand": lambda: None, "collapse": lambda *a, **k: None,
          "choose": lambda pid: None}
    page.key_act = lambda what: st["actions"].get(what, lambda: None)()
    page.escape_plan = lambda: None            # until the engine is there, Escape is the app's as on any tab
    page.escape_do = lambda _step: None
    page.recolour = lambda: None
    page.stop = lambda: None
    page.shutdown_engine = lambda: None
    page.set_row_hidden = lambda hidden: None
    page.exit_page_fullscreen = lambda: None
    page.arrive = lambda: None
    queued_urls = []
    page.open_external = lambda address, on_load=None, release_note=False: queued_urls.append((address, on_load, release_note))
    page.session_urls = lambda: ()
    page.session_records = lambda: ()
    page.open_extension_tab = lambda _address=None: None
    page.ensure_extension_tab = lambda: False
    page.agent_is_extension = lambda: False
    page.session_ready = lambda: False
    page.caption_details = lambda: ()
    page.caption_panes = lambda: ()
    page.caption_status = lambda _index: ()
    page.refresh_bookmark_bar = lambda: None
    page.agent_is_private = lambda: False
    page.set_reduce_motion = lambda _enabled: None
    page.chrome_extensions = None
    page.extension_window_closed = lambda: None

    def start():
        try:
            widgets, core = load_engine()
        except Exception as exc:                   # missing or broken: say so and leave the rest of the app be
            waiting.setText(host.engine_missing_text(exc))
            return
        try:
            assemble(widgets, core)
        except Exception as exc:
            waiting.setText(f"IGA could not start: {exc}")
            return
        waiting.hide()

    def assemble(widgets, core):
        QWebEngineView = widgets.QWebEngineView
        QWebEngineProfile, QWebEnginePage = core.QWebEngineProfile, core.QWebEnginePage
        QWebEngineSettings = core.QWebEngineSettings
        caption_tabs = bool(getattr(win, "uses_caption_tabs", False))
        extension_tabs = None

        host.lock_profile(QApplication.instance())
        _private_folder(folder)
        _private_folder(pending)
        startup_prefs = prefs()
        extension_settings = getattr(win, "chrome_extension_settings", None)
        extension_profile = None
        if use_disk_profile(startup_prefs):
            _private_folder(browser_profile)
            profile = QWebEngineProfile("aiov2-iga", page)
            profile.setPersistentStoragePath(browser_profile)
            profile.setCachePath(os.path.join(browser_profile, "cache"))
            if extension_settings is not None and hasattr(QWebEngineProfile, "extensionManager"):
                from .extensions import Extensions, profile_name

                extension_profile = QWebEngineProfile(profile_name(folder), page)
                page.chrome_extensions = Extensions(extension_profile, extension_settings)
        else:
            profile = QWebEngineProfile(page)
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        class RequestFilter(core.QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, request):
                url = request.requestUrl()
                if not getattr(win, "tor_mode", False) and is_onion_address(url.toString()):
                    request.block(True)
                    return
                main_frame = core.QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame
                if (not startup_prefs["iga_allow_tracking"] and request.resourceType() != main_frame
                        and block_tracker(url.host(), request.firstPartyUrl().host())):
                    request.block(True)

        st["tracker_filter"] = RequestFilter(profile)

        def configure_profile(session):
            session.setHttpCacheMaximumSize(DISK_CACHE_BYTES)
            session.setUrlRequestInterceptor(st["tracker_filter"])
            if not startup_prefs["iga_allow_tracking"]:
                cookie_store = session.cookieStore()
                cookie_store.setCookieFilter(lambda request: not request.thirdParty)
                st.setdefault("cookie_stores", []).append(cookie_store)
            for call, value in (("setSpellCheckEnabled", False), ("setPushServiceEnabled", False), ("setDownloadPath", pending)):
                method = getattr(session, call, None)
                if method is not None:
                    method(value)
            settings = session.settings()
            for name, value in ENGINE_SETTINGS:
                attribute = getattr(QWebEngineSettings.WebAttribute, name, None)
                if attribute is not None:
                    settings.setAttribute(attribute, value)
            settings.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, startup_prefs["iga_load_images"])

        configure_profile(profile)
        if extension_profile is not None:
            configure_profile(extension_profile)
        scrollbar = core.QWebEngineScript()
        scrollbar.setName("IGA muted scrollbars")
        scrollbar.setWorldId(core.QWebEngineScript.ScriptWorldId.ApplicationWorld.value)
        scrollbar.setInjectionPoint(core.QWebEngineScript.InjectionPoint.DocumentReady)
        scrollbar.setRunsOnSubFrames(True)
        scrollbar.setSourceCode("""
            if (document.head) {
                const style = document.createElement('style');
                style.textContent = 'html { scrollbar-color: #8886 transparent; }'
                    + '@supports not (scrollbar-color: auto) { ::-webkit-scrollbar-thumb { background: #8886; } }';
                document.head.appendChild(style);
            }
        """)
        profile.scripts().insert(scrollbar)
        if extension_profile is not None:
            extension_profile.scripts().insert(scrollbar)
        if caption_tabs:
            activity = core.QWebEngineScript()
            activity.setName("IGA page transfer indicator")
            activity.setWorldId(core.QWebEngineScript.ScriptWorldId.MainWorld.value)
            activity.setInjectionPoint(core.QWebEngineScript.InjectionPoint.DocumentCreation)
            activity.setSourceCode("""
                (() => {
                    let pending = 0;
                    const log = console.info.bind(console);
                    const start = () => { if (++pending === 1) log('IGA_PAGE_TRANSFER_START'); };
                    const end = () => { if (--pending === 0) log('IGA_PAGE_TRANSFER_END'); };
                    const fetchPage = window.fetch;
                    window.fetch = function(...args) {
                        const request = fetchPage.apply(this, args);
                        start();
                        request.then(end, end);
                        return request;
                    };
                    const send = XMLHttpRequest.prototype.send;
                    XMLHttpRequest.prototype.send = function(...args) {
                        start();
                        this.addEventListener('loadend', end, {once: true});
                        try { return send.apply(this, args); }
                        catch (error) { this.removeEventListener('loadend', end); end(); throw error; }
                    };
                })();
            """)
            profile.scripts().insert(activity)
            if extension_profile is not None:
                extension_profile.scripts().insert(activity)
        st["profile"] = profile
        pages = Pages(open_first=False, limit=DESKTOP_PAGES if caption_tabs else MOST_PAGES)         # open_page() below makes the first, with its view and its tab
        st["pages"] = pages
        groups = TabStrip()

        def private_profile():
            if "private_profile" not in st:
                from tempfile import TemporaryDirectory
                temporary = TemporaryDirectory(prefix="iga-private-tabs-", ignore_cleanup_errors=True)
                session = QWebEngineProfile(page)
                session.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
                session.setHttpCacheMaximumSize(DISK_CACHE_BYTES)
                session.setDownloadPath(temporary.name)
                session.setSpellCheckEnabled(False)
                if hasattr(session, "setPushServiceEnabled"):
                    session.setPushServiceEnabled(False)
                for script in profile.scripts().toList():
                    session.scripts().insert(script)
                private_settings = session.settings()
                for name, value in ENGINE_SETTINGS:
                    attr = getattr(QWebEngineSettings.WebAttribute, name, None)
                    if attr is not None:
                        private_settings.setAttribute(attr, value)
                private_settings.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, startup_prefs["iga_load_images"])
                if not startup_prefs["iga_allow_tracking"]:
                    store = session.cookieStore()
                    store.setCookieFilter(lambda request: not request.thirdParty)
                    st["private_cookie_store"] = store
                if "tracker_filter" in st:
                    session.setUrlRequestInterceptor(st["tracker_filter"])
                session.downloadRequested.connect(lambda request: download(request, temporary.name))
                st["private_profile"], st["private_downloads"] = session, temporary
            return st["private_profile"]

        def end_private_session(last_view=None):
            private = st.pop("private_profile", None)
            if private is None:
                return
            temporary = st.pop("private_downloads")
            for entry in st["downloads"]:
                if entry["staging"] == temporary.name and entry["state"] == "going":
                    entry["req"].cancel()
            st.pop("private_cookie_store", None)
            private.destroyed.connect(lambda: temporary.cleanup())
            if last_view is None:
                QTimer.singleShot(0, private.deleteLater)
            else:
                # Let both the last page and its containing view finish destruction first.
                last_view.destroyed.connect(private.deleteLater)

        page.caption_details = lambda: tuple((st["info"].get(pid, {}).get("icon"),
                                               bool(st["info"].get(pid, {}).get("private")))
                                              for pid in pages.order)

        def caption_media():
            return tuple(st["info"].get(pid, {}).get("media") for pid in pages.order)

        page.caption_media = caption_media
        page.caption_media_art = lambda: tuple(st["info"].get(pid, {}).get("media_art_icon") or st["info"].get(pid, {}).get("media_frame_icon") for pid in pages.order)

        def poll_artwork(pid, view):
            state = st["info"].get(pid)
            info_media = state.get("media") if state else None
            artwork = info_media.get("artwork", ()) if info_media else ()
            if not artwork or state.get("art_pending") or state.get("media_art_for") == artwork[0] or state.get("art_failed_for") == artwork[0]:
                return
            source = artwork[0]
            generation = state.get("media_generation", 0)
            state["art_pending"] = True

            def received(value):
                state = st["info"].get(pid)
                if state is None or st["views"].get(pid) is not view or state.get("media_generation", 0) != generation:
                    return
                state["art_pending"] = False
                current = state.get("media") or {}
                if not current.get("artwork") or current["artwork"][0] != source or not isinstance(value, dict):
                    return
                if value.get("status") == "unavailable":
                    state["art_failed_for"] = source
                    return
                data = value.get("data")
                if value.get("status") != "ready" or not isinstance(data, str) or len(data) > 350000:
                    return
                try:
                    import base64
                    from PyQt6.QtCore import QBuffer, QByteArray, QIODevice
                    from PyQt6.QtGui import QImageReader, QPixmap
                    head, encoded = data.split(",", 1)
                    if head not in ("data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"):
                        raise ValueError("Unsupported artwork")
                    raw = base64.b64decode(encoded, validate=True)
                    if len(raw) > 262144:
                        raise ValueError("Artwork too large")
                    buffer = QBuffer()
                    buffer.setData(QByteArray(raw))
                    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
                    reader = QImageReader(buffer)
                    size = reader.size()
                    if not size.isValid() or size.width() * size.height() > 4000000:
                        raise ValueError("Artwork dimensions are too large")
                    reader.setScaledSize(QSize(32, 32))
                    image = reader.read()
                    if image.isNull():
                        raise ValueError("Could not decode artwork")
                    state["media_art_icon"] = QIcon(QPixmap.fromImage(image))
                    state["media_art_for"] = source
                    page.media_details_changed.emit()
                except (ValueError, TypeError):
                    state["art_failed_for"] = source
            view.page().runJavaScript(media.ARTWORK_SCRIPT, 1, received)

        def poll_video_frame(pid, view):
            state = st["info"].get(pid)
            current = state.get("media") if state else None
            if not current or state.get("media_art_icon") or state.get("frame_pending") or state.get("frame_protected"):
                return
            if getattr(win, "reduce_motion", False) and state.get("media_frame_icon"):
                return
            generation = state.get("media_generation", 0)
            state["frame_pending"] = True
            def received(value):
                state = st["info"].get(pid)
                if state is None or st["views"].get(pid) is not view or state.get("media_generation", 0) != generation:
                    return
                state["frame_pending"] = False
                if not state.get("media") or state.get("media_art_icon") or not isinstance(value, dict):
                    return
                if value.get("status") == "protected":
                    state["frame_protected"] = True
                    return
                data = value.get("data")
                if value.get("status") != "ready" or not isinstance(data, str) or not data.startswith("data:image/png;base64,") or len(data) > 20000:
                    return
                try:
                    import base64
                    from PyQt6.QtGui import QImage, QPixmap
                    raw = base64.b64decode(data.split(",", 1)[1], validate=True)
                    image = QImage.fromData(raw, "PNG")
                    if image.isNull() or image.width() != 32 or image.height() != 32:
                        return
                    state["media_frame_icon"] = QIcon(QPixmap.fromImage(image))
                    page.media_frames_changed.emit()
                except (ValueError, TypeError):
                    return
            view.page().runJavaScript(media.VIDEO_FRAME_SCRIPT, 1, received)

        def record_media_probe(pid, view, state, generation):
            recorder = getattr(win, "diagnostics", None)
            if (not recorder or not recorder.enabled or view is not current()
                    or state.get("private") or state.get("diagnostic_probe_pending")):
                return
            site = diagnostics.provider(view.url().toString())
            if site is None:
                return
            state["diagnostic_probe_pending"] = True
            recording = recorder.generation

            def received(value):
                page_state = st["info"].get(pid)
                if (page_state is None or st["views"].get(pid) is not view
                        or page_state.get("media_generation", 0) != generation):
                    return
                page_state.pop("diagnostic_probe_pending", None)
                if not recorder.enabled or recorder.generation != recording:
                    return
                previous = page_state.get("diagnostic_media")
                now = time.monotonic()
                if value is None and previous is not None and previous[0][0] != "missing":
                    summary = {"state": "missing", "error": 0, "ready": 0,
                               "network": 0, "position": 0, "duration": 0, "frames": 0, "dropped": 0}
                elif isinstance(value, dict):
                    summary = value
                else:
                    return
                seek = summary.pop("seek", None)
                if "provider" in summary or not diagnostics.valid_fields("media", {"provider": site, **summary}):
                    return
                if isinstance(seek, dict) and not {"provider", "position"}.intersection(seek):
                    seek_fields = {"provider": site, "position": summary["position"], **seek}
                    if diagnostics.valid_fields("media_seek", seek_fields):
                        old_seek = page_state.get("diagnostic_seek")
                        mark = (seek["seeking"], seek["buffered"], seek["source"], summary["position"])
                        if (old_seek is not None and
                                (old_seek[0] != mark[0] or abs(mark[3] - old_seek[3]) >= 10)):
                            recorder.record("media_seek", **seek_fields)
                        page_state["diagnostic_seek"] = mark
                state_key = tuple(summary[key] for key in ("state", "error", "ready", "network"))
                if previous is None or previous[0] != state_key or now - previous[1] >= 15:
                    recorder.record("media", provider=site, **summary)
                    page_state["diagnostic_media"] = (state_key, now)

            view.page().runJavaScript(media.DIAGNOSTIC_SCRIPT, 1, received)

        def poll_media():
            for pid, view in tuple(st["views"].items()):
                state = st["info"].get(pid)
                if state is None or state.get("own") or state.get("media_pending"):
                    continue
                state["media_pending"] = True
                generation = state.get("media_generation", 0)
                record_media_probe(pid, view, state, generation)

                def received(value, key=pid, expected=view, revision=generation):
                    state = st["info"].get(key)
                    if state is None or st["views"].get(key) is not expected or state.get("media_generation", 0) != revision:
                        return
                    state["media_pending"] = False
                    snapshot = media.clean_snapshot(value)
                    previous = state.get("media")
                    old_meta = {k: v for k, v in previous.items() if k != "bands"} if previous else None
                    if snapshot != old_meta:
                        previous_art = previous.get("artwork", ()) if previous else ()
                        next_art = snapshot.get("artwork", ()) if snapshot else ()
                        if previous_art != next_art:
                            for item in ("media_art_icon", "media_art_for", "art_failed_for", "media_frame_icon", "frame_protected"):
                                state.pop(item, None)
                        if snapshot is None:
                            state.pop("media", None)
                            state.pop("media_frame_icon", None)
                            state.pop("frame_protected", None)
                        else:
                            snapshot["bands"] = (previous.get("bands", ()) if previous else ()) if snapshot["playback"] == "playing" else ()
                            state["media"] = snapshot
                        if previous and previous.get("playback") == "playing" and (snapshot is None or snapshot["playback"] != "playing"):
                            expected.page().runJavaScript(media.METER_SCRIPT, 1)
                        page.media_details_changed.emit()
                    if snapshot:
                        poll_artwork(key, expected)
                        poll_video_frame(key, expected)
                view.page().runJavaScript(media.SNAPSHOT_SCRIPT, 1, received)

        def poll_media_levels():
            if getattr(win, "reduce_motion", False):
                return
            for pid, view in tuple(st["views"].items()):
                state = st["info"].get(pid)
                info_media = state.get("media") if state else None
                if not info_media or info_media["playback"] != "playing" or state.get("meter_pending"):
                    continue
                state["meter_pending"] = True
                generation = state.get("media_generation", 0)

                def received(value, key=pid, expected=view, revision=generation):
                    state = st["info"].get(key)
                    if state is None or st["views"].get(key) is not expected or state.get("media_generation", 0) != revision:
                        return
                    state["meter_pending"] = False
                    info_media = state.get("media")
                    if not info_media or info_media["playback"] != "playing":
                        return
                    bands = media.clean_bands(value)
                    if bands != info_media.get("bands", ()):
                        info_media["bands"] = bands
                        page.media_levels_changed.emit()
                view.page().runJavaScript(media.METER_SCRIPT, 1, received)

        def toggle_caption_media(index):
            if not 0 <= index < len(pages.order):
                return
            pid = pages.order[index]
            state = st["info"].get(pid, {}).get("media")
            view = st["views"].get(pid)
            if view is not None and state and state.get("can_control"):
                view.page().runJavaScript(media.TOGGLE_SCRIPT, 1)
                QTimer.singleShot(200, poll_media)

        def set_reduce_motion(enabled):
            if not enabled:
                return
            changed = False
            for pid, view in tuple(st["views"].items()):
                state = st["info"].get(pid, {})
                info_media = state.get("media")
                if info_media and info_media.get("bands"):
                    info_media["bands"] = ()
                    changed = True
                view.page().runJavaScript(media.STOP_METER_SCRIPT, 1)
            if changed:
                page.media_levels_changed.emit()

        page.set_reduce_motion = set_reduce_motion
        page.toggle_caption_media = toggle_caption_media
        if caption_tabs:
            media_timer = QTimer(page)
            media_timer.timeout.connect(poll_media)
            media_timer.start(1000)
            meter_timer = QTimer(page)
            meter_timer.timeout.connect(poll_media_levels)
            meter_timer.start(200)

        def open_requested_window(request, private=False, extension=False):
            if not request.isUserInitiated():
                return
            pid = open_page(blank=True, private=private, extension=extension)
            if pid is not None:
                request.openIn(st["views"][pid].page())

        # ---- the one slim row: the app's own folder tabs, with the icon buttons in its two corners
        class PageBar(host.tab_bar):
            """The app's folder tab bar, with each tab as wide as row_layout() says."""

            def __init__(self):
                super().__init__()
                self.widths = []
                self.position_address = QTimer(self, singleShot=True)
                self.position_address.timeout.connect(lambda: st["place"]())

            def tabSizeHint(self, i):
                if caption_tabs:
                    return QSize(self.contentsRect().width() if i == self.currentIndex() else 0, ROW_HEIGHT)
                w = self.widths[i] if 0 <= i < len(self.widths) else ICON_TAB
                return QSize(max(0, int(w)), ROW_HEIGHT)

            def minimumTabSizeHint(self, i):
                return self.tabSizeHint(i)

            def minimumSizeHint(self):
                # Tab widths are derived from this bar's container. Feeding them back as a minimum
                # can force a standalone window wider on each layout, especially during address editing.
                return QSize(0, ROW_HEIGHT)

            def keyPressEvent(self, event):
                if int(event.key()) in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
                    st["expand"]()
                    return
                super().keyPressEvent(event)

            def tabLayoutChange(self):
                super().tabLayoutChange()
                self.position_address.start()

            def resizeEvent(self, event):
                super().resizeEvent(event)
                self.position_address.start()

        bar = PageBar()
        if compact:
            bar.setObjectName("igaAddressTabs")
        stack = QStackedWidget()                 # one page holder per tab, in the strip's order
        content_stack = QStackedWidget()
        content_stack.addWidget(stack)
        split_page = QWidget()
        split_layout = QVBoxLayout(split_page)
        split_layout.setContentsMargins(0, 0, 0, 0)
        split_layout.setSpacing(0)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setObjectName("igaSplitPanes")
        split.setAccessibleName("Side-by-side tabs")
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)
        split_layout.addWidget(split, 1)
        content_stack.addWidget(split_page)
        split_ids = ()
        row = QWidget()
        row.setObjectName("igatabs")             # style.py: the compact folder tabs of IGA's row
        row.setFixedHeight(ROW_HEIGHT + int(caption_tabs))
        bar.setFixedHeight(ROW_HEIGHT)

        class Tabs:
            """The strip and the stack moved together, as a tab widget would, without its corners and pane."""
            currentChanged = bar.currentChanged

            @staticmethod
            def blockSignals(on):
                bar.blockSignals(on)

            @staticmethod
            def insertTab(i, widget, text):
                stack.insertWidget(i, widget)
                bar.insertTab(i, text)

            @staticmethod
            def removeTab(i):
                widget = stack.widget(i)
                bar.removeTab(i)
                if widget is not None:
                    stack.removeWidget(widget)

            @staticmethod
            def setCurrentIndex(i):
                bar.setCurrentIndex(i)
                stack.setCurrentIndex(i)
        tabs = Tabs
        if caption_tabs:
            bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        bar.setDrawBase(False)
        bar.setExpanding(False)
        bar.setUsesScrollButtons(False)
        bar.setElideMode(Qt.TextElideMode.ElideRight)
        bar.setIconSize(QSize(FAVICON, FAVICON))
        bar.setFocusPolicy(Qt.FocusPolicy.StrongFocus)          # Escape from a page lands on the tabs
        bar.setAccessibleName("IGA's open pages. The current one is the address: press Enter or Ctrl+L to type")
        outer.addWidget(row)
        bookmark_bar = QWidget()
        bookmark_bar.setObjectName("igaBookmarkBar")
        bookmark_layout = QHBoxLayout(bookmark_bar)
        bookmark_layout.setContentsMargins(0, 0, 0, 1)
        bookmark_layout.setSpacing(0 if caption_tabs else 1)
        if caption_tabs:
            bookmark_bar.setFixedHeight(30)
        bookmark_bar.hide()
        outer.addWidget(bookmark_bar)
        outer.addWidget(content_stack, 1)
        buttons = {}

        def icon_button(name, slot):
            b = ReloadButton() if name == "reload" else QPushButton("")
            b.setObjectName("igaNavigationButton" if compact else "iconbtn")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)     # as on the other tabs: the D-pad highlight reaches it
            b.setFixedSize(*(CHROME_CONTROL_SIZE if caption_tabs else (BUTTON_WIDTH, ROW_HEIGHT)))
            size = CHROME_ICON_SIZE if caption_tabs else (
                14 if compact and name in ("back", "forward", "reload") else GLYPH * ICON_SCALE)
            b.setIconSize(QSize(size, size))     # pixel art: whole-number scale
            b.setToolTip(ICON_WORDS[name])
            b.setAccessibleName(ICON_WORDS[name])
            b.clicked.connect(lambda *_: slot())
            buttons[name] = b
            return b

        def corner(names_slots, left):
            box = QWidget()
            lay = QHBoxLayout(box)
            gap = 0 if caption_tabs else ROW_GAP
            lay.setContentsMargins(0 if left else gap, 0, gap if left else 0, 0)
            lay.setSpacing(0 if compact else ROW_GAP)
            for name, slot in names_slots:
                lay.addWidget(icon_button(name, slot))
            box.setFixedHeight(ROW_HEIGHT)
            return box
        left_box = corner((("back", lambda: act("back")), ("forward", lambda: act("forward")),
                           ("reload", lambda: act("reload_or_stop"))), True)
        right_box = corner((("new", lambda: (open_page(), arrive())), ("bookmark", lambda: bookmark_this()),
                            ("menu", lambda: toggle_menu())), False)
        extension_toolbar = None
        if caption_tabs:
            buttons["new"].hide()
            if page.chrome_extensions is not None:
                from .extension_toolbar import ExtensionToolbar

                extension_toolbar = ExtensionToolbar(win, page.chrome_extensions,
                                                     lambda url: page.open_extension_tab(url),
                                                     lambda: page.ensure_extension_tab(),
                                                     CHROME_CONTROL_SIZE, CHROME_ICON_SIZE, right_box)
                right_box.layout().insertWidget(1, extension_toolbar)
        rl = QHBoxLayout(row)                    # row_geometry(): inset, buttons, strip, buttons, inset
        inset = 0 if caption_tabs else ROW_INSET
        rl.setContentsMargins(inset, 0, inset, int(caption_tabs))
        rl.setSpacing(0)
        bottom = Qt.AlignmentFlag.AlignBottom
        rl.addWidget(left_box, 0, bottom)
        rl.addWidget(bar, 1, bottom)
        rl.addWidget(right_box, 0, bottom)

        # inside the current page's tab: the mark, the favicon and the address, or the typing box
        class AddressInset(QWidget):
            def paintEvent(self, event):
                paint_address_inset(self, colours()["border"])

        address_inset = AddressInset(bar)
        address_inset.setObjectName("igaAddressInset")
        address_inset.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        address_inset.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        address_inset.hide()
        address = QWidget(bar)
        address.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)   # a click is the tab's
        mark_lab = QToolButton(bar)
        mark_lab.setObjectName("igaSiteInfo")
        mark_lab.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        mark_lab.clicked.connect(lambda: site_info())
        mark_lab.hide()
        class AddressFavicon(QWidget):
            def __init__(self, parent):
                super().__init__(parent)
                self.setObjectName("igaAddressFavicon")
                self.icon = QIcon()

            def set_icon(self, icon):
                if self.icon.cacheKey() != icon.cacheKey():
                    self.icon = icon
                    self.update()

            def paintEvent(self, event):
                size = CHROME_ICON_SIZE if caption_tabs else FAVICON
                bounds = QRect((self.width() - size) // 2, (self.height() - size) // 2, size, size)
                self.icon.paint(QPainter(self), bounds)

        fav_lab, text_lab = AddressFavicon(address), QLabel(address)
        text_lab.setObjectName("igaAddressText")
        text_lab.setTextFormat(Qt.TextFormat.RichText)
        text_lab.setFont(host.pixel_font(14 if compact else FONT_PX))

        class AddressField(QLineEdit):
            def keyPressEvent(self, event):
                super().keyPressEvent(event)
                if (not self.isVisible() or len(event.text()) != 1
                        or not (event.text().isalnum() or event.text() == ".")
                        or event.modifiers() & (Qt.KeyboardModifier.ControlModifier |
                                                Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)):
                    return
                text = self.text()
                if self.cursorPosition() == len(text) and not self.hasSelectedText():
                    suffix = youtube_address_suffix(text)
                    if suffix:
                        completer.popup().hide()
                        self.setText(text + suffix)
                        self.setSelection(len(text), len(suffix))

            def paintEvent(self, event):
                super().paintEvent(event)
                palette = colours() if caption_tabs else None
                paint_address_scheme(self, palette, palette["card"] if palette else None)

            def focusOutEvent(self, event):
                super().focusOutEvent(event)
                if st["editing"]:
                    QTimer.singleShot(0, lambda: st["collapse"]() if not completer.popup().isVisible() else None)

        field = AddressField(bar)
        field.setObjectName("tabfield")         # style.py: the field colour inside the open tab, no frame of its own
        field.setFont(host.pixel_font(14 if compact else FONT_PX))
        if compact and not caption_tabs:
            field.setTextMargins(8, 0, 8, 0)
        field.setPlaceholderText("Type an address, then Enter")
        field.setAccessibleName("Address of the current page")
        field.hide()
        session_visits = []
        suggestion_model = QStringListModel(field)
        completer = QCompleter(suggestion_model, field)
        completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setMaxVisibleItems(8)
        completer.popup().setObjectName("igaAddressSuggestions")
        field.setCompleter(completer)

        def update_suggestions(text):
            if info().get("private"):
                completer.popup().hide()
                suggestion_model.setStringList([])
                return
            remembered = load_history(folder) if prefs()["iga_history"] else []
            values = history_suggestions(text, session_visits + remembered)
            suggestion_model.setStringList(values)
            if values and field.hasFocus():
                completer.complete()
            else:
                completer.popup().hide()

        field.textEdited.connect(update_suggestions)

        # under the row, inside the pane: the panels (attached, no gap) and the thin progress line
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        panel = QFrame()                        # a frame paints the style's fill; a plain widget does not
        panel.setObjectName("igapanel")         # style.py: the theme's panel colour, a border line underneath
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(8, 8, 8, 8)
        pl.setSpacing(6)
        panel.hide()
        tv.addWidget(panel)
        progress = QProgressBar()
        progress.setTextVisible(False)
        progress.setObjectName("igaPageProgress")
        progress.setMaximumHeight(1 if caption_tabs else 4)
        progress.setRange(0, 100)
        progress.hide()
        if caption_tabs:
            progress.setParent(row)
            progress.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        else:
            tv.addWidget(progress)
        st["holders"] = {}

        def current():
            return st["views"].get(pages.current)

        def info(pid=None):
            return st["info"].setdefault(pages.current if pid is None else pid, {})

        def refresh_bookmark_bar():
            enabled = (getattr(win, "show_bookmark_bar", False) and not info().get("private")
                       and getattr(win, "iga_fs", 0) != 2)
            bookmark_bar.setVisible(enabled)
            if not enabled:
                return
            while bookmark_layout.count():
                item = bookmark_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            for mark in load_bookmarks(folder)[:7]:
                label = mark["title"]
                button = QPushButton(label if len(label) <= 20 else label[:19] + "…")
                button.setObjectName("igaBookmarkTab")
                button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                button.setMaximumWidth(160)
                if caption_tabs:
                    button.setFixedHeight(29)
                button.setToolTip(mark["url"])
                button.clicked.connect(lambda _checked=False, url=mark["url"]: go(url))
                bookmark_layout.addWidget(button)
            more = QPushButton("Bookmarks…")
            more.setObjectName("igaBookmarkTab")
            if caption_tabs:
                more.setFixedHeight(29)
            more.clicked.connect(manage_bookmarks)
            bookmark_layout.addWidget(more)
            bookmark_layout.addStretch()

        page.refresh_bookmark_bar = refresh_bookmark_bar
        page.agent_is_private = lambda: bool(info().get("private"))

        def shown_url(pid):
            i = st["info"].get(pid, {})
            if i.get("own"):
                return i.get("shown", START)
            if pending := i.get("pending_session_url"):
                return pending
            view = st["views"].get(pid)
            return view.url().toString() if view is not None else ""

        def favicon(pid):
            i = st["info"].get(pid, {})
            if i.get("own"):
                return pixel_icon("app")
            icon = i.get("icon")
            return icon if icon is not None and not icon.isNull() else pixel_icon("page")

        def move_top(pid):
            holder = split_page if split_ids else st["holders"].get(pid)
            if holder is not None and top.parent() is not holder:
                holder.layout().insertWidget(0, top)
            top.show()

        def corners_visible(on):
            left_box.setVisible(on)
            right_box.setVisible(on)

        # ---- the pages in the row
        def relayout():
            n = len(pages.order)
            if not n or pages.current not in pages.order:
                return
            cur = pages.index(pages.current)
            width = max(0, page.width())                   # row_layout takes the insets off itself
            if extension_toolbar is not None:
                capacity = max(1, (width - 4 * CHROME_CONTROL_SIZE[0] - 240) // CHROME_CONTROL_SIZE[0])
                extension_toolbar.show_scope(bool(info().get("extension")), capacity)
            if caption_tabs:
                progress.setGeometry(0, row.height() - 1, row.width(), 1)
                progress.raise_()
            if caption_tabs:
                available = max(0, bar.contentsRect().width())
                widths = [available if i == cur else 0 for i in range(n)]
                plan = [{"mode": "address" if i == cur else "hidden", "width": w} for i, w in enumerate(widths)]
            else:
                plan = row_layout(width, n, cur)
            bar.widths = [p["width"] for p in plan]
            captions = []
            for i, (pid, place) in enumerate(zip(pages.order, plan)):
                if i >= bar.count():
                    break
                url = shown_url(pid)
                own = st["info"].get(pid, {}).get("own")
                view = st["views"].get(pid)
                title = "" if own or view is None else view.title()
                label = page_label(title, url, 60)
                captions.append(label)
                try:
                    bar.setTabVisible(i, place["mode"] != "hidden")
                except Exception:
                    pass
                if place["mode"] == "address":
                    bar.setTabIcon(i, QIcon())
                    bar.setTabText(i, "")
                    tip = mark_words(url, bool(own))
                    bar.setTabToolTip(i, (tip + "\n" if tip else "") + (url if url != "about:blank" else "New page")
                                      + "\nPress, or Ctrl+L, to type an address.")
                elif place["mode"] == "title":
                    bar.setTabIcon(i, QIcon())              # IGA draws favicon and title itself (title_slots)
                    bar.setTabText(i, "")
                    bar.setTabToolTip(i, label + ("\n" + url if url and url != label else ""))
                else:
                    bar.setTabIcon(i, QIcon())              # IGA centres the favicon itself (icon_slot)
                    bar.setTabText(i, "")
                    bar.setTabToolTip(i, label + ("\n" + url if url and url != label else ""))
                st.setdefault("modes", {})[pid] = place["mode"]
                try:
                    bar.setTabData(i, label)
                except Exception:
                    pass
            corners_visible(not st["row_hidden"] or st["editing"])
            bar.setElideMode(bar.elideMode())               # asks the bar to lay its tabs out again
            bar.updateGeometry()
            bar.update()
            QTimer.singleShot(0, lambda: st["place"]())
            refresh_buttons()
            if caption_tabs:
                changed = (tuple(captions), cur)
                if st.get("captions") != changed:
                    st["captions"] = changed
                    page.caption_tabs_changed.emit(*changed)

        st["relayout"] = relayout

        def title_labels(pid):
            made = st.setdefault("titles", {})
            if pid not in made:
                fav, words = QLabel(bar), QLabel(bar)
                for lab in (fav, words):
                    lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)   # a click is the tab's
                words.setTextFormat(Qt.TextFormat.RichText)
                words.setFont(host.pixel_font(FONT_PX))
                fav.setAlignment(Qt.AlignmentFlag.AlignCenter)
                made[pid] = (fav, words)
            return made[pid]

        def place_titles():
            """The favicon and title of each tab that is not open and has room for a title, at title_slots()."""
            made = st.setdefault("titles", {})
            for pid in list(made):
                if pid not in pages.order:
                    for lab in made.pop(pid):
                        lab.hide()
                        lab.deleteLater()
            for pid in pages.order:
                mode = st.get("modes", {}).get(pid)
                if mode not in ("title", "icon") or not bar.isVisible() or pid == pages.current:
                    for lab in made.get(pid, ()):
                        lab.hide()
                    continue
                fav, words = title_labels(pid)
                i = pages.index(pid)
                r = bar.tabRect(i)
                first, last = i == 0, i == len(pages.order) - 1
                slots = title_slots(r.width(), first, last) if mode == "title" else \
                    {"favicon": icon_slot(r.width(), first, last), "text": (0, 0, 0, 0)}
                fx, fy, fw, fh = slots["favicon"]
                fav.setGeometry(r.x() + bar.inset() + fx, fy, fw, fh)      # y from the row's top, not Qt's box
                fav.setPixmap(favicon(pid).pixmap(FAVICON, FAVICON))
                x, y, w, h = slots["text"]
                words.setGeometry(r.x() + bar.inset() + x, y, w, h)
                view = st["views"].get(pid)
                own = st["info"].get(pid, {}).get("own")
                label = page_label("" if own or view is None else view.title(), shown_url(pid), 200)
                cut = QFontMetrics(words.font()).elidedText(label, Qt.TextElideMode.ElideRight, max(0, w))
                words.setText(f"<span style=\"color:{colours()['muted']}\">{html.escape(cut)}</span>")
                words.setAccessibleName(label)
                fav.show()
                words.setVisible(mode == "title")
                fav.raise_()
                words.raise_()

        def place_address():
            """Put the mark, favicon and address (or the typing box) inside the current tab, at address_slots(),
            and the titles on the other tabs."""
            try:
                if not caption_tabs:
                    place_titles()
            except Exception:                     # never let the row's drawing take the tab down
                pass
            try:
                if not pages.order or pages.current not in pages.order or not bar.isVisible():
                    address.hide()
                    address_inset.hide()
                    mark_lab.hide()
                    return
                i = pages.index(pages.current)
                r = bar.contentsRect() if caption_tabs else bar.tabRect(i)
                if r.width() <= 0:
                    address.hide()
                    address_inset.hide()
                    mark_lab.hide()
                    return
                pid = pages.current
                url = shown_url(pid)
                own = bool(st["info"].get(pid, {}).get("own"))
                first, last = i == 0, i == len(pages.order) - 1
                if caption_tabs:
                    first = last = True                     # the open tab is alone across the row
                slots = address_slots(r.width(), False, first, last)
                address.setGeometry(r.x() + bar.inset(), 0, r.width(), ROW_HEIGHT)
                kind = mark_icon(url, own)
                if compact and kind == "app":
                    kind = "page"
                mx, my, mw, mh = slots["mark"]
                mark_lab.setGeometry(address.x() + mx - 2, my - 2, mw + 4, mh + 4)
                mark_lab.setIcon(pixel_icon(kind, 1) if kind else QIcon())
                mark_lab.setIconSize(QSize(min(GLYPH, mw), min(GLYPH, mh)))
                words = f"Site information · {mark_words(url, own)}"
                mark_lab.setToolTip(words)
                mark_lab.setAccessibleName(words)
                hide_favicon = compact and not caption_tabs and (own or info(pid).get("icon") is None)
                if slots["favicon"] is None or hide_favicon:
                    fav_lab.hide()
                else:
                    fav_lab.setGeometry(*slots["favicon"])
                    app_icon = win.windowIcon() if caption_tabs and own else QIcon()
                    fav_lab.set_icon(favicon(pid) if app_icon.isNull() else app_icon)
                    fav_lab.show()
                x, y, w, h = slots["text"]
                text_lab.setGeometry(x, y, w, h)
                if st["editing"]:
                    text_lab.hide()
                    if caption_tabs:
                        field.setGeometry(address.x() + x - 2, y - 1, w + 2, h)
                    else:
                        fx, fy, fw, fh = editor_box(r.width(), first, last)
                        field.setGeometry(r.x() + bar.inset() + fx, fy, fw, fh)
                    field.show()
                    field.raise_()
                else:
                    field.hide()
                    metrics = QFontMetrics(text_lab.font())
                    if own or not _web(url):
                        view = st["views"].get(pid)
                        runs = ("", "", page_label("" if own or view is None else view.title(), url, 200))
                    else:
                        runs = address_runs(url)
                    runs = elide_address(*runs, lambda s: metrics.horizontalAdvance(s) <= w)
                    text_lab.setText(address_label(*runs, colours(), mute_rest=not caption_tabs))
                    text_lab.show()
                address.show()
                address.raise_()
                mark_lab.setVisible(bool(kind))
                mark_lab.raise_()
                if caption_tabs:
                    address_inset.setGeometry(address.geometry())
                    address_inset.show()
                    address_inset.raise_()
            except Exception:                     # never let the row's drawing take the tab down
                address.hide()
                mark_lab.hide()

        st["place"] = place_address

        def refresh_buttons():
            view = current()
            if view is None:
                return
            h = view.history()
            buttons["back"].setEnabled(h.canGoBack())
            buttons["forward"].setEnabled(h.canGoForward())
            loading_now = bool(info().get("loading"))
            buttons["reload"].setIcon(pixel_icon("stop" if loading_now else "reload", ICON_SCALE))
            words = ICON_WORDS["stop" if loading_now else "reload"]
            buttons["reload"].setToolTip(words)
            buttons["reload"].setAccessibleName(words)
            for name in ("back", "forward", "new", "bookmark", "menu"):
                buttons[name].setIcon(pixel_icon(name, ICON_SCALE))
            url = shown_url(pages.current)
            buttons["bookmark"].setEnabled(_web(url) and not (info().get("own") or info().get("private")))

        def focus_current():
            if bar.isVisible():
                bar.setFocus()

        def expand():
            """Edit the current address without changing the row layout."""
            st["editing"] = True
            if st["row_hidden"]:
                row.show()                      # page full screen: the row comes back just to type
            url = shown_url(pages.current)
            field.setText("" if url in ("about:blank", START) else url)
            relayout()
            place_address()
            field.show()
            field.setFocus()
            if caption_tabs:
                field.setCursorPosition(len(field.text()))
            else:
                field.selectAll()

        def collapse(to_view=False):
            if not st["editing"]:
                return
            st["editing"] = False
            field.hide()
            if st["row_hidden"]:
                row.hide()
            relayout()
            view = current()
            if to_view and view is not None:
                focus_content(pages.current)
            elif not st["row_hidden"]:
                focus_current()

        st["expand"], st["collapse"] = expand, collapse

        def tab_pressed(i):
            if not 0 <= i < len(pages.order):
                return
            if pages.order[i] == pages.current:
                expand()
            else:
                choose(pages.order[i])

        bar.tabBarClicked.connect(tab_pressed)
        tabs.currentChanged.connect(lambda i: st["choose"](pages.order[i])
                                    if 0 <= i < len(pages.order) and pages.order[i] != pages.current else None)

        def open_onion(address):
            if hasattr(win, "open_onion"):
                win.open_onion(address)
            else:
                message("This address requires Tor. Enable Tor in the desktop browser to open it.")

        def go(text):
            p = prefs()
            meaning = to_url(text, search_template(p["iga_search"], p["iga_search_custom"]))
            if meaning is None:
                return
            kind, where = meaning
            view = current()
            if kind == "url" and is_onion_address(where) and not getattr(win, "tor_mode", False):
                open_onion(where)
                return
            if kind == "refuse":
                show_own(pages.current, "notice", "Not opened", where, shown=text.strip())
            elif where == START:
                show_own(pages.current, "start")
            elif where in internal_pages.PAGES and (
                where == "iga:graphics" or hasattr(win, "iga_settings_menu")
            ):
                if where == "iga:graphics":
                    show_own(pages.current, "graphics", shown=where)
                else:
                    view.setUrl(QUrl(internal_pages.marker(where)))
            else:
                show_native(pages.current, None)
                info()["own"] = None
                info()["session_url"] = external_address(where)
                if kind == "search" and not info().get("private"):
                    session_visits[:] = [item for item in session_visits if item["url"] != where]
                    session_visits.insert(0, {"url": where, "title": text.strip()})
                    del session_visits[HISTORY_MOST:]
                view.setUrl(QUrl(where))
                page.session_changed.emit()
            focus_content(pages.current)

        def submit_address(value):
            if not st["editing"]:
                return
            go(value)
            collapse(to_view=True)
        class SuggestionKeys(QObject):
            def eventFilter(self, watched, event):
                if (event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                        and completer.popup().isVisible()):
                    index = completer.popup().currentIndex()
                    if index.isValid():
                        value = index.data(Qt.ItemDataRole.DisplayRole)
                        if isinstance(value, str):
                            submit_address(value)
                            completer.popup().hide()
                            return True
                return False
        suggestion_keys = SuggestionKeys(completer.popup())
        field.suggestion_keys = suggestion_keys
        completer.popup().installEventFilter(suggestion_keys)
        completer.activated[str].connect(submit_address)
        field.returnPressed.connect(lambda: submit_address(field.text()))
        page.agent_view = current
        page.agent_navigate = go

        # ---- panels: IGA's own, non-modal, under the row
        def close_panel():
            kind = st["panel"]
            st["panel"] = None
            if kind == "find":
                st["finding"] = False
                view = current()
                if view is not None:
                    view.findText("")
                    view.setFocus()
            panel.hide()
            while pl.count():
                item_ = pl.takeAt(0)
                w = item_.widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()
                elif item_.layout() is not None:
                    lay = item_.layout()
                    while lay.count():
                        sub = lay.takeAt(0).widget()
                        if sub is not None:
                            sub.hide()
                            sub.deleteLater()
            if st["asks"]:
                QTimer.singleShot(0, lambda: ask_download(st["asks"].pop(0)))

        def show_panel(spec, handler):
            """Show a panel from panel_spec(); handler(button id, field text, chosen row) is called on a press."""
            if st["panel"] is not None:
                close_panel()
            st["panel"] = spec["kind"]
            if spec["text"]:
                lab = QLabel(spec["text"])
                lab.setTextFormat(Qt.TextFormat.PlainText)
                lab.setWordWrap(True)
                pl.addWidget(lab)
            box = None
            if spec["field"] is not None:
                box = QLineEdit(spec["field"])
                box.setObjectName("rowfield")
                box.setFixedHeight(ROW_HEIGHT)
            lst = None
            if spec["list"]:
                lst = QListWidget()
                lst.addItems(spec["list"])
                lst.setCurrentRow(0)
                lst.setMaximumHeight(170)
                pl.addWidget(lst)
            line = QHBoxLayout()
            line.setSpacing(6)
            if box is not None:
                line.addWidget(box, 1)

            def press(bid):
                handler(bid, box.text() if box is not None else "", lst.currentRow() if lst is not None else -1)
            for bid, words in spec["buttons"]:
                b = QPushButton(words)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(lambda *_, i=bid: press(i))
                line.addWidget(b)
            if box is None:
                line.addStretch(1)
            pl.addLayout(line)
            first = spec["buttons"][0][0]
            if box is not None:
                box.returnPressed.connect(lambda: press(first))
                if spec["kind"] == "find":
                    box.textChanged.connect(lambda t: find(t, True))
            if lst is not None:
                lst.itemActivated.connect(lambda *_: press(first))
            panel.show()
            if box is not None:
                box.setFocus()
                box.selectAll()
            elif lst is not None:
                lst.setFocus()

        def message(text):
            show_panel(panel_spec("message", text=text), lambda *_: close_panel())

        def popup_menu(anchor, items):
            popup = QMenu(anchor)
            for label, callback in items:
                if not label:
                    popup.addSeparator()
                    continue
                action = popup.addAction(label)
                if callback is None:
                    action.setEnabled(False)
                else:
                    action.triggered.connect(lambda _checked=False, callback=callback: callback())
            popup.aboutToHide.connect(popup.deleteLater)
            popup.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))

        def site_info():
            url = shown_url(pages.current)
            own = info().get("own")
            if own or not _web(url):
                popup_menu(mark_lab, ((mark_words(url, bool(own)), None),))
                return
            host_name = urlsplit(url).hostname or ""
            connection = "Encrypted HTTPS connection" if url.startswith("https://") else "Unencrypted HTTP connection"
            tracking = ("Third-party storage and known tracking hosts allowed"
                        if startup_prefs["iga_allow_tracking"] else
                        "Third-party storage and known tracking hosts blocked")
            popup_menu(mark_lab, ((host_name, None), (connection, None), (tracking, None)))

        def toggle_menu():
            items = [
                ("New tab", lambda: (open_page(), arrive())),
                ("Reopen closed tab\t" + QKeySequence("Ctrl+Shift+T").toString(QKeySequence.SequenceFormat.NativeText),
                 reopen_page),
                ("Close tab", close_page), ("", None), ("Downloads", downloads_list),
                ("History", history_list), ("Bookmarks", manage_bookmarks),
            ]
            terminal = getattr(win, "open_terminal", None)
            if caption_tabs and not getattr(win, "private_mode", False):
                items.insert(1, ("New private tab", open_private_tab))
            if terminal is not None:
                items.insert(2, ("New terminal tab", terminal))
                items.insert(3, ("New SSH tab…", win.open_ssh_terminal))
            passwords = getattr(win, "open_passwords", None)
            if passwords is not None:
                items.append(("Saved passwords", passwords))
            items.extend([("", None), ("Find in page", open_find)])
            if not getattr(win, "compact_browser_menu", False):
                items.extend([("Zoom in", lambda: zoom(1)), ("Zoom out", lambda: zoom(-1)),
                              ("Reset zoom", lambda: zoom(0))])
            items.extend([("", None), ("Clear browsing data", clear_now)])
            popup_menu(buttons["menu"], items)

        # ---- the views
        def focus_content(pid):
            native = info(pid).get("native_widget")
            (native if native is not None and not native.isHidden() else st["views"][pid]).setFocus()

        def show_native(pid, address):
            state = info(pid)
            widget = state.get("native_widget")
            if widget is not None and state.get("native_address") != address:
                widget.hide()
                widget.deleteLater()
                state.pop("native_widget", None)
                widget = None
            view = st["views"][pid]
            view.setVisible(address is None)
            if address is not None and widget is None:
                widget = (internal_pages.renderer_recovery(view.reload) if address == "renderer_stopped"
                          else internal_pages.create(address, win, page))
                state.update(native_widget=widget, native_address=address)
                view.parentWidget().layout().addWidget(widget, 1)
                widget.show()

        def show_own(pid, kind, title="", text="", shown=START):
            show_native(pid, None)
            view = st["views"][pid]
            st["info"][pid] = dict(st["info"].get(pid, {}), own=kind, shown=shown, title=title, text=text)
            page.session_changed.emit()
            if kind == "graphics":
                view.setUrl(graphics_url)
                relayout()
                return
            if kind == "start":
                body = start_page(load_bookmarks(folder), colours(), st["favicons"], desktop=compact)
            elif kind == "google_verification":
                body = google_verification_notice(shown, colours())
            else:
                body = notice_page(title, text, colours(), address=shown if shown != START else "")
            view.setHtml(body, QUrl("about:blank"))
            relayout()

        title_refresh = QTimer(page)
        title_refresh.setSingleShot(True)
        title_refresh.timeout.connect(relayout)

        class BrowserPage(QWebEnginePage):
            def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
                if url.scheme().casefold() == "nordvpn" and info(self.iga_page_id).get("extension_authorization"):
                    # The extension consumes the HTTPS callback in tabs.onUpdated.
                    # The page's desktop-app fallback has no role in this flow.
                    return False
                if url.scheme() == "data" and any(
                    url == QUrl(internal_pages.marker(address)) for address in ("iga:about", "iga:settings")
                ):
                    return is_main_frame and navigation_type in (
                        self.NavigationType.NavigationTypeTyped, self.NavigationType.NavigationTypeBackForward,
                        self.NavigationType.NavigationTypeReload,
                    )
                if is_onion_address(url.toString()) and not getattr(win, "tor_mode", False):
                    if is_main_frame:
                        address = url.toString()
                        QTimer.singleShot(0, lambda: open_onion(address))
                    return False
                return super().acceptNavigationRequest(url, navigation_type, is_main_frame)

            def _website_dialog(self, kind, origin, message, text=""):
                if st.get("website_dialog_open"):
                    return False, ""
                st["website_dialog_open"] = True
                try:
                    host_dialog = getattr(win, "show_website_dialog", None)
                    if host_dialog is not None:
                        return host_dialog(kind, origin, message, text)
                    return dialogs.website_request(win, kind, origin, message, text)
                finally:
                    st["website_dialog_open"] = False

            def javaScriptAlert(self, origin, message):
                self._website_dialog("Alert", origin, message)

            def javaScriptConfirm(self, origin, message):
                accepted, _ = self._website_dialog("Confirm", origin, message)
                return accepted

            def javaScriptPrompt(self, origin, message, default_value):
                return self._website_dialog("Prompt", origin, message, default_value)

            def javaScriptConsoleMessage(self, level, message, line, source):
                if caption_tabs and message in ("IGA_PAGE_TRANSFER_START", "IGA_PAGE_TRANSFER_END"):
                    pid = self.iga_page_id
                    if pid in st["info"]:
                        info(pid)["background_loading"] = message.endswith("_START")
                        if pid == pages.current:
                            refresh_progress()
                    return
                super().javaScriptConsoleMessage(level, message, line, source)

        def make_view(pid, private=False, extension=False):
            view = QWebEngineView()
            view.setProperty("typing_zone", True)        # the app's letter shortcuts leave a web page alone
            session = private_profile() if private else extension_profile if extension else profile
            wp = BrowserPage(session, view)
            wp.iga_page_id = pid
            if extension_tabs is not None and extension:
                extension_tabs.bind(wp, pid)
            if extension_tabs is not None and extension and page.chrome_extensions.network_apis:
                view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

                def show_context_menu(position):
                    menu = view.createStandardContextMenu()
                    extension_tabs.append_context_menu(menu, pid)
                    menu.aboutToHide.connect(menu.deleteLater)
                    menu.popup(view.mapToGlobal(position))

                view.customContextMenuRequested.connect(show_context_menu)
            def new_window_requested(request):
                if (info(pid).get("extension_authorization")
                        and request.requestedUrl().scheme().casefold() == "nordvpn"):
                    return
                open_requested_window(request, private, extension)

            wp.newWindowRequested.connect(new_window_requested)
            view.setPage(wp)
            deny_permissions(wp, QWebEnginePage)
            view.titleChanged.connect(lambda *_: title_refresh.start(0))
            view.urlChanged.connect(lambda u: url_changed(pid, u))
            view.loadStarted.connect(lambda: loading(pid, True))
            view.loadProgress.connect(lambda value: page_progress(pid, value))
            view.loadFinished.connect(lambda ok: finished(pid, ok))
            if hasattr(view, "iconChanged"):
                view.iconChanged.connect(lambda icon: got_icon(pid, icon))
            if hasattr(wp, "loadingChanged"):
                wp.loadingChanged.connect(lambda li: failed(pid, li))
            recorder = getattr(win, "diagnostics", None)

            def renderer_terminated(status, code):
                if recorder is not None and not private:
                    recorder.record("renderer", status=status.value, exit_code=code)
                if pid not in st["info"] or status == wp.RenderProcessTerminationStatus.NormalTerminationStatus:
                    return
                state = info(pid)
                state["renderer_crashed"] = True
                if not state.get("own") and _web(view.url().toString()):
                    state["background_loading"] = False
                    loading(pid, False)
                    show_native(pid, "renderer_stopped")

            wp.renderer_observer = wp.renderProcessTerminated.connect(renderer_terminated)
            if hasattr(wp, "fullScreenRequested"):
                wp.fullScreenRequested.connect(lambda req, asking=view: page_fullscreen(req, asking))
            st["views"][pid] = view
            st["info"][pid] = {"private": private, "extension": extension}
            holder = QWidget()
            hv = QVBoxLayout(holder)
            hv.setContentsMargins(0, 0, 0, 0)
            hv.setSpacing(0)
            content = QWidget()
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(0, 0, 0, 0)
            content_layout.setSpacing(0)
            content_layout.addWidget(view, 1)
            hv.addWidget(content, 1)
            info(pid)["content"] = content
            st["holders"][pid] = holder
            tabs.blockSignals(True)
            tabs.insertTab(pages.index(pid), holder, "")
            tabs.blockSignals(False)
            return view

        def got_icon(pid, icon):
            if pid not in st["info"]:
                return
            st["info"][pid]["icon"] = icon
            page.caption_details_changed.emit()
            if st["info"][pid].get("private"):
                relayout()
                return
            try:
                from PyQt6.QtCore import QBuffer, QByteArray, QIODevice
                raw = QByteArray()
                buf = QBuffer(raw)
                buf.open(QIODevice.OpenModeFlag.WriteOnly)
                icon.pixmap(16, 16).save(buf, "PNG")
                uri = "data:image/png;base64," + bytes(raw.toBase64()).decode("ascii")
                key = site_key(shown_url(pid))
                if key and favicon_ok(uri):
                    st["favicons"][key] = uri           # this session only, from the page itself
            except Exception:
                pass
            relayout()

        def page_fullscreen(req, asking=None):
            """Only the page in front may take the window full screen, and only that page's leaving ends it."""
            try:
                on = req.toggleOn()
                if on and asking is not current():
                    req.reject()
                    return
                req.accept()
            except Exception:
                return
            if on:
                st["fullscreen_view"] = asking
            elif st.get("fullscreen_view") is not asking:
                return
            else:
                st["fullscreen_view"] = None
            hook = getattr(win, "iga_fullscreen", None)
            if hook is not None:
                hook("page_on" if on else "page_off")

        def url_changed(pid, url):
            if pid not in st["views"]:
                return
            i = info(pid)
            i["media_generation"] = i.get("media_generation", 0) + 1
            i.pop("diagnostic_probe_pending", None)
            i.pop("diagnostic_media", None)
            i.pop("diagnostic_seek", None)
            previous_media = i.pop("media", None)
            for item in ("media_pending", "meter_pending", "art_pending", "media_art_icon", "media_art_for", "art_failed_for", "media_frame_icon", "frame_pending", "frame_protected"):
                i.pop(item, None)
            if previous_media:
                page.media_details_changed.emit()
            native_address = next((address for address in ("iga:about", "iga:settings")
                                   if url == QUrl(internal_pages.marker(address))), None)
            show_native(pid, native_address)
            if native_address:
                i.update(own="internal", shown=native_address, title=internal_pages.PAGES[native_address])
                if pid == pages.current and not st["editing"]:
                    focus_content(pid)
            elif url == graphics_url:
                i.update(own="graphics", shown="iga:graphics", title=internal_pages.PAGES["iga:graphics"])
            elif url.scheme() in ("http", "https"):
                if i.get("own") == "internal":
                    i["own"] = None
                i["was_own"], i["own"] = i.get("own") or i.get("was_own"), None
                if not i.get("extension_authorization"):
                    i["session_url"] = external_address(url.toString())
            else:
                if i.get("own") == "internal":
                    i.update(own=None, shown=START)
                if not i.get("own") and i.get("was_own"):      # Back to one of the app's own pages
                    i["own"] = i["was_own"]
            if extension_tabs is not None and i.get("extension"):
                extension_tabs.updated(st["views"][pid].page(), pid, {"url": exposed_url(url)})
            page.session_changed.emit()
            relayout()

        def refresh_progress():
            state = info()
            active = state.get("loading")
            background = caption_tabs and state.get("background_loading")
            progress.setRange(0, 100 if active or not background else 0)
            progress.setValue(state.get("progress", 0))
            progress.setVisible(bool(active or background))
            if caption_tabs:
                progress.raise_()

        def page_progress(pid, value):
            if pid in st["info"]:
                info(pid)["progress"] = value
                if pid == pages.current:
                    refresh_progress()

        def loading(pid, on):
            if pid not in st["views"]:
                return
            state = info(pid)
            changed = bool(state.get("loading")) != on
            state["loading"] = on
            if on:
                if state.get("native_address") == "renderer_stopped":
                    show_native(pid, None)
                state.update(progress=0, background_loading=False, renderer_crashed=False)
            if extension_tabs is not None and changed and state.get("extension"):
                extension_tabs.updated(st["views"][pid].page(), pid,
                                       {"status": "loading" if on else "complete"})
            if pid == pages.current:
                refresh_progress()
                refresh_buttons()

        def finished(pid, ok):
            loading(pid, False)
            view = st["views"].get(pid)
            recorder = getattr(win, "diagnostics", None)
            if ok and view is not None and recorder is not None and recorder.enabled and not info(pid).get("private"):
                site = diagnostics.provider(view.url().toString())
                if site is not None:
                    recorder.record("page", provider=site, state="loaded", domain=0, code=0)
            if ok and view is not None and not any(
                info(pid).get(key) for key in ("own", "private", "extension_authorization")
            ):
                visit_url = view.url().toString()
                if google_verification_terms(visit_url) is not None:
                    relayout()
                    return
                if _web(visit_url):
                    session_visits[:] = [item for item in session_visits if item["url"] != visit_url]
                    session_visits.insert(0, {"url": visit_url, "title": view.title()})
                    del session_visits[HISTORY_MOST:]
                add_visit(folder, visit_url, view.title(), time.time(), prefs()["iga_history"])
            relayout()

        def failed(pid, li):
            if pid not in st["views"]:
                return
            try:
                if li.status() != li.LoadStatus.LoadFailedStatus:
                    return
                kind = error_kind(li.errorCode())
                url = li.url().toString()
            except Exception:
                return
            recorder = getattr(win, "diagnostics", None)
            if recorder is not None and recorder.enabled and not st["info"].get(pid, {}).get("private"):
                site = diagnostics.provider(url)
                if site is not None:
                    recorder.record("page", provider=site, state="failed", domain=li.errorDomain().value, code=li.errorCode())
            if kind is not None and google_verification_terms(url) is not None:
                view = st["views"].get(pid)
                if view is None:
                    return

                def preserve_challenge(has_content):
                    if st["views"].get(pid) is not view:
                        return
                    view_url = view.url().toString()
                    if view_url != url and view.page().requestedUrl().toString() != url:
                        return
                    if view_url != url or not has_content:
                        show_own(pid, "google_verification", "Google verification", shown=url)

                view.page().runJavaScript("Boolean(document.body?.innerText.trim() || document.querySelector('iframe'))",
                                          1, preserve_challenge)
            elif kind is not None:
                show_own(pid, "notice", "Not loaded", load_error_text(kind), shown=url)

        def theme_devtools(tools_page):
            palette = colours()
            background = QColor(palette["bg"])
            tools_page.setBackgroundColor(background)
            dark = background.lightness() < 128
            dark_mode = getattr(QWebEngineSettings.WebAttribute, "ForceDarkMode", None)
            if dark_mode is not None:
                tools_page.settings().setAttribute(dark_mode, dark)
            tokens = {"--sys-color-cdt-base-container": palette["bg"],
                      "--sys-color-surface": palette["card"],
                      "--sys-color-surface-container": palette["card"],
                      "--sys-color-on-surface": palette["text"],
                      "--sys-color-on-surface-subtle": palette["muted"],
                      "--sys-color-outline": palette["border"],
                      "--sys-color-primary": palette["accent"],
                      "--sys-color-primary-bright": palette["accent"]}
            script = """(() => {
                const values = %s;
                const root = document.documentElement;
                if (!root || !document.body) return;
                root.classList.toggle('theme-with-dark-background', %s);
                for (const [name, value] of Object.entries(values)) {
                    root.style.setProperty(name, value, 'important');
                    document.body.style.setProperty(name, value, 'important');
                }
            })()""" % (json.dumps(tokens), json.dumps(dark))
            tools_page.runJavaScript(script)

        def place_devtools(placement):
            if placement not in ("left", "right", "bottom", "window"):
                return
            if placement != getattr(win, "devtools_placement", "bottom"):
                win.devtools_placement = placement
                save_placement = getattr(win, "save_devtools_placement", None)
                if save_placement is not None:
                    save_placement(placement)
            dock = st.get("devtools_docks", {}).get(pages.current)
            if dock is None:
                open_devtools()
                return
            area = {"left": Qt.DockWidgetArea.LeftDockWidgetArea,
                    "right": Qt.DockWidgetArea.RightDockWidgetArea,
                    "bottom": Qt.DockWidgetArea.BottomDockWidgetArea,
                    "window": Qt.DockWidgetArea.BottomDockWidgetArea}[placement]
            dock.setFloating(False)
            win.addDockWidget(area, dock)
            if placement == "window":
                dock.setFloating(True)
                dock.resize(1000, 680)
            dock.show()
            dock.raise_()

        def open_devtools():
            view = current()
            if view is None:
                return
            inspected = view.page()
            if caption_tabs:
                docks = st.setdefault("devtools_docks", {})
                dock = docks.get(pages.current)
                if dock is not None:
                    dock.show()
                    dock.raise_()
                    return
                pid = pages.current
                class ToolsDock(QDockWidget):
                    def dispose(self):
                        if docks.get(pid) is self:
                            docks.pop(pid, None)
                        if inspected.devToolsPage() is self.widget().page():
                            inspected.setDevToolsPage(None)
                        self.hide()
                        self.deleteLater()

                dock = ToolsDock("IGA Developer Tools", win)
                dock.setObjectName("igaDevToolsDock")
                dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea |
                                     Qt.DockWidgetArea.BottomDockWidgetArea)
                dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable |
                                 QDockWidget.DockWidgetFeature.DockWidgetMovable |
                                 QDockWidget.DockWidgetFeature.DockWidgetFloatable)
                # A dismiss/reopen keeps the frontend attached. Disposing it while Chromium is
                # still resetting the inspector can leave an immediately reopened frontend blank.
                tools = QWebEngineView(dock)
                tools.setPage(QWebEnginePage(inspected.profile(), tools))
                dock.setWidget(tools)
                docks[pid] = dock
                def forget_dock(_obj=None, key=pid, expected=dock):
                    if docks.get(key) is expected:
                        docks.pop(key, None)
                dock.destroyed.connect(forget_dock)
                theme_devtools(tools.page())
                tools.loadFinished.connect(lambda _ok: theme_devtools(tools.page()))
                inspected.setDevToolsPage(tools.page())
                place_devtools(getattr(win, "devtools_placement", "bottom"))
                return
            existing = inspected.devToolsPage()
            if existing is not None and existing.parent() is not None:
                existing.parent().show()
                existing.parent().raise_()
                return
            tools = QWebEngineView(page)
            tools.setWindowFlag(Qt.WindowType.Window)
            tools.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            tools.setWindowTitle("IGA Developer Tools")
            tools.resize(1000, 680)
            tools.setPage(QWebEnginePage(inspected.profile(), tools))
            theme_devtools(tools.page())
            tools.loadFinished.connect(lambda _ok: theme_devtools(tools.page()))
            inspected.setDevToolsPage(tools.page())
            tools.show()

        page.open_devtools = open_devtools
        page.place_devtools = place_devtools

        def open_page(blank=False, url=None, on_load=None, release_note=False, private=False,
                      activate=True, deferred_url=None, extension=False):
            extension = bool(extension and extension_profile is not None and not private)
            previous = pages.current
            pid, why = pages.open(extra=release_note)
            if pid is None:
                message(why)
                return None
            position = pages.index(pid)
            inherited_group = groups.membership.get(previous)
            groups.add(pid, position)
            if inherited_group is not None:
                groups.move(pid, position, inherited_group)
            pages.move(pid, groups.tabs.index(pid))
            make_view(pid, private, extension)
            if release_note:
                st["info"][pid]["release_note"] = True
            if deferred_url:
                info(pid).update(session_url=deferred_url, pending_session_url=deferred_url)
            choose(pid if activate or previous is None else previous)
            page.caption_details_changed.emit()
            if url:
                if on_load is not None:
                    view = st["views"][pid]

                    def loaded(ok):
                        view.loadFinished.disconnect(loaded)
                        on_load(ok and shown_address(view.url().toString()) == shown_address(url))

                    view.loadFinished.connect(loaded)
                go(url)
            elif not blank and not deferred_url:
                show_own(pid, "start")
            return pid

        def open_private_tab():
            if open_page(private=True) is not None:
                arrive()

        page.open_private_tab = open_private_tab

        def open_graphics():
            open_page(url="iga:graphics")

        page.open_graphics = open_graphics

        def load_restored_page(pid):
            if address := info(pid).pop("pending_session_url", None):
                st["views"][pid].setUrl(QUrl(address))

        def set_split(ids):
            nonlocal split_ids
            previous = split_ids
            split_ids = ()
            if not ids:
                content_stack.setCurrentWidget(stack)
            for pid in previous:
                if pid not in ids:
                    content = info(pid)["content"]
                    st["holders"][pid].layout().addWidget(content, 1)
                    content.show()
            for index, pid in enumerate(ids):
                content = info(pid)["content"]
                engine = st["views"][pid].page()
                if engine.lifecycleState() != QWebEnginePage.LifecycleState.Active:
                    engine.setLifecycleState(QWebEnginePage.LifecycleState.Active)
                split.insertWidget(index, content)
                content.show()
                load_restored_page(pid)
            split_ids = ids
            move_top(pages.current)
            if ids:
                content_stack.setCurrentWidget(split_page)
                split.setSizes([1, 1])
            page.caption_details_changed.emit()

        def split_with(pid):
            if pid != pages.current:
                set_split((pages.current, pid))

        def pane_focused(_previous, target):
            if target is None:
                return
            for pid in split_ids:
                content = info(pid)["content"]
                if pid != pages.current and (content is target or content.isAncestorOf(target)):
                    choose(pid)
                    return

        app = QApplication.instance()
        app.focusChanged.connect(pane_focused)
        page.destroyed.connect(lambda: app.focusChanged.disconnect(pane_focused))
        page.caption_panes = lambda: tuple(
            ("Left pane", "Right pane")[split_ids.index(pid)] if pid in split_ids else ""
            for pid in pages.order
        )

        def caption_status(index):
            if not 0 <= index < len(pages.order):
                return ()
            pid = pages.order[index]
            state = info(pid)
            web_page = st["views"][pid].page()
            address = shown_url(pid) if state.get("own") else ""
            if not address:
                # Hostnames identify the tab without displaying URL paths, query data or credentials.
                address = QUrl(shown_url(pid)).host() or ""
            if state.get("renderer_crashed"):
                status = "Renderer stopped"
            elif state.get("pending_session_url"):
                status = "Loads when selected"
            elif state.get("loading"):
                status = f'Loading · {state.get("progress", 0)}%'
            elif web_page.lifecycleState() == QWebEnginePage.LifecycleState.Frozen:
                status = "Sleeping"
            elif state.get("background_loading"):
                status = "Loading in background"
            elif state.get("own") == "notice":
                status = "Page unavailable"
            else:
                status = "Ready"
            renderer = web_page.renderProcessPid()
            process = f"Renderer PID {renderer}" if renderer > 0 and not state.get("renderer_crashed") else ""
            scope = "Extension tab" if state.get("extension") else ""
            return tuple(detail for detail in (address, scope, status, process) if detail)

        page.caption_status = caption_status

        def choose(pid):
            if split_ids and pid not in split_ids:
                set_split(())
            previous = st.get("previous_active")
            if previous is not None and previous != pid:
                completer.popup().hide()
                suggestion_model.setStringList([])
                if st["editing"]:
                    collapse()
            if previous in st["info"]:
                info(previous)["active_at"] = time.monotonic()
            pages.select(pid)
            st["previous_active"] = pid
            engine_page = current().page()
            if extension_tabs is not None and previous != pid and info(pid).get("extension"):
                extension_tabs.send_event(engine_page, "tabs.onActivated",
                                          {"tabId": pid, "windowId": extension_tabs.window_id})
            if extension_tabs is not None and not info(pid).get("extension"):
                page.chrome_extensions.dismiss_action_controls()
            if caption_tabs and engine_page.lifecycleState() == QWebEnginePage.LifecycleState.Frozen:
                engine_page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
            refresh_bookmark_bar()
            tabs.blockSignals(True)
            if caption_tabs:
                bar.setTabVisible(pages.index(pid), True)
            tabs.setCurrentIndex(pages.index(pid))
            tabs.blockSignals(False)
            bar.update()
            move_top(pid)
            load_restored_page(pid)
            refresh_progress()
            relayout()

        st["choose"] = choose

        if caption_tabs:
            def pause_idle():
                if not getattr(win, "pause_background_tabs", False):
                    return
                now = time.monotonic()
                for pid, view in st["views"].items():
                    state = info(pid)
                    engine_page = view.page()
                    if (pid != pages.current and pid not in split_ids and not state.get("loading") and not state.get("background_loading")
                            and now - state.get("active_at", now) >= 120
                            and engine_page.lifecycleState() == QWebEnginePage.LifecycleState.Active
                            and engine_page.recommendedState() != QWebEnginePage.LifecycleState.Active):
                        engine_page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)

            pause_timer = QTimer(page)
            pause_timer.timeout.connect(pause_idle)
            pause_timer.start(30000)

        def select_caption_tab(index):
            if 0 <= index < len(pages.order):
                choose(pages.order[index])
                arrive()

        page.select_caption_tab = select_caption_tab

        def close_page(pid=None):
            pid = pages.current if pid is None else pid
            QToolTip.hideText()
            if pid in split_ids:
                partner = next(other for other in split_ids if other != pid)
                set_split(())
                choose(partner)
            at = pages.index(pid)
            groups.remove(pid)
            fresh = pages.close(pid)
            view = st["views"].pop(pid)
            closed = st["info"].pop(pid, {})
            if extension_tabs is not None and closed.get("extension"):
                extension_tabs.send_event(view.page(), "tabs.onRemoved", pid,
                                          {"windowId": extension_tabs.window_id, "isWindowClosing": False})
            address = (external_address(view.url().toString())
                       if not any(closed.get(key) for key in ("own", "private", "extension_authorization")) else None)
            if address:
                st["last_closed_page"] = (address, closed.get("extension", False))
            holder = st["holders"].pop(pid, None)
            if top.parent() is holder:
                top.setParent(page)                 # kept: it moves to the next current page
                top.hide()
            tabs.blockSignals(True)
            tabs.removeTab(at)
            tabs.blockSignals(False)
            dock = st.get("devtools_docks", {}).pop(pid, None)
            if dock is not None:
                dock.dispose()
            else:
                inspector = view.page().devToolsPage()
                if inspector is not None and inspector.parent() is not None:
                    inspector.parent().close()
            engine_page = view.page()
            QObject.disconnect(engine_page.renderer_observer)
            view.stop()
            if closed.get("private") and not any(item.get("private") for item in st["info"].values()):
                end_private_session(view)
            view.deleteLater()                   # the view owns its page
            if holder is not None:
                holder.deleteLater()
            if fresh is not None:
                groups.add(fresh, pages.index(fresh))
                make_view(fresh)
                show_own(fresh, "start")
            choose(pages.current)
            page.caption_details_changed.emit()
            page.session_changed.emit()

        def reopen_page():
            record = st.get("last_closed_page")
            if not record:
                message("There is no recently closed web page in this session.")
            elif open_page(url=record[0], extension=record[1]) is not None:
                st.pop("last_closed_page", None)
                arrive()

        def close_caption_tab(index):
            if 0 <= index < len(pages.order):
                close_page(pages.order[index])

        page.close_caption_tab = close_caption_tab

        def sync_group_order():
            current_holder = st["holders"][pages.current]
            with QSignalBlocker(bar), QSignalBlocker(stack):
                for destination, pid in enumerate(groups.tabs):
                    source = pages.index(pid)
                    if source == destination:
                        continue
                    holder = st["holders"][pid]
                    pages.move(pid, destination)
                    bar.moveTab(source, destination)
                    stack.removeWidget(holder)
                    stack.insertWidget(destination, holder)
                stack.setCurrentWidget(current_holder)
                bar.setCurrentIndex(pages.index(pages.current))
            relayout()
            page.caption_details_changed.emit()
            page.session_changed.emit()

        def move_caption_tab(source, destination):
            if not (0 <= source < len(pages.order) and 0 <= destination < len(pages.order)):
                return False
            if source == destination:
                return True
            pid = pages.order[source]
            destination_group = groups.membership.get(pages.order[destination])
            groups.move(pid, destination, destination_group)
            sync_group_order()
            return True

        page.move_caption_tab = move_caption_tab
        page.caption_tab_ids = lambda: tuple(pages.order)

        def caption_groups():
            return tuple(groups.groups.get(groups.membership.get(pid)) for pid in pages.order)

        def create_caption_group(index, name, colour):
            if not 0 <= index < len(pages.order):
                return None
            key = groups.create_group(pages.order[index], name, colour)
            sync_group_order()
            return key

        def assign_caption_group(index, key):
            if not 0 <= index < len(pages.order):
                return
            if key is None:
                groups.ungroup(pages.order[index])
            else:
                groups.assign(pages.order[index], key)
            sync_group_order()

        def dissolve_caption_group(key):
            groups.dissolve_group(key)
            sync_group_order()

        def rename_caption_group(key, name):
            groups.rename_group(key, name)
            sync_group_order()

        def move_caption_group(key, destination):
            if key not in groups.groups or not 0 <= destination <= len(pages.order):
                return False
            position = sum(1 for pid in pages.order[:destination] if groups.membership.get(pid) != key)
            groups.move_group(key, position)
            sync_group_order()
            return True

        page.caption_groups = caption_groups
        page.create_caption_group = create_caption_group
        page.assign_caption_group = assign_caption_group
        page.dissolve_caption_group = dissolve_caption_group
        page.rename_caption_group = rename_caption_group
        page.move_caption_group = move_caption_group

        def caption_tab_actions(index):
            if not 0 <= index < len(pages.order):
                return ()
            pid = pages.order[index]
            address = external_address(shown_url(pid)) if not st["info"][pid].get("own") else None
            room = len(pages.order) < pages.limit

            def reload_tab():
                choose(pid)
                act("reload")

            def close_others():
                for other in tuple(pages.order):
                    if other != pid:
                        close_page(other)

            if pid in split_ids:
                split_actions = (
                    ("Swap split panes", lambda: set_split(tuple(reversed(split_ids))), True),
                    ("Exit split view", lambda: set_split(()), True),
                )
            else:
                split_actions = (("Split to the right of the active tab", lambda: split_with(pid),
                                  pid != pages.current),)
            return (
                ("Reload tab", reload_tab, True),
                *split_actions,
                ("Duplicate tab", lambda: open_page(url=address, private=info(pid).get("private", False),
                                                   extension=info(pid).get("extension", False)), bool(address) and room),
                ("Reopen closed tab", reopen_page, bool(st.get("last_closed_page")) and room),
                ("Close other tabs", close_others, len(pages.order) > 1),
                ("Close tab", lambda: close_page(pid), True),
            )

        page.caption_tab_actions = caption_tab_actions

        def act(what):
            view = current()
            if view is None:
                return
            if what == "back":
                view.back()
            elif what == "forward":
                view.forward()
            elif what == "reload_or_stop":
                if info().get("loading"):
                    buttons["reload"].cancel_spin()
                    view.stop()
                elif info().get("own") == "start":
                    buttons["reload"].start_spin()
                    show_own(pages.current, "start")
                elif not info().get("own"):
                    buttons["reload"].start_spin()
                    view.reload()
            elif what == "reload":
                if not info().get("own"):
                    if not info().get("loading"):
                        buttons["reload"].start_spin()
                    view.reload()
            elif what == "stop":
                buttons["reload"].cancel_spin()
                view.stop()

        def zoom(direction):
            view = current()
            if view is not None:
                view.setZoomFactor(zoom_step(view.zoomFactor(), direction))

        def find(text, forward=True):
            view = current()
            if view is None:
                return
            if forward:
                view.findText(text)
            else:
                view.findText(text, QWebEnginePage.FindFlag.FindBackward)

        def open_find():
            def pressed(bid, text, _row):
                if bid == "close":
                    close_panel()
                elif text:
                    find(text, bid == "next")
            show_panel(panel_spec("find"), pressed)
            st["finding"] = True

        def bookmark_this():
            if info().get("private"):
                return
            view = current()
            if view is None or info().get("own"):
                return
            url = view.url().toString()

            def pressed(bid, text, _row):
                close_panel()
                if bid == "save":
                    if add_bookmark(folder, text, url):
                        refresh_start_pages()
                    else:
                        message("Only web addresses (http and https) can be kept as bookmarks.")
            show_panel(panel_spec("bookmark", title=view.title() or url), pressed)

        def manage_bookmarks():
            marks = load_bookmarks(folder)

            def pressed(bid, _text, row_):
                close_panel()
                if not marks or bid in ("ok", "close") or not 0 <= row_ < len(marks):
                    return
                chosen = marks[row_]
                if bid == "open":
                    go(chosen["url"])
                elif bid == "rename":
                    def renamed(b2, text, _r):
                        close_panel()
                        if b2 == "save":
                            rename_bookmark(folder, chosen["url"], text)
                            refresh_start_pages()
                    show_panel(panel_spec("rename", title=chosen["title"]), renamed)
                elif bid == "remove":
                    def removed(b2, *_):
                        close_panel()
                        if b2 == "remove":
                            remove_bookmark(folder, chosen["url"])
                            refresh_start_pages()
                    show_panel(panel_spec("remove", title=chosen["title"]), removed)
            show_panel(panel_spec("bookmarks", bookmarks=marks), pressed)

        def refresh_start_pages():
            refresh_bookmark_bar()
            for pid in list(pages.order):
                own = st["info"].get(pid, {}).get("own")
                if own and own != "internal":
                    i = st["info"][pid]
                    show_own(pid, own, i.get("title", ""), i.get("text", ""), i.get("shown", START))
            relayout()

        def manager(title):
            existing = st.get(title)
            if existing is not None:
                existing.raise_()
                existing.activateWindow()
                return None
            dialog = QDialog(win)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.setWindowTitle(title)
            dialog.resize(540, 360)
            layout = QVBoxLayout(dialog)
            st[title] = dialog
            dialog.finished.connect(lambda _result: st.pop(title, None))
            return dialog, layout

        def manager_button(layout, label, callback):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False: callback())
            layout.addWidget(button)
            return button

        def downloads_list():
            panel = manager("Downloads")
            if panel is None:
                return
            from pathlib import Path
            from PyQt6.QtGui import QDesktopServices

            dialog, layout = panel
            note = QLabel("No downloads in this session.")
            listing = QListWidget()
            layout.addWidget(note)
            layout.addWidget(listing)
            actions = QHBoxLayout()
            layout.addLayout(actions)
            snapshot = ()

            def selected():
                index = listing.currentRow()
                return st["downloads"][index] if 0 <= index < len(st["downloads"]) else {}

            def refresh():
                nonlocal snapshot
                rows = tuple((d["name"], d["got"], d["total"], d["state"], bool(d.get("moved")), bool(d.get("target")))
                             for d in st["downloads"])
                if rows != snapshot:
                    listing.blockSignals(True)
                    row = listing.currentRow()
                    listing.clear()
                    for name, got, total, status, moved, target in rows:
                        if status == "done" and not (moved and target):
                            line = f"{name}: ready to save"
                        else:
                            line = download_line(name, got, total, status)
                            if status == "going":
                                line += f" · {min(100, got * 100 // total)}%" if total > 0 else " · size unknown"
                        listing.addItem(line)
                    listing.setCurrentRow(min(max(0, row), len(rows) - 1))
                    listing.blockSignals(False)
                    snapshot = rows
                active = sum(row[3] == "going" for row in rows)
                note.setText(f"{active} active · {len(rows)} this session" if rows else "No downloads in this session.")
                current = selected()
                cancel.setEnabled(current.get("state") == "going")
                save.setEnabled(bool(current and current.get("state") in ("going", "done") and not current.get("moved")))
                reveal.setEnabled(bool(current.get("state") == "done" and current.get("moved") and current.get("target")))

            def cancel_download():
                entry = selected()
                if entry.get("state") == "going":
                    entry["req"].cancel()

            def show_folder():
                target = selected().get("target")
                if target:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(target).parent)))

            def save_download():
                entry = selected()
                if entry and entry["state"] in ("going", "done") and not entry.get("moved"):
                    folder_name = QFileDialog.getExistingDirectory(dialog, "Save to folder", downloads_folder())
                    if folder_name:
                        choose_target(entry, folder_name)

            cancel = manager_button(actions, "Cancel download", cancel_download)
            save = manager_button(actions, "Save to folder…", save_download)
            reveal = manager_button(actions, "Show folder", show_folder)
            actions.addStretch()
            manager_button(actions, "Close", dialog.close)
            listing.currentRowChanged.connect(lambda _row: refresh())
            timer = QTimer(dialog)
            timer.timeout.connect(refresh)
            timer.start(250)
            refresh()
            dialog.show()

        def history_list():
            panel = manager("History")
            if panel is None:
                return
            dialog, layout = panel
            banner = QLabel("Visited pages are recorded only when history is enabled in Settings.")
            banner.setWordWrap(True)
            layout.addWidget(banner)
            search = QLineEdit()
            search.setPlaceholderText("Filter by page title or address")
            layout.addWidget(search)
            listing = QListWidget()
            layout.addWidget(listing)
            actions = QHBoxLayout()
            layout.addLayout(actions)
            visible = []

            def refresh():
                query = search.text().casefold()
                visible[:] = [row for row in load_history(folder)
                              if query in (str(row.get("title", "")) + " " + row["url"]).casefold()]
                listing.clear()
                listing.addItems([f'{row.get("title") or row["url"]} · {row["url"]}' for row in visible])

            def open_visit():
                row = listing.currentRow()
                if 0 <= row < len(visible):
                    go(visible[row]["url"])
                    dialog.close()

            def remove_visit():
                row = listing.currentRow()
                if 0 <= row < len(visible):
                    url = visible[row]["url"]
                    _write_private(history_path(folder), [item for item in load_history(folder) if item["url"] != url])
                    session_visits[:] = [item for item in session_visits if item["url"] != url]
                    refresh()

            def clear_visits():
                if dialogs.question(dialog, "Clear history?", "Delete all recorded visits on this device?") == QMessageBox.StandardButton.Yes:
                    clear_history(folder)
                    session_visits.clear()
                    refresh()

            manager_button(actions, "Open page", open_visit)
            manager_button(actions, "Remove entry", remove_visit)
            manager_button(actions, "Clear history", clear_visits)
            actions.addStretch()
            manager_button(actions, "Close", dialog.close)
            search.textChanged.connect(refresh)
            listing.itemActivated.connect(lambda _item: open_visit())
            refresh()
            dialog.show()

        def clear_now():
            def pressed(bid, *_):
                close_panel()
                if bid == "clear":
                    clear_data()
                    message("Requested cookie and cache clearing. IGA history was cleared.")
            show_panel(panel_spec("clear"), pressed)

        def clear_data():
            st.pop("last_closed_page", None)
            session = extension_profile if info().get("extension") else profile
            for call in (session.clearHttpCache, session.cookieStore().deleteAllCookies, session.clearAllVisitedLinks):
                try:
                    call()
                except Exception:
                    pass
            clear_history(folder)
            session_visits.clear()

        # ---- downloads: written to IGA's private folder while you choose where they go
        def discard_download(entry):
            try:
                os.remove(os.path.join(entry["folder"], entry["file"]))
            except OSError:
                pass
            try:
                os.rmdir(entry["folder"])
            except OSError:
                pass

        def settle(entry):
            what = download_next(entry["state"], entry.get("target"), entry.get("moved"))
            src = os.path.join(entry["folder"], entry["file"])
            try:
                if what == "move":
                    target = save_download_file(src, entry["target"], entry["name"])
                    entry.update(target=target, name=os.path.basename(target), moved=True)
                    discard_download(entry)
                    win.say(f"Saved {target}")
                elif what == "delete":
                    discard_download(entry)
                    entry["moved"] = True
            except OSError as exc:
                entry["target"] = None
                if not os.path.isfile(src):
                    entry["state"] = "failed"
                    discard_download(entry)
                message(f"{entry['name']} could not be saved: {exc}")

        def choose_target(entry, where):
            entry["target"] = where
            settle(entry)

        def ask_download(entry):
            if st["panel"] is not None:
                st["asks"].append(entry)
                return
            if entry["state"] in ("cancelled", "failed"):
                return
            home_dl = downloads_folder()

            def pressed(bid, *_):
                close_panel()
                if bid == "save":
                    try:
                        os.makedirs(home_dl, exist_ok=True)
                    except OSError as exc:
                        message(f"The Downloads folder could not be opened: {exc}")
                        return
                    choose_target(entry, home_dl)
                elif bid == "choose":
                    browse(entry, home_dl if os.path.isdir(home_dl) else os.path.expanduser("~"))
                else:
                    try:
                        entry["req"].cancel()
                    except Exception:
                        pass
                    entry["state"] = "cancelled"
                    settle(entry)
            show_panel(panel_spec("download", name=entry["name"], folder=home_dl), pressed)

        def browse(entry, where):
            try:
                names = os.listdir(where)
            except OSError:
                names = []
            rows = folder_entries(where, names, os.path.isdir)

            def pressed(bid, _text, row_):
                close_panel()
                if bid == "open" and 0 <= row_ < len(rows):
                    browse(entry, rows[row_][1])
                elif bid == "here":
                    choose_target(entry, where)
                else:
                    ask_download(entry)
            show_panel(panel_spec("folders", name=entry["name"], folder=where, entries=rows), pressed)

        def download_progress(completed=False):
            progress = getattr(win, "set_transfer_progress", None)
            if progress is None:
                return
            active = [entry for entry in st["downloads"] if entry["state"] == "going"]
            if not active:
                if completed:
                    win.complete_transfer_progress("downloads")
                else:
                    progress("downloads")
                return
            total = sum(entry["total"] for entry in active) if all(entry["total"] > 0 for entry in active) else 0
            progress("downloads", sum(entry["got"] for entry in active), total)

        def download(req, staging=pending):
            try:
                suggested = req.downloadFileName()
            except Exception:
                suggested = ""
            try:
                os.makedirs(staging, exist_ok=True)
                incoming = mkdtemp(prefix="download-", dir=staging)
            except OSError as exc:
                message(f"The download could not start: {exc}")
                return
            name = safe_name(suggested, incoming)
            entry = {"name": name, "file": name, "folder": incoming, "staging": staging,
                     "got": 0, "total": 0, "state": "going", "req": req}
            try:
                req.setDownloadDirectory(incoming)
                req.setDownloadFileName(name)
            except Exception as exc:
                discard_download(entry)
                message(f"The download could not start: {exc}")
                return
            st["downloads"].append(entry)
            download_progress()

            def update(*_):
                try:
                    entry["got"], entry["total"] = req.receivedBytes(), req.totalBytes()
                    s = req.state()
                    kinds = type(s)
                    entry["state"] = {kinds.DownloadCompleted: "done", kinds.DownloadCancelled: "cancelled",
                                      kinds.DownloadInterrupted: "failed"}.get(s, "going")
                except Exception:
                    pass
                if entry["state"] != "going":
                    settle(entry)
                download_progress(entry["state"] == "done")
            for sig in ("receivedBytesChanged", "stateChanged", "isFinishedChanged"):
                if hasattr(req, sig):
                    getattr(req, sig).connect(update)
            try:
                req.accept()
            except Exception as exc:
                st["downloads"].remove(entry)
                discard_download(entry)
                download_progress()
                message(f"The download could not start: {exc}")
                return
            ask_download(entry)
        profile.downloadRequested.connect(download)
        if extension_profile is not None:
            extension_profile.downloadRequested.connect(download)

        # ---- the strip that slides in at the top right in full screen
        strip = QFrame(win)
        strip.setObjectName("card")
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(6, 2, 6, 2)
        strip_addr = QLabel("")
        strip_addr.setTextFormat(Qt.TextFormat.PlainText)
        sl.addWidget(strip_addr)
        for words, action in (("Back one step", "back"), ("Leave full screen", "leave")):
            b = QPushButton(words)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda *_, a=action: (strip.hide(), getattr(win, "iga_fullscreen", lambda _a: None)(a)))
            sl.addWidget(b)
        strip.hide()

        def peek_tick():
            from PyQt6.QtGui import QCursor
            state = getattr(win, "iga_fs", 0)
            if not state or not page.isVisible():
                if strip.isVisible():
                    strip.hide()
                st["peek"] = (False, 0)
                return
            pos = win.mapFromGlobal(QCursor.pos())
            shown, count, what = top_peek_step(st["peek"][0], st["peek"][1], pos.y(), win.rect().contains(pos))
            st["peek"] = (shown, count)
            if what == "show":
                strip_addr.setText(shown_url(pages.current) if state == 2 else "")
                strip_addr.setVisible(state == 2)
                strip.adjustSize()
                strip.move(max(0, win.width() - strip.width() - 8), 0)
                strip.raise_()
                strip.show()
                if win.settings.get("reduce_motion"):
                    return
                try:
                    from PyQt6.QtCore import QPoint, QPropertyAnimation
                    anim = QPropertyAnimation(strip, b"pos", strip)
                    anim.setDuration(150)
                    anim.setStartValue(QPoint(strip.x(), -strip.height()))
                    anim.setEndValue(QPoint(strip.x(), 0))
                    anim.start()
                    st["anim"] = anim
                except Exception:
                    pass
            elif what == "hide":
                strip.hide()
        peek_timer = QTimer(page)
        peek_timer.timeout.connect(peek_tick)
        peek_timer.start(250)

        # ---- keys
        st["actions"].update({
            "address": expand,
            "new": lambda: (open_page(), arrive()),
            "close": lambda: close_page(),
            "reopen": reopen_page,
            "next": lambda: choose(pages.step(1)),
            "previous": lambda: choose(pages.step(-1)),
            "reload": lambda: act("reload"),
            "find": open_find,
            "zoom_in": lambda: zoom(1),
            "zoom_out": lambda: zoom(-1),
            "zoom_reset": lambda: zoom(0),
            "back": lambda: act("back"),
            "forward": lambda: act("forward"),
        })
        context = (Qt.ShortcutContext.WindowShortcut if getattr(host, "window_shortcuts", False)
                   else Qt.ShortcutContext.WidgetWithChildrenShortcut)
        for seq, what in SHORTCUTS:
            sc = QShortcut(QKeySequence(seq), page)
            sc.setContext(context)
            sc.activated.connect(st["actions"][what])
            st.setdefault("shortcuts", []).append(sc)

        def escape_plan():
            focus = QApplication.focusWidget()
            view = current()
            in_page = focus is not None and view is not None and (focus is view or view.isAncestorOf(focus))
            where = "page" if in_page else ("address" if focus is not None and page.isAncestorOf(focus) else None)
            return escape_step(st["finding"], bool(info().get("loading")), where, panel=st["panel"] is not None,
                               editing=st["editing"], fullscreen=getattr(win, "iga_fs", 0))

        def escape_do(step_):
            if step_ in ("panel", "find"):
                close_panel()
            elif step_ == "collapse":
                collapse()
            elif step_ == "stop":
                act("stop")
            elif step_ == "fullscreen":
                hook = getattr(win, "iga_fullscreen", None)
                if hook is not None:
                    hook("back")
            elif step_ == "address":
                focus_current()

        def arrive():
            """Put the keyboard inside IGA: on the page, or in the open address field for an empty page."""
            view = current()
            if view is None:
                return
            own = info().get("own")
            if arrival_focus(own, "" if own else view.url().toString()) == "field":
                expand()
            else:
                focus_content(pages.current)

        def exit_page_fullscreen():
            """End the full screen a page holds, when the person leaves it from IGA instead of from the page."""
            holder = st.get("fullscreen_view")
            st["fullscreen_view"] = None
            try:
                if holder is not None:
                    holder.page().triggerAction(QWebEnginePage.WebAction.ExitFullScreen)
            except RuntimeError:
                pass  # The page was closed while it held full screen.

        def set_row_hidden(hidden):
            entering = bool(hidden) and not st["row_hidden"]
            st["row_hidden"] = bool(hidden)
            if entering and st["editing"]:
                collapse(to_view=True)      # going to page full screen with the address open: fold it away
            if not st["editing"]:
                row.setVisible(not hidden)
            if hidden:
                strip.hide()
            elif not getattr(win, "iga_fs", 0):
                strip.hide()

        def stop():
            if prefs()["iga_clear_on_close"]:
                clear_data()

        def shutdown_engine():
            if caption_tabs:
                media_timer.stop()
                meter_timer.stop()
            for browser_view in st["views"].values():
                QObject.disconnect(browser_view.page().renderer_observer)
            for dock in tuple(st.get("devtools_docks", {}).values()):
                dock.dispose()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            # Qt requires the pages, including DevTools, to release the profile before its owner is destroyed.
            for engine_page in page.findChildren(QWebEnginePage):
                engine_page.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            end_private_session()

        def recolour():
            for browser_view in st["views"].values():
                tools_page = browser_view.page().devToolsPage()
                if tools_page is not None:
                    theme_devtools(tools_page)
            refresh_start_pages()               # the app's own pages, never a site's
            relayout()

        page.shutdown_engine = shutdown_engine
        page.escape_plan = escape_plan
        page.escape_do = escape_do
        page.recolour = recolour
        page.stop = stop
        page.set_row_hidden = set_row_hidden
        page.exit_page_fullscreen = exit_page_fullscreen
        page.arrive = arrive
        def session_records():
            return tuple((entry["session_url"], bool(entry.get("extension")))
                         for pid in pages.order if (entry := st["info"][pid])
                         and entry.get("session_url") and not any(entry.get(key) for key in
                             ("own", "release_note", "private", "extension_authorization")))

        page.session_records = session_records
        page.session_urls = lambda: tuple(address for address, _extension in session_records())
        page.session_ready = lambda: True
        st["ready"] = True
        page.open_external = lambda address, on_load=None, release_note=False: open_page(
            url=address, on_load=on_load, release_note=release_note)
        if page.chrome_extensions is not None and caption_tabs:
            from .extension_tabs import AUTH_WORKER_PROPERTY, ExtensionTabs, exposed_url

            def open_extension_tab(address=None):
                win.select_auxiliary(-1)
                pid = open_page(url=address, extension=True)
                if pid is not None:
                    arrive()
                return pid

            def ensure_extension_tab():
                win.select_auxiliary(-1)
                if info().get("extension"):
                    return True
                existing = next((pid for pid in pages.order if info(pid).get("extension")), None)
                if existing is not None:
                    choose(existing)
                    return True
                return open_extension_tab() is not None

            page.open_extension_tab = open_extension_tab
            page.ensure_extension_tab = ensure_extension_tab
            page.agent_is_extension = lambda: bool(info().get("extension"))

            def extension_profile_tabs():
                rows = []
                for pid in pages.order:
                    if not info(pid).get("extension"):
                        continue
                    view = st["views"][pid]
                    address = exposed_url(view.url())
                    rows.append({"id": pid, "index": len(rows), "url": address, "title": view.title(),
                                 "active": pid == pages.current, "highlighted": pid == pages.current,
                                 "pinned": False, "status": "loading" if st["info"][pid].get("loading") else "complete",
                                 "authorization": st["info"][pid].get("extension_authorization")})
                return rows

            def extension_open(url, activate, authorization=None):
                pid = open_page(blank=True, activate=activate, extension=True)
                if pid is not None:
                    view = st["views"][pid]
                    if authorization:
                        info(pid)["extension_authorization"] = authorization
                        view.page().setProperty(AUTH_WORKER_PROPERTY, authorization)
                    view.setUrl(url)
                return pid

            def extension_select(pid, activate, url):
                if url is not None:
                    st["views"][pid].setUrl(url)
                if activate:
                    choose(pid)

            def extension_event_page():
                first = next((pid for pid in pages.order if info(pid).get("extension")), None)
                return st["views"][first].page() if first is not None else None

            def extension_reload(pid, bypass_cache):
                action = (QWebEnginePage.WebAction.ReloadAndBypassCache if bypass_cache
                          else QWebEnginePage.WebAction.Reload)
                st["views"][pid].page().triggerAction(action)

            extension_tabs = ExtensionTabs(
                win, page, extension_profile_tabs, extension_event_page, extension_open, extension_select, close_page,
                extension_reload,
                lambda extension_id: any(item.id() == extension_id and item.isEnabled()
                                         for item in page.chrome_extensions.manager.extensions()),
                page.chrome_extensions.dismiss_controls,
            )
            page.chrome_extensions.tab_host = extension_tabs
            page.extension_window_closed = extension_tabs.window_closed
        if initial_url:
            page.open_external(initial_url)
        records = ((item, False) if isinstance(item, str) else item for item in restore_urls)
        restored = sum(open_page(activate=False, deferred_url=url, extension=is_extension) is not None
                       for url, is_extension in records if not is_extension or extension_profile is not None)
        if restored:
            page.session_restored.emit(restored)
        if queued_urls:
            for queued_url, on_load, release_note in queued_urls:
                page.open_external(queued_url, on_load, release_note)
            queued_urls.clear()
        elif not pages.order:
            open_page()
        set_row_hidden(getattr(win, "iga_fs", 0) == 2)
        arrive()

    return page



def deny_permissions(web_page, QWebEnginePage):
    """Location, camera, microphone, notifications and the rest are refused without asking, in this first version.
    Newer Qt (6.8 and later) asks through permissionRequested; older Qt through featurePermissionRequested."""
    if hasattr(web_page, "permissionRequested"):
        web_page.permissionRequested.connect(lambda p: p.deny())
    elif hasattr(web_page, "featurePermissionRequested"):
        denied = QWebEnginePage.PermissionPolicy.PermissionDeniedByUser
        web_page.featurePermissionRequested.connect(
            lambda url, feature: web_page.setFeaturePermission(url, feature, denied))

