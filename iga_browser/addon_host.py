"""Download and verify the optional Windows add-on renderer."""
from pathlib import Path
import hashlib
import json
import shutil

from . import updates

NAME = "IGA-AddonHost-windows-x64.exe"


def _matches(executable, digest, size):
    try:
        if executable.stat().st_size != size:
            return False
        with executable.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == digest
    except OSError:
        return False


def prepare(folder, progress=None):
    directory = Path(folder) / "addon-host" / updates.CURRENT
    directory.mkdir(parents=True, exist_ok=True)
    executable = directory / NAME
    receipt = directory / "verified.json"
    try:
        cached = json.loads(receipt.read_text(encoding="utf-8"))
        if _matches(executable, cached["digest"], cached["size"]):
            return executable
    except (OSError, KeyError, TypeError, ValueError):
        pass
    for release in updates.read_feed(updates.FEED):
        if release.get("tag_name") != updates.CURRENT or release.get("draft"):
            continue
        asset = updates.windows_asset(release, name=NAME)
        if asset:
            break
    else:
        raise ValueError("This release has no Windows add-on renderer.")
    _, digest, size = asset
    staged = updates.download_setup(asset, directory, progress, name=NAME)
    try:
        metadata = staged.parent / receipt.name
        metadata.write_text(json.dumps({"digest": digest, "size": size}), encoding="utf-8")
        staged.replace(executable)
        metadata.replace(receipt)
    finally:
        shutil.rmtree(staged.parent, ignore_errors=True)
    return executable
