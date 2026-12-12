"""Optional loopback-only Ollama embeddings and an incremental SQLite vector cache."""
import array
import hashlib
import heapq
import ipaddress
import json
import math
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

DEFAULT={'enabled':False,'base_url':'http://127.0.0.1:11434','model':'bge-m3','min_score':0.45}
KEY='semantic_search'

PASSAGES="""WITH semantic_passages AS (
    SELECT id,item_id,position,text,origin FROM chunks
    UNION ALL SELECT -id,item_id,-2,text,'{}' FROM semantic_summaries
) """


def initialize(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS semantic_vectors(
        chunk_id INTEGER PRIMARY KEY, signature TEXT NOT NULL, digest TEXT NOT NULL,
        dimensions INTEGER NOT NULL, vector BLOB NOT NULL);
        CREATE TRIGGER IF NOT EXISTS semantic_chunk_deleted AFTER DELETE ON chunks BEGIN
            DELETE FROM semantic_vectors WHERE chunk_id=OLD.id;
        END;
        CREATE TRIGGER IF NOT EXISTS semantic_chunk_changed AFTER UPDATE ON chunks BEGIN
            DELETE FROM semantic_vectors WHERE chunk_id=OLD.id;
        END;
        CREATE TRIGGER IF NOT EXISTS semantic_title_changed AFTER UPDATE OF title ON items BEGIN
            DELETE FROM semantic_vectors WHERE chunk_id IN (SELECT id FROM chunks WHERE item_id=NEW.id);
        END;''')

    # Negative passage IDs keep summary vectors separate from original chunk IDs.
    fresh=not db.execute("SELECT 1 FROM sqlite_master WHERE name='semantic_summaries'").fetchone()
    db.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS semantic_summaries(id INTEGER PRIMARY KEY,item_id TEXT NOT NULL,text TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS semantic_summary_item ON semantic_summaries(item_id);
        CREATE TABLE IF NOT EXISTS semantic_pending(item_id TEXT PRIMARY KEY);
        CREATE TRIGGER IF NOT EXISTS semantic_summary_deleted AFTER DELETE ON semantic_summaries BEGIN
          DELETE FROM semantic_vectors WHERE chunk_id=-OLD.id;
        END;
        CREATE TRIGGER IF NOT EXISTS semantic_new_summary AFTER INSERT ON items WHEN NEW.summary!='' BEGIN
          INSERT OR IGNORE INTO semantic_pending VALUES(NEW.id);
        END;
        CREATE TRIGGER IF NOT EXISTS semantic_changed_summary AFTER UPDATE OF title,summary,additions ON items BEGIN
          DELETE FROM semantic_summaries WHERE item_id=NEW.id;
          INSERT OR IGNORE INTO semantic_pending VALUES(NEW.id);
        END;
        CREATE TRIGGER IF NOT EXISTS semantic_removed_summary AFTER DELETE ON items BEGIN
          DELETE FROM semantic_summaries WHERE item_id=OLD.id;
          DELETE FROM semantic_pending WHERE item_id=OLD.id;
        END;
    """)
    # Commit schema and initial queue together. Older interrupted source builds
    # may already have the summary table but no initial queue.
    marker='semantic_summary_backfill_v1'
    if fresh or not db.execute('SELECT 1 FROM settings WHERE key=?',(marker,)).fetchone():
        db.execute("""INSERT OR IGNORE INTO semantic_pending SELECT id FROM items
                      WHERE (summary!='' OR additions!='[]') AND NOT EXISTS
                      (SELECT 1 FROM semantic_summaries s WHERE s.item_id=items.id)""")
        db.execute('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)',(marker,'1'))
    db.commit()


def normalize(body):
    if not isinstance(body,dict):raise ValueError('语义检索设置格式无效')
    value={key:body.get(key,default) for key,default in DEFAULT.items()}
    if type(value['enabled']) is not bool:raise ValueError('语义检索设置格式无效')
    url=value['base_url']
    if not isinstance(url,str) or len(url)>200:raise ValueError('语义服务地址仅支持本机回环地址')
    try:
        parsed=urlsplit(url.strip())
        host=parsed.hostname
        # Use numeric loopback addresses, so a DNS name cannot route library text elsewhere.
        if host=='localhost':host='127.0.0.1'
        if parsed.scheme not in ('http','https') or not ipaddress.ip_address(host).is_loopback or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('','/'):
            raise ValueError()
        port=parsed.port
        if port is not None and port<1:raise ValueError()
        authority=('['+host+']' if ':' in host else host)+((':'+str(port)) if port else '')
    except (ValueError,TypeError):raise ValueError('语义服务地址仅支持本机回环地址') from None
    value['base_url']=parsed.scheme+'://'+authority
    if not isinstance(value['model'],str) or not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,150}',value['model']):raise ValueError('请填写本机嵌入模型名称')
    if type(value['min_score']) not in (int,float) or not math.isfinite(value['min_score']) or not 0<=value['min_score']<=1:raise ValueError('语义相似度阈值需在 0 到 1 之间')
    return value


def config(archive):
    with archive.db() as db:row=db.execute('SELECT value FROM settings WHERE key=?',(KEY,)).fetchone()
    try:return normalize(json.loads(row[0])) if row else dict(DEFAULT)
    except (ValueError,TypeError):return dict(DEFAULT)


def signature(value):
    return hashlib.sha256((value['base_url']+'\n'+value['model']+'\nfloat32-v1').encode()).hexdigest()


def text(row):return row['title']+'\n'+row['text']
def digest(row):return hashlib.sha256(text(row).encode()).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def unit(vector):
    if not isinstance(vector,list) or not 1<=len(vector)<=8192 or any(type(v) not in (int,float) or not -sys.float_info.max<=v<=sys.float_info.max for v in vector):raise ValueError('嵌入模型返回了无效向量')
    scale=max(map(abs,vector))
    if not scale:raise ValueError('嵌入模型返回了无效向量')
    scaled=[v/scale for v in vector]
    norm=math.hypot(*scaled)
    return [v/norm for v in scaled]


class _ContextLimit(RuntimeError):
    pass


def _embed_request(value,inputs,opener,timeout):
    payload=json.dumps({'model':value['model'],'input':inputs,'truncate':False},ensure_ascii=False).encode()
    request=urllib.request.Request(value['base_url']+'/api/embed',data=payload,headers={'Content-Type':'application/json'})
    try:
        with opener.open(request,timeout=timeout) as response:raw=response.read(8_000_001)
        if len(raw)>8_000_000:raise ValueError('嵌入模型返回内容过大')
        result=json.loads(raw);vectors=result.get('embeddings')
        if not isinstance(vectors,list) or len(vectors)!=len(inputs):raise ValueError('嵌入模型返回的向量数量不正确')
        vectors=[unit(vector) for vector in vectors]
        if len({len(v) for v in vectors})!=1:raise ValueError('嵌入模型返回的向量维度不一致')
        return vectors
    except urllib.error.HTTPError as exc:
        with exc:
            message=exc.read(4096).decode('utf-8','replace').lower()
        if exc.code in (400,413,500) and 'context length' in message and 'exceed' in message:
            raise _ContextLimit('输入超过本机嵌入模型的上下文长度') from None
        raise RuntimeError('本机嵌入服务请求失败，请确认模型已下载且支持嵌入（HTTP '+str(exc.code)+'）') from None
    except (urllib.error.URLError,OSError,TimeoutError):
        raise RuntimeError('无法连接本机嵌入服务，请启动 Ollama 并检查地址') from None
    except (KeyError,TypeError,AttributeError,json.JSONDecodeError):
        raise ValueError('嵌入模型返回了无效向量') from None


def embed(value,inputs,timeout=15):
    value=normalize(value)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    deadline=time.monotonic()+timeout

    def request(batch):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise RuntimeError('本机嵌入服务请求超时')
        try:
            return _embed_request(value,batch,opener,remaining)
        except _ContextLimit:
            if len(batch)==1 and len(batch[0])<2:raise
        if len(batch)>1:
            middle=len(batch)//2
            vectors=request(batch[:middle])+request(batch[middle:])
            if len({len(v) for v in vectors})!=1:raise ValueError('嵌入模型返回的向量维度不一致')
            return vectors

        # Keep both parts of the passage, including evidence near its end.
        passage=batch[0]
        middle=len(passage)//2
        left,right=request([passage[:middle],passage[middle:]])
        return [unit([a*middle+b*(len(passage)-middle) for a,b in zip(left,right)])]

    return request(inputs)


class SemanticIndex:
    def __init__(self,archive):
        self.archive=archive;self.stop=threading.Event();self.wake=threading.Event()
        self.lock=threading.RLock();self.thread=None;self.error='';self.building=False;self.generation=0
        self.start()

    def start(self):
        with self.lock:
            if config(self.archive)['enabled'] and self.thread is None and not self.stop.is_set():
                self.thread=threading.Thread(target=self._worker,name='semantic-index',daemon=True);self.thread.start()
        self.wake.set()

    def library_restored(self):
        with self.lock:
            self.generation+=1
            self.error=''
        self.start()

    def close(self):
        self.stop.set();self.wake.set()
        if self.thread:self.thread.join(timeout=1)

    def save(self,body,rebuild=False):
        value=normalize(body)
        with self.archive.lock,self.lock,self.archive.db() as db:
            previous=config(self.archive)
            if rebuild or signature(previous)!=signature(value):db.execute('DELETE FROM semantic_vectors')
            db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(KEY,json.dumps(value)))
            self.error='';self.generation+=1
        self.start()
        return self.status()

    def status(self):
        value=config(self.archive);sig=signature(value)
        with self.archive.db() as db:
            db.execute('BEGIN')
            total=db.execute(PASSAGES+"SELECT count(*) FROM semantic_passages c JOIN items i ON i.id=c.item_id WHERE i.trashed_at=''").fetchone()[0]
            pending=db.execute("SELECT count(*) FROM semantic_pending p JOIN items i ON i.id=p.item_id WHERE i.trashed_at=''").fetchone()[0]
            indexed=db.execute(PASSAGES+"SELECT count(*) FROM semantic_vectors v JOIN semantic_passages c ON c.id=v.chunk_id JOIN items i ON i.id=c.item_id WHERE v.signature=? AND i.trashed_at=''",(sig,)).fetchone()[0]
        with self.lock:return dict(config=value,total=total,indexed=indexed,pending=pending,building=self.building,error=self.error)

    def build_batch(self):
        with self.lock:
            value=config(self.archive)
            generation=self.generation
        if not value['enabled'] or self.stop.is_set():return 0
        sig=signature(value)
        from . import additions
        with self.archive.lock,self.archive.db() as db:
            pending=db.execute("""SELECT i.id,i.summary,i.additions FROM semantic_pending p JOIN items i ON i.id=p.item_id
                                  WHERE i.trashed_at='' LIMIT 16""").fetchall()
            for item in pending:
                summary=additions.combined_summary(item['summary'],additions.records(item['additions']))
                db.executemany('INSERT INTO semantic_summaries(item_id,text) VALUES (?,?)',
                               ((item['id'],summary[n:n+1200]) for n in range(0,len(summary),1000)))
                db.execute('DELETE FROM semantic_pending WHERE item_id=?',(item['id'],))
        with self.archive.db() as db:
            rows=[dict(row) for row in db.execute(PASSAGES+"""SELECT c.*,i.title FROM semantic_passages c JOIN items i ON i.id=c.item_id
                LEFT JOIN semantic_vectors v ON v.chunk_id=c.id AND v.signature=?
                WHERE i.trashed_at='' AND v.chunk_id IS NULL ORDER BY c.id LIMIT 16""",(sig,))]
        if not rows:
            # A full batch of empty summaries can leave more records queued.
            if len(pending)==16:self.wake.set()
            return 0
        vectors=embed(value,[text(row) for row in rows],timeout=30)
        if self.stop.is_set():return 0
        written=0
        with self.archive.lock,self.lock,self.archive.db() as db:
            current=config(self.archive)
            if not current['enabled'] or signature(current)!=sig or generation!=self.generation:return 0
            previous=db.execute('SELECT dimensions FROM semantic_vectors WHERE signature=? LIMIT 1',(sig,)).fetchone()
            if previous and previous[0]!=len(vectors[0]):raise ValueError('嵌入模型维度已变化，请重建语义索引')
            for row,vector in zip(rows,vectors):
                source_table='semantic_summaries' if row['id']<0 else 'chunks'
                latest=db.execute("SELECT c.text,i.title,i.trashed_at FROM "+source_table+" c JOIN items i ON i.id=c.item_id WHERE c.id=?",(abs(row['id']),)).fetchone()
                if latest is None or latest['trashed_at'] or digest(latest)!=digest(row):continue
                blob=array.array('f',vector)
                if sys.byteorder!='little':blob.byteswap()
                db.execute('INSERT OR REPLACE INTO semantic_vectors VALUES (?,?,?,?,?)',(row['id'],sig,digest(row),len(vector),blob.tobytes()));written+=1
        return written

    def _worker(self):
        while not self.stop.is_set():
            try:
                with self.lock:
                    generation=self.generation
                    self.building=config(self.archive)['enabled']
                count=self.build_batch()
                with self.lock:
                    if generation==self.generation:self.error=''
            except Exception as exc:
                count=0
                with self.lock:
                    if generation==self.generation:self.error=str(exc)
            finally:
                with self.lock:self.building=False
            if count:continue
            self.wake.wait(5 if not self.error else 30);self.wake.clear()

    def search(self,queries,limit=8,*,library_filter=None,sort=''):
        with self.lock:
            value=config(self.archive)
            generation=self.generation
        if not value['enabled']:return []
        self.start();sig=signature(value)
        with self.archive.db() as db:
            available=db.execute('SELECT 1 FROM semantic_vectors WHERE signature=? LIMIT 1',(sig,)).fetchone()
        if not available:return []
        try:
            query_vectors=embed(value,queries[:4],timeout=8)
        except (ValueError,RuntimeError):
            with self.lock:
                if generation!=self.generation:return []
            raise
        candidates={}
        date_field={'created':'created','updated':'revision','viewed':'last_viewed'}.get(sort)
        with self.archive.db() as db:
            clause=" AND c.position!=-2"
            params=[sig]
            if library_filter is not None:
                conditions,arguments=library_filter
                clause=' AND i.id IN (SELECT id FROM items WHERE '+conditions+')'
                params.extend(arguments)
            for row in db.execute(PASSAGES+"""SELECT c.*,i.title,i.url,i.filename,i.updated AS revision,i.created,i.last_viewed,v.vector,v.dimensions,v.digest FROM semantic_vectors v
                JOIN semantic_passages c ON c.id=v.chunk_id JOIN items i ON i.id=c.item_id
                WHERE v.signature=? AND i.trashed_at=''"""+clause,params):
                if digest(row)!=row['digest']:continue
                vector=array.array('f');vector.frombytes(row['vector'])
                if sys.byteorder!='little':vector.byteswap()
                if len(vector)!=row['dimensions'] or any(not math.isfinite(v) for v in vector):continue
                scores=[sum(a*b for a,b in zip(vector,q)) for q in query_vectors if len(q)==len(vector)]
                if not scores:raise ValueError('嵌入模型维度已变化，请重建语义索引')
                score=max(scores)
                if score>=value['min_score']:
                    hit={key:row[key] for key in ('id','item_id','position','text','origin','title','url','filename','revision','created')}
                    if library_filter is not None:hit['last_viewed']=row['last_viewed']
                    hit['origin']=json.loads(hit['origin']);hit['semantic_score']=score
                    origin=hit['origin']
                    key=hit['item_id'] if library_filter is not None else (hit['item_id'],origin.get('batch_id'),origin.get('attachment_id'),origin.get('page'))
                    rank=(score,)
                    if library_filter is not None:
                        rank=(row[date_field],row['created'],score) if date_field else (score,row['created'])
                        rank+=(hit['item_id'],bool(hit['text'].strip()),bool(origin.get('page')))
                    candidate=(rank,hit['id'],hit)
                    if key not in candidates or candidate[:2]>candidates[key][:2]:candidates[key]=candidate
        current=config(self.archive)
        if not current['enabled'] or signature(current)!=sig:return []
        with self.lock:
            if generation!=self.generation:return []
        return [hit for _,_,hit in heapq.nlargest(limit,candidates.values())]


def neighbors(archive, item_id):
    """Reuse the first indexed summary or opening passage, without embedding a new query."""
    value = config(archive)
    if not value['enabled']:
        return {}
    vectors = {}
    with archive.db() as db:
        rows = db.execute(PASSAGES + """SELECT c.item_id,c.text,i.title,v.digest,v.vector,v.dimensions
            FROM semantic_passages c JOIN items i ON i.id=c.item_id
            JOIN semantic_vectors v ON v.chunk_id=c.id
            WHERE i.trashed_at='' AND v.signature=? AND c.position IN (-2,0)
            ORDER BY c.position,abs(c.id)""", (signature(value),))
        for row in rows:
            if row['item_id'] in vectors or digest(row) != row['digest']:
                continue
            if len(row['vector']) != 4 * row['dimensions']:
                continue
            vector = array.array('f', row['vector'])
            if sys.byteorder != 'little':
                vector.byteswap()
            vectors[row['item_id']] = vector
    source = vectors.pop(item_id, None)
    if not source:
        return {}
    scores = {}
    for key, vector in vectors.items():
        if len(vector) == len(source):
            score = sum(a*b for a, b in zip(source, vector))
            if math.isfinite(score) and score >= max(.7, value['min_score']):
                scores[key] = score
    return scores
