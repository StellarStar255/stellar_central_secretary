"""Library result ranking, filters and bounded result pages."""
from datetime import datetime,timedelta,timezone
from . import attachment_editor, bundles, image_formats, media
from .note_dates import date_summary

SORTS=('', 'relevance','created','updated','viewed')
STATES=('', 'ready','pending','active','error','needs_content','saved')

def rank(item,words):
    title=item['title'].casefold()
    fields=((title,20),(' '.join(item['tags']).casefold(),10),
            (item.get('filename','').casefold(),4),(item['summary'].casefold(),2))
    score=100 if words and ' '.join(words) in title else 0
    for word in words:
        score+=sum(weight for field,weight in fields if word in field)
    return score

# One indexed document per record. Trigrams preserve substring search, including
# punctuation and paths; short one/two-character terms use SQL substring checks.
FIELDS=('title','summary','text','tags','category','note','user_context','vision_text','additions','group_links','pdf_reads','url','filename','custom_url')
# Older versions stored explicitly requested bookmarks as plain notes.
LEGACY_URL="CASE WHEN kind='note' AND url='' THEN bookmark_url(text) ELSE '' END"
DISPLAY_KIND=f"CASE WHEN ({LEGACY_URL})!='' THEN 'link' ELSE kind END"
COLUMNS=f"id,title,{DISPLAY_KIND} AS kind,CASE WHEN url='' THEN ({LEGACY_URL}) ELSE url END AS url,custom_url,filename,company_data,summary,tags,category,state,error,created,updated,last_viewed,favorite,pinned,trashed_at,length(text) AS text_length,CASE WHEN kind='note' THEN local_path_target(text) ELSE '' END AS local_path_target,note,user_context,additions,(group_links!='[]') AS has_group_links"

def document_text(*values):
    import json
    from .rich_text import searchable_text
    from . import additions,links,pdf_reading
    row=dict(zip(FIELDS,values));batches=additions.records(row['additions'])
    return '\n'.join([str(row[name] or '') for name in ('title','summary','filename','url','custom_url','category','note','user_context','vision_text')]+json.loads(row['tags'])+[searchable_text(row['text']),additions.index_text(batches),links.source(links.records(json.loads(row['group_links']))),pdf_reading.index_text(row['pdf_reads'])])

def document(*values):
    from .core import search_aliases
    content=document_text(*values)
    return (content+'\n'+search_aliases(content)).casefold()

def initialize(db):
    exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='library_search'").fetchone()
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS library_search USING fts5(content,tokenize='trigram')")
    previous_trigger=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name='library_update'").fetchone()
    db.execute('CREATE TABLE IF NOT EXISTS library_dirty(item_id TEXT PRIMARY KEY)')
    if exists and (not previous_trigger or 'custom_url' not in previous_trigger[0]):
        # A previous version could clear a URL without invalidating its indexed text.
        db.execute("""INSERT OR IGNORE INTO library_dirty SELECT id FROM items WHERE custom_url!=''
                      UNION SELECT items.id FROM library_search JOIN items ON items.rowid=library_search.rowid
                      WHERE library_search MATCH 'http' """)
    db.executescript(
        'DROP TRIGGER IF EXISTS library_insert; DROP TRIGGER IF EXISTS library_update; DROP TRIGGER IF EXISTS library_delete;'+
        'CREATE TRIGGER library_insert AFTER INSERT ON items BEGIN INSERT OR IGNORE INTO library_dirty VALUES(new.id); END;'+
        'CREATE TRIGGER library_update AFTER UPDATE OF '+','.join(FIELDS)+' ON items BEGIN INSERT OR IGNORE INTO library_dirty VALUES(new.id); END;'+
        'CREATE TRIGGER library_delete AFTER DELETE ON items BEGIN DELETE FROM library_search WHERE rowid=old.rowid; DELETE FROM library_dirty WHERE item_id=old.id; END;'+
        'CREATE INDEX IF NOT EXISTS library_created ON items(trashed_at,created DESC);')
    if not exists:db.execute('INSERT INTO library_search(rowid,content) SELECT rowid,library_document('+','.join(FIELDS)+') FROM items')
    db.execute('CREATE INDEX IF NOT EXISTS library_origin_chunks ON chunks(item_id) WHERE position=-1')
    sync(db)

