import tempfile
import threading
import unittest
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
