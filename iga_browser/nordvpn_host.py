"""Prepare the pinned Windows browser runtime and the official NordVPN add-on."""
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
import shutil
import struct
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import quote
from urllib.request import Request, urlopen
from zipfile import ZipFile


VERSION = "158.0.7+g8900448+chromium-158.0.8127.108"
CLIENT = f"cef_binary_{VERSION}_windows64_client.tar.bz2"
CLIENT_URL = f"https://cef-builds.spotifycdn.com/{quote(CLIENT, safe='')}"
CLIENT_SHA = "c366b8ddbf10458cb77640a0050f5ee2248eb6f562152c9ddb8e770ed22dd55c"
CLIENT_SIZE = 178833414
NORD_ID = "fjoaledfpmneenckfbpdfhkmimnjocfa"
NORD_VERSION = "6.5.0"
NORD_URL = (
    "https://clients2.google.com/service/update2/crx?response=redirect&prodversion=158.0.8127.108"
    f"&acceptformat=crx3&x=id%3D{NORD_ID}%26uc"
)
NORD_SHA = "e7f5808ac20e114b0f528fcebc01fed1d6962a5ab7bd8d52d67f52371cd7df82"
# SPKI from the matching CRX3 developer proof. Retaining this key keeps the original extension ID.
NORD_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAovAakLldwMVE/HIEVD/yHY9EfNA+cTxEyR2u6Iw400mcGqz0fN"
    "+p93GNoP29k9XMWnlUYg63wKvxtDBfsEgoI064GHspNtooo2Sx3UIHcQB5L1jXoNcvmMLRbsqbdZfTSUDHmr6UeVoMmMtV5"
    "G08YR6bUVQPghkPfq03NhZ1M3ElFgjz6iCwyCl1WRDzbdntXZeFspJRQ9B2IaehFzjNDsN3nXR9QV6WRdN/VDh3EuWJjvwZ"
    "Acer/uzDXCXGGJedsX+WwKVdiLBlvwF8y66EHPV4hqqfvHJHajp12Ia7EUGzoTtwD4vs/fCqkMtEIjbeLhmj6nO4SUfPRHQ"
    "bRQIHSwIDAQAB"
)

HELPER_ID = "hfpegiolcaagcgjlkblchjibodghkljc"
HELPER_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEArNYf/JPLSReTxjBOc3HPZFsuD/q0DeNZHcjZ4iw+Ft06ai7ZgWAj"
    "Zf2bVJr6joiPbIF1a7hzQh5w9/qktVOUC9FR0r8MWpS5En8q+WR/ZJkBVxTuvXG/wm40TIIgo+lmQXpJrIRtR0eCey3Dk"
    "benHGOHPQbUDovE3v2YgoEB1Kony2/F3lOLObTaRpvm25nAVBAVyj9Czy975eE0t62YTViRhtrpB3sygwMyzpG08aoMJ0iK"
    "+NvsnHT/6YSrdihPVPxPi4Z0QHopE5v+biefcZhGBRylmbA5WlHaRfDzeoH9Sg1gXxInUTsfN5b9WS2ca/7c5tOp28IDu"
    "Ot8UhW2bwIDAQAB"
)
SETUP_TITLE = "IGA NordVPN setup"
TAB_TITLE = "NordVPN browser"


def cache_path(folder):
    return Path(folder).resolve() / "nordvpn-host" / f"{VERSION}-{NORD_VERSION}"


def installed(root):
    return all((root / path).is_file() for path in
               ("Release/cefclient.exe", "Release/libcef.dll", "helper/manifest.json", "nordvpn/manifest.json"))


def seed_profile(profile):
    """Pin NordVPN when creating its separate profile, preserving later user choices."""
    preferences = profile / "Default" / "Preferences"
    preferences.parent.mkdir(parents=True, exist_ok=True)
    try:
        with preferences.open("x", encoding="utf-8") as output:
            json.dump({"extensions": {"pinned_extensions": [NORD_ID]}}, output)
    except FileExistsError:
        pass


def _download(url, path, expected, limit, progress=None):
    request = Request(url, headers={"User-Agent": "Ace-IGA-add-ons"})
    total = 0
    with urlopen(request, timeout=30) as response, path.open("xb") as output:
        while block := response.read(256 * 1024):
            total += len(block)
            if total > limit:
                raise ValueError("The add-on download exceeded its expected size.")
            output.write(block)
            if progress:
                progress(total, limit)
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("The add-on download did not match the version verified for this IGA release.")


def _relative(name):
    parts = PurePosixPath(name).parts
    if not parts or any(part in ("..", "/") or ":" in part or "\\" in part for part in parts):
        raise ValueError("An add-on archive contained an invalid path.")
    return parts


