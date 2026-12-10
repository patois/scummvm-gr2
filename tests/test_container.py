"""Exercise the container boundary without Docker, downloads, or device access."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROJECT = 'scummvm-gr2'


class ContainerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.log = self.root / 'docker.jsonl'
        self.checkout = self.root / PROJECT
        shutil.copytree(ROOT, self.checkout, ignore=shutil.ignore_patterns('build', 'dist', '.git', '__pycache__', '.DS_Store', '*.pyc'))
        self.docker = self.root / 'docker'
        self.docker.write_text('''#!/usr/bin/env python3
import json,os,sys
with open(os.environ['DOCKER_CALLS'],'a') as f:f.write(json.dumps(sys.argv[1:])+'\\n')
''')
        self.docker.chmod(0o755)
        self.env = dict(os.environ, DOCKER=str(self.docker), DOCKER_CALLS=str(self.log))
        self.env.pop('GR2_BUILDER_IMAGE', None)

    def run_build(self, *args):
        return subprocess.run(['bash', str(self.checkout/'build-container.sh'), *args], env=self.env,
                              capture_output=True, text=True)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_help_and_missing_input_need_no_container_or_connection(self):
        self.assertEqual(self.run_build('--help').returncode, 0)
        result = self.run_build('--source-archive', str(self.root/'missing.tar.gz'))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_image_only_uses_canonical_name_and_arm64_without_running_app(self):
        result = self.run_build('--build-env-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls(); self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], 'build')
        self.assertIn(PROJECT+':builder', calls[0])
        self.assertIn('linux/arm64', calls[0])
        self.assertIn('DEBIAN_SNAPSHOT=20261201T000000Z', calls[0])

    def test_archive_outside_checkout_is_readonly_and_paths_keep_spaces(self):
        source = self.root/'official source.tar.gz'; source.write_bytes(b'input')
        result = self.run_build('--source-archive='+str(source), '--version', 'next')
        self.assertEqual(result.returncode, 0, result.stderr)
        run = self.calls()[-1]
        self.assertIn(str(source)+':/inputs/0/official source.tar.gz:ro', run)
        self.assertEqual(run[-4:], ['--source-archive', '/inputs/0/official source.tar.gz', '--version', 'next'])
        self.assertIn('GR2_BUILD_ROOT=/build', run)
        self.assertIn('GR2_OUTPUT=/dist', run)
        self.assertIn(str(self.checkout/'dist')+':/dist', run)
        self.assertIn('--user', run)

    def test_source_directory_and_custom_output_use_separate_mounts(self):
        source = self.root/'new source'; source.mkdir()
        output = self.root/'new output/app.tar.gz'
        result = self.run_build('--source', str(source), '--output', str(output))
        self.assertEqual(result.returncode, 0, result.stderr)
        run = self.calls()[-1]
        self.assertIn(str(source)+':/inputs/0/source:ro', run)
        self.assertIn(str(output.parent)+':/outputs/1', run)
        self.assertEqual(run[-4:], ['--source', '/inputs/0/source', '--output', '/outputs/1/app.tar.gz'])

    def test_default_build_accepts_no_optional_arguments_on_host_bash(self):
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[-1][-1], PROJECT+':builder')
        self.assertIn(str(self.checkout/'dist')+':/dist', self.calls()[-1])

    def test_environment_check_overrides_application_entrypoint(self):
        result = self.run_build('--check-environment')
        self.assertEqual(result.returncode, 0, result.stderr)
        run = self.calls()[-1]
        self.assertIn('--entrypoint', run)
        self.assertIn(PROJECT+':builder', run)
        self.assertIn('debian:12', run[-1])

    def test_native_script_help_and_invalid_snapshot_have_no_side_effects(self):
        for name in ('prepare-build.sh', 'download.sh'):
            result = subprocess.run(['bash', str(self.checkout/name), '--help'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run(['bash', str(self.checkout/'tools/configure-build-apt.sh')],
                                env=dict(self.env, DEBIAN_SNAPSHOT='invalid'), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Invalid snapshot', result.stderr)

    def test_source_export_contains_clean_build_recipe_and_installer(self):
        output = self.root/(PROJECT+'-source.tar.gz')
        result = subprocess.run(['python3', str(self.checkout/'tools/export-source.py'), str(output)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        import tarfile
        with tarfile.open(output) as archive:
            names = [m.name for m in archive if m.isfile()]
        for name in ('download.sh', 'prepare-build.sh', 'Dockerfile', '.dockerignore', 'build.sh', 'build-container.sh', 'BUILDING.md',
                     'tools/install-build-deps.sh', 'tools/configure-build-apt.sh'):
            self.assertIn(PROJECT+'/'+name, names)
        self.assertTrue(all('/build/' not in n and '/dist/' not in n for n in names))
        self.assertTrue(any('/install' in n or '/bundle.py' in n for n in names))


if __name__ == '__main__': unittest.main()
