"""Local intent routing for short messages. Only user-authored text becomes a note."""

import hashlib
import re
from datetime import date, datetime, timezone, timedelta

from . import note_dates, archived_birthdays

DAY = re.compile(
    r"\d{4}年\d{1,2}月\d{1,2}日(?:（周[一二三四五六日]）)?|\d{4}-\d\d-\d\d|\d{1,2}月\d{1,2}日|"
    + note_dates.TOKEN.pattern
)
PERIOD = re.compile(r"凌晨|早上|上午|中午|下午|傍晚|晚上")
CLOCK = re.compile(
    r"(?:凌晨|早上|上午|中午|下午|傍晚|晚上)?(?:[零一二三四五六七八九十两\d]{1,3}(?:点|时)(?:半|\d{1,2}分)?|\d{1,2}[:：]\d{2})"
)
QUESTION = re.compile(
    r"[?？]|(?:吗|么|呢|不|如何|行不行|好不好)[。！!]*$|什么|啥|干嘛|干啥|怎么|哪|几[点时号]|为何|是否|有没|能否|可不可以|谁|多久|多少|为啥|^(?:帮我查|查查|查一下|看看|请问|告诉我|解释|分析|比较|总结|推荐|列出|搜索|查询|找一下|帮我写|请你)"
)
HYPOTHETICAL = re.compile(
    r"如果|假如|假设|假定|要是|比如|例如|举例|要不要|讨论|设想|能不能|别(?:记|存)|不要(?:记|存|归档|建档)|不用(?:记|存|归档|建档)|[“”「」]"
)
UNCERTAIN = re.compile(
    r"可能|也许|大概|考虑|暂定|不确定|说不定|想去|还没定|或许|要不|打算|再说|应该会|取消|不去|改期|每周|每个星期|推迟|待定|或者|好像|不一定|听说|转述|据说|猜测|听起来|据报道|看来|大约|我想|感觉|似乎|没决定|未确定|没确定|没想好|说不准|应该|可以|最好"
)
FACT = re.compile(
    r"^(?:我(?:本人)?(?:一直|通常|平时|一般|最|更|比较|特别|从不|不)?(?:喜欢|偏好|习惯|爱吃|爱喝|讨厌|常用|住在|就读于|毕业于|任职于|入职了|负责|对.{1,24}过敏|不吃|不喝)|我的.{1,20}(?:是|在|为|叫|[：:])|.{1,18}的(?:生日|出生日期|纪念日|截止日期|地址|电话|邮箱|编号|位置)(?:是|在|为|[：:])|(?:备忘|待办|注意事项|偏好|重要信息)\s*[:：])"
)
ACTION = re.compile(
    r"去|来|陪|带|约|见|参加|拜访|出发|出差|旅行|上班|上课|开会|会议|聚餐|吃饭|聚会|面试|考试|演出|领取|送|接|提交|交付|交稿|签约|办理|复查|就诊|训练|比赛|值班|搬家|预订|预约|截止|完成|归还|购买|缴|还书|还款|有个|有一|要|安排了|报名|拍摄|演讲|讲座|上台|志愿者|排练|报到|签收"
)
STATUS = re.compile(
    r"^(?:请问|请确认|帮我确认|帮我查一下)?(?:你|我|刚才|刚刚|这条|这个|那条|这件事|这个安排|上面那条|刚才的安排|已经|有|没|是否|到底|真的|都|给我|帮我|被|已|\s)*(?:归档|建档|保存|记录|记下|存下|记住|存档|存|记)(?:到知识库|成功|[过好了吗没有啊呀\s])*[?？。！!]*$"
)
CHANGE = re.compile(r"(.*?)(?:改到|改成|改为|移到|推迟到|提前到|调整到|变更为|换成|改至)(.+)")
AGENDA = re.compile(
    r"(?:请问|查一下|看看|帮我查一下)?(?:我|我的)?在?的?还?(?:要|得|有没有|有|有什么|有哪些|有啥|都|安排了)?(?:做啥|做什么|干什么|干嘛|干啥|安排|行程|日程|计划|什么事|有事吗|有什么事|有哪些事|要做什么|有什么安排)[呢吗啊呀?？。!！]*"
)


