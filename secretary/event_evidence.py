"""Evidence constraints for short Chinese social-event lookups."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .note_dates import TOKEN, relative_date

EVENTS = (
    ('聚餐', '吃饭', '吃顿饭', '聚个餐', '饭局', '晚餐', '午餐', '会餐', '聚会', '聚一聚'),
    ('看电影', '观影'),
    ('接机',), ('送机',), ('生日会', '生日派对'),
)
PARTICIPANTS = (
    ('同学', '同窗'), ('同事', '同僚'), ('家人', '家里人'), ('朋友', '好友'),
)
ABSOLUTE = re.compile(r'(?<!\d)(?:(\d{4})[-年/.])?(\d{1,2})(?:月|[-/.])(\d{1,2})(?:日|号)?(?!\d)')
DAY = re.compile(r'上(?:个)?(?:周|星期|礼拜)[一二三四五六日天]|' + TOKEN.pattern)
LOOKUP = re.compile(r'^(?:帮我|请)?(?:查一下|找一下|查查|找找|看看|之前记的|之前的)?')
TAIL = re.compile(r'(?:的)?(?:安排|记录|地点|地址|时间)?(?:是|在)?(?:在哪[里儿]|哪里|哪儿|几点|什么时候|有吗|吗|呢)?$')

EVENT_PREFIX = re.compile(r'(?:我|们|老|和|跟|与|一起|的|请|来我家|去|要|有|晚上|中午|上午|下午|\s)*')


def event_day(word, base):
    if word.startswith('上'):
        weekday = '一二三四五六日'.index(word[-1].replace('天', '日'))
        return base + timedelta(days=weekday - base.weekday() - 7)
    return relative_date(TOKEN.fullmatch(word), base)


@dataclass
class EventQuery:
    activities: tuple
    people: tuple
    day: date | None

    @classmethod
    def parse(cls, question):
        value = LOOKUP.sub('', (question or '').strip().rstrip('。？！?!'), count=1)
        if len(value) > 60:
            return None
        for activities in EVENTS:
            match = re.search('|'.join(activities), value)
            if not match or not TAIL.fullmatch(value[match.end():]):
                continue
            prefix = value[:match.start()]
            days = list(DAY.finditer(prefix))
            if len(days) > 1:
                continue
            people = next((group for group in PARTICIPANTS if any(p in prefix for p in group)), ())
            # Unknown people, comparisons and compound requests need the general planner.
            remaining = DAY.sub('', prefix)
            for person in people:
                remaining = remaining.replace(person, '')
            if not (people or days) or not EVENT_PREFIX.fullmatch(remaining):
                continue
            target = event_day(days[0].group(), date.today()) if days else None
            return cls(activities, people, target)
        return None

    def answers_prompt(self, question, turns):
        if not turns or re.search(r'[?？]|查|找|哪里|哪儿|几点|什么时候|吗|呢', question):
            return False
        prompt = re.split(r'[。！？!?\n]', turns[-1]['answer'].rstrip('？?'))[-1]
        if not re.fullmatch(r'(?:那|那么)?你(?:自己)?(?:'+DAY.pattern+r'|周末|这周末|那天|接下来)?(?:有什么安排|有什么计划|打算做什么|准备做什么)[呀呢啊]?',prompt):
            return False
        days = list(DAY.finditer(prompt))
        return not days or (self.day and event_day(days[-1].group(),date.today())==self.day)

    def strength(self, hit):
        """Rank dated support above partial evidence. Zero excludes the passage."""
        title, body = hit['title'], hit['text']
        # Prefer the archived absolute interpretation of a relative note.
        if '【日期解析】' in body:
            body = body.split('【日期解析】',1)[1].split('\n',2)[-1]
        if self.day and not self.date_matches(title+' '+body,hit.get('created')):
            return 0
        best = 0
        for line in re.split(r'[。！？；;\n]+',body):
            if not line.strip():
                continue
            context = title+' '+line
            if not any(term in context for term in self.activities):
                continue
            if self.people and not any(term in context for term in self.people):
                continue
            if self.day and not self.date_matches(context, hit.get('created')):
                continue
            if self.day and (ABSOLUTE.search(context) or DAY.search(context)):
                return 2
            best = 1
        return best

    def date_matches(self, text, created):
        dates = ABSOLUTE.findall(text)
        if dates:
            return any((not year or int(year)==self.day.year) and
                       (int(month),int(day))==(self.day.month,self.day.day) for year,month,day in dates)
        relative = list(DAY.finditer(text))
        if relative:
            try:
                base = datetime.fromisoformat(created).astimezone().date()
            except (TypeError,ValueError,OverflowError):
                return False
            return any(event_day(match.group(),base)==self.day for match in relative)
        return True  # Undated evidence can support the activity only.
