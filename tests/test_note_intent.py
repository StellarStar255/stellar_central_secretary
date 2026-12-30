import tempfile
import unittest
from datetime import datetime, timedelta

from secretary import note_intent
from secretary.server import Service


class NoteIntentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service = Service(tmp.name)
        self.addCleanup(self.service.close)
        self.archive = self.service.archive
        self.now = datetime(2026, 12, 30, 12).astimezone()

    def call(self, text="", **fields):
        return note_intent.apply(self.service, dict(text=text, **fields), self.now)

    def save(self, text):
        return self.call(text, action="save")

    def test_intents(self):
        cases = {
            "record": [
                "明天下午三点参加合唱排练",
                "我这周六带朋友去科技馆",
                "下周一提交样章",
                "我更喜欢低糖饮品",
                "我对花粉过敏",
                "我的常用编辑器是示例工具",
                "待办：寄出明信片",
                "哥哥的生日是3月5日",
            ],
            "agenda": ["我下周一干嘛", "明天有什么安排？", "这周六要做什么", "我周日的行程"],
            "lookup": ["我喜欢喝什么", "我的常用工具是什么", "我的名字是什么"],
            "chat": [
                "如果下周一交稿怎么样",
                "别记住我喜欢红色",
                "今天有课吗",
                "根据周五的笔记分析一下",
                "我喜欢哪种茶",
                "我觉得明天出发更好",
            ],
            "clarify": ["下周二可能去游泳", "周末去公园", "明天或者后天出发", "2月30日开会"],
            "status": ["你归档了吗", "刚才保存了没", "记住了吗？", "有没有记录"],
            "change": ["把周四的安排改到周五", "明天的排练改到下午两点"],
        }
        for kind, examples in cases.items():
            for text in examples:
                with self.subTest(text=text):
                    self.assertEqual(note_intent.classify(text), kind)
        self.assertFalse(self.archive.list())

    def test_dates_duplicates_and_live_status(self):
        text = "下周一提交样章"
        prior = [dict(text="我下周一干嘛"), dict(text=text, createdAt=self.now.isoformat())]
        self.assertEqual(self.call("归档了吗", recent=prior)["kind"], "missing")
        saved = self.save(text)
        self.assertIn("2027年1月4日", saved["lines"][0])
        self.assertEqual(self.save("我下周一提交样章。")["kind"], "duplicate")
        self.assertEqual(self.call("你归档了吗", recent=prior)["items"], saved["items"])
        self.assertEqual(self.call("下周一有什么安排")["items"], saved["items"])
        self.now += timedelta(days=7)
        self.assertFalse(self.call("下周一有什么安排")["items"])
        self.assertEqual(self.call("归档了吗", recent=prior)["items"], saved["items"])
        self.assertEqual(self.save(text)["kind"], "saved")
        self.call(**saved["undo"])
        self.assertEqual(self.call("归档了吗", recent=prior)["kind"], "missing")
        self.assertEqual(len(self.archive.list()), 1)
        self.assertEqual(len(self.archive.trash_items()), 1)

    def test_edit_and_undo_restore_original_and_index(self):
        saved = self.save("这周六上午十点去展馆")
        ident = saved["items"][0]
        before = self.archive.get(ident)
        option = self.call("周六的安排改到周日下午三点")["options"][0]
        self.assertEqual(self.archive.get(ident), before)
        result = self.call(action="edit", **option)
        self.assertFalse(self.call("这周六干嘛")["items"])
        self.assertEqual(self.call("这周日干嘛")["items"], [ident])
        self.assertIn("下午三点", self.archive.get(ident)["text"])
        self.assertTrue(self.archive.list(q="下午三点"))
        self.assertFalse(self.archive.list(q="上午十点"))
        with self.assertRaises(ValueError):
            self.call(action="edit", **option)
        with self.assertRaises(ValueError):
            self.call(**saved["undo"])
        self.now += timedelta(days=10)
        self.call(**result["undo"])
        for field in ("title", "text", "user_context", "digest", "created"):
            self.assertEqual(self.archive.get(ident)[field], before[field])

    def test_preference_and_fact_lookup_are_live(self):
        drink = self.save("我喜欢喝热可可")
        self.save("我喜欢看舞台剧")
        self.assertEqual(self.call("我喜欢喝什么？")["items"], drink["items"])
        self.call(**drink["undo"])
        self.assertEqual(self.call("我喜欢喝什么？")["kind"], "chat")
        self.save("我的常用工具是铅笔")
        choice = self.call("把我的常用工具改为毛笔")["options"][0]
        self.assertEqual(choice["text"], "我的常用工具是毛笔")
        self.call(action="edit", **choice)
        self.assertEqual(self.call("我的常用工具是什么")["lines"], ["我的常用工具是毛笔"])

    def test_old_chat_and_manual_corrections_do_not_confirm_stale_text(self):
        prior = dict(text="明天去看展", createdAt=self.now.isoformat())
        turns = [dict(text="我明天干嘛"), prior]
        proposed = self.call("你归档了吗", recent=turns)
        self.assertEqual(proposed["kind"], "missing")
        self.assertEqual(proposed["offer"], prior["text"])
        self.now += timedelta(days=3)
        item = self.call(proposed["offer"], reference=proposed["reference"], action="save")
        self.assertIn("2026年12月31日", item["lines"][0])
        self.assertEqual(self.call("你归档了吗", recent=turns)["kind"], "found")
        self.archive.update(item["items"][0], text="原安排已经取消")
        self.assertEqual(self.call("你归档了吗", recent=turns)["kind"], "missing")
        self.assertFalse(self.call("2026年12月31日有什么安排")["items"])

    def test_multiple_and_conflicting_changes(self):
        a = self.save("明天去看展")
        b = self.save("明天去还书")
        self.assertEqual(len(self.call("明天的安排改到后天")["options"]), 2)
        self.assertEqual(self.call("改到后天")["kind"], "unclear")
        edit = self.call("改到后天", recent=[a])["options"][0]
        self.assertEqual(edit["id"], a["items"][0])
        self.archive.update(edit["id"], title="新标题")
        with self.assertRaises(ValueError):
            self.call(action="edit", **edit)
        self.assertEqual(self.call("你归档了吗", recent=[b])["items"], b["items"])
        self.assertEqual(len(self.archive.list()), 2)

    def test_questions_and_suggestions_never_auto_save(self):
        for day in ("明天", "我下周三", "星期五"):
            for suffix in ("要做啥", "还有什么安排", "有没有安排", "还要做什么"):
                self.assertEqual(self.call(day + suffix)["kind"], "agenda")
            for suffix in ("去写生不", "有会么", "不去写生", "去写生吧", "开会还是去看展？"):
                self.assertIn(self.call(day + suffix)["kind"], ("chat", "clarify"))
        for text in (
            "我喜欢红茶，推荐几款",
            '用"明天开会"写一首诗',
            "明天99:99去读书",
            "2027年1月2日（周一）去读书",
        ):
            self.assertNotEqual(self.call(text)["kind"], "record")
        self.assertFalse(self.archive.list())

    def test_current_context_only(self):
        a = self.save("明天去还书")
        b = self.save("后天去排练")
        for latest in (
            dict(text="别保存我的偏好"),
            dict(kind="dismiss", text="明天可能去写生"),
            self.call("今天干嘛"),
        ):
            self.assertNotEqual(self.call("你归档了吗", recent=[latest, b])["kind"], "found")
            self.assertEqual(self.call("改到今天", recent=[latest, b])["kind"], "unclear")
        recent = [self.call("明天要做啥"), b]
        self.assertEqual(self.call("改到今天", recent=recent)["options"][0]["id"], a["items"][0])

    def test_corrected_body_is_not_a_duplicate(self):
        for text in ("我喜欢喝花茶", "明天去还书"):
            a = self.save(text)
            self.archive.update(a["items"][0], text="已取消")
            recent = [dict(a, text=text, createdAt=self.now.isoformat())]
            self.assertEqual(self.call("你归档了吗", recent=recent)["kind"], "missing")
            b = self.save(text)
            self.assertEqual(b["kind"], "saved")
            self.assertNotEqual(a["items"], b["items"])
            self.assertEqual(self.save(text)["items"], b["items"])
            self.assertEqual(self.archive.get(a["items"][0])["text"], "已取消")

    def test_confirmed_date_and_calendar_boundaries(self):
        for text, day in (("明天可能提交样章", "2026年12月31日"), ("我计划1月3日去写生", "2027年1月3日")):
            a = self.save(text)
            self.assertIn(day, a["lines"][0])
            self.assertEqual(self.call(day + "有什么安排")["items"], a["items"])
        self.save("我的生日是1月5日")
        self.assertFalse(self.call("1月5日干嘛")["items"])
        self.assertEqual(self.call("1月5日的安排改到明天")["kind"], "unclear")

    def test_clock_preserves_period_and_exact_match(self):
        a = self.save("明天下午三点去画室")
        self.assertIn("下午四点", self.call("改到四点", recent=[a])["options"][0]["text"])
        self.assertIn("上午九点", self.call("改到后天上午九点", recent=[a])["options"][0]["text"])
        b = self.save("后天13点去排练")
        for text in ("3点改到四点", "改到25:45", "改到明天10:75", "改到2027年1月2日（周一）"):
            self.assertEqual(self.call(text, recent=[b])["kind"], "unclear")
        c = self.save("今天下午开会")
        self.assertTrue(
            self.call("改到明天上午十点", recent=[c])["options"][0]["text"].endswith("上午十点开会")
        )
