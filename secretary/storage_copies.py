"""Reclaim disposable browser caches and unchanged, unused viewer copies only."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from .backup_workspace import _plain

PROFILES = ('browser-live-profile', 'web-browser-profile')
CACHE_DIRS = (('Default','Cache'), ('Default','Code Cache'), ('Default','GPUCache'),
              ('Default','DawnGraphiteCache'), ('Default','DawnWebGPUCache'),
              ('GPUPersistentCache',), ('ShaderCache',), ('GrShaderCache',), ('GraphiteDawnCache',))


def cache_path(parts):
    return any(parts[:len(prefix)] == prefix for prefix in CACHE_DIRS)


def usage(profile):
    """An orphaned lock is inconclusive. Never remove it or assume Chrome has exited."""
    from . import browser_session, browser_reader
    try:
        chrome=browser_reader.chrome_executable()
        if (browser_reader.saved_session(profile)
                or browser_session.active_port_session(profile,browser_reader.debug_info)
                or browser_session.owned_processes(profile,chrome,check_usage=True)):
            return 'running'
        for name in ('SingletonLock','SingletonSocket'):
            try:(profile/name).lstat()
            except FileNotFoundError:continue
            return 'locked'
        return 'idle' if chrome else 'unknown'
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return 'unknown'


def idle(profile):
    return usage(profile)=='idle'


def unused(path):
    if os.name == 'nt':
        # The delete itself also fails for handles without delete sharing.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        create = kernel.CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        handle = create(str(path), 0x80000000, 0, None, 3, 0, None)
        if handle == wintypes.HANDLE(-1).value:
            return False
        kernel.CloseHandle(wintypes.HANDLE(handle))
        return True
    try:
        command = ['/usr/sbin/lsof','-nP','-t'] if sys.platform=='darwin' else ['fuser']
        result = subprocess.run([*command,str(path)],capture_output=True,timeout=3)
        return result.returncode == 1 and not result.stdout and not result.stderr
    except (OSError,subprocess.TimeoutExpired):
        return False


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def unchanged(archive, *, viewers_only=False):
    root = archive.root
    cutoff = time.time() - 30*86400
    if not _plain(root/'open-files',stat.S_ISDIR) or not _plain(root/'files',stat.S_ISDIR):
        return
    for folder in (root/'open-files').iterdir():
        key = folder.name
        if not re.fullmatch('[a-f0-9]{32}',key) or not _plain(folder,stat.S_ISDIR):
            continue
        try:
            original = root/'files'/key
            if not _plain(original,stat.S_ISREG):
                continue
            item = archive.get(key)
            name = item['filename'].replace('\\','/').split('/')[-1]
            if name in ('','.','..'):
                continue
            candidates = [folder/name] if name.lower().endswith('.pdf') else []
            if not viewers_only:
                from .attachment_editor import directory
                edit = directory(archive,key,'','')
                meta = edit/'state'/'edit.json'
                if (_plain(edit,stat.S_ISDIR) and _plain(meta.parent,stat.S_ISDIR)
                        and _plain(meta,stat.S_ISREG) and meta.stat().st_size<=4096):
                    record = json.loads(meta.read_text(encoding='utf-8'))
                    if record.get('name')==name and record.get('base_sha')==item['digest']:
                        candidates.append(edit/name)
            for path in candidates:
                if not _plain(path,stat.S_ISREG):
                    continue
                before = path.stat()
                if (before.st_mtime < cutoff and (not viewers_only or before.st_atime < cutoff)
                        and before.st_size == original.stat().st_size and unused(path)
                        and sha(path)==item['digest']==sha(original)
                        and identity(path.lstat())==identity(before)):
                    yield path,identity(before)
        except (OSError,KeyError,ValueError,AttributeError):
            continue


def expire_viewers(archive):
    try:
        with archive.lock:
            for path,verified in unchanged(archive,viewers_only=True):
                if unused(path) and identity(path.lstat())==verified:
                    path.unlink(missing_ok=True)
    except OSError:
        pass
