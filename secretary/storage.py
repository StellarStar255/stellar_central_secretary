"""Read-only accounting and explicit, expiring cleanup plans for managed files."""
import hashlib,json,logging,os,re,shutil,stat,threading,time,uuid
from collections import Counter
from pathlib import Path
from . import backup_index, backup_workspace, snapshot_objects, storage_copies, browser_storage
from .backup_index import directory_key

KINDS=('originals','backups','deleted_attachments','uploads','working_files','video_cache','database','browser_cache','browser_data','other')
def linked(path):
    try:
        if os.name=='nt':return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return path.is_symlink()
    except OSError:return True

def files(root,seen_directories=None):
    if linked(root):return []
    if root.is_file():return [] if root.is_symlink() else [root]
    result=[]
    for directory,folders,names in os.walk(root,followlinks=False):
        if seen_directories is not None:
            key=directory_key(Path(directory))
            if key in seen_directories:
                folders.clear()
                continue
            seen_directories.add(key)
        folders[:]=[name for name in folders if not linked(Path(directory)/name)]
        for name in names:
            path=Path(directory)/name
            if not linked(path) and path.is_file():result.append(path)
    return result

def fingerprint(paths,verified=None):
    values=[]
    for path in paths:
        if path.is_symlink():raise ValueError('文件已变化，请重新预览清理内容')
        current=storage_copies.identity(path.lstat())
        if verified is not None and current!=verified:raise OSError('文件已变化，请重新预览清理内容')
        values.append((str(path),current))
    return hashlib.sha256(json.dumps(sorted(values)).encode()).hexdigest()