def invalid_time(text):
    return any(
        int(hour) > 23 or int(minute or 0) > 59
        for hour, minute in re.findall(r"(\d{1,3})(?:[:：](\d{2})|[点时](?!间))", text)
    )


def clock_replacement(old, new):
    # Keep a specified day period for an unqualified 12-hour time.
    period = PERIOD.search(old)
    hour = re.match(r"\d+", new)
    if period and not PERIOD.match(new) and not (hour and int(hour.group()) > 12):
        return period.group() + new
    return new


def calendar_day(token, base):
    match = note_dates.TOKEN.fullmatch(token)
    if match:
        return note_dates.relative_date(match, base)
    parts = list(map(int, re.findall(r"\d+", token)))
    if len(parts) == 2:
        value = note_dates.resolve_month_day(token, base)
        if not value:
            return None
        parts = list(map(int, re.findall(r"\d+", value)))
    try:
        result = date(*parts)
        if "（周" in token and not token.endswith(display_day(result)[-4:]):
            return None
        return result
    except ValueError:
        return None


def display_day(day):
    return f'{day.year}年{day.month}月{day.day}日（周{"一二三四五六日"[day.weekday()]}）'


def property_query(text):
    """Match a self-contained subject, never a pronoun or an assistant guess."""
    match = re.fullmatch(
        r"(?:请问|你记得)?(我的[\w· ]{1,20}?)(?:是|叫|在|为)(?:什么|哪里|哪儿|多少|谁)[呢吗？?。]*", text
    )
    if match and not re.search(r"生日|出生日期|日程|安排|计划|时间", match[1]):
        return re.compile(re.escape(match[1]) + r"(?:是|叫|为|在|[：:])")
    match = re.fullmatch(
        r"(?:你知道|你记得)?我(?:最|更|平时)?(喜欢|偏好|习惯|讨厌|常用)(喝|吃|用|看|听)?(?:什么|哪些|哪种)(?:东西)?[呢吗？?。]*",
        text,
    )
    if match:
        return re.compile(r"我(?:更|最|平时|通常|比较|特别)?" + match[1] + (match[2] or ""))
    return None


def classify(text, base=None):
    value = text.strip()
    if not value or len(value) > 300 or "\n" in value or re.search(r"https?://|^\x60", value):
        return "default"
    if STATUS.fullmatch(value) and re.search(r"吗|没|是否|[?？]|确认", value):
        return "status"
    if (
        re.search(r"""["‘’'].*["‘’']""", value)
        or HYPOTHETICAL.search(value)
        or re.search(
            r"不去|不需要|不想|不要|不用|别帮|不是|没去|没打算|我觉得|我希望|不能|不打算|不参加|别归档|别建档|别保存|不归档|不保存|依照|请按|根据|猜猜|猜一下|查一查|[，,。]\s*(?:请|推荐|帮|建议|介绍|分析|解释)|说说|帮忙|请你|帮我看",
            value,
        )
    ):
        return "chat"
    day = DAY.search(value)
    if day and AGENDA.fullmatch(value[: day.start()] + value[day.end() :]):
        return "agenda"
    if property_query(value):
        return "lookup"
    if QUESTION.search(value) or re.search(
        r"([去看做要能可行想会有好])不\1|你记得|你知道|是不是|有没有|建议|算一下|请给|请查|请列|要如何|帮忙|可否",
        value,
    ):
        return "chat"
    if CHANGE.fullmatch(value):
        return "clarify" if re.search(r"可能|也许|考虑|暂定|不确定", value) else "change"
    if re.search(r"查找|检索|提醒我|帮我|请帮|^(?:为什么|能帮|建议|继续|然后呢)", value):
        return "chat"
    birthday = re.fullmatch(
        r"[\w ·]{0,40}?(?:出生日期|生日)\s*[是在为]?\s*[:：]?\s*(.{1,64}?)[。！!]?", value
    )
    if birthday and archived_birthdays.date_identity(birthday[1]):
        return "record"
    fact = FACT.search(value)
    if re.search(r"周末|这周|下周|下个月|月底|明早|今晚", value) and not day and ACTION.search(value):
        return "clarify"
    if fact or day:
        if re.search(r"^你|吧[!！。]*$", value) or UNCERTAIN.search(value) or (day and invalid_time(value)):
            return "clarify"
        if fact:
            return "record" if value[fact.end() :].strip(" 。！!") or "过敏" in value else "clarify"
        if len(list(DAY.finditer(value))) != 1 or not calendar_day(day.group(), base or date.today()):
            return "clarify"
        body = value[: day.start()] + value[day.end() :]
        if re.search(
            r"根据|按照|以此|判断|参考|对比|举个例子|这份|这张|之前说|那天|改一下|课程表|天气", body
        ):
            return "chat"
        if ACTION.search(body) or (CLOCK.search(body) and len(CLOCK.sub("", body).strip("我 ，。")) >= 2):
            return "record"
        return "clarify"
    if re.match(r"^(?:我想|我觉得|我认为|我希望|谢谢|你好|好的|聊聊|能帮|再说|你觉得)", value):
        return "chat"
    return "default"


