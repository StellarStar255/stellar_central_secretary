"""Local topic grouping and per-library corrections."""
from collections import Counter
import json
import re

RULES = {
    '人工智能技术': r'人工智能|大模型|模型训练|机器学习|深度学习|神经网络|生成式|多模态|智能体|提示词|自然语言处理|(?<![a-z])AI(?![a-z])|GPT|LLM|transformer|machine learning',
    '经济与金融': r'经济|金融|财政|货币|资本|证券|基金|会计|投资|理财|税务|银行|贸易|股票|通胀|债券|市场行情|财务|econom|financ|invest',
    '历史与人文': r'历史|史学|古代|近代史|现代史|文明|哲学|考古|宗教|文化|人文|史$|history|philosoph',
    '社会与公共事务': r'社会|政治|法律|国际关系|政策|公共|地缘|外交|国家|军事|战争|法治|制度|时事|新闻|politic|social|policy',
    '编程与数字技术': r'软件|开发|编程|程序|代码|计算机|网络|系统|数据|算法|数据库|前端|后端|服务器|信息安全|互联网|终端|自动化|python|linux|macos|windows|(?<![a-z])ios\b|git\b|software|programming|coding|javascript|computer',
    '工作与商业': r'工作|商务|商业|管理|企业|营销|创业|市场|产品|项目|职场|招聘|运营|办公|会议|职业|行业|business|workshop|marketing|management',
    '科学与工程': r'科学|数学|物理|化学|生物|地理|天文|科技|工程|机械|电子|硬件|芯片|能源|工业|制造|通信|技术|science|engineering|physics',
    '艺术与娱乐': r'艺术|设计|绘画|图片|影像|摄影|娱乐|音乐|电影|影视|文学|小说|游戏|视频|动漫|漫画|创作|媒体|素材|节目|music|photograph|design|cinema|games?',
    '学习与教育': r'教育|学习|课程|考试|语言|英语|日语|翻译|教学|研究|阅读|读书|学校|论文|education|learning|language|school',
    '日常生活': r'生活|日常|医疗|健康|关系|心理|家庭|饮食|运动|旅行|旅游|交通|汽车|购物|日程|安排|个人|餐饮|美食|自然|风景|风光|宠物|体育|食品|健身|育儿|家居|出行|消费|设备|指南|说明书|travel|health|food|camera',
}
DOMAINS = [*RULES, '其他领域']
PATTERNS = {name: re.compile(pattern, re.I) for name, pattern in RULES.items()}


def classify(category, tags):
    if category == '未分类':
        return DOMAINS[-1]
    for name, pattern in PATTERNS.items():
        if pattern.search(category):
            return name
    votes = Counter()
    for tag, count in tags.items():
        for name, pattern in PATTERNS.items():
            if pattern.search(tag):
                votes[name] += count
                break
    return max(votes, key=lambda name: (votes[name], name), default=DOMAINS[-1])


def overrides(db):
    row = db.execute("SELECT value FROM settings WHERE key='topic_domains'").fetchone()
    return json.loads(row[0]) if row else {}


def assign(archive, body):
    category, domain = body.get('category'), body.get('domain')
    if not isinstance(category, str) or not category or domain not in ['', *DOMAINS]:
        raise ValueError('无效的知识库筛选选项')
    with archive.lock, archive.db() as db:
        db.execute('BEGIN IMMEDIATE')
        saved = overrides(db)
        if saved.get(category, '') != body.get('expected'):
            raise ValueError('资料已更新，请刷新后重试。')
        if domain:
            saved[category] = domain
        else:
            saved.pop(category, None)
        db.execute("INSERT OR REPLACE INTO settings VALUES ('topic_domains',?)", (json.dumps(saved),))
    return {'ok': True}


def related(archive, item_id):
    """Rank cross-topic matches by uncommon shared tags and title terms."""
    with archive.db() as db:
        source = db.execute("SELECT category,tags,title FROM items WHERE id=? AND trashed_at=''", (item_id,)).fetchone()
        if not source:
            return []
        rows = db.execute("SELECT id,title,category,tags FROM items WHERE trashed_at='' ORDER BY updated DESC").fetchall()

    def terms(row):
        tags = {tag.strip().casefold() for tag in json.loads(row['tags']) if tag.strip()}
        words = set(re.findall(r'[a-z][a-z0-9.+#-]{3,}', row['title'].casefold()))
        for part in re.findall(r'[一-鿿]{3,}', row['title']):
            words.update(part[i:i+3] for i in range(len(part)-2))
        return tags, words

    tags, words = terms(source)
    counts = Counter()
    matches = []
    for row in rows:
        other_tags, other_words = terms(row)
        common_tags = tags & other_tags
        common_words = words & other_words
        counts.update(common_tags | common_words)
        if row['id'] != item_id and row['category'] != source['category'] and (common_tags or common_words):
            matches.append((row, common_tags, common_words))
    ranked = []
    for row, shared, titles in matches:
        useful = sorted((term for term in shared | titles if counts[term] <= max(3, len(rows) // 5)),
                        key=lambda term: (term not in shared, counts[term], term))
        if not useful:
            continue
        score = sum((4 if term in shared else 1) / counts[term] for term in useful[:3])
        ranked.append((score, dict(id=row['id'], title=row['title'], category=row['category'] or '未分类',
                                   reason=useful[0])))
    ranked.sort(key=lambda pair: -pair[0])
    return [item for _, item in ranked[:5]]
