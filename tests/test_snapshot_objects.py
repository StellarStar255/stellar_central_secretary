import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from secretary import attachment_editor, snapshot_objects, storage_copies
from secretary.server import Service


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service = Service(Path(tmp.name)/'library')
        self.addCleanup(self.service.close)
        self.archive = self.service.archive
        self.root = self.archive.root
        self.backups = self.service.backups
        self.storage = self.service.storage
        self.data = os.urandom(256*1024)
        self.key,_ = self.archive.add('Atlas','maps',filename='atlas.pdf',data=self.data)

    def blobs(self):
        return list(snapshot_objects.objects(snapshot_objects.store(self.backups.folder,self.backups.library_id)))

    def test_shared_objects_restore_and_independent_export(self):
        b = self.backups
        first = b.create('daily')
        self.archive.update(self.key,title='Revised')
        second = b.create('daily')
        blob, = self.blobs()
        self.assertGreater(blob.stat().st_size,len(self.data))
        self.assertLess(second['size'],len(self.data))
        self.assertEqual(b.status()['owned_bytes'],first['size']+second['size']+blob.stat().st_size)
        with zipfile.ZipFile(b.folder/(b.create()['id']+'.zip')) as archive:
            self.assertEqual(archive.read('files/'+self.key),self.data)
        (b.folder/(first['id']+'.json')).unlink()
        b.repair_indexes()
        self.assertTrue(b.owns(b.verify(first['id'])))
        b.restore(first['id'])
        self.assertEqual(self.archive.get(self.key)['title'],'Atlas')
        self.assertEqual((self.root/'files'/self.key).read_bytes(),self.data)

    def test_corruption_blocks_restore_and_next_snapshot_repairs(self):
        b = self.backups
        daily = b.create('daily')
        blob, = self.blobs()
        blob.write_bytes(b'broken')
        self.archive.update(self.key,title='Still live')
        with self.assertRaises((OSError,ValueError)):
            b.restore(daily['id'])
        self.assertEqual(self.archive.get(self.key)['title'],'Still live')
        b.create('daily')
        self.assertEqual(b.verify(daily['id'])['verification']['state'],'verified')
        blob.unlink()
        with self.assertRaises(ValueError):
            b.verify(daily['id'])

    def test_rotation_capacity_and_explicit_cleanup(self):
        b = self.backups
        b.configure({'folder':str(self.root.parent/'external')})
        b.limit=400_000
        b.create('daily')
        b.create('daily')
        blob, = self.blobs()
        self.assertEqual(len(b.entries()),2)
        self.assertEqual(self.storage.overview()['groups']['backups']['bytes'],
                         sum(p.stat().st_size for p in b.folder.rglob('*') if p.is_file()))
        plan=self.storage.preview()
        choice,=plan['items']
        self.storage.clean(dict(token=plan['token'],ids=[choice['id']],confirmed=True))
        self.assertTrue(blob.exists())
        self.assertEqual(len(b.entries()),1)
        self.archive.add('Globe','maps',filename='globe.jpg',data=os.urandom(250_000))
        with self.assertRaisesRegex(ValueError,'容量'):
            b.create('daily')
        self.assertEqual(self.blobs(),[blob])
        self.assertEqual(b.verify(b.entries()[0]['id'])['verification']['state'],'verified')

    def test_last_reference_and_unreadable_manifest(self):
        b=self.backups
        b.daily_keep=1
        daily=b.create('daily')
        blob,=self.blobs()
        extra=blob.parent/('a'*64)
        extra.write_bytes(b'unlinked')
        meta=b.folder/(daily['id']+'.json')
        value=meta.read_bytes()
        meta.write_bytes(b'{')
        snapshot_objects.collect(b.folder,b.library_id)
        self.assertTrue(extra.exists())
        meta.write_bytes(value)
        self.archive.delete(self.key,self.archive.get(self.key)['updated'])
        b.create('daily')
        self.assertFalse(blob.exists())
        self.assertFalse(extra.exists())

    def test_cache_excludes_profile_data_and_rechecks_browser(self):
        profile=self.root/'web-browser-profile'
        cache=profile/'Default'/'Cache'/'Cache_Data'
        cache.mkdir(parents=True)
        file=cache/'index'
        file.write_bytes(b'cache')
        cookies=profile/'Default'/'Cookies'
        cookies.write_bytes(b'keep')
        groups=self.storage.overview()['groups']
        self.assertEqual(groups['browser_cache']['bytes'],5)
        self.assertEqual(groups['browser_data']['bytes'],4)
        with patch.object(storage_copies,'usage',return_value='idle') as idle:
            plan=self.storage.preview()
            choice,=plan['items']
            request=dict(token=plan['token'],ids=[choice['id']],confirmed=True)
            idle.return_value='running'
            with self.assertRaises(ValueError):self.storage.clean(request)
            idle.return_value='idle'
            self.storage.clean(request)
        self.assertFalse(file.exists())
        self.assertTrue(cookies.exists())

    def test_expiry_preserves_open_changed_and_edit_copies(self):
        copy,_,_=attachment_editor.local_copy(self.archive,self.key)
        viewer=self.root/'open-files'/self.key/'atlas.pdf'
        viewer.write_bytes(self.data)
        old=time.time()-35*86400
        for path in (viewer,copy):os.utime(path,(old,old))
        with patch.object(storage_copies,'unused',return_value=False):
            storage_copies.expire_viewers(self.archive)
            self.assertTrue(viewer.exists())
        with patch.object(storage_copies,'unused',return_value=True):
            storage_copies.expire_viewers(self.archive)
            self.assertFalse(viewer.exists())
            self.assertTrue(copy.exists())
            plan=self.storage.preview()
            choice,=plan['items']
            copy.write_bytes(b'new edits')
            with self.assertRaises(ValueError):
                self.storage.clean(dict(token=plan['token'],ids=[choice['id']],confirmed=True))
            self.assertEqual(copy.read_bytes(),b'new edits')

    def test_viewer_changes_during_final_open_handle_check(self):
        viewer=self.root/'open-files'/self.key/'atlas.pdf'
        viewer.parent.mkdir(parents=True)
        viewer.write_bytes(self.data)
        old=time.time()-35*86400
        os.utime(viewer,(old,old))
        def released(path):
            if check.call_count==2:
                path.write_bytes(b'annotations saved while checking')
            return True
        with patch.object(storage_copies,'unused',side_effect=released) as check:
            storage_copies.expire_viewers(self.archive)
        self.assertTrue(viewer.exists())
        self.assertEqual(viewer.read_bytes(),b'annotations saved while checking')

    def test_daily_rotation_with_changed_files_and_reopen(self):
        from secretary.local_backups import Backups
        b=self.backups
        b.configure({'daily_keep':3})
        expected={}
        for i in range(10):
            if i%2==0:
                self.archive.add(f'Card {i}', 'collection', filename=f'{i}.png', data=os.urandom(8192))
            snap=b.create('daily')
            expected[snap['id']]={p.name:p.read_bytes() for p in (self.root/'files').iterdir()}
            b=Backups(self.archive)
            self.assertEqual(len(b.entries()),min(3,i+1))
        for e in b.entries():
            b.restore(e['id'])
            self.assertEqual({p.name:p.read_bytes() for p in (self.root/'files').iterdir()},expected[e['id']])

    def test_shared_folder_isolation_after_pruning(self):
        other=Service(self.root.parent/'second')
        self.addCleanup(other.close)
        other.archive.add('Other','catalogue',filename='sample.pdf',data=self.data)
        for b in (self.backups,other.backups):
            b.configure({'folder':str(self.root.parent/'shared'),'daily_keep':1})
            b.create('daily')
        daily=next(e for e in other.backups.entries() if other.backups.owns(e))
        self.archive.delete(self.key,self.archive.get(self.key)['updated'])
        self.backups.create('daily')
        self.assertEqual(self.blobs(),[])
        self.assertEqual(other.backups.verify(daily['id'])['verification']['state'],'verified')

    def test_manual_cleanup_rechecks_after_editor_releases_file(self):
        copy,_,_=attachment_editor.local_copy(self.archive,self.key)
        old=time.time()-35*86400
        os.utime(copy,(old,old))
        with patch.object(storage_copies,'unused',return_value=True):
            plan=self.storage.preview()
        choice,=plan['items']
        def released(path):
            if check.call_count==2:
                path.write_bytes(b'edited')
            return True
        with patch.object(storage_copies,'unused',side_effect=released) as check:
            result=self.storage.clean(dict(token=plan['token'],ids=[choice['id']],confirmed=True))
        self.assertEqual(result['removed'],[])
        self.assertEqual(result['failed'],[copy.name])
        self.assertEqual(copy.read_bytes(),b'edited')