def reference_time(value, now):
    if value is None:
        return now
    if not isinstance(value, str) or len(value) > 80:
        raise ValueError("原消息时间无效")
    reference = datetime.fromisoformat(value)
    if reference.tzinfo is None or reference > now + timedelta(minutes=5):
        raise ValueError("原消息时间无效")
    return reference.astimezone()


def resolve(text, stamp):
    base = datetime.fromisoformat(stamp).date()
    days = list(DAY.finditer(text))
    if len(days) != 1 or not calendar_day(days[0].group(), base) or invalid_time(text):
        return ""
    arrangement = classify(text, base) in ("record", "clarify") and not FACT.search(text)
    return note_dates.resolve(text, stamp, arrangement=arrangement)


def original(row):
    result = {"text": row["text"]}
    match = re.search(r"(\d{4}-\d{2}-\d{2})（([+-]\d{4})）", row["user_context"])
    if match:
        result["reference"] = match[1] + "T00:00:00" + match[2]
    return result


def key(text):
    value = note_dates.arrangement_text(text).strip().rstrip("。！!")
    return re.sub(r"（周[一二三四五六日]）", "", value)


def rows(archive):
    with archive.db() as db:
        return db.execute(
            """SELECT id,text,user_context,updated,created,digest FROM items
          WHERE kind='note' AND trashed_at='' AND length(text)<=1000
          ORDER BY updated DESC"""
        ).fetchall()


def shown(row):
    ctx = row["user_context"]
    if ctx.startswith(note_dates.MARKER):
        dated = ctx.split("\n", 2)[-1]
        # A manual edit can leave the old date annotation behind.
        if note_dates.dated_digest(row["text"], dated) == row["digest"]:
            return dated
    return row["text"]


def matches(archive, text, reference):
    target = key(resolve(text, reference).split("\n", 2)[-1] or text)
    return [row for row in rows(archive) if key(shown(row)) == target]


def reply(kind, items=(), **fields):
    return dict(kind=kind, items=[row["id"] for row in items], **fields)


def on_day(row, target):
    dates = list(DAY.finditer(shown(row)))
    if len(dates) != 1 or not target:
        return False
    base = datetime.fromisoformat(row["created"]).astimezone().date()
    return calendar_day(dates[0].group(), base) == target


