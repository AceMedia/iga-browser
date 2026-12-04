import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from iga_browser import tor_install as installer


class InstallerTests(unittest.TestCase):
    def package(self, entries):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w:gz') as archive:
            for name, kind in entries:
                item = tarfile.TarInfo(name)
                if kind == 'link':
                    item.type = tarfile.SYMTYPE
                    item.linkname = '../outside'
                    archive.addfile(item)
                else:
                    item.size = 1
                    archive.addfile(item, io.BytesIO(b'x'))
        data.seek(0)
        return data

    def test_extracts_normal_file(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'input.tar.gz'
            archive.write_bytes(self.package([('tor/tor.exe', 'file')]).getvalue())
            installer.extract_archive(archive, Path(folder) / 'output')
            self.assertEqual((Path(folder) / 'output/tor/tor.exe').read_bytes(), b'x')

    def test_rejects_traversal_links_and_case_collisions(self):
        for entries in ([('../outside', 'file')], [('/absolute', 'file')],
                        [('tor/link', 'link')], [('tor/a', 'file'), ('tor/A', 'file')],
                        [('tor\\escape', 'file')]):
            with self.subTest(entries=entries), tempfile.TemporaryDirectory() as folder:
                archive = Path(folder) / 'input.tar.gz'
                archive.write_bytes(self.package(entries).getvalue())
                with self.assertRaises(ValueError):
                    installer.extract_archive(archive, Path(folder) / 'output')

    def test_checksum_must_be_unique_and_exact(self):
        digest = 'a' * 64
        line = f'{digest}  tor-expert-bundle-linux-x86_64-16.0.3.tar.gz'
        name = 'tor-expert-bundle-linux-x86_64-16.0.3.tar.gz'
        self.assertEqual(installer.expected_hash(line, name), digest)
        for text in ('', line + '\n' + line, line.replace(name, name + '.other')):
            with self.assertRaises(ValueError):
                installer.expected_hash(text, name)

    def test_tor_project_signature_and_tampering(self):
        fixtures = Path(__file__).parent / 'fixtures' / 'tor'
        key = (fixtures / 'tor-key').read_bytes()
        signature = (fixtures / 'checksums.asc').read_bytes()
        data = (fixtures / 'checksums').read_bytes()
        manifest = installer.verified_manifest('16.0.3', key, signature, data)
        self.assertEqual(installer.expected_hash(manifest, 'tor-expert-bundle-windows-x86_64-16.0.3.tar.gz'),
                         'b70cabe2b93b5b1fd144466e42afaabe7a1a470228912657b3b5776e9cb7a9f1')
        with self.assertRaises(RuntimeError):
            installer.verified_manifest('16.0.3', key, signature, data + b'corruption')

    def test_platform_detection(self):
        self.assertEqual(installer.platform_names('Windows', 'AMD64'),
                         ('windows-x86_64', 'windows-x86_64', 'tor.exe'))
        self.assertEqual(installer.platform_names('Darwin', 'arm64'),
                         ('macos', 'macos-aarch64', 'tor'))
        with self.assertRaises(ValueError):
            installer.platform_names('Windows', 'arm64')

    def test_does_not_downgrade_an_existing_install(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / '17.0.1').mkdir()
            with patch.object(installer, 'read_url', return_value=b'{"version":"16.0.3"}'):
                with self.assertRaisesRegex(ValueError, 'older'):
                    installer.stage(folder)

    def test_selects_latest_complete_bundle(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(installer, 'platform_names', return_value=('test', 'test', 'tor.exe')):
            root = Path(folder)
            for version in ('16.0.2', '16.0.10'):
                parent = root / version / 'tor'
                parent.mkdir(parents=True)
                (parent / 'tor.exe').write_bytes(b'fixture')
            (root / '17.0').mkdir()
            self.assertEqual(installer.installed(root), ('16.0.10', root / '16.0.10/tor/tor.exe'))


if __name__ == '__main__':
    unittest.main()
