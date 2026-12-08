import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('game_archive', ROOT / 'tools/game_archive.py')
game = importlib.util.module_from_spec(spec)
spec.loader.exec_module(game)


class GameInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.prefix = self.root / 'scummvm'
        self.prefix.mkdir()
        (self.prefix / '.scummvm-gr2').touch()
        self.data = self.root / 'custom-data'
        (self.data / 'games').mkdir(parents=True)
        (self.prefix / 'data-dir').write_text(str(self.data))

    def archive(self, names):
        archive = self.root / 'My Game.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            for name in names:
                stream.writestr(name, b'game data')
        return archive

    def test_prepare_strips_wrapper_and_preserves_game_files(self):
        archive = self.archive(['Game/DATA/file.dat', 'Game/readme.txt'])
        output = self.root / 'upload.tar.gz'
        game.prepare(archive, output)
        with tarfile.open(output) as stream:
            self.assertEqual(set(stream.getnames()), {'DATA', 'DATA/file.dat', 'readme.txt'})
            self.assertEqual(stream.extractfile('DATA/file.dat').read(), b'game data')
        self.assertEqual(game.suggest(archive), 'My-Game')
        self.assertEqual(game.suggest('Other Game.tar.xz'), 'Other-Game')

    def test_traversal_absolute_and_duplicate_paths_rejected(self):
        for names in (['../escape'], ['/escape'], ['a\\b'], ['x', './x']):
            with self.subTest(names=names):
                archive = self.archive(names)
                destination = self.root / 'out'
                destination.mkdir(exist_ok=True)
                with self.assertRaises((ValueError, FileExistsError)):
                    game.unpack(archive, destination)
        self.assertFalse((self.root / 'escape').exists())

    def test_tar_links_and_zip_symlinks_rejected(self):
        archive = self.root / 'bad.tar'
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            with tarfile.open(archive, 'w') as stream:
                entry = tarfile.TarInfo('bad')
                entry.type = kind
                entry.linkname = '/etc/passwd'
                stream.addfile(entry)
            with self.assertRaises(ValueError):
                game.unpack(archive, self.root / 'out')
        archive = self.root / 'bad.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            entry = zipfile.ZipInfo('link')
            entry.create_system = 3
            entry.external_attr = 0o120777 << 16
            stream.writestr(entry, '/etc/passwd')
        with self.assertRaises(ValueError):
            game.unpack(archive, self.root / 'out')

    def test_missing_installation_games_and_existing_destination_rejected(self):
        games = self.data / 'games'
        self.assertEqual(game.games_directory(self.prefix, 'custom')[0], games)
        (games / 'custom').symlink_to(self.root / 'missing')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            game.games_directory(self.prefix, 'custom')
        (games / 'custom').unlink()
        games.rmdir()
        with self.assertRaisesRegex(ValueError, 'does not exist'):
            game.games_directory(self.prefix, 'custom')
        self.assertFalse(games.exists())
        (self.prefix / '.scummvm-gr2').unlink()
        with self.assertRaisesRegex(ValueError, 'No ScummVM'):
            game.games_directory(self.prefix, 'custom')
        for name in ('../bad', 'bad/name', '-bad', 'bad;command'):
            with self.assertRaises(ValueError):
                game.game_name(name)

    def test_publish_and_failure_cleanup_preserve_existing_games(self):
        archive = self.archive(['data.dat'])
        owner = SimpleNamespace(pw_uid=os.geteuid(), pw_gid=os.getegid())
        with patch.object(game.pwd, 'getpwnam', return_value=owner):
            game.install(self.prefix, 'custom', archive)
            installed = self.data / 'games/custom/data.dat'
            self.assertEqual(installed.read_bytes(), b'game data')
            self.assertEqual(installed.stat().st_uid, owner.pw_uid)
            with self.assertRaisesRegex(ValueError, 'already exists'):
                game.install(self.prefix, 'custom', archive)
            bad = self.archive(['../escape'])
            with self.assertRaises(ValueError):
                game.install(self.prefix, 'bad', bad)
        self.assertEqual(sorted(p.name for p in (self.data / 'games').iterdir()), ['custom'])

    def test_transport_checks_before_upload_and_uses_data_disk(self):
        commands = self.root / 'bin'
        commands.mkdir()
        log = self.root / 'calls'
        expect = commands / 'expect'
        expect.write_text('#!' + sys.executable + '\n' + '''import json, os, sys, tarfile
with open(os.environ['CALL_LOG'], 'a') as log:
    log.write(json.dumps(sys.argv[1:]) + '\\n')
if 'scp' in sys.argv and sys.argv[-2].endswith('game.tar.gz'):
    with tarfile.open(sys.argv[-2]) as stream:
        assert stream.getnames() == ['data.dat']
if 'ssh' in sys.argv and 'SCUMMVM_GAMES=' in sys.argv[-1]:
    if os.environ.get('FAIL_CHECK'): sys.exit(1)
    print('SCUMMVM_GAMES=/media/internal/custom/games')
''')
        expect.chmod(0o755)
        archive = self.archive(['Game/data.dat'])
        env = dict(os.environ, PATH=str(commands) + ':' + os.environ['PATH'],
                   CALL_LOG=str(log), SCUMMVM_GR2_KNOWN_HOSTS=str(self.root / 'known_hosts'))
        args = ['bash', str(ROOT / 'install-game.sh'), str(archive), '--name', 'chosen', '--yes']
        failure = subprocess.run(args, env=dict(env, FAIL_CHECK='1'), capture_output=True, text=True)
        self.assertNotEqual(failure.returncode, 0)
        self.assertTrue(log.exists(), failure.stdout + failure.stderr)
        self.assertNotIn('"scp"', log.read_text())
        log.unlink()
        result = subprocess.run(args, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = log.read_text()
        self.assertIn('/media/internal/custom/games/.scummvm-game.', calls)
        self.assertIn('install /media/internal/apps/scummvm chosen', calls)
        self.assertIn('rm -rf -- /media/internal/custom/games/.scummvm-game.', calls)


if __name__ == '__main__':
    unittest.main()
