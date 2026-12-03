"""Stage a checksum-pinned Tor Project expert bundle for the desktop release test."""
import hashlib
from pathlib import Path
import sys
import tarfile
from urllib.request import urlretrieve

BUNDLES = {
    "windows-x64": ("windows-x86_64", "b70cabe2b93b5b1fd144466e42afaabe7a1a470228912657b3b5776e9cb7a9f1"),
    "macos-arm64": ("macos-aarch64", "0afc78ae11288edd5e5cbb6f3ca45ede0505f275aabd95ccccd620630ee59e28"),
    "macos-x64": ("macos-x86_64", "57b86966733bc1abf7f2aedaad95a94f4dd79517bdadf9028260f2ac97204a8a"),
}

platform, expected = BUNDLES[sys.argv[1]]
destination = Path(sys.argv[2])
destination.mkdir()
archive = destination / "tor.tar.gz"
release = "16.0.3"
urlretrieve(f"https://dist.torproject.org/torbrowser/{release}/tor-expert-bundle-{platform}-{release}.tar.gz", archive)
with archive.open("rb") as data:
    if hashlib.file_digest(data, "sha256").hexdigest() != expected:
        raise SystemExit("Tor expert bundle checksum did not match.")
with tarfile.open(archive) as data:
    data.extractall(destination, filter="data")
archive.unlink()
exe = "tor.exe" if platform.startswith("windows") else "tor"
binary, = (path for path in destination.rglob(exe) if path.is_file())
print(binary.parent)
