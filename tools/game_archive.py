#!/usr/bin/env python3
"""Validate game archives locally and publish into an existing installation."""
import argparse
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import zipfile


def game_name(value):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,99}', value):
        raise ValueError('Use a game name of 1–100 letters, digits, dots, underscores or hyphens, starting with a letter or digit.')
    return value


def suggest(archive):
    name = Path(archive).name
    for suffix in ('.tar.gz', '.tar.bz2', '.tar.xz', '.tgz', '.tbz2', '.txz', '.zip', '.tar'):
        if name.lower().endswith(suffix):
            name = name[:-len(suffix)]
            break
    return game_name(re.sub(r'[^A-Za-z0-9_.-]+', '-', name).strip('.-_')[:100] or 'game')


def unpack(archive, destination):
    """Extract regular files/directories only; never use archive-owned permissions."""
    seen = set()
    count = 0

    def write(name, directory, source):
        nonlocal count
        path = PurePosixPath(name)
        if (not name or '\\' in name or '\x00' in name or path.is_absolute()
                or '..' in path.parts):
            raise ValueError('Unsafe archive path: ' + repr(name))
        if not path.parts:
            if directory:
                return
            raise ValueError('Empty file path in archive.')
        if path in seen:
            raise ValueError('Duplicate archive path: ' + name)
        seen.add(path)
        target = destination.joinpath(*path.parts)
        if directory:
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                shutil.copyfileobj(source, output)
            target.chmod(0o644)
            count += 1

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as stream:
            for entry in stream.infolist():
                mode = entry.external_attr >> 16
                kind = stat.S_IFMT(mode)
                if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError('Archive links/special files are not allowed: ' + entry.filename)
                if entry.is_dir():
                    write(entry.filename, True, None)
                else:
                    with stream.open(entry) as source:
                        write(entry.filename, False, source)
    else:
        with tarfile.open(archive, 'r:*') as stream:
            for entry in stream:
                if not (entry.isfile() or entry.isdir()):
                    raise ValueError('Archive links/special files are not allowed: ' + entry.name)
                if entry.isdir():
                    write(entry.name, True, None)
                else:
                    with stream.extractfile(entry) as source:
                        write(entry.name, False, source)
    if not count:
        raise ValueError('Archive contains no game files.')


def prepare(archive, output):
    with tempfile.TemporaryDirectory(prefix='scummvm-game-') as scratch:
        root = Path(scratch)
        unpack(archive, root)
        # Avoid a redundant game/game/ wrapper while preserving multi-folder games.
        children = list(root.iterdir())
        while len(children) == 1 and children[0].is_dir():
            root = children[0]
            children = list(root.iterdir())
        with tarfile.open(output, 'w:gz') as stream:
            for child in sorted(children):
                stream.add(child, arcname=child.name)


def games_directory(prefix, name):
    prefix = Path(prefix)
    if not (prefix / '.scummvm-gr2').is_file():
        raise ValueError('No ScummVM GR-2 installation at ' + str(prefix))
    data = Path((prefix / 'data-dir').read_text().strip())
    if not data.is_absolute():
        raise ValueError('Installed data-dir must be absolute.')
    games = data / 'games'
    if not games.is_dir():
        raise ValueError('Games directory does not exist: ' + str(games))
    for path in (games, games.resolve()):
        if path.is_relative_to('/media/internal') and not os.path.ismount('/media/internal'):
            raise ValueError('Internal storage is not mounted.')
    if not os.access(games, os.W_OK | os.X_OK):
        raise ValueError('Games directory is not writable: ' + str(games))
    destination = games / game_name(name)
    if os.path.lexists(destination):
        raise ValueError('Game destination already exists: ' + str(destination))
    return games, destination


def install(prefix, name, archive):
    games, destination = games_directory(prefix, name)
    owner = pwd.getpwnam('gr2')
    if os.geteuid() not in (0, owner.pw_uid):
        raise ValueError('Connect as gr2 (or root) to install gr2-owned game files.')
    with tempfile.TemporaryDirectory(prefix='.install-game-', dir=games) as scratch:
        root = Path(scratch) / 'content'
        root.mkdir()
        unpack(archive, root)
        for path in [root, *root.rglob('*')]:
            path.chmod(0o755 if path.is_dir() else 0o644)
            if os.geteuid() == 0:
                os.chown(path, owner.pw_uid, owner.pw_gid)
        # Serialize cooperating uploads and recheck before publishing.
        import fcntl
        descriptor = os.open(games, os.O_RDONLY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            games_directory(prefix, name)
            os.rename(root, destination)
        finally:
            os.close(descriptor)
    print('Installed game files: ' + str(destination))
    print('In ScummVM, choose Add Game and select this directory (or its game-data subdirectory).')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('suggest', 'prepare', 'check', 'install'))
    parser.add_argument('arguments', nargs='+')
    args = parser.parse_args()
    if args.action == 'suggest':
        print(suggest(*args.arguments))
    elif args.action == 'prepare':
        prepare(*args.arguments)
    elif args.action == 'check':
        games, destination = games_directory(*args.arguments)
        owner = pwd.getpwnam('gr2')
        if os.geteuid() not in (0, owner.pw_uid):
            raise ValueError('Connect as gr2 (or root) to install gr2-owned game files.')
        print('Existing games directory: ' + str(games))
        print('Destination: ' + str(destination))
        print('SCUMMVM_GAMES=' + str(games))
    else:
        install(*args.arguments)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile, RuntimeError) as error:
        sys.exit('Game install failed: ' + str(error))
