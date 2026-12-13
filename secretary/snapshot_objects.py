"""Daily snapshots share immutable gzip objects within one library and folder.

Only .snapshot containers may have external members. Manual exports are always
self-contained v1 ZIPs. Never link objects to writable library originals.
"""
import gzip
import hashlib
import json
import os
import re
import stat
import zipfile
import zlib
from functools import lru_cache
from pathlib import Path
from .backup_workspace import _plain

PREFIX = 'stellar-objects-'
BLOCK = 1024 * 1024


def payload(entry):
    return Path(entry['folder']) / (entry['id'] + ('.snapshot' if entry.get('shared') else '.zip'))


def store(folder, owner):
    if not isinstance(owner, str) or not re.fullmatch('[a-f0-9]{32}', owner):
        raise ValueError('备份资料编号无效')
    directory = folder / (PREFIX + owner)
    if os.path.lexists(directory) and not _plain(directory, stat.S_ISDIR):
        raise ValueError('备份工作目录不可用。')
    return directory


def objects(directory):
    if _plain(directory, stat.S_ISDIR):
        for path in directory.iterdir():
            if re.fullmatch('[a-f0-9]{64}', path.name) and _plain(path, stat.S_ISREG):
                yield path


@lru_cache(maxsize=64)
def _usage(directory, inode, modified):
    return sum(p.stat().st_size for p in objects(directory))


def usage(folder, owner=None):
    try:
        dirs = [store(folder, owner)] if owner else folder.glob(PREFIX + '[a-f0-9]' * 32)
        return sum(_usage(p, s.st_ino, s.st_mtime_ns) for p in dirs
                   if _plain(p, stat.S_ISDIR) and (s := p.stat()))
    except (OSError, ValueError):
        return 0


def check(stream, value, output=None):
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(BLOCK):
        size += len(chunk)
        if size > value['size']:
            raise ValueError('备份文件清单无效')
        digest.update(chunk)
        if output:
            output.write(chunk)
    if size != value['size'] or digest.hexdigest() != value['sha256']:
        raise ValueError('备份 SHA256 校验失败，当前资料未修改')


def put(directory, source, temporary):
    directory.mkdir(mode=0o700, exist_ok=True)
    if not _plain(source, stat.S_ISREG):
        raise ValueError('备份包含无效文件')
    with source.open('rb') as stream:
        value = {'size':source.stat().st_size, 'sha256':hashlib.file_digest(stream,'sha256').hexdigest()}
    target = directory / value['sha256']
    if _plain(target, stat.S_ISREG):
        try:
            with gzip.open(target, 'rb') as existing:
                check(existing, value)
            return value
        except (OSError, EOFError, ValueError, zlib.error):
            pass  # Repair only from a matching original, never from a different version.
    elif os.path.lexists(target):
        raise ValueError('备份包含无效文件')
    with source.open('rb') as stream, temporary.open('xb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, compresslevel=1, mtime=0) as out:
            check(stream, value, out)
        raw.flush()
        os.fsync(raw.fileno())
    temporary.replace(target)
    _usage.cache_clear()
    return value


def references(source, manifest):
    if source.suffix != '.snapshot':
        return {}
    if not isinstance(manifest, dict):
        raise ValueError('备份文件清单无效')
    info = manifest.get('snapshot')
    if (manifest.get('version') != 2 or not isinstance(info, dict)
            or info.get('id') != source.stem or info.get('reason') != 'daily'
            or not isinstance(manifest.get('files'), dict)):
        raise ValueError('备份文件清单无效')
    directory = store(source.parent, info.get('library_id'))
    result = {}
    for name, value in manifest['files'].items():
        if not name.startswith('files/'):
            continue
        if (not re.fullmatch('files/[a-f0-9]{32}', name) or not isinstance(value, dict)
                or not isinstance(value.get('sha256'),str) or not re.fullmatch('[a-f0-9]{64}', value['sha256'])
                or type(value.get('size')) is not int or value['size'] < 0):
            raise ValueError('备份文件清单无效')
        result[name] = directory / value['sha256']
    return result


def read_objects(source, manifest, destination=None):
    refs = references(source, manifest)
    for name, path in refs.items():
        if not _plain(path, stat.S_ISREG):
            raise ValueError('备份缺少原件：' + name)
        try:
            with gzip.open(path, 'rb') as stream:
                if destination is None:
                    check(stream, manifest['files'][name])
                else:
                    with (destination/name).open('xb') as out:
                        check(stream, manifest['files'][name], out)
        except (gzip.BadGzipFile, EOFError, zlib.error) as error:
            raise ValueError('备份文件校验失败：'+name) from error
    return refs


def inventory(folder, owner):
    """Fail closed on missing indexes, damaged manifests or disconnected drives."""
    directory = store(folder, owner)
    sizes = {p:p.stat().st_size for p in objects(directory)}
    refs = {}
    for path in folder.iterdir():
        if (path.suffix=='.json' and re.fullmatch('[0-9a-f]{32}',path.stem)
                and not path.with_suffix('.zip').is_file() and not path.with_suffix('.snapshot').is_file()):
            raise ValueError('备份文件清单无效')
        if path.suffix != '.snapshot':
            continue
        if path.with_suffix('.zip').exists():
            raise ValueError('备份文件清单无效')
        meta = path.with_suffix('.json')
        if not _plain(path, stat.S_ISREG) or not _plain(meta, stat.S_ISREG):
            raise ValueError('备份文件清单无效')
        index = json.loads(meta.read_text(encoding='utf-8'))
        with path.open('rb') as stream:
            if not isinstance(index,dict) or hashlib.file_digest(stream,'sha256').hexdigest() != index.get('sha256'):
                raise ValueError('备份文件清单无效')
        with zipfile.ZipFile(path) as archive:
            if archive.getinfo('manifest.json').file_size > 32*1024**2:
                raise ValueError('备份清单过大')
            manifest = json.loads(archive.read('manifest.json'))
            paths = references(path, manifest)
            if manifest['snapshot']['library_id'] == owner:
                refs[path.stem] = set(paths.values())
    return sizes, refs


INVENTORY_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile,
                    zlib.error, EOFError, RuntimeError, NotImplementedError)


def collect(folder, owner):
    if not owner:
        return
    try:
        sizes, refs = inventory(folder, owner)
        unused = set(sizes).difference(*refs.values())
        for path in unused:
            path.unlink()
        _usage.cache_clear()
    except INVENTORY_ERRORS:
        return  # Keep all unproven objects for the next rotation.