def propose(archive, text, recent, now):
    source, replacement = CHANGE.fullmatch(text).groups()
    source = re.sub(r"^(?:请|帮我|把|将|麻烦|给我|刚才|那条|这条|上面|的|我想|想把)+", "", source).strip()
    replacement = replacement.strip(" 。")
    if invalid_time(replacement) or not replacement or len(replacement) > 150 or "://" in replacement:
        return reply("unclear")
    day = DAY.search(source)
    clock = CLOCK.search(source)
    topic = CLOCK.sub("", DAY.sub("", source)).strip(" 的我")
    if topic in ("安排", "日程", "行程", "时间", "日期", "计划", "这件事", "那个", "那条记录"):
        topic = ""
    target = calendar_day(day.group(), now.date()) if day else None
    options = []
    for row in rows(archive):
        old = shown(row)
        if day and not on_day(row, target):
            continue
        if clock and clock.group() not in CLOCK.findall(old) or topic and topic not in old:
            continue
        if not (day or clock or topic) and row["id"] not in recent:
            continue
        new = old
        next_day = DAY.match(replacement)
        if next_day:
            if len(DAY.findall(old)) != 1 or FACT.search(old) or invalid_time(old):
                continue
            new_clock = replacement[next_day.end() :].strip()
            if new_clock and not CLOCK.fullmatch(new_clock):
                continue
            newday = calendar_day(next_day.group(), now.date())
            if not newday:
                continue
            if new_clock and len(list(CLOCK.finditer(old))) > 1:
                continue
            new = DAY.sub(display_day(newday), old, count=1)
            if new_clock:
                if CLOCK.search(new):
                    new = CLOCK.sub(lambda m: clock_replacement(m.group(), new_clock), new, count=1)
                elif PERIOD.search(new):
                    new = PERIOD.sub(lambda m: clock_replacement(m.group(), new_clock), new, count=1)
                else:
                    new = DAY.sub(display_day(newday) + new_clock, old, count=1)
        elif CLOCK.fullmatch(replacement) and len(list(CLOCK.finditer(old))) == 1:
            new = CLOCK.sub(lambda m: clock_replacement(m.group(), replacement), old, count=1)
        elif CLOCK.fullmatch(replacement):
            continue
        elif topic and old.startswith("我的" + topic + "是") and not DAY.search(replacement):
            new = "我的" + topic + "是" + replacement
        elif topic and old.count(topic) == 1 and not DAY.search(replacement):
            new = old.replace(topic, replacement, 1)
        elif not source and classify(replacement) == "record":
            new = replacement
        if new != old:
            options.append(dict(id=row["id"], updated=row["updated"], before=old, text=new))
    return reply("change", options=options) if 0 < len(options) <= 5 else reply("unclear")


def decide(archive, body, now):
    text = body.get("text")
    if not isinstance(text, str):
        raise ValueError("请输入文字")
    intent = classify(text, now.date())
    if intent in ("default", "chat", "clarify"):
        return reply(intent)
    recent = body.get("recent", [])
    if (
        not isinstance(recent, list)
        or len(recent) > 12
        or any(not isinstance(t, dict) or not isinstance(t.get("items", []), list) for t in recent)
    ):
        raise ValueError("对话格式无效")
    if intent == "lookup":
        pattern = property_query(text.strip())
        found = [
            row for row in rows(archive) if pattern.match(row["text"]) and classify(row["text"]) == "record"
        ]
        if found:
            return reply("lookup", found[:10], lines=[shown(r) for r in found[:10]], total=len(found))
        return reply("chat")
    if intent == "status":
        agenda_ids = None
        for turn in recent:
            prior = turn.get("text", "")
            kind = turn.get("kind")
            if kind in ("dismiss", "undone"):
                return reply("missing")
            if kind == "agenda" and agenda_ids is None:
                agenda_ids = turn.get("items", [])
            if kind == "agenda" or (not kind and isinstance(prior, str) and classify(prior) == "agenda"):
                continue
            ids = turn.get("items", [])
            if ids:
                if agenda_ids is not None and not any(i in agenda_ids for i in ids):
                    return reply("unclear")
                found = []
                for ident in ids[:10]:
                    if not isinstance(ident, str):
                        continue
                    try:
                        item = archive.get(ident)
                        if (
                            isinstance(prior, str)
                            and classify(prior) in ("record", "clarify")
                            and item["kind"] == "note"
                        ):
                            stamp = reference_time(turn.get("createdAt"), now).isoformat()
                            if key(shown(item)) != key(resolve(prior, stamp).split("\n", 2)[-1] or prior):
                                continue
                        found.append(item)
                    except KeyError:
                        pass
                if found:
                    return reply(
                        "found",
                        found,
                        lines=[shown(item) if item["kind"] == "note" else item["title"] for item in found],
                    )
                return reply("missing")
            if isinstance(prior, str) and classify(prior) in ("record", "clarify"):
                reference = reference_time(turn.get("createdAt"), now)
                found = matches(archive, prior, reference.isoformat())
                if found:
                    return reply("found", found[:1], lines=[shown(found[0])])
                return reply("missing", offer=prior, reference=reference.isoformat())
            if not isinstance(prior, str) or classify(prior) != "status":
                return reply("unclear")
        return reply("unclear")
    if intent == "agenda":
        target = calendar_day(DAY.search(text).group(), now.date())
        if not target:
            return reply("unclear")
        found = [
            r
            for r in rows(archive)
            if not FACT.search(note_dates.arrangement_text(r["text"]))
            and on_day(r, target)
            and (
                r["user_context"].startswith(note_dates.MARKER)
                or classify(note_dates.arrangement_text(r["text"])) == "record"
            )
        ]
        return reply(
            "agenda",
            found[:20],
            day=display_day(target),
            lines=[shown(r) for r in found[:20]],
            total=len(found),
        )
    if intent == "change":
        ids = recent[0].get("items", []) if recent else []
        return propose(archive, text, ids, now)
    return reply(intent)


