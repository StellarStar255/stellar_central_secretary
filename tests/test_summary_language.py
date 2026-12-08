import io
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from secretary import ai, model_api, summary_language
from secretary.server import Service


class SummaryLanguageTests(unittest.TestCase):
    def test_auto_ignores_capture_markers_and_falls_back_for_short_sources(self):
        self.assertEqual(summary_language.detect('【部分对话归档】最近 20 轮，仅供核对\nThe garden will open on Saturday.'), 'en')
        self.assertEqual(summary_language.detect('English Report.pdf\n[第 5 页]\n这是一份以中文写成的会议记录。'), 'zh')
        self.assertIsNone(summary_language.detect('https://example.com/english-words\nGarden reference photo.png'))
        with summary_language.preferences({'summary_language':'auto','ui_language':'en'}):
            self.assertEqual(summary_language.resolve('123'), 'en')

    def test_short_texts_and_english_capture_headers(self):
        header = ('[Loaded webpage capture] Text snapshot at 2026-07-01T12:34:56+00:00. '
                  'Scope: displayed, already-loaded text. Collapsed, paginated and unloaded content is not included. '
                  'Only the first 120,000 characters are included.')
        for sample, code in [('Add a small button.', 'en'), ('A água é azul.', 'pt'), ('È già qui.', 'it'),
                             ('Bonjour tout le monde.', 'fr'), ('Nos vemos el miércoles.', 'es'),
                             ('ｶﾀｶﾅﾉﾒﾓ', 'ja'), ('会议安排已经确定，明天上午十点出发。商品名为「さ」。', 'zh'),
                             ('鳥兒飛過藍天。', 'zh-Hant'), ('這是一場音乐会，欢迎大家参加。', 'zh')]:
            with self.subTest(sample=sample):
                self.assertEqual(summary_language.detect(header+'\n\n'+sample), code)
                scope = summary_language.scope_text(header, code)
                self.assertIn('2026-07-01T12:34:56+00:00', scope)
                cap = '本次最多保留前 12 万字符。'
                self.assertIn(cap if code=='zh' else summary_language.catalogue(code)[cap],scope)
                if code != 'en':
                    self.assertNotIn('Text snapshot at', scope)
        self.assertIsNone(summary_language.detect(header))

    def test_additional_summary_languages(self):
        samples = {'fr': 'Le jardin sera ouvert demain.', 'es': 'El jardín está abierto hoy.',
                   'ja': '土曜日に図書館が開きます。', 'ru': 'Библиотека открыта в субботу.',
                   'ar': 'تفتح المكتبة أبوابها يوم السبت.', 'de': 'Der Garten ist am Samstag geöffnet.', 'it': 'Il giardino sarà aperto al pubblico.',
                   'pt': 'O jardim está aberto para todos os visitantes.', 'zh-Hant': '這份會議記錄已經整理完成。'}
        for code, sample in samples.items():
            with self.subTest(code=code):
                self.assertEqual(summary_language.detect(sample), code)
                with summary_language.preferences({'summary_language':code,'ui_language':'zh'}):
                    self.assertEqual(summary_language.resolve('123'), code)
                self.assertIn(summary_language.LANGUAGES[code], ai.model_rules(code))
                scope = summary_language.scope_text('【PDF OCR概览：第 3–5 页 / 共 80 页】',code)
                self.assertIn('3–5',scope)
                self.assertIn('80',scope)

    def test_stored_preference_applies_to_summary_jobs_without_changing_existing_summaries(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(folder)
            try:
                item, _ = service.archive.add('中文资料', '请在周末前完成这份中文会议记录。')
                service.archive.update(item,summary='先前已保存的摘要')
                self.assertEqual(service.archive.settings()['summary_language'],'auto')
                service.save_settings({'backend':'codex','auto_ai':False,'summary_language':'en'})
                self.assertEqual(service.archive.settings()['summary_language'],'en')
                self.assertEqual(service.archive.get(item)['summary'],'先前已保存的摘要')
                with patch.object(ai,'run',return_value='{"summary":"Finish writing the meeting notes by the weekend.","tags":[]}') as model:
                    service.process(item)
                self.assertIn('in English',model.call_args.args[0])
                self.assertEqual(service.archive.get(item)['summary'],'Finish writing the meeting notes by the weekend.')
                self.assertIsNone(summary_language.output.get())
                self.assertEqual(ai.model_rules(),ai.RULES)
            finally:
                service.close()

    def test_english_pdf_coverage_and_all_segment_calls_use_english(self):
        with summary_language.preferences({'summary_language':'en','ui_language':'zh'}):
            source='[第 1 页]\n'+('Water when the soil is dry. '*1000)
            with patch.object(ai,'run',side_effect=['Section one notes','Section two notes','{"summary":"A plant care guide.","tags":[]}']) as model:
                fields=ai.summary_fields({'title':'PDF','text':source,'filename':'guide.pdf'},'codex',full_pdf=True)
        self.assertEqual(model.call_count,3)
        self.assertTrue(all('in English' in call.args[0] for call in model.call_args_list))
        self.assertTrue(fields['summary'].startswith('[Full PDF summary]'))

    def test_api_system_rules_receive_summary_language(self):
        response=io.BytesIO(b'{"choices":[{"message":{"content":"English result"}}]}')
        opener=Mock()
        opener.open.return_value=response
        config={**model_api.DEFAULT,'base_url':'http://localhost:1234/v1','use_key':False}
        with patch.object(model_api.urllib.request,'build_opener',return_value=opener):
            model_api.complete(config,'Test',[],summary_language='en')
        payload=json.loads(opener.open.call_args.args[0].data)
        self.assertIn('in English',payload['messages'][0]['content'])
