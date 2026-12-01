import json
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from secretary.server import Service


class EvidenceSelectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.service = Service(directory.name)
        self.addCleanup(self.service.close)
        self.archive = self.service.archive
        self.archive.configure('codex', False)
        self.question = '这周六同学聚餐'

    def test_mixed_library_preview_answer_and_removal(self):
        saturday = date.today() + timedelta(days=5-date.today().weekday())
        self.archive.add('Higgs 模型', '想继续抠细节的同学，建议先看原视频。')
        self.archive.add('公司聚餐', '周六公司全员聚餐。')
        self.archive.add('旧通知', f'{saturday-timedelta(days=7)} 和同学聚餐。')
        current, _ = self.archive.add('班级通知', f'{saturday} 和老同窗一起吃饭。')
        for question in (self.question, self.question+'在哪里？'):
            stages = []
            with patch('secretary.ai.run', return_value='班级通知。[1]') as model:
                result = self.service.ask_library(question, progress=lambda *stage: stages.append(stage))
            model.assert_called_once()
            passages = json.loads(model.call_args.args[0].split('\n',1)[1])['passages']
            self.assertEqual([p['title'] for p in passages], ['班级通知'])
            previews = [p['item_id'] for stage, rows in stages if stage=='excerpts' for p in rows]
            self.assertEqual(previews, [current])
            self.assertEqual(result['sources'][0]['item_id'], current)
        self.archive.trash_item(current, self.archive.get(current)['updated'])
        with patch('secretary.ai.run', side_effect=AssertionError('No supporting records')):
            stages = []
            result = self.service.ask_library(self.question, progress=lambda *stage: stages.append(stage))
            self.assertEqual(result['answer_evidence']['kind'], 'no_match')
            self.assertFalse(any(stage=='excerpts' for stage, _ in stages))

    def test_old_exact_wording_uses_original_message_date(self):
        old = (date.today()-timedelta(weeks=2)).isoformat()+'T09:00:00+08:00'
        self.service.ingest({'text':self.question,'note_reference':old,'archive_only':True})
        with patch('secretary.ai.run', side_effect=AssertionError('Only an old record exists')):
            result = self.service.ask_library(self.question)
        self.assertEqual(result['answer_evidence']['kind'],'no_match')

    def test_undated_partial_evidence_and_conversational_reply(self):
        self.archive.add('班级讨论', '同学聚餐，日期待定。')
        with patch('secretary.ai.run',return_value='同学聚餐的日期待定。[1]') as model:
            result = self.service.ask_library(self.question)
        self.assertIn('日期待定',model.call_args.args[0])
        self.assertEqual(result['answer_evidence']['passage_count'],1)
        history = [dict(question='聊聊周末吧',answer='你这周六有什么安排？',source_ids=[])]
        with patch('secretary.ai.run',side_effect=AssertionError('Answer supplied by user')):
            result = self.service.ask_library(self.question,history)
        self.assertEqual(result['answer_evidence']['kind'],'local')
        self.assertEqual(result['sources'],[])
        self.assertEqual(len(self.archive.list()),1)

    def test_single_incidental_bigram_is_not_enough_on_literal_fallback(self):
        self.archive.add('旅游', '参观当地矿石博物馆。')
        with patch('secretary.ai.run',return_value='{}') as model:
            result = self.service.ask_library('矿石晶体光谱')
        model.assert_called_once()
        self.assertEqual(result['answer_evidence']['kind'],'no_match')

    def test_literal_english_question_matches_its_subject(self):
        from secretary.knowledge_chat import keyword_evidence
        self.archive.add('Noise', 'What is the plan for today?')
        item, _ = self.archive.add('Synthetic source', 'Synthetic searchable reference material')
        hits = keyword_evidence(self.archive, 'What is the synthetic reference?', 4)
        self.assertEqual([hit['item_id'] for hit in hits], [item])

    def test_explicit_day_ranks_above_undated_event(self):
        self.archive.add('同学聚餐', '班级聚餐日期待定。')
        current,_ = self.archive.add('班级通知', '这周六跟同窗吃饭。')
        with patch('secretary.ai.run',return_value='时间见通知。[1]') as model:
            result = self.service.ask_library(self.question)
        payload=json.loads(model.call_args.args[0].split('\n',1)[1])
        self.assertEqual(len(payload['passages']),2)
        self.assertEqual(result['sources'][0]['item_id'],current)

    def test_other_topics_may_require_two_concepts_in_one_source(self):
        self.archive.add('青杉项目', '介绍新人入职。')
        self.archive.add('其他项目', '报销流程。')
        self.archive.add('青杉说明', '差旅费用如何报销。')
        plan = json.dumps(dict(queries=['青杉','报销'],required_groups=[['青杉'],['报销','费用核销']]),ensure_ascii=False)
        with patch('secretary.ai.run',side_effect=[plan,'有报销说明。[1]']) as model:
            self.service.ask_library('找下青杉的报销说明')
        payload = json.loads(model.call_args.args[0].split('\n',1)[1])
        self.assertEqual([p['title'] for p in payload['passages']],['青杉说明'])

    def test_date_and_people_belong_to_the_same_event_entry(self):
        from secretary.event_evidence import EventQuery
        event = EventQuery.parse(self.question)
        cases = [
            ('周记', '上周六同学聚餐，这周六公司团建。', 0),
            ('周记', '上周六同学聚餐，而这周六公司团建。', 0),
            ('周记', '上周六：\n同学聚餐。\n这周六：\n公司团建。', 0),
            ('同学聚餐', '上周六活动结束。这周六同事吃饭。', 0),
            ('周记', '2001年1月1日观影。\n这周六和同学吃饭。', 2),
            ('周记', '这周六：\n和同学吃饭。', 2),
            ('周记', '这周六同学聚餐，预计10-12人，每位80-90元。', 2),
            ('周记', '和同学吃饭。\n日期：上周六。', 0),
            ('周记', '和同学吃饭。\n日期：这周六。', 2),
        ]
        for title, text, score in cases:
            with self.subTest(text=text):
                hit = dict(title=title,text=text,created=date.today().isoformat())
                self.assertEqual(event.strength(hit),score)

    def test_preview_shows_current_entry_when_old_one_has_more_matching_words(self):
        self.archive.add('班级日志','上周六同学聚餐在甲地。这周六老同窗吃饭在乙地。')
        stages = []
        with patch('secretary.ai.run',return_value='在乙地。[1]'):
            self.service.ask_library(self.question,progress=lambda *stage: stages.append(stage))
        rows = next(rows for name,rows in stages if name=='excerpts')
        self.assertEqual([p['text'] for p in rows],['这周六老同窗吃饭在乙地'])

    def test_current_record_survives_many_better_ranked_old_matches(self):
        for i in range(140):
            self.archive.add('同学聚餐',f'这周六同学聚餐 {i}')
        with self.archive.db() as db:
            db.execute("UPDATE items SET created=?",((date.today()-timedelta(weeks=2)).isoformat(),))
        wanted,_ = self.archive.add('同学聚餐','这周六同学聚餐，地点是新食堂。')
        with patch('secretary.ai.run',return_value='新食堂。[1]') as model:
            result = self.service.ask_library(self.question)
        self.assertEqual(result['sources'][0]['item_id'],wanted)
        self.assertEqual(len(json.loads(model.call_args.args[0].split('\n',1)[1])['passages']),1)

    def test_followup_and_semantic_rank_cannot_resurrect_unrelated_sources(self):
        wrong,_ = self.archive.add('Higgs 模型','同学们来讨论模型。')
        hit = self.archive.retrieve('Higgs')[0]
        history = [dict(question='上一次读的是什么',answer='模型。[1]',source_ids=[wrong])]
        plan = json.dumps(dict(queries=['同学'],followup=True))
        with patch.object(self.service.semantic,'search',return_value=[dict(hit,semantic_score=0.99)]), \
                patch('secretary.ai.run',return_value=plan) as model:
            result = self.service.ask_library(self.question,history)
        model.assert_called_once()
        self.assertEqual(result['answer_evidence']['kind'],'no_match')
        self.assertEqual(result['sources'],[])

    def test_relative_preview_uses_saved_message_day_for_later_archiving(self):
        original = '下周六跟老同学吃饭'
        earlier = datetime.combine(date.today()-timedelta(weeks=1),time(12)).astimezone().isoformat()
        self.service.ingest(dict(text=original,note_reference=earlier,archive_only=True))
        stages = []
        with patch('secretary.ai.run',return_value='可以确认安排。[1]'):
            self.service.ask_library(self.question,progress=lambda *stage: stages.append(stage))
        rows = next(rows for name,rows in stages if name=='excerpts')
        self.assertEqual([p['text'] for p in rows],[original])

    def test_date_only_body_and_yearless_date_across_new_year(self):
        from secretary.event_evidence import EventQuery
        event = EventQuery(('吃饭','聚餐'),('同学',),date(2027,1,2))
        for body,created,expected in [
            ('日期：2027年1月2日','2026-12-31',2),
            ('1月2日','2026-12-31',2),
            ('1月2日','2025-12-31',0),
            ('地点待定。','2026-12-31',1),
        ]:
            with self.subTest(body=body,created=created):
                self.assertEqual(event.strength(dict(title='同学聚餐',text=body,created=created)),expected)

    def test_explicit_event_location_after_topic_switch_needs_only_answer_model(self):
        old,_ = self.archive.add('模型文章','听讲座的同学们。')
        self.archive.add('班级安排','同学聚餐考虑在青禾厅，日期待定。')
        history = [dict(question='模型讲座说什么？',answer='训练方法。[1]',source_ids=[old])]
        with patch('secretary.ai.run',return_value='日期待定。[1]') as model:
            result = self.service.ask_library(self.question+'在哪里？',history)
        model.assert_called_once()
        sent = json.loads(model.call_args.args[0].split('\n',1)[1])
        self.assertEqual(sent['history'],[])
        self.assertEqual([p['title'] for p in sent['passages']],['班级安排'])
        self.assertEqual(result['timings']['model_calls'],1)
