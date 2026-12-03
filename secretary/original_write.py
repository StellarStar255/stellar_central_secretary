"""Coordinate an imported original with its SQLite record across process exits."""
import hashlib
import os
import re
import shutil
from contextlib import contextmanager
from pathlib import Path

from . import bundles


def _settle(root, db):
    # All callers hold SQLite's write lock, including independent importers.
    stage = root / '.stellar-original-write'
    if stage.is_symlink():
        raise ValueError('原件导入工作目录无效')
    if not stage.exists():
        return
    for marker in stage.iterdir():
        match = re.fullmatch(r'([a-f0-9]{32})-([a-f0-9]{64})', marker.name)
        if not match:
            continue
        item_id, digest = match.groups()
        row = db.execute('SELECT digest,filename FROM items WHERE id=?', (item_id,)).fetchone()
        if row and row['filename'] and row['digest'] == digest:
            break
        target = root / 'files' / item_id
        if not (stage / 'incoming').exists() and target.is_file():
            # A later edit outside this import may already own the destination.
            with target.open('rb') as stream:
                installed = hashlib.file_digest(stream, 'sha256').hexdigest() == digest
            if installed:
                previous = stage / 'previous'
                if previous.exists():
                    previous.replace(target)
                elif (stage / 'new-file').exists():
                    target.unlink()
        break
    shutil.rmtree(stage)


@contextmanager
def locked(archive):
    with archive.db() as db:
        db.execute('BEGIN IMMEDIATE')
        _settle(archive.root, db)
        yield db


def recover(archive):
    if (archive.root / '.stellar-original-write').exists():
        with locked(archive):
            pass


@contextmanager
def transaction(archive):
    root = archive.root
    stage = root / '.stellar-original-write'
    started = False

    def install(item_id, source, digest):
        nonlocal started
        target = root / 'files' / item_id
        stage.mkdir(mode=0o700)
        started = True
        incoming = stage / 'incoming'
        bundles.copy_data(source, incoming)
        if isinstance(source, Path):
            with incoming.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                    raise ValueError('导入期间原件已更改，请重新导入。')
        if target.exists():
            previous = stage / 'previous'
            try:
                os.link(target, previous)
            except OSError:
                shutil.copyfile(target, previous)
        else:
            (stage / 'new-file').touch()
        # No destination bytes change until the rollback copy is complete.
        (stage / (item_id + '-' + digest)).touch()
        incoming.replace(target)

    try:
        with locked(archive) as db:
            yield db, install
    finally:
        if started:
            recover(archive)
