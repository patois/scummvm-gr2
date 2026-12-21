"""Collect exact Debian source packages and notices for the sealed ARM64 payload."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def owner(path):
    # ldd and dpkg can disagree about /usr prefixes on merged systems.
    paths = [path, str(Path(path).resolve())]
    paths.extend(p[4:] for p in paths[:] if p.startswith('/usr/lib/'))
    for candidate in dict.fromkeys(paths):
        result = subprocess.run(['dpkg-query', '-S', candidate], capture_output=True, text=True)
        for line in result.stdout.splitlines():
            package, _, name = line.partition(': ')
            if name == candidate and ',' not in package:
                return package
    raise RuntimeError('No unique package for ' + path)


def verify_sources(output, expected):
    found = set()
    allowed = {'notices', 'packages.json'}
    for control in output.glob('*.dsc'):
        lines = control.read_text().split('-----BEGIN PGP SIGNATURE-----', 1)[0].splitlines()
        fields = dict(line.split(': ', 1) for line in lines if ': ' in line and not line.startswith(' '))
        spec = fields['Source'] + '=' + fields['Version']
        if spec not in expected or spec in found:
            raise ValueError('Unexpected source package ' + spec)
        found.add(spec)
        allowed.add(control.name)
        start = lines.index('Checksums-Sha256:') + 1
        if not lines[start].startswith(' '):
            raise ValueError('Missing source checksums')
        for line in lines[start:]:
            if not line.startswith(' '):
                break
            digest, size, name = line.split()
            path = output/name
            if Path(name).name != name or path.is_symlink() or path.stat().st_size != int(size):
                raise ValueError('Invalid source file ' + name)
            with path.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                    raise ValueError('Source checksum mismatch for ' + name)
            allowed.add(name)
    if found != expected or allowed != {p.name for p in output.iterdir()}:
        raise ValueError('Incomplete or unexpected Debian source set')


def collect(payload, output):
    libraries = json.loads((payload/'bundled-libraries.json').read_text())
    if not libraries or set(libraries) != {p.name for p in (payload/'lib').iterdir()}:
        raise ValueError('Incomplete library inventory')
    packages = {'scummvm', 'scummvm-data'}
    for name, path in libraries.items():
        if (payload/'lib'/name).read_bytes() != Path(path).read_bytes():
            raise ValueError('Library mismatch for ' + name)
        packages.add(owner(path))
    notices = output/'notices'
    notices.mkdir(parents=True)
    sources = {}
    for package in sorted(packages):
        name = package.split(':')[0]
        shutil.copyfile(Path('/usr/share/doc')/name/'copyright', notices/(name+'.copyright'))
        spec = subprocess.check_output(['dpkg-query', '-W', '-f=${source:Package}=${source:Version}', package], text=True)
        sources[package] = spec
    expected = json.loads((payload/'build-info.json').read_text())['scummvm_source_version']
    if sources['scummvm'] != 'scummvm=' + expected:
        raise ValueError('Source version differs from ScummVM build')
    (output/'packages.json').write_text(json.dumps(sources, indent=2)+'\n')
    shutil.copytree('/usr/share/common-licenses', notices/'common-licenses')
    def fetch(spec):
        subprocess.run(['apt-get', '-o', 'Acquire::Retries=3', 'source', '--only-source', '--download-only', spec],
                       cwd=output, check=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch, sorted(set(sources.values()))))
    verify_sources(output, set(sources.values()))


if __name__ == '__main__':
    collect(Path(sys.argv[1]), Path(sys.argv[2]))
