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
# Bare numeric ranges such as “10-12人” occur frequently in invitations.
ABSOLUTE = re.compile(
    r'(?<!\d)(?:(\d{4})[-年/.])?(0?[1-9]|1[0-2])(?:月|[-/.])'
    r'(0?[1-9]|[12]\d|3[01])(?:日|号)?(?!\d)(?(1)|(?!\s*(?:人|位|个|名|元|岁|点|时|分钟|小时|桌|份|%)))'
)
DAY = re.compile(r'上(?:个)?(?:周|星期|礼拜)[一二三四五六日天]|' + TOKEN.pattern)
LOOKUP = re.compile(r'^(?:帮我|请)?(?:查一下|找一下|查查|找找|看看|之前记的|之前的)?')
TAIL = re.compile(r'(?:的)?(?:安排|记录|地点|地址|时间)?(?:是|在)?(?:在哪[里儿]|哪里|哪儿|几点|什么时候|有吗|吗|呢)?$')

EVENT_PREFIX = re.compile(r'(?:我|们|老|和|跟|与|一起|的|请|来我家|去|要|有|晚上|中午|上午|下午|\s)*')

# Keep location/details after a comma with their event. A comma introducing
# a new date starts another entry, as do sentence and list boundaries.
DATE_PATTERN = '(?:' + ABSOLUTE.pattern + '|' + DAY.pattern + ')'
ENTRY_BREAK = re.compile(r'[。！？；;\n]+|[，,](?=\s*(?:而|但|不过|另外)?' + DATE_PATTERN + ')')
DATE_HEADING = re.compile(r'(?:日期\s*[:：]\s*)?' + DATE_PATTERN + r'\s*[:：]?')


def has_date(text):
    return ABSOLUTE.search(text) or DAY.search(text)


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

    def standalone_lookup(self, question):
        # A fully specified who/what/day plus an explicit lookup can start a new
        # search even in an existing chat. Elliptical follow-ups keep the planner.
        return self.day and self.people and re.search(r'查|找|哪里|哪儿|几点|什么时候', question)

    def answers_prompt(self, question, turns):
        if not turns or re.search(r'[?？]|查|找|哪里|哪儿|几点|什么时候|吗|呢', question):
            return False
        prompt = re.split(r'[。！？!?\n]', turns[-1]['answer'].rstrip('？?'))[-1]
        if not re.fullmatch(r'(?:那|那么)?你(?:自己)?(?:'+DAY.pattern+r'|周末|这周末|那天|接下来)?(?:有什么安排|有什么计划|打算做什么|准备做什么)[呀呢啊]?',prompt):
            return False
        days = list(DAY.finditer(prompt))
        return not days or (self.day and event_day(days[-1].group(),date.today())==self.day)

    def strength(self, hit):
        return self.best_excerpt(hit)[0]

    def best_excerpt(self, hit):
        """Return a score and the original clause supporting that score."""
        title, body = hit['title'], hit['text']
        if '【日期解析】' in body:
            body = body.split('【日期解析】', 1)[1].split('\n', 2)[-1]
        # A title can supply a missing subject, but cannot override participants
        # or activities explicitly listed for a different entry in the body.
        title_activity = (any(t in title for t in self.activities)
                          and not any(t in body for group in EVENTS for t in group))
        title_people = (any(t in title for t in self.people)
                        and not any(t in body for group in PARTICIPANTS for t in group))
        parts = ENTRY_BREAK.sub("\n", body).splitlines()
        date_scope = title
        # A separately labelled date field can follow the event description.
        fields = [part for part in parts if re.match(r'^\s*(?:日期|时间)\s*[:：]', part)]
        if len(fields) == 1 and not any(has_date(p) for p in parts if p != fields[0]):
            date_scope = fields[0]
        best = (0, '')
        for part in parts:
            line = part.strip()
            if not line:
                continue
            if DATE_HEADING.fullmatch(line):
                date_scope = line
                if not title_activity or (self.people and not title_people):
                    continue
            if not title_activity and not any(t in line for t in self.activities):
                continue
            if self.people and not title_people and not any(t in line for t in self.people):
                continue
            dated = line if has_date(line) else date_scope
            score = 1
            if self.day and has_date(dated):
                if not self.date_matches(dated, hit.get('created')):
                    continue
                score = 2
            if score > best[0]:
                best = (score, line)
            if score == 2:
                break
        return best

    def date_matches(self, text, created):
        try:
            base = datetime.fromisoformat(created).astimezone().date()
        except (TypeError, ValueError, OverflowError):
            base = None
        absolute = list(ABSOLUTE.finditer(text))
        if absolute:
            for match in absolute:
                year, month, day = match.groups()
                if (int(month), int(day)) != (self.day.month, self.day.day):
                    continue
                if not year and not base:
                    continue
                # A month/day in an archived plan uses its original reference
                # year, rolling forward once, just like note_dates.resolve_month_day.
                candidate_year = int(year) if year else base.year + ((int(month), int(day)) < (base.month, base.day))
                if candidate_year == self.day.year:
                    return True
            return False
        relative = list(DAY.finditer(text))
        return not relative or bool(base and any(event_day(m.group(), base) == self.day for m in relative))