def sync(db):
    # Stored triggers use only standard SQL. Older app versions can keep writing
    # after a program rollback; this version catches up before indexed queries.
    db.execute('INSERT OR REPLACE INTO library_search(rowid,content) SELECT items.rowid,library_document('+','.join('items.'+name for name in FIELDS)+') FROM items JOIN library_dirty ON library_dirty.item_id=items.id')
    db.execute('DELETE FROM library_dirty')

def decode(row):
    import json
    from . import additions
    value=dict(row);value['tags']=json.loads(value['tags']);value['favorite']=bool(value['favorite']);value['pinned']=bool(value['pinned'])
    batches=additions.records(value.pop('additions'));value['addition_count']=len(batches);value['summary']=additions.combined_summary(date_summary(value['summary'],value['user_context']) if value['kind']=='note' else value['summary'],batches)
    return value

def snippet(content,words):
    folded=content.casefold()
    hits=[offset for word in words if (offset:=folded.find(word))>=0]
    if not hits:return ''
    first=min(hits)
    if len(folded)!=len(content):
        # Case folding can expand one original character into several.
        offset=0
        for index,char in enumerate(content):
            offset+=len(char.casefold())
            if offset>first:
                first=index
                break
    start=max(0,first-65)
    return ('…' if start else '')+content[start:start+240]+('…' if len(content)>start+240 else '')

def matching_sources(db,item_id,words):
    import json
    result=[]
    seen=set()
    rows=db.execute('SELECT text,origin FROM chunks WHERE item_id=? AND position=-1 ORDER BY id',(item_id,))
    for row in rows:
        if row['origin'] in seen:continue
        excerpt=snippet(row['text'],words)
        if not excerpt:continue
        seen.add(row['origin'])
        result.append({'text':excerpt,'origin':json.loads(row['origin'])})
        if len(result)==3:break
    return result

def filter_conditions(category,kind,state,days,favorite,active_ids,tag=''):
    if str(favorite) not in ('','0','1') or state not in STATES or str(days) not in ('','0','7','30','90','365'):
        raise ValueError('无效的知识库筛选选项')
    where=["trashed_at=''"];params=[]
    for name,value in (('category',category),(DISPLAY_KIND,kind)):
        if name=='category' and value=='未分类':
            where.append("(category=? OR category='' OR category IS NULL)");params.append(value)
        elif value:where.append(name+'=?');params.append(value)
    if tag:
        where.append("EXISTS (SELECT 1 FROM json_each(items.tags) WHERE value=?)")
        params.append(tag)
    if days and int(days):where.append('created>=?');params.append((datetime.now(timezone.utc)-timedelta(days=int(days))).isoformat())
    if str(favorite)=='1':where.append('favorite=1')
    active=list(set(active_ids));active_sql=('id IN ('+','.join('?' for _ in active)+')') if active else '0'
    if state=='active':where.append('('+active_sql+" OR state IN ('processing','queued_capture','opening_browser','waiting_login','confirming_login','reading','waiting_browser_close'))");params.extend(active)
    elif state=='pending':where.append("state IN ('pending','saved') AND NOT ("+active_sql+')');params.extend(active)
    elif state:where.append('state=?');params.append(state)
    return where,params

def meaning_revision(updated,last_viewed,sort):
    return updated+'|'+last_viewed if sort=='viewed' else updated

def meaning(index,q='',category='',kind='',state='',days='',favorite='',active_ids=(),sort='',tag=''):
    if not isinstance(q,str) or not q.strip() or len(q)>1000 or sort not in SORTS:raise ValueError('无效的知识库筛选选项')
    where,params=filter_conditions(category,kind,state,days,favorite,active_ids,tag)
    status=index.status()
    if not status['config']['enabled']:return {'items':[],'notice':'请先在设置中启用本机语义检索。'}
    if not status['indexed']:
        waiting='正在等待本机语义索引，请稍后重试。' if status['total'] or status['pending'] else ''
        return {'items':[],'notice':status['error'] or waiting}
    hits=index.search([q.strip()],10,library_filter=(' AND '.join(where),params),sort=sort)
    items=[{'id':h['item_id'],'revision':meaning_revision(h['revision'],h['last_viewed'],sort),'title':h['title'],'text':h['text'].strip() or h['title'],'origin':h['origin'],
            'source':'summary' if h['position']==-2 else 'passage' if h['text'].strip() else 'title'} for h in hits]
    partial=status['pending'] or status['indexed']<status['total']
    return {'items':items,'notice':status['error'] or ('部分资料仍在建立语义索引。' if partial else '')}

