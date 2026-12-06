from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from iga_browser import extension_downloads


def varint(value):
    encoded = bytearray()
    while value > 127:
        encoded.append((value & 127) | 128)
        value >>= 7
    encoded.append(value)
    return bytes(encoded)


def field(tag, value):
    return varint(tag * 8 + 2) + varint(len(value)) + value


def archive_with(filename, contents):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(filename, contents)
    return output.getvalue()


class ExtensionDownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.developer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.publisher = ec.generate_private_key(ec.SECP256R1())

    def signed_package(self, archive):
        developer = self.developer.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        publisher = self.publisher.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        key_id = sha256(developer).digest()[:16]
        signed_header = field(1, key_id)
        message = b"CRX3 SignedData\0" + pack("<I", len(signed_header)) + signed_header + archive
        developer_sig = self.developer.sign(message, padding.PKCS1v15(), hashes.SHA256())
        publisher_sig = self.publisher.sign(message, ec.ECDSA(hashes.SHA256()))
        header = (field(10000, signed_header) + field(2, field(1, developer) + field(2, developer_sig))
                  + field(3, field(1, publisher) + field(2, publisher_sig)))
        extension_id = key_id.hex().translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
        return pack("<4sII", b"Cr24", 3, len(header)) + header + archive, extension_id, sha256(publisher).digest()

    def test_requires_both_signatures_and_the_requested_id(self):
        archive = archive_with("manifest.json", '{"manifest_version":3,"name":"Test","version":"1"}')
        raw, extension_id, publisher = self.signed_package(archive)
        verify = extension_downloads._verified_archive
        with self.assertRaisesRegex(ValueError, "required"):
            verify(raw, extension_id)
        with patch.object(extension_downloads, "PUBLISHER_KEY_HASH", publisher):
            verified, key = verify(raw, extension_id)
            self.assertEqual(verified, archive)
            with self.assertRaisesRegex(ValueError, "different extension"):
                verify(raw, "a" * 32)
            with self.assertRaisesRegex(ValueError, "signature"):
                verify(raw[:-1] + bytes([raw[-1] ^ 1]), extension_id)
        with TemporaryDirectory() as folder:
            from iga_browser.extensions import load_manifest
            extension_downloads._unpack(verified, Path(folder), key)
            self.assertEqual(load_manifest(folder)["key"], key)

    def test_refuses_to_extract_windows_and_parent_paths(self):
        with TemporaryDirectory() as folder:
            for filename in ("../outside", "nested/CON.txt", "nested/one:two"):
                with self.subTest(filename=filename), self.assertRaisesRegex(ValueError, "invalid path"):
                    extension_downloads._unpack(archive_with(filename, ""), Path(folder), "")
