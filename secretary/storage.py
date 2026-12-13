"""Read-only accounting and explicit, expiring cleanup plans for managed files."""
import hashlib,json,os,re,shutil,threading,time,uuid
from collections import Counter
from pathlib import Path
from . import backup_index, backup_workspace, snapshot_objects, storage_copies
from .backup_index import directory_key

KINDS=('originals','backups','deleted_attachments','uploads','working_files','video_cache','database','browser_cache','browser_data','other')
def files(root,seen_directories=None):
    if root.is_symlink():return []
    if root.is_file():return [] if root.is_symlink() else [root]
    result=[]
    for directory,folders,names in os.walk(root,followlinks=False):
        if seen_directories is not None:
            key=directory_key(Path(directory))
            if key in seen_directories:
                folders.clear()
                continue
            seen_directories.add(key)
        folders[:]=[name for name in folders if not (Path(directory)/name).is_symlink()]
        for name in names:
            path=Path(directory)/name
            if not path.is_symlink() and path.is_file():result.append(path)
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
    def __init__(self,service):self.service=service;self.lock=threading.RLock();self.plans={}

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
        return hashlib.sha256(repr((backups.binding,hints,backups.config.get('revision',0),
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
                        kind='browser_cache' if storage_copies.cache_path(relative.parts[1:]) else 'browser_data'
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
                    totals[kind]['bytes']+=path.stat().st_size;totals[kind]['files']+=1
                except OSError:continue
        return {'groups':totals,'total_bytes':sum(value['bytes'] for value in totals.values()),'scanned_at':time.time(),'revision':revision}
    def candidates(self):
        service=self.service;root=service.archive.root;result=[]
        backup_folders=service.backups.folders()
        def add(kind,name,paths,directory=None,*,verified=None):
            if len(result)>=500 or not paths:return
            try:
                base=root if paths[0].is_relative_to(root) else next((folder for folder in backup_folders if paths[0].is_relative_to(folder)),None)
                if base is None or any(path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent==base or base in parent.parents) for path in paths):return
                item={'id':uuid.uuid4().hex,'kind':kind,'name':name,'bytes':sum(path.stat().st_size for path in paths),'files':len(paths),'paths':paths,'directory':directory,'fingerprint':fingerprint(paths,verified)}
                result.append(item)
                return item
            except OSError:return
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
        for profile in storage_copies.PROFILES:
            base=root/profile
            if base.is_symlink() or not base.is_dir() or service.captures:continue
            paths=[]
            for parts in storage_copies.CACHE_DIRS:
                cache=base.joinpath(*parts)
                if not cache.parent.is_symlink():paths.extend(files(cache))
            if paths and storage_copies.idle(base):add('browser_cache',profile,paths)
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
            token=uuid.uuid4().hex;items=self.candidates();self.plans[token]={'created':time.time(),'items':{item['id']:item for item in items}}
            legacy=[{k:entry[k] for k in ('id','folder','created','size')} for entry in self.service.backups.entries()
                    if not entry.get('library_id') and not entry.get('index_issue')]
            return {'legacy':legacy,'token':token,'expires_in':600,'items':[{key:value for key,value in item.items() if key not in ('paths','directory','fingerprint')} for item in items],'overview':self.overview()}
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
            return {'removed':removed,'failed':failed,'overview':self.overview()}
