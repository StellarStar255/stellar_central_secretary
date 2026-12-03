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
    if not stage.is_dir():
        raise ValueError('原件导入工作目录无效')
    operation = None
    for entry in stage.iterdir():
        if entry.is_symlink() or not entry.is_file():
            raise ValueError('原件导入工作目录含有未知文件，已保留')
        if entry.name in {'incoming', 'previous', 'new-file'}:
            continue
        marker = re.fullmatch(r'([a-f0-9]{32})-([a-f0-9]{64})', entry.name)
        if not marker or operation:
            raise ValueError('原件导入工作目录含有未知文件，已保留')
        operation = marker.groups()
    if operation:
        item_id, digest = operation
        row = db.execute('SELECT digest,filename FROM items WHERE id=?', (item_id,)).fetchone()
        committed = row and row['filename'] and row['digest'] == digest
        target = root / 'files' / item_id
        if not committed and not (stage / 'incoming').exists() and target.is_file():
            # A later edit outside this import may already own the destination.
            with target.open('rb') as stream:
                installed = hashlib.file_digest(stream, 'sha256').hexdigest() == digest
            if installed:
                previous = stage / 'previous'
                if previous.exists():
                    previous.replace(target)
                elif (stage / 'new-file').exists():
                    target.unlink()
    shutil.rmtree(stage)


@contextmanager
def locked(archive):
    with archive.db() as db:
        db.execute('BEGIN IMMEDIATE')
        _settle(archive.root, db)
        yield db


def recover(archive):
    if os.path.lexists(archive.root / '.stellar-original-write'):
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