def _runtime(archive, target):
    with tarfile.open(archive, "r:bz2") as package:
        for member in package:
            parts = _relative(member.name)
            if len(parts) < 2 or parts[1] not in ("Release", "CREDITS.html", "LICENSE.txt"):
                continue
            output = target.joinpath(*parts[1:])
            if member.isdir():
                output.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.extractfile(member) as contents, output.open("xb") as dest:
                    shutil.copyfileobj(contents, dest)
            else:
                raise ValueError("An add-on archive contained an unsupported file.")


def _extension(archive, target):
    # The exact CRX bytes are checked against the package whose two CRX3 signatures were verified.
    with archive.open("rb") as stream:
        magic, version, header = struct.unpack("<4sII", stream.read(12))
        if magic != b"Cr24" or version != 3 or header > 1024 * 1024:
            raise ValueError("The NordVPN add-on header was invalid.")
        stream.seek(12 + header)
        if stream.read(4) != b"PK\x03\x04":
            raise ValueError("The NordVPN add-on payload was invalid.")
    # ZipFile handles the prefixed CRX archive and validates member CRCs.
    with ZipFile(archive) as package:
        for member in package.infolist():
            output = target.joinpath(*_relative(member.filename))
            if member.is_dir():
                output.mkdir(parents=True, exist_ok=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.open(member) as contents, output.open("xb") as dest:
                    shutil.copyfileobj(contents, dest)
    manifest_path = target / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("version") != NORD_VERSION:
        raise ValueError("The NordVPN add-on version was unexpected.")
    manifest["key"] = NORD_KEY
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def _helper(target):
    target.mkdir()
    files = {
        "manifest.json": json.dumps({
            "manifest_version": 3, "name": "IGA NordVPN browser setup", "version": "1.0",
            "key": HELPER_KEY, "permissions": ["declarativeNetRequest", "tabs"],
            "host_permissions": ["http://*.onion/*", "https://*.onion/*"],
            "declarative_net_request": {"rule_resources": [
                {"id": "onion-routing", "enabled": True, "path": "rules.json"},
            ]},
        }),
        "rules.json": json.dumps([{
            "id": 1, "priority": 100000, "action": {"type": "block"},
            "condition": {"requestDomains": ["onion"]},
        }]),
        "setup.html": f'<!doctype html><meta charset="utf-8"><title>{SETUP_TITLE}</title><script src="setup.js" defer></script>',
        "setup.js": (
            "chrome.windows.create({type:'normal', focused:false, "
            "url:chrome.runtime.getURL('home.html')});"
        ),
        "home.html": (
            f'<!doctype html><meta charset="utf-8"><title>{TAB_TITLE}</title>'
            '<style>html{color-scheme:dark light;font:16px system-ui}body{max-width:34rem;margin:4rem auto;padding:0 1rem}'
            'button{font:inherit;padding:.5em 1em}</style>'
            '<h1>NordVPN</h1><p>Open the NordVPN add-on to sign in and connect. '
            'Its connection covers pages opened in this NordVPN browser profile.</p>'
            '<p>Use an IGA Tor tab for onion addresses.</p>'
            '<button id="open">Open NordVPN</button> '
            '<a href="https://nordvpn.com/what-is-my-ip/" target="_blank" rel="noopener">Check this browser’s public IP</a>'
            '<script src="home.js" defer></script>'
        ),
        "home.js": (
            "document.getElementById('open').addEventListener('click', async () => {"
            " const tab = await chrome.tabs.getCurrent();"
            f" await chrome.tabs.create({{windowId:tab.windowId, url:'chrome-extension://{NORD_ID}/index.html'}});"
            "});"
        ),
    }
    for name, content in files.items():
        (target / name).write_text(content, encoding="utf-8")


def prepare(folder, progress=None):
    root = cache_path(folder)
    if installed(root):
        return root
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="download-", dir=root.parent, ignore_cleanup_errors=True) as folder:
        stage = Path(folder)
        archive = stage / CLIENT
        package = stage / "NordVPN.crx"
        _download(CLIENT_URL, archive, CLIENT_SHA, CLIENT_SIZE, progress)
        _download(NORD_URL, package, NORD_SHA, 16 * 1024 * 1024)
        result = stage / "runtime"
        _runtime(archive, result)
        _extension(package, result / "nordvpn")
        _helper(result / "helper")
        if not installed(result):
            raise ValueError("The downloaded add-on browser was incomplete.")
        if not installed(root):
            if root.exists():
                shutil.rmtree(root)
            result.replace(root)
    return root
