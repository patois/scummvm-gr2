import tempfile
import unittest
from pathlib import Path

from tools.scummvm_manifest import manifest


class LauncherManifestTests(unittest.TestCase):
    def test_manifest_uses_direct_command_and_preserves_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp).resolve()
            data = app / 'user data'
            (app / 'data-dir').write_text(str(data))
            with self.assertRaises(ValueError):
                manifest(app)
            binary = app / 'current/bin/scummvm'
            binary.parent.mkdir(parents=True)
            binary.touch()
            entry = manifest(app)
            self.assertEqual(entry['command'][0], str(binary))
            self.assertIn('--savepath=' + str(data / 'saves'), entry['command'])
            self.assertEqual(entry['controls'], 'mouse')
            self.assertFalse((app / 'gr2-app.json').exists())
