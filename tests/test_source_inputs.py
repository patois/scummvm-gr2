import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from source_inputs import select


class SourceInputTests(unittest.TestCase):
    def test_archive_selection_preserves_executable_mode_and_checks_hash(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name); path = root/'source.tar.gz'
            with tarfile.open(path, 'w:gz') as archive:
                info = tarfile.TarInfo('app/configure'); info.size = 4; info.mode = 0o755
                archive.addfile(info, io.BytesIO(b'test'))
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            source, record = select('owner/app', root/'cache', 'next', path, expected=sha)
            self.assertEqual((source/'configure').read_bytes(), b'test')
            self.assertEqual((source/'configure').stat().st_mode & 0o777, 0o755)
            self.assertEqual(record['source_sha256'], sha)
            with self.assertRaises(ValueError): select('owner/app', root/'cache', 'next', path, expected='0'*64)

    def test_source_links_and_traversal_are_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for entry, link in (('../escape', False), ('link', True)):
                path = root/'bad.tar.gz'
                with tarfile.open(path, 'w:gz') as archive:
                    info = tarfile.TarInfo(entry)
                    if link: info.type = tarfile.SYMTYPE; info.linkname = '/tmp/escape'
                    archive.addfile(info)
                with self.assertRaises(ValueError): select('owner/app', root/'cache', 'next', path)
            self.assertFalse((root/'escape').exists())



if __name__ == '__main__': unittest.main()
