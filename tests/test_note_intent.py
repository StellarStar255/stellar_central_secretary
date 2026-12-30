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
