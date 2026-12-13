"""Account for dedicated Chrome profiles without reading cookies or browsing history."""
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid

from . import storage_copies as copies
from .backup_workspace import _plain

MIB = 1024**2
LIMITS = (0, 64, 128, 256, 512, 1024)
DEFAULT_LIMIT = 256
OFFLINE = ('Default','Service Worker','CacheStorage')
WARNING = 1_000_000_000
# Only standalone downloaded model payloads. Never remove component registries,
# installed extensions, security lists, site databases or offline content.
MODELS = {'optimization_guide_model_store', 'OptGuideOnDeviceModel',
          'OptimizationGuidePredictionModels', 'OnDeviceHeadSuggestModel'}
PACKAGES = {'component_crx_cache', 'extensions_crx_cache'}
HOST = re.compile(r'[a-zA-Z0-9.-]{1,253}')
STALE = '文件已变化，请重新预览清理内容'
BUSY = '请先关闭专用浏览器，再重新扫描。'


def category(parts):
    if not parts:return 'other'
    if parts[0] in MODELS:
        return 'models'
    if parts[0] in PACKAGES:
        return 'packages'
    if len(parts)>3 and parts[:3]==OFFLINE:
        return 'offline'
    if copies.cache_path(parts):
        return 'cache'
    if parts[0]=='Default' and len(parts)>1:
        if parts[1] in ('Extensions','Extension State','Local Extension Settings','Sync Extension Settings'):
            return 'extensions'
        if parts[1] in ('IndexedDB','WebStorage','Service Worker','File System','Storage','Local Storage','Session Storage'):
            return 'sites'
    return 'other'


def bucket_hosts(base):
    directory = base/'Default'/'WebStorage'
    path = directory/'QuotaManager'
    if not (_plain(base/'Default',stat.S_ISDIR) and _plain(directory,stat.S_ISDIR)
            and _plain(path,stat.S_ISREG)):
        return {}
    try:
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            return {str(key):host.lower() for key,host in db.execute('SELECT id,host FROM buckets')
                    if isinstance(host,str) and HOST.fullmatch(host)}
    except (OSError,sqlite3.Error):
        return {}


def site(parts, hosts):
    if len(parts)<3 or parts[0]!='Default':
        return None
    if parts[1]=='WebStorage':
        return hosts.get(parts[2])
    if parts[1]=='IndexedDB':
        match = re.fullmatch(r'https?_([a-zA-Z0-9.-]{1,253})_\d+\.indexeddb\.(?:leveldb|blob)',parts[2])
        if match:
            return match[1].lower()


def allowed(base, backups):
    if not _plain(base,stat.S_ISDIR) or base.is_mount():
        return False
    root = base.resolve()
    for folder in backups.folders():
        folder = folder.resolve()
        if folder.is_relative_to(root) or root.is_relative_to(folder):
            return False
    return True


