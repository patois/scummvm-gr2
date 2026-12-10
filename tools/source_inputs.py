"""Select a pinned default or a different upstream source archive safely."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import tempfile
import urllib.parse
import urllib.request


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for data in iter(lambda: stream.read(1024*1024), b''): h.update(data)
    return h.hexdigest()


def select(repository, cache, ref, archive=None, url=None, expected=None):
    cache = Path(cache); cache.mkdir(parents=True, exist_ok=True)
    url = url or ('https://codeload.github.com/' + repository + '/tar.gz/' + urllib.parse.quote(ref, safe=''))
    if archive: path = Path(archive).resolve()
    else:
        path = cache / ('source-' + hashlib.sha256(url.encode()).hexdigest()[:16] + '.tar.gz')
        if not path.exists():
            part = path.with_suffix('.part')
            try:
                with urllib.request.urlopen(url, timeout=60) as response, part.open('wb') as stream:
                    shutil.copyfileobj(response, stream)
                part.replace(path)
            finally: part.unlink(missing_ok=True)
    digest = sha(path)
    if expected and digest != expected.lower(): raise ValueError('Source SHA256 mismatch')
    destination = cache / ('source-' + digest)
    # Extract fresh: cached trees may contain prior build products or patches.
    if destination.exists(): shutil.rmtree(destination)
    destination.mkdir()
    with tarfile.open(path, 'r:*') as source:
        total = 0; names = set()
        for member in source.getmembers():
            name = PurePosixPath(member.name)
            if name.is_absolute() or '..' in name.parts or member.name in names:
                raise ValueError('Unsafe source path: ' + member.name)
            names.add(member.name); total += member.size
            if total > 2*1024**3: raise ValueError('Oversized source archive')
            # Explicitly copy only directories/regular files, never archive links.
            if not (member.isdir() or member.isfile()): raise ValueError('Source contains a link or special file: ' + member.name)
        for member in source.getmembers():
            target = destination / member.name
            if member.isdir(): target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.extractfile(member) as stream, target.open('wb') as out: shutil.copyfileobj(stream, out)
                target.chmod(member.mode & 0o755)
    children = list(destination.iterdir())
    root = children[0] if len(children) == 1 and children[0].is_dir() else destination
    return root, dict(repository=repository, ref=ref, source_url=url,
                      source_archive=path.name, source_sha256=digest)
