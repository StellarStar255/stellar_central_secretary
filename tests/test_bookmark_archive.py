import base64
import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from secretary.backup_import import import_backup
from secretary.server import Service
from secretary.library import query
from secretary.links import bookmark_url


class BookmarkArchiveTests(unittest.TestCase):
    def test_url_in_query_and_ambiguous_commands(self):
        url = 'https://catalog.example.invalid/open?next=https://pages.example.invalid/book#notes'
        self.assertEqual(bookmark_url('收藏：\n书目\n' + url), url)
        self.assertFalse(bookmark_url('归档：\ncurl '+chr(92)+'\n'+url))
        self.assertFalse(bookmark_url('归档：\n'+url+'，https://example.invalid/'))

    def test_resave_failed_bookmark_with_auto_summary_enabled(self):
        text = '归档\n\n春季书单\nhttps://catalog.example.invalid/spring'
        with tempfile.TemporaryDirectory() as root:
            service = Service(root)
            try:
                service.archive.configure('codex', True)
                with patch.object(service,'queue') as queue:
                    item = service.ingest({'text':text})['item']
                    self.assertEqual(item['state'],'saved')
                    service.archive.update(item['id'],state='error',error='fixture error')
                    recovered = service.ingest({'text':text})['item']
                    self.assertEqual((recovered['id'], recovered['state'], recovered['error']),
                                     (item['id'], 'saved', ''))
                    queue.assert_not_called()
            finally:
                service.close()

    def test_interrupted_save_and_older_pending_bookmark_restart_locally(self):
        text = '保存：\n散步书单\nhttps://books.example.invalid/walk'
        with tempfile.TemporaryDirectory() as root:
            service = Service(root)
            try:
                with patch.object(service.archive,'get',side_effect=RuntimeError('simulated interruption')):
                    with self.assertRaisesRegex(RuntimeError,'interruption'):
                        service.ingest({'text':text})
                item, = service.archive.list()
                self.assertEqual(item['state'],'saved')
                service.archive.update(item['id'],state='pending')
                note,_ = service.archive.add('普通笔记','可整理的普通正文')
            finally:
                service.close()
            restarted = Service(root)
            try:
                self.assertEqual(restarted.archive.get(item['id'])['state'],'saved')
                self.assertEqual(restarted.archive.get(note)['state'],'pending')
            finally:
                restarted.close()

    def test_copy_of_empty_link_cannot_overwrite_active_capture(self):
        url = 'https://books.example.invalid/summer'
        with tempfile.TemporaryDirectory() as root:
            service = Service(root)
            try:
                ident,_ = service.archive.add('夏季书目',url=url)
                before = service.archive.get(ident)
                service.captures[ident] = threading.Event()
                with self.assertRaisesRegex(ValueError,'正在处理'):
                    service.ingest({'text':'归档：\n夏季书目\n'+url})
                self.assertEqual(service.archive.get(ident), before)
            finally:
                service.captures.clear()
                service.close()

    def test_first_capture_fills_bookmark_and_preserves_caption(self):
        from secretary import browser_reader, extension_chat
        url = 'https://books.example.invalid/list?edition='+'s'*100
        caption = '今年的书单'
        for path in ('extension', 'file', 'browser', 'partial'):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as root:
                service = Service(root)
                try:
                    service.archive.configure('codex',False)
                    item = service.ingest({'text':'归档：\n'+caption+'\n'+url})['item']
                    captured = 'Reading list for autumn.'
                    if path=='partial':
                        captured = browser_reader.PARTIAL_PREFIX+'\n'+captured
                    if path=='extension':
                        payload = {'text':captured,'url':url,'title':'Reading list',
                                   'browser_extension':True,'extension_event_id':'b'*32}
                        result = extension_chat.ingest(service,payload)
                        self.assertTrue(result['updated'])
                        self.assertTrue(result['chat_synced'])
                        self.assertFalse(extension_chat.ingest(service,payload)['updated'])
                    elif path=='file':
                        body=json.dumps({'title':'Reading list','text':captured,'url':url}).encode()
                        imported=service.ingest({'filename':'reading.knowledge.json','data':base64.b64encode(body).decode()})
                        self.assertTrue(imported['updated'])
                        self.assertEqual((service.archive.root/'files'/item['id']).read_bytes(),body)
                    else:
                        ident = item['id']
                        service.login_confirmations[ident] = threading.Event()
                        result = {'title':'Reading list','text':captured,'partial':path=='partial'}
                        with patch('secretary.capture_worker.run',return_value=result):
                            service.capture(ident,threading.Event(),False)
                    saved = service.archive.get(item['id'])
                    self.assertEqual(saved['state'],'saved')
                    self.assertEqual(saved['text'],captured)
                    self.assertEqual(saved['user_context'],caption)
                    again=service.ingest({'text':'归档：\n'+caption+'\n'+url})
                    self.assertFalse(again['updated'])
                    self.assertEqual(again['item']['user_context'],caption)
                    self.assertEqual(saved['url'],url)
                    self.assertEqual(len(service.archive.list()),1)
                    self.assertTrue(service.archive.retrieve(caption))
                finally:
                    service.close()

    def test_cancelled_bookmark_capture_remains_saved_after_restart(self):
        from secretary import browser_reader
        text = '归档：春季书目\nhttps://books.example.invalid/spring'
        with tempfile.TemporaryDirectory() as root:
            service = Service(root)
            try:
                item = service.ingest({'text':text})['item']
                started = threading.Event()
                def wait_for_stop(kind,url,profile,notify,stop,*args,**kwargs):
                    started.set()
                    self.assertTrue(stop.wait(5))
                    raise browser_reader.CaptureCancelled('已停止读取。')
                with patch('secretary.capture_worker.run',side_effect=wait_for_stop):
                    service.start_capture(item['id'])
                    self.assertTrue(started.wait(5))
                    self.assertTrue(service.cancel_capture(item['id'])['stopped'])
                self.assertEqual(service.archive.get(item['id'])['state'],'saved')
                # Simulate the next read being interrupted before its callback.
                service.archive.update(item['id'],state='waiting_login')
            finally:
                service.close()
            restarted = Service(root)
            try:
                self.assertEqual(restarted.archive.get(item['id'])['state'],'saved')
            finally:
                restarted.close()

    def test_first_commit_includes_capture_policy_and_annotation(self):
        url='https://reading.example.invalid/list'
        for first_bookmark,save_only in ((False,True),(True,True),(True,False)):
            with self.subTest(first_bookmark=first_bookmark,save_only=save_only), tempfile.TemporaryDirectory() as root:
                service=Service(root)
                try:
                    service.archive.set_company_mode(True)
                    if first_bookmark:service.ingest({'text':'收藏：诗歌\n'+url})
                    original_db=service.archive.db
                    @contextmanager
                    def interrupt_after_write(*args,**kwargs):
                        with original_db(*args,**kwargs) as db:
                            yield db
                            written=db.total_changes
                        if written:raise RuntimeError('test interruption after commit')
                    with patch.object(service.archive,'db',interrupt_after_write):
                        with self.assertRaisesRegex(RuntimeError,'after commit'):
                            service.ingest({'url':url,'text':'Library reading at noon.','context':'书会',
                                            'archive_only':save_only})
                finally:service.close()
                restarted=Service(root)
                try:
                    row,=restarted.archive.list()
                    item=restarted.archive.get(row['id'])
                    self.assertEqual(item['state'],'saved' if save_only else 'pending')
                    self.assertTrue(item['company_data'])
                    self.assertIn('书会',item['user_context'])
                    self.assertTrue(restarted.archive.retrieve('书会'))
                    if not save_only:
                        with patch('secretary.ai.run') as model:
                            restarted.queue(item['id'])
                            self.assertEqual(restarted.archive.get(item['id'])['state'],'saved')
                            model.assert_not_called()
                finally:restarted.close()

    def test_repeat_restore_and_legacy_edits(self):
        url = 'https://catalog.example.invalid/collection?sort=date#spring'
        text = '归档：\n\n阅读记录\n' + url
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as destination:
            service = Service(folder)
            restored = Service(destination)
            try:
                for app in (service, restored):
                    app.archive.configure('codex', False)
                with patch('secretary.server.fetch_page', side_effect=AssertionError('unexpected fetch')):
                    def save(app, value):
                        return app.ingest({'text': value, 'archive_only': True})
                    initial = save(service, text)
                    ident = initial['item']['id']
                    other = text.replace('阅读记录', '阅读计划')
                    for value in (text, other, other):
                        result = save(service, value)
                        self.assertFalse(result['created'])
                        self.assertEqual(result['item']['id'], ident)
                    item = service.archive.get(ident)
                    self.assertEqual(item['text'], text)
                    self.assertEqual(item['user_context'].count('阅读计划'), 1)
                    import_backup(restored.archive, service.backup())
                    self.assertFalse(save(restored, text)['created'])
                    self.assertEqual(len(restored.archive.list(kind='link')), 1)

                    old = url.replace('spring','autumn')
                    legacy, _ = service.archive.add('旧书目', text.replace(url, old))
                    self.assertEqual(save(service, other.replace(url, old))['item']['id'], legacy)
                    service.archive.update(legacy, text='普通文字')
                    self.assertEqual(service.archive.get(legacy)['url'], old)
                    rows=query(service.archive, kind='link')['items']
                    self.assertIn((legacy,old), [(v['id'],v['url']) for v in rows])
            finally:
                restored.close()
                service.close()
