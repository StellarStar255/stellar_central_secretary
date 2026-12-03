import base64
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from secretary.backup_import import import_backup
from secretary.core import Archive
from secretary.server import Service


class BackupImportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = Service(Path(self.temp.name) / 'source')
        self.target = Archive(Path(self.temp.name) / 'target')

    def tearDown(self):
        self.source.close()
        self.temp.cleanup()

    def backup(self):
        return self.source.backup()

    def test_round_trip_merge_original_search_and_duplicates(self):
        original = '资料原文件：火星气候'.encode()
        item, _ = self.source.archive.add('研究资料', '火星气候研究正文', filename='研究.txt', data=original)
        self.source.archive.update(item, summary='研究摘要', tags=['天文'], category='研究', state='ready')
        self.target.add('已有笔记', '已有知识保留')
        result = import_backup(self.target, self.backup())
        self.assertEqual(result, {'imported': 1, 'skipped': 0, 'total': 1})
        restored = next(i for i in self.target.export() if i['filename'])
        self.assertNotEqual(restored['id'], item)
        self.assertEqual(restored['summary'], '研究摘要')
        self.assertEqual(restored['tags'], ['天文'])
        self.assertEqual((self.target.root / 'files' / restored['id']).read_bytes(), original)
        self.assertTrue(self.target.retrieve('火星气候'))
        self.target.update(restored['id'], summary='本机修改保留')
        self.assertEqual(import_backup(self.target, self.backup())['skipped'], 1)
        self.assertEqual(self.target.get(restored['id'])['summary'], '本机修改保留')
        self.assertEqual(len(self.target.list()), 2)

    def test_failed_capture_import_keeps_original_and_successful_retry_verifies(self):
        url='https://fieldnotes.example.invalid/garden'
        def capture(text):
            raw=json.dumps({'url':url,'text':text,'archive_only':True}).encode()
            body={'filename':'garden.knowledge.json','data':base64.b64encode(raw).decode()}
            return body,raw
        empty,old_bytes=capture('')
        complete,new_bytes=capture('The public garden opens in spring.')
        ident=self.source.ingest(empty)['item']['id']
        original=self.source.archive.root/'files'/ident
        before=self.source.archive.get(ident)
        with patch.object(self.source.archive,'_index',side_effect=RuntimeError('index failure')):
            with self.assertRaisesRegex(RuntimeError,'index failure'):
                self.source.ingest(complete)
        self.assertEqual(self.source.archive.get(ident),before)
        self.assertEqual(original.read_bytes(),old_bytes)
        self.assertTrue(self.source.ingest(complete)['updated'])
        self.assertEqual(original.read_bytes(),new_bytes)
        self.assertEqual(self.source.archive.get(ident)['digest'],hashlib.sha256(new_bytes).hexdigest())
        self.assertEqual(self.source.backups.create()['verification']['state'],'verified')
        # A historical record may retain the digest of its first link-only file.
        with self.source.archive.db() as db:
            db.execute('UPDATE items SET digest=? WHERE id=?',(hashlib.sha256(old_bytes).hexdigest(),ident))
        self.assertFalse(self.source.ingest(complete)['updated'])
        self.assertEqual(self.source.backups.create()['verification']['state'],'verified')
        with patch.object(self.source.archive,'_index',side_effect=RuntimeError('index failure')):
            with self.assertRaises(RuntimeError):
                self.source.archive.add(filename='new.txt',text='Second book',data=b'Another original')
        self.assertEqual(list(original.parent.iterdir()),[original])

    def test_saved_capture_retains_kind_policy_and_identity_after_merge(self):
        url='https://fieldnotes.example.invalid/list'
        saved=self.source.ingest({'text':'归档：花园书单\n'+url})['item']
        raw=json.dumps({'url':url,'text':'A garden reading list.','archive_only':True}).encode()
        body={'filename':'list.knowledge.json','data':base64.b64encode(raw).decode()}
        self.source.ingest(body)
        backup=self.backup()
        self.assertEqual(import_backup(self.target,backup)['imported'],1)
        self.assertEqual(import_backup(self.target,backup)['skipped'],1)
        row,=self.target.list()
        item=self.target.get(row['id'])
        self.assertEqual((item['kind'],item['state'],item['user_context']),('link','saved','花园书单'))
        self.assertTrue(item['company_data'])
        self.assertEqual((self.target.root/'files'/item['id']).read_bytes(),raw)
        legacy=Archive(Path(self.temp.name)/'legacy')
        legacy.add('花园书单',saved['text'])
        self.assertEqual(import_backup(legacy,backup)['skipped'],1)
        self.assertEqual(len(legacy.list()),1)

    def test_invalid_archive_does_not_mutate(self):
        item, _ = self.source.archive.add('测试', '完整原件正文', filename='a.txt', data=b'original')
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('archive.json', json.dumps(self.source.archive.export()))
        with self.assertRaisesRegex(ValueError, '缺少资料原文件'):
            import_backup(self.target, buffer.getvalue())
        self.assertEqual(self.target.list(), [])
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('archive.json', '[]')
            z.writestr('../escape', 'bad')
        with self.assertRaisesRegex(ValueError, '无效路径'):
            import_backup(self.target, buffer.getvalue())

    def test_legacy_bookmark_import_recognizes_url_and_restores_saved_state(self):
        url = 'https://shelves.example.invalid/poems'
        old = {'id': 'a' * 32, 'kind': 'note', 'text': '收藏：诗集\n' + url,
               'state': 'processing', 'error': 'interrupted'}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as backup:
            backup.writestr('archive.json', json.dumps([old]))
        data = buffer.getvalue()
        self.assertEqual(import_backup(self.target, data)['imported'], 1)
        row, = self.target.list()
        self.assertEqual((row['kind'], row['url'], row['state']), ('link', url, 'saved'))
        self.assertFalse(self.target.get(row['id'])['error'])
        current = self.source.ingest({'text': '归档：本月选读\n' + url})['item']
        self.assertEqual(import_backup(self.source.archive, data)['skipped'], 1)
        self.assertEqual(self.source.archive.get(current['id'])['text'], current['text'])

    def test_merge_keeps_company_protection_on_an_existing_copy(self):
        content = 'Spring reading club programme'
        existing, _ = self.target.add('My edition', content)
        self.source.ingest({'text': content, 'company_data': True, 'archive_only': True})
        self.assertEqual(import_backup(self.target, self.backup())['skipped'], 1)
        current = self.target.get(existing)
        self.assertTrue(current['company_data'])
        self.assertEqual(current['title'], 'My edition')

    def test_recovery_preserves_unrecognized_work_directory_contents(self):
        stage = self.target.root / '.stellar-original-write'
        stage.mkdir()
        original = stage / 'reading-list.txt'
        original.write_bytes(b'Books about gardens')
        with self.assertRaisesRegex(ValueError, '已保留'):
            Archive(self.target.root)
        self.assertEqual(original.read_bytes(), b'Books about gardens')

    def test_index_failure_rolls_back_rows_and_originals(self):
        self.source.archive.add('原件', '正文', filename='a.txt', data=b'original')
        with patch.object(self.target, '_index', side_effect=RuntimeError('index failure')):
            with self.assertRaisesRegex(RuntimeError, 'index failure'):
                import_backup(self.target, self.backup())
        self.assertEqual(self.target.list(), [])
        self.assertEqual(list((self.target.root / 'files').iterdir()), [])

    def test_browser_preferences_persist_and_legacy_settings_preserve_them(self):
        self.assertTrue(self.target.settings()['capture_background'])
        self.assertTrue(self.target.settings()['capture_close_tabs'])
        self.target.configure('codex', False, False, False)
        self.target.configure('codex', True)
        reopened = Archive(self.target.root)
        self.assertFalse(reopened.settings()['capture_background'])
        self.assertFalse(reopened.settings()['capture_close_tabs'])
