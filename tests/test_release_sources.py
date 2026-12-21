from pathlib import Path
import hashlib
import importlib.util
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('release_sources',
        Path(__file__).resolve().parents[1]/'tools/release_sources.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseSourcesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/'notices').mkdir()
        (self.root/'packages.json').write_text('{}')
        self.source = self.root/'example.tar.gz'
        self.source.write_bytes(b'abc')
        (self.root/'example.dsc').write_text(
            'Source: example\nVersion: 1:2.0\nChecksums-Sha256:\n '
            + hashlib.sha256(b'abc').hexdigest() + ' 3 example.tar.gz\nFiles:\n-----BEGIN PGP SIGNATURE-----\nVersion: GnuPG v2\n')
        self.expected = {'example=1:2.0'}

    def test_exact_package_and_digest(self):
        release.verify_sources(self.root, self.expected)
        self.source.write_bytes(b'xyz')
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            release.verify_sources(self.root, self.expected)

    def test_reject_missing_extra_and_mismatched_packages(self):
        for expected in [self.expected | {'other=1'}, {'example=2.0'}]:
            with self.assertRaises(ValueError):
                release.verify_sources(self.root, expected)
        (self.root/'unrelated').touch()
        with self.assertRaises(ValueError):
            release.verify_sources(self.root, self.expected)
