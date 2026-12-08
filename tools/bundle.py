"""Create/check file manifests and safely extract a self-contained runtime."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(stream.read()).hexdigest()


def safe_name(name):
    item = PurePosixPath(name)
    if item.is_absolute() or '..' in item.parts or not item.parts:
        raise ValueError(f'Unsafe bundle path: {name}')
    return item


def seal(root):
    root = Path(root)
    files = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink(): raise ValueError(f'Symlink not allowed: {path}')
        if path.is_file() and path.name not in ('manifest.json', 'bundle-id'):
            files[path.relative_to(root).as_posix()] = digest(path)
    (root/'manifest.json').write_text(json.dumps({'format':1, 'files':files}, sort_keys=True, indent=2)+'\n')
    (root/'bundle-id').write_text(digest(root/'manifest.json')+'\n')


def verify(root):
    root = Path(root).resolve()
    identity = (root/'bundle-id').read_text().strip()
    if not re.fullmatch('[a-f0-9]{64}', identity) or identity != digest(root/'manifest.json'):
        raise ValueError('Invalid bundle identity')
    manifest = json.loads((root/'manifest.json').read_text())
    if manifest.get('format') != 1 or not isinstance(manifest.get('files'), dict):
        raise ValueError('Unsupported bundle format')
    for name, expected in manifest['files'].items():
        safe_name(name)
        path = root/name
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file() or digest(path) != expected:
            raise ValueError(f'Bundle file failed validation: {name}')
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    if actual != set(manifest['files']) | {'manifest.json','bundle-id'}:
        raise ValueError('Unexpected bundle files')
    return identity


def extract(archive, destination):
    destination = Path(destination)
    if destination.exists(): raise ValueError('Extraction destination must not exist')
    checksum = Path(str(archive)+'.sha256').read_text().split()[0]
    if not re.fullmatch('[a-f0-9]{64}', checksum) or digest(archive) != checksum:
        raise ValueError('Archive SHA-256 mismatch')
    with tarfile.open(archive, 'r:*') as stream:
        entries = stream.getmembers()
        seen = set()
        for entry in entries:
            name = safe_name(entry.name)
            if name.parts[0] != 'payload' or not (entry.isfile() or entry.isdir()) or name.as_posix() in seen:
                raise ValueError(f'Invalid archive member: {entry.name}')
            seen.add(name.as_posix())
        destination.mkdir(parents=True)
        for entry in entries:
            target = destination/entry.name
            if entry.isdir(): target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with stream.extractfile(entry) as source, target.open('wb') as output:
                    import shutil
                    shutil.copyfileobj(source, output)
                target.chmod(entry.mode & 0o777)
    verify(destination/'payload')


def refresh(root, source):
    """Keep a verified runtime, updating deployment code from this checkout."""
    import shutil
    root, source = Path(root), Path(source)
    base_identity = verify(root)
    replacements = [(path, path.name, 0o755) for path in sorted((source/'target').iterdir())
                    if path.is_file() and path.suffix in ('.sh', '.py')]
    replacements += [(source/name, target, mode) for name, target, mode in (
        ('tools/bundle.py', 'bundle.py', 0o755),
        ('config/scummvm.ini', 'default-scummvm.ini', 0o644),
        ('config/input.json', 'default-input.json', 0o644),
        ('hardware/gr2_hardware.py', 'gr2_hardware.py', 0o644),
        ('hardware/gr2-cm4-profile.json', 'gr2-cm4-profile.json', 0o644))]
    for path, target, mode in replacements:
        shutil.copyfile(path, root/target)
        (root/target).chmod(mode)
    (root/'source-refresh.json').write_text(json.dumps({
        'base_bundle_id': base_identity,
        'deployment_files': sorted(target for _, target, _ in replacements)
    }, sort_keys=True, indent=2)+'\n')
    seal(root)
    return verify(root)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['seal','verify','extract','refresh'])
    parser.add_argument('path')
    parser.add_argument('destination',nargs='?')
    args=parser.parse_args()
    try:
        if args.action=='seal': seal(args.path)
        elif args.action=='verify': print(verify(args.path))
        elif args.action=='refresh':
            if not args.destination: parser.error('refresh needs a source checkout')
            print(refresh(args.path,args.destination))
        elif args.destination: extract(args.path,args.destination)
        else: parser.error('extract needs a destination')
    except (OSError,ValueError,KeyError,tarfile.TarError) as error:
        parser.exit(1,f'Bundle error: {error}\n')
