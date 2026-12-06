"""Stage a checksum-pinned Tor Project expert bundle for the desktop release test."""
import hashlib
from http.client import IncompleteRead
from pathlib import Path
from shutil import copyfileobj
import sys
import tarfile
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

BUNDLES = {
    "windows-x64": ("windows-x86_64", "b70cabe2b93b5b1fd144466e42afaabe7a1a470228912657b3b5776e9cb7a9f1"),
    "macos-arm64": ("macos-aarch64", "0afc78ae11288edd5e5cbb6f3ca45ede0505f275aabd95ccccd620630ee59e28"),
    "macos-x64": ("macos-x86_64", "57b86966733bc1abf7f2aedaad95a94f4dd79517bdadf9028260f2ac97204a8a"),
}

def download(url, archive):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=30) as response, archive.open("wb") as output:
                copyfileobj(response, output, length=256 * 1024)
            return
        except (URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
            archive.unlink(missing_ok=True)
            permanent = isinstance(error, HTTPError) and error.code not in (408, 429) and error.code < 500
            if permanent or attempt == 2:
                raise
            delay = 2 ** (attempt + 1)
            print(f"Tor bundle download interrupted. Retrying in {delay}s ({error}).", file=sys.stderr)
            sleep(delay)


def main(target, destination):
    platform, expected = BUNDLES[target]
    destination.mkdir()
    archive = destination / "tor.tar.gz"
    release = "16.0.3"
    download(f"https://dist.torproject.org/torbrowser/{release}/tor-expert-bundle-{platform}-{release}.tar.gz", archive)
    with archive.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != expected:
            raise SystemExit("Tor expert bundle checksum did not match.")
    with tarfile.open(archive) as data:
        data.extractall(destination, filter="data")
    archive.unlink()
    exe = "tor.exe" if platform.startswith("windows") else "tor"
    binary, = (path for path in destination.rglob(exe) if path.is_file())
    print(binary.parent)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
