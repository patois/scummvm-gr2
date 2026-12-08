import importlib.util
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('scummvm_bundle',ROOT/'tools/bundle.py')
bundle=importlib.util.module_from_spec(spec); spec.loader.exec_module(bundle)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.payload=self.root/'payload'; (self.payload/'bin').mkdir(parents=True)
        self.binary=self.payload/'bin/scummvm'
        self.binary.write_text('test runtime\n'); self.binary.chmod(0o755)
        bundle.seal(self.payload)

    def archive(self):
        archive=self.root/'runtime.tar.gz'
        with tarfile.open(archive,'w:gz') as stream: stream.add(self.payload,arcname='payload')
        Path(str(archive)+'.sha256').write_text(bundle.digest(archive)+' runtime.tar.gz\n')
        return archive

    def test_roundtrip_preserves_binary_and_execute_bit(self):
        identity=bundle.verify(self.payload)
        destination=self.root/'extracted'
        bundle.extract(self.archive(),destination)
        self.assertEqual(bundle.verify(destination/'payload'),identity)
        self.assertEqual((destination/'payload/bin/scummvm').read_bytes(),self.binary.read_bytes())
        self.assertTrue((destination/'payload/bin/scummvm').stat().st_mode & 0o111)

    def test_modified_runtime_and_extra_file_rejected(self):
        self.binary.write_text('changed')
        with self.assertRaises(ValueError): bundle.verify(self.payload)
        bundle.seal(self.payload)
        (self.payload/'extra').write_text('unexpected')
        with self.assertRaises(ValueError): bundle.verify(self.payload)

    def test_bad_archive_checksum_rejected_before_extraction(self):
        archive=self.archive()
        Path(str(archive)+'.sha256').write_text('0'*64)
        destination=self.root/'extracted'
        with self.assertRaises(ValueError): bundle.extract(archive,destination)
        self.assertFalse(destination.exists())

    def test_traversal_links_and_duplicate_members_rejected(self):
        for kind in ('traversal','link','duplicate'):
            with self.subTest(kind=kind):
                archive=self.root/(kind+'.tar.gz')
                with tarfile.open(archive,'w:gz') as stream:
                    entry=tarfile.TarInfo('payload/../../escape' if kind=='traversal' else 'payload/file')
                    if kind=='link': entry.type=tarfile.SYMTYPE; entry.linkname='/etc/passwd'
                    stream.addfile(entry,io.BytesIO(b''))
                    if kind=='duplicate': stream.addfile(entry,io.BytesIO(b''))
                Path(str(archive)+'.sha256').write_text(bundle.digest(archive))
                with self.assertRaises(ValueError): bundle.extract(archive,self.root/kind)
                self.assertFalse((self.root/kind).exists())

    def test_existing_extraction_directory_is_not_overwritten(self):
        destination=self.root/'existing'; destination.mkdir()
        with self.assertRaises(ValueError): bundle.extract(self.archive(),destination)

    def test_old_runtime_refresh_includes_current_input_and_volume(self):
        base_identity=bundle.verify(self.payload)
        binary=self.binary.read_bytes()
        identity=bundle.refresh(self.payload,ROOT)
        self.assertNotEqual(identity,base_identity)
        self.assertEqual(self.binary.read_bytes(),binary)
        self.assertTrue(self.binary.stat().st_mode & 0o111)
        for name in ('input-session.py','gr2_volume.py','gr2_hardware.py','launch-scummvm.sh','install.sh'):
            self.assertTrue((self.payload/name).is_file(),name)
        self.assertEqual((self.payload/'default-input.json').read_bytes(),(ROOT/'config/input.json').read_bytes())
        self.assertEqual(bundle.verify(self.payload),identity)
        import json
        provenance=json.loads((self.payload/'source-refresh.json').read_text())
        self.assertEqual(provenance['base_bundle_id'],base_identity)
        self.assertIn('gr2_volume.py',provenance['deployment_files'])