def apply(service, body, now):
    archive = service.archive
    action = body.get("action")
    if not action:
        return decide(archive, body, now)
    if action == "save":
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 300 or "://" in text:
            raise ValueError("笔记格式无效")
        reference = reference_time(body.get("reference"), now)
        stamp = reference.isoformat()
        context = resolve(text, stamp)
        title = context.split("\n", 2)[-1] or text
        with archive.lock:
            existing = matches(archive, text, stamp)
            if existing:
                return reply("duplicate", existing[:1], lines=[shown(existing[0])])
            ident, created, _ = archive.store_material(
                title[:300], text, archive_only=True, dated_note=context.split("\n", 2)[-1], context=context
            )
            item = archive.get(ident)
            return reply(
                "saved" if created else "duplicate",
                [item],
                lines=[shown(item)],
                undo=dict(action="undo", id=ident, updated=item["updated"]) if created else None,
            )
    ident = body.get("id")
    if action not in ("undo", "edit") or not isinstance(ident, str):
        raise ValueError("无效操作")
    with service.lock, archive.lock:
        item = archive.get(ident)
        if item["updated"] != body.get("updated") or ident in service.busy or ident in service.captures:
            raise ValueError("资料已更新或正在处理，请打开原记录核对。")
        if (
            item["kind"] != "note"
            or item["additions"]
            or item["note"]
            or item["note_images"]
            or item["company_data"]
        ):
            raise ValueError("请在资料详情中核对这条记录。")
        if action == "undo":
            archive.trash_item(ident, item["updated"])
            return reply("undone")
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 1000 or "://" in text:
            raise ValueError("笔记格式无效")
        if item["user_context"] and shown(item) == item["text"]:
            raise ValueError("请在资料详情中核对这条记录。")
        stamp = reference_time(body.get("reference"), now).isoformat()
        if any(r["id"] != ident for r in matches(archive, text, stamp)):
            raise ValueError("知识库中已有相同内容，未修改原记录。")
        context = resolve(text, stamp)
        dated = context.split("\n", 2)[-1]
        digest = note_dates.dated_digest(text, dated) if dated else hashlib.sha256(text.encode()).hexdigest()
        version = datetime.now(timezone.utc).isoformat()
        title = (
            (dated or text)[:300]
            if item["title"] in (item["text"][:100], shown(item)[:300])
            else item["title"]
        )
        with archive.db() as db:
            change = db.execute(
                """UPDATE items SET title=?,text=?,digest=?,user_context=?,updated=?,error=CASE WHEN summary!='' THEN '正文已修改，已有摘要可能过期；可手动重新整理。' ELSE error END
                WHERE id=? AND updated=? AND trashed_at=''""",
                (title, text, digest, context, version, ident, item["updated"]),
            )
            if change.rowcount != 1:
                raise ValueError("资料已更新，请刷新后重试。")
            archive._index(db, ident, text)
        return reply(
            "edited",
            [item],
            lines=[dated or text],
            undo=dict(action="edit", id=ident, updated=version, **original(item)),
        )