def query(archive,q='',category='',kind='',state='',days='',sort='',favorite='',offset=0,limit=100,active_ids=(),meaning_ids=(),tag=''):
    if not isinstance(q,str) or len(q)>1000 or sort not in SORTS:raise ValueError('无效的知识库筛选选项')
    try:offset=int(offset);limit=int(limit)
    except (ValueError,TypeError):raise ValueError('无效的分页参数') from None
    if offset<0 or not 1<=limit<=100:raise ValueError('无效的分页参数')
    words=list(dict.fromkeys(q.casefold().split()))
    if len(words)>80:raise ValueError('搜索关键词过多')
    where,params=filter_conditions(category,kind,state,days,favorite,active_ids,tag)
    if len(meaning_ids)>10:raise ValueError('资料列表参数无效')
    facet_sql=' AND '.join(where)
    facet_params=list(params)
    long=[word for word in words if len(word)>=3]
    if words:
        clauses=[]
        if long:clauses.append('library_search MATCH ?');params.append(' AND '.join('"'+word.replace('"','""')+'"' for word in long))
        clauses.extend('instr(content,?)>0' for _ in words);params.extend(words)
        where.append('rowid IN (SELECT rowid FROM library_search WHERE '+' AND '.join(clauses)+')')
    sql=' FROM items WHERE '+' AND '.join(where)
    order='created DESC'
    if sort in ('updated','viewed'):order=('updated' if sort=='updated' else 'last_viewed')+' DESC,created DESC'
    elif q.strip() and sort in ('','relevance'):order='library_rank(title,tags,filename,summary,additions,?) DESC,created DESC'
    elif not q.strip() and sort in ('','created'):order='pinned DESC,created DESC'
    with archive.lock,archive.db() as db:
        sync(db)
        revisions={}
        if meaning_ids:
            placeholders=','.join('?' for _ in meaning_ids)
            versions=db.execute('SELECT id,updated,last_viewed FROM items WHERE '+facet_sql+
                                ' AND id IN ('+placeholders+')',facet_params+list(meaning_ids))
            revisions={ident:meaning_revision(updated,viewed,sort) for ident,updated,viewed in versions}
        total=db.execute('SELECT count(*)'+sql,params).fetchone()[0]
        rank_params=[q] if order.startswith('library_rank') else []
        rows=db.execute('SELECT '+COLUMNS+sql+' ORDER BY '+order+' LIMIT ? OFFSET ?',params+rank_params+[limit,offset]).fetchall()
        items=[decode(row) for row in rows]
        if words:
            for item in items:
                from . import additions,pdf_reading
                from .rich_text import searchable_text
                row=db.execute('SELECT text,pdf_reads,vision_text,note,additions FROM items WHERE id=?',(item['id'],)).fetchone()
                content=searchable_text(row['text'])+'\n'+pdf_reading.index_text(row['pdf_reads'])+'\n'+row['vision_text']+'\n'+row['note']+'\n'+additions.index_text(additions.records(row['additions']))
                excerpt=snippet(content,words)
                if excerpt:item['search_snippet']=excerpt
                item['source_matches']=matching_sources(db,item['id'],words)

    for item in items:
        name=item['filename']
        if not name or bundles.is_bundle(name):continue
        if name.lower().endswith('.pdf') or image_formats.is_image(name) or media.video_type(name):
            item['original_file_action']='preview'
        elif attachment_editor.can_open(name):
            item['original_file_action']='open'
    result={'items':items,'total':total,'offset':offset,'limit':limit}
    if meaning_ids:result['meaning_revisions']=revisions
    return result

