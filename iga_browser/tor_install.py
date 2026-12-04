"""Tor Project expert-bundle verification and staging."""
import hashlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import tarfile
import tempfile
from urllib.request import Request, urlopen

FINGERPRINT = 'ef6e286dda85ea2a4ba7de684e2c6e8793298290'
KEY_URL = 'https://openpgpkey.torproject.org/.well-known/openpgpkey/torproject.org/hu/kounek7zrdx745qydx6p59t9mqjpuhdf'
UPDATE_URL = 'https://aus1.torproject.org/torbrowser/update_3/release/download-{platform}.json'
DIST = 'https://dist.torproject.org/torbrowser/{version}/'
MAX_ARCHIVE = 150 * 1024 * 1024
MAX_EXTRACTED = 512 * 1024 * 1024
VERSION = re.compile(r'\d+\.\d+(?:\.\d+){0,2}')


def read_url(url, limit):
    request = Request(url, headers={'User-Agent': 'IGA Browser Tor installer'})
    with urlopen(request, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Tor Project response exceeded its size limit')
    return data


def platform_names(system=None, machine=None):
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    arch = {'amd64': 'x86_64', 'x86_64': 'x86_64', 'arm64': 'aarch64', 'aarch64': 'aarch64'}.get(machine)
    if system == 'Windows' and arch == 'x86_64':
        return 'windows-x86_64', 'windows-x86_64', 'tor.exe'
    if system == 'Darwin' and arch:
        return 'macos', 'macos-' + arch, 'tor'
    if system == 'Linux' and arch:
        return 'linux-' + arch, 'linux-' + arch, 'tor'
    raise ValueError('No supported Tor Project expert bundle for this platform')


def verified_manifest(version, key_bytes, signature, data):
    import pysequoia
    if not VERSION.fullmatch(version):
        raise ValueError('Invalid Tor release version')
    cert = pysequoia.Cert.from_bytes(key_bytes)
    if cert.fingerprint != FINGERPRINT or cert.is_revoked:
        raise ValueError('Tor signing certificate did not match the trusted fingerprint')
    sig = pysequoia.Sig.from_bytes(signature)
    result = pysequoia.verify(bytes=data, signature=sig, store=lambda _ids: [cert])
    if not result.valid_sigs:
        raise ValueError('Tor checksum signature did not verify')
    return data.decode('ascii')


def expected_hash(manifest, filename):
    matches = []
    for line in manifest.splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_.-]+)', line)
        if match and match.group(2) == filename:
            matches.append(match.group(1))
    if len(matches) != 1:
        raise ValueError('Tor bundle checksum missing or ambiguous')
    return matches[0]


def installed(root):
    """Find the newest complete managed bundle; leave previous versions in place."""
    try:
        _update_platform, _bundle_platform, executable = platform_names()
    except ValueError:
        return None
    root = Path(root)
    if not root.is_dir():
        return None
    choices = []
    for directory in root.iterdir():
        if directory.is_dir() and not directory.is_symlink() and VERSION.fullmatch(directory.name):
            binary = directory / 'tor' / executable
            if binary.is_file() and not binary.is_symlink():
                choices.append((tuple(map(int, directory.name.split('.'))), directory.name, binary))
    if not choices:
        return None
    _key, version, binary = max(choices)
    return version, binary


def reserved_windows_name(part):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def extract_archive(archive, destination):
    seen = set()
    total = 0
    with tarfile.open(archive, 'r:gz') as package:
        members = package.getmembers()
        if len(members) > 5000:
            raise ValueError('Too many files in Tor bundle')
        for entry in members:
            name = entry.name.rstrip('/')
            parts = name.split('/')
            if (not parts or name.startswith('/') or '\\' in name or ':' in name or
                    any(not part or part.endswith(('.', ' ')) or reserved_windows_name(part)
                        for part in parts) or
                    not (entry.isdir() or entry.isfile())):
                raise ValueError('Unsafe Tor bundle entry')
            canonical = '/'.join(parts).casefold()
            if canonical in seen:
                raise ValueError('Duplicate Tor bundle entry')
            seen.add(canonical)
            total += entry.size
            if entry.size < 0 or total > MAX_EXTRACTED:
                raise ValueError('Tor bundle expands beyond its size limit')
            target = destination.joinpath(*parts)
            if entry.isdir():
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
                continue
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            source = package.extractfile(entry)
            if source is None:
                raise ValueError('Tor bundle file is missing')
            with source, target.open('xb') as output:
                shutil.copyfileobj(source, output, length=256 * 1024)
            if os.name != 'nt':
                target.chmod(0o700 if entry.mode & 0o111 else 0o600)


def stage(root, progress=None):
    update_platform, bundle_platform, executable = platform_names()
    metadata = json.loads(read_url(UPDATE_URL.format(platform=update_platform), 16384))
    version = metadata.get('version')
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError('Tor Project returned an invalid version')
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    candidate = tuple(map(int, version.split('.')))
    existing = [tuple(map(int, path.name.split('.'))) for path in root.iterdir()
                if path.is_dir() and VERSION.fullmatch(path.name)]
    if existing and candidate < max(existing):
        raise ValueError('Refusing to replace a newer Tor version with an older release')
    if (root / version).exists():
        raise FileExistsError('This Tor version is already present')
    base = DIST.format(version=version)
    key = read_url(KEY_URL, 256 * 1024)
    signed = read_url(base + 'sha256sums-signed-build.txt', 256 * 1024)
    signature = read_url(base + 'sha256sums-signed-build.txt.asc', 65536)
    manifest = verified_manifest(version, key, signature, signed)
    filename = f'tor-expert-bundle-{bundle_platform}-{version}.tar.gz'
    digest = expected_hash(manifest, filename)
    with tempfile.TemporaryDirectory(prefix='tor-stage-', dir=root) as scratch:
        scratch = Path(scratch)
        archive = scratch / 'bundle.tar.gz'
        hasher = hashlib.sha256()
        total = 0
        with urlopen(base + filename, timeout=30) as response, archive.open('xb') as output:
            while block := response.read(256 * 1024):
                total += len(block)
                if total > MAX_ARCHIVE:
                    raise ValueError('Tor bundle exceeded its size limit')
                hasher.update(block)
                output.write(block)
                if progress:
                    progress(total)
        if hasher.hexdigest() != digest:
            raise ValueError('Tor bundle did not match the signed checksum')
        unpacked = scratch / 'unpacked'
        unpacked.mkdir(mode=0o700)
        extract_archive(archive, unpacked)
        binary = unpacked / 'tor' / executable
        if not binary.is_file():
            raise ValueError('Tor executable was missing from the bundle')
        destination = root / version
        if destination.exists():
            raise FileExistsError('This Tor version is already present')
        os.replace(unpacked, destination)
    return version, destination / 'tor' / executable


if __name__ == '__main__':
    import sys
    print(stage(sys.argv[1]))
