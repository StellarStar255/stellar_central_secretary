import tempfile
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