def entries(base, *, strict=False):
    """Skip links, junctions and mount points. Reset refuses incomplete trees."""
    def fail(error):
        raise error
    if not _plain(base,stat.S_ISDIR):
        return
    for directory,folders,names in os.walk(base, onerror=fail if strict else None):
        parent = Path(directory)
        for name in list(folders):
            path=parent/name
            if not _plain(path,stat.S_ISDIR) or path.is_mount():
                if strict:raise ValueError(STALE)
                folders.remove(name)
            elif strict:
                yield path,path.lstat()
        for name in names:
            path=parent/name
            try:
                info=path.lstat()
                if stat.S_ISREG(info.st_mode) and not getattr(info,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    yield path,info
                elif strict:raise ValueError(STALE)
            except OSError:
                if strict:raise


def scan(service, *, details=False):
    reports=[]
    choices=[]
    for profile in copies.PROFILES:
        base=service.archive.root/profile
        if not _plain(base,stat.S_ISDIR) or base.is_mount():
            continue
        state=('protected' if not allowed(base,service.backups) else
               'capturing' if service.captures else copies.usage(base))
        idle=state=='idle'
        hosts=bucket_hosts(base) if details else {}
        directories=Counter()
        sites=Counter()
        groups=defaultdict(list)
        total=0
        for path,info in entries(base):
            parts=path.relative_to(base).parts
            kind=category(parts)
            if details:
                if parts[0]=='Default' and len(parts)>2:
                    label='/'.join(parts[:3] if kind=='offline' else parts[:2])
                elif parts[0]=='Default':
                    label='Default/*'
                else:
                    label=parts[0] if len(parts)>1 else './*'
                directories[kind,label]+=info.st_size
                host=site(parts,hosts)
                if host:sites[host]+=info.st_size
                total+=info.st_size
            if idle and kind in ('cache','packages','models','offline'):
                groups[kind].append(path)
        for kind,paths in groups.items():
            choices.append(('browser_'+kind,profile,paths))
        if details:
            reports.append(dict(profile=profile,idle=idle,state=state,bytes=total,sites=sites.most_common(),
                                directories=[[kind,name,size] for (kind,name),size in directories.most_common()]))
    return reports,choices


def settings(root,key='limit'):
    path=root/'browser-storage.json'
    try:
        if not _plain(path,stat.S_ISREG):return 0 if os.path.lexists(path) else (DEFAULT_LIMIT if key=='limit' else 0)
        limit=json.loads(path.read_text(encoding='utf-8'))[key]
        if type(limit) is int and limit in LIMITS:return limit
    except (OSError,TypeError,ValueError,KeyError):pass
    return 0


def configure(root,limit,offline_limit):
    if any(type(n) is not int or n not in LIMITS for n in (limit,offline_limit)):raise ValueError('无效的请求')
    with tempfile.NamedTemporaryFile(dir=root,delete=False,mode='w',encoding='utf-8') as stream:
        json.dump({'limit':limit,'offline_limit':offline_limit},stream)
    tmp=Path(stream.name)
    try:tmp.replace(root/'browser-storage.json')
    finally:tmp.unlink(missing_ok=True)
    return {'limit':limit,'offline_limit':offline_limit}


def recognized(base):
    return any(_plain(base/name,stat.S_ISREG) for name in ('Local State','.reader-start.lock','.reader-session.json'))


def reset_key(base):
    if not recognized(base):
        return None
    values=[('',copies.identity(base.lstat()))]
    for path,info in entries(base,strict=True):
        values.append((str(path.relative_to(base)),copies.identity(info)))
    return hashlib.sha256(json.dumps(sorted(values)).encode()).hexdigest()


def reset(service,profile,expected):
    if not isinstance(profile,str) or profile not in copies.PROFILES or not expected:raise ValueError(STALE)
    base=service.archive.root/profile
    if service.captures or not allowed(base,service.backups) or not copies.idle(base):
        raise ValueError(BUSY)
    if reset_key(base)!=expected or not copies.idle(base):
        raise ValueError(STALE)
    # Detach atomically before removal. Never follow a newly created profile.
    detached=base.with_name('.reset-'+uuid.uuid4().hex)
    base.rename(detached)
    try:
        shutil.rmtree(detached)
    except OSError:
        if not os.path.lexists(base):detached.rename(base)
        raise


def maintain(service):
    """Apply independent budgets. Offline storage is never automatically cleared by default."""
    root=service.archive.root
    limits={key:settings(root,key)*MIB for key in ('limit','offline_limit')}
    if not any(limits.values()) or service.captures or service.stopping:return 0
    removed=0
    for name in copies.PROFILES:
        base=root/name
        if not allowed(base,service.backups) or not recognized(base) or not copies.idle(base):continue
        for key,limit in limits.items():
            if not limit:continue
            folders=[OFFLINE] if key=='offline_limit' else [*copies.CACHE_DIRS,*((p,) for p in PACKAGES)]
            removed+=_trim(service,base,key,limit,folders)
    return removed


def _trim(service,base,key,limit,folders):
    removed=0
    groups={}
    for parts in folders:
        folder=base
        for part in parts:
            folder=folder/part
            if not _plain(folder,stat.S_ISDIR) or folder.is_mount():break
        else:
            # CacheStorage indexes and payloads form one unit. Skip incomplete trees.
            try:group=[(p,i) for p,i in entries(folder,strict=True) if stat.S_ISREG(i.st_mode)]
            except (ValueError,OSError):continue
            if group:groups[parts]=group
    size=sum(info.st_size for group in groups.values() for _,info in group)
    if size<=limit:return 0
    for group in sorted(groups.values(),key=lambda g:max(info.st_mtime for _,info in g)):
        if size<=limit:break
        with service.lock,service.backups.lock:
            if (service.captures or service.stopping or not allowed(base,service.backups)
                    or not copies.idle(base) or settings(service.archive.root,key)*MIB!=limit):break
            for path,info in group:
                if (path.resolve()!=base.resolve()/path.relative_to(base)
                        or copies.identity(path.lstat())!=copies.identity(info)):
                    raise ValueError(STALE)
            if not copies.idle(base):break
            for path,info in group:
                if copies.identity(path.lstat())!=copies.identity(info):raise ValueError(STALE)
                path.unlink()
                size-=info.st_size
                removed+=info.st_size
    return removed