def rank_values(title,tags,filename,summary,batches,q):
    import json
    from . import additions
    return rank({'title':title,'tags':json.loads(tags),'filename':filename,'summary':additions.combined_summary(summary,additions.records(batches))},list(dict.fromkeys(q.casefold().split())))

def topic_map(archive, days='', search='', *, complete=False):
    import json
    from collections import Counter
    from . import knowledge_map

    if days not in ('', '7', '30', '365'):
        raise ValueError('无效的知识库筛选选项')
    cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat() if days else ''
    terms = search.casefold().split()
    if len(search) > 300:
        raise ValueError('无效的知识库筛选选项')
    topics = {}
    with archive.db() as db:
        db.execute('BEGIN')
        state = knowledge_map.layout(db)
        saved = knowledge_map.overrides(db)
        rows = db.execute("""SELECT id,title,category,tags,updated,created,last_viewed FROM items
                             WHERE trashed_at='' ORDER BY updated DESC,created DESC,id""")
        for row in rows:
            category = row['category'] or '未分类'
            if category not in topics:
                topics[category] = dict(category=category, count=0, tags=Counter(), items=[],
                                        all_tags=Counter(), last_viewed='', created='')
            topic = topics[category]
            tags = set(filter(None, json.loads(row['tags'])))
            topic['all_tags'].update(tags)
            topic['last_viewed'] = max(topic['last_viewed'], row['last_viewed'] or '')
            topic['created'] = max(topic['created'], row['created'] or '')
            if cutoff and (row['created'] or '') < cutoff:
                continue
            if terms:
                content = ' '.join([category, row['title'], *tags]).casefold()
                if not all(term in content for term in terms):
                    continue
            topic['count'] += 1
            topic['tags'].update(tags)
            if complete:
                topic['items'].append({'title': row['title']})
            elif terms or len(topic['items']) < 5:
                topic['items'].append({key: row[key] for key in ('id', 'title', 'updated')})

    ordered = sorted((topic for topic in topics.values() if topic['count']),
                     key=lambda topic: (-topic['count'], topic['category'].casefold(), topic['category']))
    for topic in ordered:
        domain = knowledge_map.classify(topic['category'], topic.pop('all_tags'))
        topic['automatic'] = state['routes'].get(domain, domain)
        topic['override'] = saved.get(topic['category'], '')
        tags = sorted(topic['tags'].items(), key=lambda entry: (-entry[1], entry[0].casefold(), entry[0]))
        topic['tags'] = [{'name': name, 'count': count} for i, (name, count) in enumerate(tags)
                         if i < 8 or any(term in name.casefold() for term in terms)]
    return {'total': sum(topic['count'] for topic in ordered), 'topics': ordered,
            'domains': state['names'], 'revision': state['revision'], 'presets': knowledge_map.DOMAINS}


def dashboard(archive,ids,active_ids=()):
    import re
    if not isinstance(ids,list) or len(ids)>1000 or any(not isinstance(key,str) or not re.fullmatch('[a-f0-9]{32}',key) for key in ids):raise ValueError('资料列表参数无效')
    requested=list(set(ids)|set(active_ids))
    with archive.db() as db:
        total=db.execute("SELECT count(*) FROM items WHERE trashed_at=''").fetchone()[0]
        categories=[row[0] for row in db.execute("SELECT DISTINCT coalesce(nullif(category,''),'未分类') AS topic FROM items WHERE trashed_at='' ORDER BY topic")]
        recent=[row[0] for row in db.execute("SELECT id FROM items WHERE trashed_at='' ORDER BY created DESC LIMIT 30")]
        keys=list(set(recent)|set(requested))
        rows=db.execute('SELECT '+COLUMNS+" FROM items WHERE trashed_at='' AND id IN ("+','.join('?' for _ in keys)+') ORDER BY created DESC',keys).fetchall() if keys else []
        states={}
        for item in requested:
            row=db.execute('SELECT updated,trashed_at FROM items WHERE id=?',(item,)).fetchone()
            states[item]={'state':'missing'} if row is None else {'state':'trashed' if row['trashed_at'] else 'available','revision':row['updated']}
    return {'items':[decode(row) for row in rows],'total':total,'categories':categories,'source_states':states}
