import json
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tarfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


class ScriptsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.bin=self.root/'commands'; self.bin.mkdir()
        self.log=self.root/'calls'
        self.env=dict(os.environ,PATH=str(self.bin)+':'+os.environ['PATH'],CALL_LOG=str(self.log))

    def command(self,name,body):
        script=self.bin/name; script.write_text('#!/bin/sh\n'+body+'\n'); script.chmod(0o755)

    def run_script(self,name,*args):
        return subprocess.run(['bash',str(ROOT/name),*args],env=self.env,text=True,capture_output=True)

    def test_help_requires_no_connection_or_device(self):
        for name in ('remote-install.sh','remote-start.sh','remote-update-input.sh','install-game.sh','build-bundle.sh'):
            with self.subTest(script=name):
                result=self.run_script(name,'--help')
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn('Usage:',result.stdout)

    def test_bad_remote_options_rejected_before_transport(self):
        for args in (('bad;command','22'),('10.55.0.1','0'),('10.55.0.1','65536'),
                     ('10.55.0.1','22','--prefix','/opt/../scummvm-gr2'),
                     ('10.55.0.1','22','--prefix','/opt//scummvm-gr2'),
                     ('10.55.0.1','22','--prefix','/opt'),
                     ('10.55.0.1','22','--prefix','/media/internal'),
                     ('10.55.0.1','22','--data-dir','/a/b')):
            with self.subTest(args=args):
                result=self.run_script('remote-start.sh',*args)
                self.assertEqual(result.returncode,2,result.stderr)

    def test_remote_defaults_named_overrides_and_legacy_arguments(self):
        self.command('expect', 'printf "%s\\n" "$@"')
        env = dict(self.env, SCUMMVM_GR2_KNOWN_HOSTS=str(self.root/'known_hosts'))
        for args, host, port in (([], '10.55.0.1', '22'),
                                 (['--host', 'other-device', '--port', '2222'], 'other-device', '2222'),
                                 (['legacy-device', '2200'], 'legacy-device', '2200')):
            with self.subTest(args=args):
                result = subprocess.run(['bash', str(ROOT/'remote-start.sh'), *args, '--yes'],
                                        env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('gr2@' + host, result.stdout)
                self.assertIn('\n' + port + '\n', result.stdout)
                self.assertNotIn('Proceed?', result.stderr)

    def test_remote_cancellation_and_eof_never_connect(self):
        self.command('expect', 'echo connected >> "$CALL_LOG"')
        archive = self.root/'game.zip'
        archive.touch()
        for name, args in (('remote-start.sh', []),
                           ('remote-install.sh', ['--bundle', 'runtime.tar.gz']),
                           ('remote-update-input.sh', []),
                           ('install-game.sh', [str(archive)])):
            for answer in ('n\n', ''):
                with self.subTest(script=name, answer=answer):
                    result = subprocess.run(['bash', str(ROOT/name), *args], env=self.env,
                                            input=answer, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn('gr2@10.55.0.1:22', result.stderr)
                    self.assertIn('Cancelled', result.stderr)
                    self.assertFalse(self.log.exists())

    def test_remote_confirmation_accepts_yes_and_shows_action(self):
        self.command('expect', 'printf "%s\\n" "$@"')
        env = dict(self.env, SCUMMVM_GR2_KNOWN_HOSTS=str(self.root/'known_hosts'))
        result = subprocess.run(['bash', str(ROOT/'remote-start.sh'), '--stop',
                                 '--host', 'other-device', '--port', '2222'],
                                env=env, input='yes\n', text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Stop ScummVM', result.stderr)
        self.assertIn('gr2@other-device:2222', result.stderr)
        self.assertIn('/media/internal/apps/scummvm', result.stderr)
        self.assertIn('--stop', result.stdout)

    def test_remote_start_uses_separate_service_and_preserves_stop(self):
        self.command('expect','printf "%s\\n" "$@"')
        for option in ([],['--stop']):
            env=dict(self.env,SCUMMVM_GR2_KNOWN_HOSTS=str(self.root/'known_hosts'))
            result=subprocess.run(['bash',str(ROOT/'remote-start.sh'),'10.55.0.1','22','--yes',*option],env=env,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('/media/internal/apps/scummvm/start-gr2.sh',result.stdout)
            if option: self.assertIn('--stop',result.stdout)

    def test_installing_old_bundle_uploads_current_touch_and_volume_code(self):
        spec=importlib.util.spec_from_file_location('install_bundle',ROOT/'tools/bundle.py')
        bundle=importlib.util.module_from_spec(spec); spec.loader.exec_module(bundle)
        payload=self.root/'payload'; (payload/'bin').mkdir(parents=True)
        (payload/'bin/scummvm').write_bytes(b'old verified runtime')
        (payload/'bin/scummvm').chmod(0o755)
        bundle.seal(payload)
        archive=self.root/'old.tar.gz'
        with tarfile.open(archive,'w:gz') as stream: stream.add(payload,arcname='payload')
        Path(str(archive)+'.sha256').write_text(bundle.digest(archive)+' old.tar.gz\n')
        expect=self.bin/'expect'
        expect.write_text('#!'+sys.executable+'\n'+'''import json,os,sys,tarfile
if 'scp' in sys.argv:
    with tarfile.open(sys.argv[-2],'r:gz') as stream:
        names=stream.getnames()
        binary=stream.extractfile('payload/bin/scummvm').read().decode()
        installer=stream.extractfile('payload/install.sh').read().decode()
    with open(os.environ['CALL_LOG'],'w') as log:
        json.dump({'names':names,'binary':binary,'installer':installer},log)
''')
        expect.chmod(0o755)
        result=subprocess.run(['bash',str(ROOT/'remote-install.sh'),'10.55.0.1','22','--yes','--bundle',str(archive)],
                              env=dict(self.env,SCUMMVM_GR2_KNOWN_HOSTS=str(self.root/'known_hosts')),
                              text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        uploaded=json.loads(self.log.read_text())
        for name in ('input-session.py','gr2_volume.py','default-input.json','source-refresh.json'):
            self.assertIn('payload/'+name,uploaded['names'])
        self.assertEqual(uploaded['binary'],'old verified runtime')
        self.assertIn('PREFIX=/media/internal/apps/scummvm',uploaded['installer'])

    def test_installer_refuses_internal_path_when_storage_is_unmounted(self):
        self.command('id','echo 0')
        self.command('findmnt','echo /')
        result=self.run_script('target/install.sh')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Internal storage is not mounted',result.stderr)

    def test_installer_refuses_readonly_volatile_or_noexec_internal_mount(self):
        self.command('id','echo 0')
        self.command('findmnt','''case "$*" in
  *SOURCE,FSTYPE,OPTIONS*) echo "$FAKE_MOUNT_INFO" ;;
  *) echo /media/internal ;;
esac''')
        for info in ('/dev/mmcblk0p3 btrfs ro,noatime', 'tmpfs tmpfs rw',
                     '/dev/mmcblk0p3 btrfs rw,noexec'):
            with self.subTest(mount=info):
                result=subprocess.run(['bash',str(ROOT/'target/install.sh')],
                                      env=dict(self.env,FAKE_MOUNT_INFO=info),text=True,capture_output=True)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('Internal storage must',result.stderr)

    def target_start(self,stop=False):
        self.command('id','echo 0')
        self.command('flock','exit 0')
        script=self.root/'start-gr2.sh'
        script.write_text((ROOT/'target/start-gr2.sh').read_text().replace('/run/lock/scummvm-gr2-start.lock',str(self.root/'session.lock')))
        return subprocess.run(['bash',str(script),*(['--stop'] if stop else [])],env=self.env,text=True,capture_output=True)

    def test_invalid_start_arguments_do_not_change_services(self):
        self.command('id','echo 0')
        self.command('systemctl','printf "%s\\n" "$*" >> "$CALL_LOG"')
        result=self.run_script('target/start-gr2.sh','--unexpected')
        self.assertEqual(result.returncode,2)
        self.assertIn('Usage:',result.stderr)
        self.assertFalse(self.log.exists())

    def test_stop_of_absent_service_is_harmless(self):
        self.command('systemctl','''printf '%s\\n' "$*" >> "$CALL_LOG"
if [ "$1" = show ]; then echo not-found; fi''')
        result=self.target_start(stop=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertFalse(any(line.startswith('stop ') for line in self.log.read_text().splitlines()))

    def test_restore_only_starts_recorded_vendor_services(self):
        self.command('systemctl','printf "%s\\n" "$*" >> "$CALL_LOG"')
        result=self.run_script('target/restore-gr2.sh','1','0')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(self.log.read_text().splitlines(),['start rs.service'])

    def test_launcher_keeps_config_audio_and_arguments_local(self):
        runtime=self.root/'current'; (runtime/'bin').mkdir(parents=True)
        data=self.root/'userdata'
        for name in ('config','saves','games'): (data/name).mkdir(parents=True)
        (data/'config/scummvm.ini').write_text('[scummvm]\n')
        (self.root/'data-dir').write_text(str(data))
        shutil.copyfile(ROOT/'target/launch-scummvm.sh',self.root/'launch-scummvm.sh')
        program=runtime/'bin/scummvm'
        program.write_text('#!'+sys.executable+'\nimport json,os,sys\nprint(json.dumps({"args":sys.argv[1:],"card":os.environ["ALSA_CARD"],"audio":os.environ["SDL_AUDIODRIVER"],"video":os.environ["SDL_VIDEODRIVER"]}))\n')
        program.chmod(0o755)
        env=dict(self.env)
        for key in ('ALSA_CARD','SCUMMVM_GR2_AUDIO_DRIVER','SCUMMVM_GR2_VIDEO_DRIVER'): env.pop(key,None)
        result=subprocess.run(['sh',str(self.root/'launch-scummvm.sh')],env=env,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        output=json.loads(result.stdout)
        self.assertEqual((output['card'],output['audio'],output['video']),('audioinjectorpi','alsa','kmsdrm'))
        self.assertIn('--config='+str(data/'config/scummvm.ini'),output['args'])
        self.assertIn('--savepath='+str(data/'saves'),output['args'])