class Storage:
    def __init__(self,service):self.service=service;self.lock=threading.RLock();self.plans={};self.browser_revision=0

    def revision(self):
        """Cheap change hints. Nested changes are also covered by a bounded UI TTL."""
        backups=self.service.backups
        root=self.service.archive.root
        hints=[]
        for name in ('files','uploads','open-files','video-cache','updates','archive.sqlite3',
                     'conversations.json',*storage_copies.PROFILES):
            try:
                info=(root/name).stat()
                # SQLite can commit background metadata between the status poll
                # and the scan. Same-size writes do not change storage usage.
                hints.append(info.st_size if name.startswith('archive.sqlite3') else (info.st_mtime_ns,info.st_size))
            except OSError:hints.append(None)
        return hashlib.sha256(repr((backups.binding,hints,self.browser_revision,backups.config.get('revision',0),
                                    backups.state.get('revision',0))).encode()).hexdigest()

    def _external_backup_files(self, folder):
        if folder.is_symlink():
            return
        for entry in backup_index.entries(folder):
            if self.service.backups.owns(entry):
                for path in (snapshot_objects.payload(entry),folder/(entry['id']+'.json')):
                    if not path.is_symlink() and path.is_file():
                        yield path
        owner=self.service.backups.library_id
        if owner:
            try:yield from snapshot_objects.objects(snapshot_objects.store(folder,owner))
            except (OSError,ValueError):pass
        yield from backup_workspace.library_files(folder, self.service.archive.root)

    def overview(self):
        root=self.service.archive.root.resolve();totals={key:{'bytes':0,'files':0} for key in KINDS}
        revision=self.revision()
        seen=set()
        browser_bytes=Counter()
        # Count backup directories first, including ones reachable inside the library.
        for location in [*self.service.backups.folders(),root]:
            if location.resolve().is_relative_to(root):
                managed = files(location,seen)
            else:
                managed = self._external_backup_files(location)
            for path in managed:
                try:
                    relative=path.relative_to(root) if location==root else None
                    if relative is None:kind='backups'
                    elif relative and relative.parts[0] in storage_copies.PROFILES:
                        category=browser_storage.category(relative.parts[1:])
                        kind='browser_cache' if category in ('cache','packages') else 'browser_data'
                    elif relative and relative.parts[0]=='files':kind='originals'
                    elif relative and relative.parts[0]=='uploads':kind='uploads'
                    elif relative and relative.parts[0]=='open-files':
                        parts=relative.parts
                        deleted=(len(parts)>=7 and parts[2]=='edits' and parts[4]=='history'
                                 and '-deleted-' in parts[5])
                        kind='deleted_attachments' if deleted else 'working_files'
                    elif relative and relative.parts[0]=='video-cache':kind='video_cache'
                    elif relative and relative.name.startswith('archive.sqlite3'):kind='database'
                    else:kind='other'
                    size=path.stat().st_size
                    if kind.startswith('browser_'):browser_bytes[relative.parts[0]]+=size
                    totals[kind]['bytes']+=size;totals[kind]['files']+=1
                except OSError:continue
        return {'browser_bytes':browser_bytes,'warning_bytes':browser_storage.WARNING,'groups':totals,'total_bytes':sum(value['bytes'] for kind,value in totals.items() if not kind.startswith('browser_')),'scanned_at':time.time(),'revision':revision}
    def candidates(self,profiles=None):
        service=self.service;root=service.archive.root;result=[]
        backup_folders=service.backups.folders()
        def add(kind,name,paths,directory=None,*,verified=None):
            if len(result)>=500 or not paths:return
            try:
                base=root if paths[0].is_relative_to(root) else next((folder for folder in backup_folders if paths[0].is_relative_to(folder)),None)
                if base is None or any(linked(path) or any(linked(parent) for parent in path.parents if parent==base or base in parent.parents) for path in paths):return
                item={'id':uuid.uuid4().hex,'kind':kind,'name':name,'bytes':sum(path.stat().st_size for path in paths),'files':len(paths),'paths':paths,'directory':directory,'fingerprint':fingerprint(paths,verified)}
                result.append(item)
                return item
            except OSError:return
        # Reserve the small, bounded set of profile actions before large upload queues.
        reports,choices=browser_storage.scan(service,details=profiles is not None)
        if profiles is not None:profiles.extend(reports)
        for kind,profile,paths in choices:add(kind,profile,paths)
        for meta in service.uploads.folder.glob('*.json'):
            try:
                value=json.loads(meta.read_text())
                if re.fullmatch('[a-f0-9]{32}',meta.stem) and time.time()-value.get('updated',meta.stat().st_mtime)>86400:add('uploads',str(value.get('name',''))[:300],[meta,service.uploads.path(meta.stem)])
            except (OSError,ValueError,TypeError):continue
        for meta in (root/'open-files').glob('*/edits/*/history/*-deleted-*/state/metadata.json'):
            try:
                value=json.loads(meta.read_text());directory=meta.parent.parent
                if value.get('kind')=='attachment-deletion' and re.fullmatch('[a-f0-9]{32}',str(value.get('item_id',''))):add('deleted_attachments',str(value['attachment']['name'])[:300],files(directory),directory)
            except (OSError,ValueError,KeyError):continue
        for copy,verified in storage_copies.unchanged(service.archive):
            add('unchanged',copy.name,[copy],verified=verified)
        entries=[entry for entry in service.backups.entries() if service.backups.owns(entry)]
        copies=Counter(entry['id'] for entry in entries)
        restore_protected=service.backups.restore_protected()
        protected=set()
        for folder in backup_folders:
            values=[entry for entry in entries if Path(entry['folder'])==folder]
            if values:protected.add((folder,values[0]['id']))
            verified=next((entry for entry in values if entry.get('verification',{}).get('state')=='verified'),None)
            if verified:protected.add((folder,verified['id']))
        for entry in entries:
            folder=Path(entry['folder'])
            if not entry.get('index_issue') and entry['id'] not in restore_protected and (folder,entry['id']) not in protected:
                item=add('backups',entry['created'],[snapshot_objects.payload(entry),folder/(entry['id']+'.json')])
                if item and copies[entry['id']]>1:
                    item.update(backup_folder=str(folder),current_folder=folder==service.backups.folder)
        return result
    def preview(self):
        with self.lock:
            self.plans={key:value for key,value in self.plans.items() if time.time()-value['created']<600}
            while len(self.plans)>=8:self.plans.pop(next(iter(self.plans)))
            token=uuid.uuid4().hex
            profiles=[];items=self.candidates(profiles)
            keys={}
            for report in profiles:
                profile=report['profile']
                if report['idle']:
                    try:keys[profile]=browser_storage.reset_key(self.service.archive.root/profile)
                    except (OSError,ValueError):pass
                report['resettable']=bool(keys.get(profile))
            self.plans[token]={'created':time.time(),'resets':keys,'items':{item['id']:item for item in items}}
            legacy=[{k:entry[k] for k in ('id','folder','created','size')} for entry in self.service.backups.entries()
                    if not entry.get('library_id') and not entry.get('index_issue')]
            return {'profiles':profiles,'cache_limit':browser_storage.settings(self.service.archive.root),'offline_limit':browser_storage.settings(self.service.archive.root,'offline_limit'),'legacy':legacy,'token':token,'expires_in':600,'items':[{key:value for key,value in item.items() if key not in ('paths','directory','fingerprint')} for item in items],'overview':self.overview()}
    def configure_browser(self,body):
        with self.lock:
            root=self.service.archive.root
            return browser_storage.configure(root,body.get('limit'),body.get('offline_limit',browser_storage.settings(root,'offline_limit')))

    def reset_browser(self,body):
        token=body.get('token');profile=body.get('profile')
        if (not isinstance(token,str) or not isinstance(profile,str) or body.get('confirmed') is not True
                or body.get('confirm_profile')!=profile):raise ValueError(browser_storage.STALE)
        service=self.service
        with self.lock,service.lock,service.backups.lock:
            plan=self.plans.get(token)
            if not plan or time.time()-plan['created']>=600:raise ValueError(browser_storage.STALE)
            if service.busy or service.captures or service.questions or service.stopping:
                raise ValueError('请等待当前任务结束后清理')
            browser_storage.reset(service,profile,plan['resets'].get(profile))
            self.plans.clear()
            self.browser_revision+=1
            return {'ok':True}

    def start(self):
        self.stop=threading.Event()
        def loop():
            while not self.stop.is_set():
                try:
                    with self.lock:
                        if browser_storage.maintain(self.service):
                            self.plans.clear()
                            self.browser_revision+=1
                except (OSError,ValueError):
                    logging.getLogger(__name__).warning('Browser cache cleanup deferred')
                self.stop.wait(6*3600)
        self.worker=threading.Thread(target=loop,name='browser-cache',daemon=True)
        self.worker.start()

    def close(self):
        if hasattr(self,'worker'):
            self.stop.set()
            self.worker.join()

    def clean(self,body):
        ids=body.get('ids');token=body.get('token')
        if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{32}',token) or body.get('confirmed') is not True or not isinstance(ids,list) or not ids or len(ids)>500 or len(set(map(str,ids)))!=len(ids):raise ValueError('请选择并确认具体清理项目')
        with self.lock,self.service.lock,self.service.backups.lock,self.service.uploads.lock,self.service.archive.lock:
            if self.service.busy or self.service.captures or self.service.questions:raise ValueError('请等待当前任务结束后清理')
            plan=self.plans.get(token)
            if not plan or time.time()-plan['created']>=600 or any(not isinstance(key,str) or key not in plan['items'] for key in ids):raise ValueError('清理预览已失效，请重新预览')
            chosen=[plan['items'][key] for key in ids]
            # Recompute eligibility as well as file identity before deleting anything.
            eligible={item['fingerprint'] for item in self.candidates()}
            for item in chosen:
                if item['fingerprint'] not in eligible or fingerprint(files(item['directory']) if item['directory'] else item['paths'])!=item['fingerprint']:raise ValueError('文件已变化，请重新预览清理内容')
            del self.plans[token];removed=[];failed=[]
            for item in chosen:
                try:
                    if item['kind'].startswith('browser_'):
                        base=self.service.archive.root/item['name']
                        if (not browser_storage.allowed(base,self.service.backups) or not storage_copies.idle(base)
                                or fingerprint(item['paths'])!=item['fingerprint']):
                            failed.append(item['name'])
                            continue
                    if item['kind']=='unchanged':
                        if not storage_copies.unused(item['paths'][0]) or fingerprint(item['paths'])!=item['fingerprint']:
                            failed.append(item['name'])
                            continue
                    if item['directory']:shutil.rmtree(item['directory'])
                    else:
                        # Remove backup/upload payload before metadata so a failed unlink keeps its record.
                        for path in sorted(item['paths'],key=lambda path:path.suffix=='.json'):path.unlink()
                    removed.append(item['id'])
                except OSError:failed.append(item['name'])
            for folder in {item['paths'][0].parent for item in chosen if item['kind']=='backups'}:
                snapshot_objects.collect(folder,self.service.backups.library_id)
            if removed:self.browser_revision+=1
            return {'removed':removed,'failed':failed,'overview':self.overview()}
