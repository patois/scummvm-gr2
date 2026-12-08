"""Update integration uses a fake executable/runtime check and no target hardware."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('update_bundle', ROOT/'tools/bundle.py')
bundle = importlib.util.module_from_spec(spec); spec.loader.exec_module(bundle)


class InputUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.prefix = self.root/'installation'
        self.release = self.prefix/'releases/original'
        (self.release/'bin').mkdir(parents=True)
        (self.release/'bin/scummvm').write_text('fixture runtime')
        (self.release/'bin/scummvm').chmod(0o755)
        (self.release/'default-scummvm.ini').write_text('[scummvm]\n')
        bundle.seal(self.release)
        (self.prefix/'.scummvm-gr2').touch()
        (self.prefix/'current').symlink_to('releases/original')
        self.data = self.root/'userdata'
        (self.data/'config').mkdir(parents=True)
        (self.data/'config/scummvm.ini').write_text('keep settings')
        (self.data/'saves').mkdir()
        (self.data/'saves/game.sav').write_text('keep save')
        (self.prefix/'data-dir').write_text(str(self.data)+'\n')
        self.source = self.root/'source'; self.source.mkdir()
        self.chown_log = self.root/'ownership.jsonl'
        for directory in ('target','config','hardware','tools'):
            shutil.copytree(ROOT/directory, self.source/directory, ignore=shutil.ignore_patterns('__pycache__'))
        # A fake compatibility check is deliberate: no ARM64 runtime runs here.
        (self.source/'target/runtime-check.py').write_text('pass\n')
        commands = self.root/'commands'; commands.mkdir()
        for name, body in (('id','''case "$*" in
  '-u gr2') [ "${FAKE_MISSING_GR2:-0}" = 0 ] || exit 1; echo 4242 ;;
  '-g gr2') echo 4243 ;;
  *) echo 0 ;;
esac'''), ('systemctl','exit "${FAKE_ACTIVE:-1}"')):
            script = commands/name; script.write_text('#!/bin/sh\n'+body+'\n'); script.chmod(0o755)
        # Target install uses GNU mv's atomic -T replacement, absent on macOS.
        move = commands/'mv'
        move.write_text('#!'+sys.executable+'\nimport os,sys\n'
                        'if sys.argv[1] == "-Tf": os.replace(sys.argv[2],sys.argv[3])\n'
                        'else: os.execv("/bin/mv",["mv",*sys.argv[1:]])\n')
        move.chmod(0o755)
        chown = commands/'chown'
        chown.write_text('#!'+sys.executable+'\nimport json,os,sys\n'
                         'with open(os.environ["CHOWN_LOG"],"a") as log: '
                         'log.write(json.dumps(sys.argv[1:])+"\\n")\n')
        chown.chmod(0o755)
        self.env = dict(os.environ, PATH=str(commands)+':'+os.environ['PATH'],CHOWN_LOG=str(self.chown_log))

    def run_update(self, **environment):
        return subprocess.run(['bash', str(self.source/'target/update-input.sh'), '--prefix', str(self.prefix)],
                              env=dict(self.env, **environment), text=True, capture_output=True)

    def test_update_creates_manifested_release_and_preserves_userdata(self):
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        current = (self.prefix/'current').resolve()
        self.assertNotEqual(current, self.release)
        bundle.verify(current)
        bundle.verify(self.release)
        self.assertEqual((current/'bin/scummvm').read_bytes(), (self.release/'bin/scummvm').read_bytes())
        self.assertTrue(os.path.samefile(current/'bin/scummvm', self.release/'bin/scummvm'))
        self.assertFalse(os.path.samefile(current/'manifest.json', self.release/'manifest.json'))
        self.assertEqual((self.data/'saves/game.sav').read_text(), 'keep save')
        self.assertEqual((self.data/'config/scummvm.ini').read_text(), 'keep settings')
        self.assertTrue(json.loads((self.data/'config/input.json').read_text())['enabled'])
        self.assertTrue((current/'input-session.py').exists())
        # Reinstalling must preserve custom input settings as well.
        (self.data/'config/input.json').write_text('{"enabled":false}\n')
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertEqual((self.data/'config/input.json').read_text(), '{"enabled":false}\n')

    def test_running_application_is_not_interrupted_or_updated(self):
        result = self.run_update(FAKE_ACTIVE='0')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Save your game and stop ScummVM', result.stderr)
        self.assertEqual((self.prefix/'current').resolve(), self.release)
        self.assertFalse((self.data/'config/input.json').exists())

    def test_installer_assigns_gr2_ownership_to_application_and_external_data(self):
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        calls = [json.loads(line) for line in self.chown_log.read_text().splitlines()]
        self.assertEqual(calls, [
            ['-hR','-P','--','4242:4243',str(self.prefix)],
            ['-hR','-P','--','4242:4243',str(self.data)]])
        self.assertTrue((self.prefix/'current/bin/scummvm').stat().st_mode & 0o111)

    def test_missing_gr2_account_does_not_replace_current_or_create_userdata(self):
        result = self.run_update(FAKE_MISSING_GR2='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('gr2 account must exist', result.stderr)
        self.assertEqual((self.prefix/'current').resolve(), self.release)
        self.assertFalse((self.data/'config/input.json').exists())
        self.assertFalse(self.chown_log.exists())
