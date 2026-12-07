"""Merge exported knowledge backups; never extract arbitrary ZIP paths."""
import hashlib
import io
import json
import re
import stat
import uuid
import zipfile
import tempfile,shutil
from pathlib import Path
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from .notes import image_bytes,MAX_IMAGE,MAX_IMAGES
from . import additions,bundles,links,pdf_reading,attachment_order

MAX_BACKUP = 8 * 1024**3
MAX_EXPANDED = 16 * 1024**3


def import_backup(archive,data):
    with tempfile.TemporaryDirectory(prefix='stellar-import-') as temp:return _import_backup(archive,data,Path(temp))

def _import_backup(archive, data,stage):
    size=data.stat().st_size if isinstance(data,Path) else len(data)
    if size > MAX_BACKUP:
        raise ValueError('备份不能超过 8 GB')
    try:
        z = zipfile.ZipFile(data if isinstance(data,Path) else io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError('请选择知识秘书导出的 ZIP 备份') from exc
    with z:
        infos = z.infolist()
        if len(infos) > 10002 or sum(i.file_size for i in infos) > MAX_EXPANDED:
            raise ValueError('备份展开后过大或文件数量过多')
        names = set()
        for info in infos:
            path = PurePosixPath(info.filename)
            if (path.is_absolute() or '..' in path.parts or '\\' in info.filename
                    or info.filename in names or stat.S_ISLNK(info.external_attr >> 16)
                    or info.flag_bits & 1):
                raise ValueError('备份包含无效路径、重复文件或不支持的文件类型')
            names.add(info.filename)
        if 'archive.json' not in names or z.getinfo('archive.json').file_size > 64 * 1024 * 1024:
            raise ValueError('备份缺少有效的 archive.json')
        try:
            records = json.loads(z.read('archive.json'))
        except (ValueError, UnicodeError) as exc:
            raise ValueError('备份资料清单无法读取') from exc
        if not isinstance(records, list) or len(records) > 10000:
            raise ValueError('备份资料清单格式无效')
        def payload(name):
            target=stage/(str(len(list(stage.iterdir()))))
            with z.open(name) as src,target.open('wb') as dst:shutil.copyfileobj(src,dst,1024*1024)
            return target
        prepared = []
        for item in records:
            if not isinstance(item, dict) or not re.fullmatch(r'[a-f0-9]{32}', str(item.get('id', ''))):
                raise ValueError('备份中存在无效的资料编号')
            for field in ('title', 'text', 'url', 'filename', 'summary', 'category', 'error', 'state', 'created', 'updated','note','vision_text','user_context'):
                if not isinstance(item.get(field, ''), str):
                    raise ValueError('备份中存在无效的资料字段')
            if len(item.get('text', '')) > 2_000_000:
                raise ValueError('备份单条正文超过 200 万字符')
            if len(item.get('user_context',''))>20000:raise ValueError('链接说明不能超过 20000 个字符')
            for flag in ('favorite','pinned','company_data'):
                if type(item.get(flag,False)) not in (bool,int) or item.get(flag,False) not in (0,1):raise ValueError('备份中的收藏或置顶格式无效')
            for field in ('last_viewed','trashed_at'):
                value=item.get(field,'')
                if not isinstance(value,str) or len(value)>80:raise ValueError('备份中的资料时间无效')
                if value:
                    try:datetime.fromisoformat(value)
                    except ValueError:raise ValueError('备份中的资料时间无效')
            tags = item.get('tags', [])
            if not isinstance(tags, list) or len(tags) > 100 or any(not isinstance(t, str) for t in tags):
                raise ValueError('备份中的标签格式无效')
            if item.get('tags_manual',0) not in (0,1):raise ValueError('备份中的标签格式无效')
            filename = item.get('filename', '')
            if filename and (PurePosixPath(filename).name != filename or '\\' in filename or filename in ('.', '..')):
                raise ValueError('备份中的原文件名无效')
            url = item.get('url', '')
            if not url and not filename and item.get('kind', 'note') == 'note':
                url = links.bookmark_url(item.get('text', ''))
                if url:
                    item['url'] = url
            item['custom_url'] = links.custom_url(item.get('custom_url', ''))
            parsed = urlsplit(url)
            if url and (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password):
                raise ValueError('备份包含无效的资料链接')
            original = 'files/' + item['id'] if filename else None
            if original and (original not in names or z.getinfo(original).is_dir()):
                raise ValueError('备份缺少资料原文件，未导入任何内容')
            # Read every original before mutation so corrupt ZIP entries fail atomically.
            content = payload(original) if original else None
            url, text = item.get('url', ''), item.get('text', '')
            if content is not None:
                with content.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            else:
                digest=hashlib.sha256((url or text).encode()).hexdigest()
                from .note_dates import MARKER,dated_digest
                context=item.get('user_context','').split('\n',2)
                if not url and len(context)==3 and context[0]==MARKER:
                    candidate=dated_digest(text,context[2])
                    if item.get('digest')==candidate:digest=candidate
            if len(item.get('note',''))>20000:raise ValueError('速记文字不能超过 20000 个字符。')
            note_images=item.get('note_images',[])
            if not isinstance(note_images,list) or len(note_images)>MAX_IMAGES:raise ValueError('备份中的速记图片无效')
            attachments=[];seen_images=set()
            for image in note_images:
                if not isinstance(image,dict) or not re.fullmatch('[a-f0-9]{32}',str(image.get('id',''))) or image['id'] in seen_images or not isinstance(image.get('name'),str):raise ValueError('备份中的速记图片无效')
                seen_images.add(image['id']);name='files/'+image['id']
                if name not in names or z.getinfo(name).file_size>MAX_IMAGE:raise ValueError('备份缺少速记图片或图片过大')
                image_data=z.read(name);media=image_bytes(image_data)
                attachments.append((image['name'][:180],media,image_data))
            links.records(item.get('group_links',[]))
            item['attachment_order']=attachment_order.records(item.get('attachment_order',[]))
            item['pdf_reads']=pdf_reading.records(item.get('pdf_reads',{}))
            batches=additions.records(item.get('additions',[]));batch_files=[]
            for batch in batches:
                name='files/'+batch['id']
                if name not in names or z.getinfo(name).file_size>bundles.MAX_BYTES:raise ValueError('备份缺少追加资料或文件过大')
                raw=payload(name);bundles.metadata(raw);batch_files.append(raw)
            if not isinstance(item.get('base_summary',item.get('summary','')),str):raise ValueError('备份摘要字段无效')
            prepared.append((item, content, digest,attachments,batches,batch_files))
        imported = skipped = 0
        created_files = []
        try:
            with archive.lock, archive.db() as db:
                db.execute('BEGIN IMMEDIATE')
                for item, content, digest,attachments,batches,batch_files in prepared:
                    url = item.get('url', '')
                    trash=item.get('trashed_at','')
                    company_data = bool(item.get('company_data', bool(url)))
                    existing=db.execute("SELECT id FROM items WHERE trashed_at=? AND (digest=? OR (url=? AND ?!=''))",
                                        (trash,digest,url,url)).fetchone()
                    if not existing and url:
                        existing=db.execute("SELECT id FROM items WHERE trashed_at=? AND kind='note' AND url='' AND bookmark_url(text)=?",(trash,url)).fetchone()
                    if existing:
                        if company_data:
                            db.execute('UPDATE items SET company_data=1 WHERE id=? AND company_data=0', (existing['id'],))
                        skipped += 1
                        continue
                    item_id = uuid.uuid4().hex
                    filename, text, summary = item.get('filename', ''), item.get('text', ''), item.get('base_summary',item.get('summary', ''))
                    if content is not None:
                        path = archive.root/'files'/item_id
                        with path.open('xb') as f:
                            created_files.append(path)
                            with content.open('rb') as src:shutil.copyfileobj(src,f,1024*1024)
                    note_images=[]
                    for name,media,image_data in attachments:
                        image_id=uuid.uuid4().hex;path=archive.root/'files'/image_id
                        with path.open('xb') as stream:created_files.append(path);stream.write(image_data)
                        note_images.append({'id':image_id,'name':name,'media':media})
                    now = datetime.now(timezone.utc).isoformat()
                    batch_map={}
                    for batch,raw in zip(batches,batch_files):
                        old_batch=batch['id'];batch['id']=uuid.uuid4().hex;batch_map[old_batch]=batch['id'];path=archive.root/'files'/batch['id']
                        with path.open('xb') as stream:
                            created_files.append(path)
                            with raw.open('rb') as src:shutil.copyfileobj(src,stream,1024*1024)
                        if batch['state']=='processing':batch.update(state='error',error='上次追加整理被中断，可重新生成补充摘要')
                    state = item.get('state', 'pending')
                    error = item.get('error', '')
                    if state in ('pending', 'processing') and not filename and url and links.bookmark_url(text) == url:
                        state = 'ready' if summary else 'saved'
                        error = ''
                    elif state in ('opening_browser','queued_capture','waiting_login','confirming_login','waiting_browser_close','reading'):
                        state='ready' if summary else ('saved' if text.strip() else 'needs_content')
                    elif state not in ('ready', 'pending', 'error', 'needs_content', 'saved'):
                        state = 'ready' if summary else ('pending' if text.strip() else 'needs_content')
                    kind='file' if filename else ('link' if url else 'note')
                    if url and item.get('kind')=='link':kind='link'
                    db.execute('''INSERT INTO items(id,title,kind,url,filename,digest,text,summary,tags,category,state,error,created,updated,tags_manual,note,note_images,note_version)
                                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                               (item_id, item.get('title') or filename or url or '未命名资料',
                                kind, url, filename, digest,
                                text, summary, json.dumps(item.get('tags', []), ensure_ascii=False),
                                item.get('category') or '未分类', state, error,
                                item.get('created') or now, item.get('updated') or now,int(item.get('tags_manual',0)),item.get('note',''),json.dumps(note_images,ensure_ascii=False),0))
                    db.execute('UPDATE items SET vision_text=?,user_context=? WHERE id=?',(item.get('vision_text','')[:60000],item.get('user_context','')[:20000],item_id))
                    db.execute('UPDATE items SET additions=?,group_links=? WHERE id=?',(json.dumps(batches,ensure_ascii=False),json.dumps(item.get('group_links',[]),ensure_ascii=False),item_id))
                    db.execute('UPDATE items SET favorite=?,pinned=?,last_viewed=?,trashed_at=? WHERE id=?',(int(item.get('favorite',False)),int(item.get('pinned',False)),item.get('last_viewed',''),item.get('trashed_at',''),item_id))
                    db.execute('UPDATE items SET company_data=?,custom_url=? WHERE id=?',(int(company_data),item['custom_url'],item_id))
                    selected={((batch_map.get(token.split(':')[0],token.split(':')[0]))+':'+token.split(':')[1]):entry for token,entry in item.get('pdf_reads',{}).items()}
                    db.execute('UPDATE items SET pdf_reads=? WHERE id=?',(json.dumps(selected,ensure_ascii=False),item_id))
                    db.execute('UPDATE items SET attachment_order=? WHERE id=?',(json.dumps(attachment_order.remap(item['attachment_order'],batch_map)),item_id))
                    archive._index(db, item_id, text)
                    imported += 1
        except BaseException:
            for path in created_files:
                path.unlink(missing_ok=True)
            raise
    return {'imported': imported, 'skipped': skipped, 'total': len(prepared)}
