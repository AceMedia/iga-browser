"""Download and verify the optional Chrome Web Store packages offered by IGA."""
import base64
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
import ntpath
from pathlib import PureWindowsPath
import re
import shutil
from stat import S_IFDIR, S_IFMT, S_IFREG
from struct import pack, unpack_from
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile


UBLOCK_LITE_ID = "ddkjiahejlhfcafbddmgiahcphecmpfh"
NORDVPN_ID = "fjoaledfpmneenckfbpdfhkmimnjocfa"
EXTENSIONS = {UBLOCK_LITE_ID: "uBlock Origin Lite", NORDVPN_ID: "NordVPN"}
STORE_UPDATE = "https://clients2.google.com/service/update2/crx"
STORE_HOSTS = {"clients2.google.com", "clients2.googleusercontent.com", "www.gstatic.com"}
# Chromium components/crx_file/crx_verifier.cc, production publisher key.
PUBLISHER_KEY_HASH = bytes.fromhex(
    "61f7f2a6bfcf74cd0bc1fe2497cc9b04254c658f79f2145392867ea8366367cf"
)
MAX_DOWNLOAD = 32 * 1024 * 1024
ID_DIGITS = str.maketrans("abcdefghijklmnop", "0123456789abcdef")
_is_reserved = getattr(ntpath, "isreserved", lambda name: PureWindowsPath(name).is_reserved())


class StoreRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (target.scheme != "https" or target.hostname not in STORE_HOSTS
                or target.port not in (None, 443) or target.username is not None):
            raise ValueError("The store redirected to an unexpected download host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _varint(data, offset):
    value = 0
    for shift in range(0, 35, 7):
        if offset >= len(data):
            break
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
    raise ValueError("The extension signature header is malformed.")


def _fields(data):
    fields = defaultdict(list)
    offset = 0
    while offset < len(data):
        tag, offset = _varint(data, offset)
        size, offset = _varint(data, offset)
        if tag & 7 != 2 or tag < 8 or size > len(data) - offset:
            raise ValueError("The extension signature header is malformed.")
        fields[tag >> 3].append(data[offset:offset + size])
        offset += size
    return fields


def _single(fields, field):
    values = fields[field]
    if len(values) != 1:
        raise ValueError("The extension signature header is missing a required field.")
    return values[0]


def _verified_archive(raw, extension_id):
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils

    if len(raw) < 12:
        raise ValueError("The store did not return an extension package.")
    magic, version, header_size = unpack_from("<4sII", raw)
    if magic != b"Cr24" or version != 3 or not 0 < header_size <= 1024 * 1024:
        raise ValueError("The store did not return a CRX3 extension package.")
    header_end = 12 + header_size
    archive = memoryview(raw)[header_end:]
    if archive[:4] != b"PK\x03\x04":
        raise ValueError("The extension archive is invalid.")
    header = _fields(raw[12:header_end])
    signed = _single(header, 10000)
    expected_id = bytes.fromhex(extension_id.translate(ID_DIGITS))
    if _single(_fields(signed), 1) != expected_id:
        raise ValueError("The store returned a different extension.")

    payload_hash = sha256(b"CRX3 SignedData\0" + pack("<I", len(signed)) + signed)
    payload_hash.update(archive)
    digest = payload_hash.digest()
    algorithm = utils.Prehashed(hashes.SHA256())
    developer_key = None
    publisher_verified = False
    for proof_type in (2, 3):
        for proof_bytes in header[proof_type]:
            proof = _fields(proof_bytes)
            key = _single(proof, 1)
            signature = _single(proof, 2)
            fingerprint = sha256(key).digest()
            try:
                public_key = serialization.load_der_public_key(key)
                if proof_type == 2 and isinstance(public_key, rsa.RSAPublicKey):
                    public_key.verify(signature, digest, padding.PKCS1v15(), algorithm)
                elif proof_type == 3 and isinstance(public_key, ec.EllipticCurvePublicKey):
                    public_key.verify(signature, digest, ec.ECDSA(algorithm))
                else:
                    raise ValueError("The extension uses an unsupported signature.")
            except (InvalidSignature, UnsupportedAlgorithm) as error:
                raise ValueError("The extension package signature could not be verified.") from error
            if fingerprint[:16] == expected_id:
                developer_key = key
            if fingerprint == PUBLISHER_KEY_HASH:
                publisher_verified = True
    if developer_key is None or not publisher_verified:
        raise ValueError("The package lacks the required developer and Chrome Web Store signatures.")
    return archive, base64.b64encode(developer_key).decode("ascii")


def _unpack(archive, target, developer_key):
    with ZipFile(BytesIO(archive)) as package:
        members = package.infolist()
        if len(members) > 12_000 or sum(item.file_size for item in members) > 160 * 1024 * 1024:
            raise ValueError("The unpacked extension is too large.")
        for item in members:
            name = item.orig_filename.removesuffix("/")
            parts = name.split("/")
            if any(part in ("", ".", "..") or part.endswith((".", " "))
                   or re.search(r'[\\:\x00-\x1f<>"|?*]', part)
                   or _is_reserved(part) for part in parts):
                raise ValueError("The extension archive contains an invalid path.")
            if S_IFMT(item.external_attr >> 16) not in (0, S_IFDIR, S_IFREG):
                raise ValueError("The extension archive contains an unsupported file.")
            output = target.joinpath(*parts)
            if item.is_dir():
                output.mkdir(parents=True, exist_ok=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.open(item) as source, output.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
    manifest_path = target / "manifest.json"
    if manifest_path.stat().st_size > 1024 * 1024:
        raise ValueError("The extension manifest is too large.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != 3:
        raise ValueError("The extension requires a different manifest version.")
    if manifest.get("key", developer_key) != developer_key:
        raise ValueError("The extension manifest has a different public key.")
    # The unpacked installer uses this key to retain the original extension ID.
    manifest["key"] = developer_key
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def download(extension_id, chromium_version, target):
    if extension_id not in EXTENSIONS:
        raise ValueError("IGA does not offer this extension.")
    query = urlencode({"response": "redirect", "prodversion": chromium_version,
                       "acceptformat": "crx3", "x": f"id={extension_id}&uc"})
    opener = build_opener(StoreRedirect())
    request = Request(f"{STORE_UPDATE}?{query}", headers={"User-Agent": "Ace-IGA-extension-download"})
    with opener.open(request, timeout=20) as response:
        raw = response.read(MAX_DOWNLOAD + 1)
    if len(raw) > MAX_DOWNLOAD:
        raise ValueError("The extension package is too large.")
    archive, developer_key = _verified_archive(raw, extension_id)
    _unpack(archive, target, developer_key)
