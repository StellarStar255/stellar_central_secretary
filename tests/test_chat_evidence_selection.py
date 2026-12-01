import json
import tempfile
import unittest
from datetime import date, timedelta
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
