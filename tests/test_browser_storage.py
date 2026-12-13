"""Synthetic browser profiles. No live Chrome or personal data."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from secretary import browser_storage as bs, storage_copies
from secretary.server import Service


class BrowserStorageTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service=Service(Path(tmp.name)/'library')
        self.addCleanup(self.service.close)
        self.storage=self.service.storage
        self.root=self.service.archive.root
        self.chat,self.web=[self.root/name for name in storage_copies.PROFILES]
        self.web.mkdir()
        (self.web/'Local State').write_text('{}')
        self.chat.mkdir()
        (self.chat/'Local State').write_text('{}')
        idle=patch.object(storage_copies,'usage',return_value='idle')
        self.usage=idle.start()
        self.addCleanup(idle.stop)

    def file(self,name,size=7,profile=None):
        path=(profile or self.web)/name
        path.parent.mkdir(exist_ok=True,parents=True)
        with path.open('wb') as stream:stream.truncate(size)
        return path

    def request(self,plan,profile=None):
        name=(profile or self.web).name
        return dict(profile=name,confirm_profile=name,confirmed=True,token=plan['token'])

    def test_offline_action_survives_full_cleanup_list(self):
        target=self.file('Default/Service Worker/CacheStorage/catalog/index')
        for n in range(500):
            key=f'{n:032x}'
            (self.service.uploads.folder/(key+'.json')).write_text('{"updated":1}')
            self.service.uploads.path(key).write_bytes(b'book')
        plan=self.storage.preview()
        self.assertEqual(len(plan['items']),500)
        choices=[i['id'] for i in plan['items'] if i['kind']=='browser_offline']
        self.assertEqual(len(choices),1)
        result=self.storage.clean(dict(token=plan['token'],ids=choices,confirmed=True))
        self.assertEqual(result['removed'],choices)
        self.assertFalse(target.exists())
        self.assertTrue(self.service.uploads.path(key).exists())

    def test_site_and_directory_accounting(self):
        self.file('Default/IndexedDB/https_garden.example.invalid_0.indexeddb.leveldb/log',40)
        self.file('Default/WebStorage/42/CacheStorage/data',10)
        self.file('Default/WebStorage/99/CacheStorage/data',55)
        self.file('Default/Local Storage/leveldb/log',77)
        self.file('Default/Cookies').write_bytes(b'private-sentinel')
        with sqlite3.connect(self.web/'Default/WebStorage/QuotaManager') as db:
            db.execute('CREATE TABLE buckets(id INTEGER,host TEXT)')
            db.executemany('INSERT INTO buckets VALUES (?,?)',[(42,'garden.example.invalid'),(99,'private-sentinel/path')])
        db.close()
        plan=self.storage.preview()
        profile=next(p for p in plan['profiles'] if p['profile']==self.web.name)
        self.assertEqual(profile['sites'],[('garden.example.invalid',50)])
        self.assertEqual(sum(row[2] for row in profile['directories']),profile['bytes'])
        self.assertEqual(sum(p['bytes'] for p in plan['profiles']),plan['overview']['groups']['browser_data']['bytes'])
        self.assertNotIn('private-sentinel',json.dumps(plan))
        self.assertEqual(plan['items'],[])

    def test_deep_clean_protects_login_sites_extensions_and_security(self):
        kept=[self.file(p) for p in ('Default/Cookies','Default/Login Data','Default/IndexedDB/store',
              'Default/Extensions/addon','Default/Service Worker/Database/index','Default/Local Storage/db',
              'Safe Browsing/list','CertificateRevocation/component','Default/Network/Cookies','Default/History')]
        removed=[self.file(p) for p in ('component_crx_cache/payload','extensions_crx_cache/pkg',
                 'OptGuideOnDeviceModel/1/weights','optimization_guide_model_store/file','Default/DawnWebGPUCache/bin')]
        plan=self.storage.preview()
        self.assertEqual({i['kind'] for i in plan['items']},{'browser_models','browser_packages','browser_cache'})
        result=self.storage.clean(dict(token=plan['token'],confirmed=True,ids=[i['id'] for i in plan['items']]))
        self.assertFalse(result['failed'])
        self.assertTrue(all(p.exists() for p in kept))
        self.assertFalse(any(p.exists() for p in removed))

    def test_offline_cache_is_separate_explicit_and_profile_specific(self):
        before=self.storage.overview()['total_bytes']
        name='Default/Service Worker/CacheStorage/catalog/index'
        target=self.file(name,300*bs.MIB)
        kept=[self.file(name,9,self.chat)]
        kept.extend(self.file(p) for p in ('Default/Network/Cookies','Default/Service Worker/ScriptCache/code',
            'Default/Service Worker/Database/log','Default/IndexedDB/books','Default/WebStorage/7/CacheStorage/index',
            'Default/Cache/index','Default/Local Storage/db'))
        self.assertEqual(bs.maintain(self.service),0)
        plan=self.storage.preview()
        self.assertEqual(plan['overview']['total_bytes'],before)
        choice,=[i for i in plan['items'] if i['kind']=='browser_offline' and i['name']==self.web.name]
        self.assertEqual(choice['bytes'],300*bs.MIB)
        request=dict(token=plan['token'],ids=[choice['id']],confirmed=True)
        with self.assertRaises(ValueError):self.storage.clean(dict(request,confirmed=False))
        self.usage.return_value='running'
        with self.assertRaises(ValueError):self.storage.clean(request)
        self.usage.return_value='idle'
        extra=self.file('Default/Service Worker/CacheStorage/catalog/extra')
        with self.assertRaises(ValueError):self.storage.clean(request)
        self.assertTrue(target.exists())
        plan=self.storage.preview()
        ids=[i['id'] for i in plan['items'] if i['kind']=='browser_offline' and i['name']==self.web.name]
        result=self.storage.clean(dict(token=plan['token'],ids=ids,confirmed=True))
        self.assertEqual(result['removed'],ids)
        self.assertFalse(target.exists() or extra.exists())
        self.assertTrue(all(p.exists() for p in kept))
        self.assertEqual(result['overview']['total_bytes'],before)

    def test_automatic_limit_is_per_profile_persistent_and_idle_only(self):
        a=self.file('Default/Cache/data',40*bs.MIB)
        b=self.file('Default/GPUCache/index',30*bs.MIB)
        other=self.file('Default/Cache/data',60*bs.MIB,self.chat)
        model=self.file('OptGuideOnDeviceModel/data',70*bs.MIB)
        os.utime(a,(1,1))
        self.assertEqual(bs.maintain(self.service),0)
        for limit in (True,-1,1,None,'64'):
            with self.assertRaises(ValueError):self.storage.configure_browser({'limit':limit})
        self.storage.configure_browser({'limit':64})
        self.assertEqual(bs.settings(self.root),64)
        self.usage.return_value='running'
        self.assertEqual(bs.maintain(self.service),0)
        self.usage.return_value='idle'
        self.assertEqual(bs.maintain(self.service),40*bs.MIB)
        self.assertFalse(a.exists())
        self.assertTrue(all(p.exists() for p in (b,other,model)))
        self.storage.configure_browser({'limit':0})
        self.file('component_crx_cache/pack',88*bs.MIB)
        self.assertEqual(bs.maintain(self.service),0)

    def test_offline_budget_is_independent_and_opt_in(self):
        path='Default/Service Worker/CacheStorage/catalog/body'
        large=self.file(path,65*bs.MIB)
        keep=[self.file(path,64*bs.MIB,self.chat),self.file('Default/Network/Cookies'),
              self.file('Default/Service Worker/Database/store'),self.file('Default/Cache/index',80*bs.MIB)]
        (self.root/'browser-storage.json').write_text('{"limit":0}')
        self.assertEqual(self.storage.preview()['offline_limit'],0)
        self.assertEqual(bs.maintain(self.service),0)
        for bad in [True,None,-1,1,'64']:
            with self.assertRaises(ValueError):self.storage.configure_browser(dict(limit=0,offline_limit=bad))
        self.storage.configure_browser(dict(limit=0,offline_limit=64))
        self.storage.configure_browser(dict(limit=0))
        self.assertEqual(self.storage.preview()['offline_limit'],64)
        for state in ['running','locked','unknown']:
            self.usage.return_value=state
            self.assertEqual(bs.maintain(self.service),0)
            self.assertFalse(self.storage.preview()['items'])
        self.usage.return_value='idle'
        self.assertEqual(bs.maintain(self.service),65*bs.MIB)
        self.assertFalse(large.exists())
        self.assertTrue(all(p.exists() for p in keep))
        self.assertEqual(bs.maintain(self.service),0)

    def test_offline_cache_skips_links_and_active_capture(self):
        large=self.file('Default/Service Worker/CacheStorage/shelf/data',80*bs.MIB)
        self.storage.configure_browser(dict(limit=0,offline_limit=64))
        self.service.captures['reading']=True
        try:
            self.assertEqual(bs.maintain(self.service),0)
            self.assertTrue(all(p['state']=='capturing' for p in self.storage.preview()['profiles']))
            with self.assertRaises(ValueError):self.service.close_capture_browsers(profile=self.web.name)
        finally:self.service.captures.clear()
        marker=self.file('Default/Local Storage/books')
        try:(large.parent/'link').symlink_to(marker)
        except OSError:self.skipTest('links not supported')
        self.assertEqual(bs.maintain(self.service),0)
        self.assertTrue(marker.exists() and large.exists())

    def test_scoped_close_does_not_fall_back_to_all_profiles(self):
        for invalid in ('','../other','other'):
            with self.assertRaises(ValueError):self.service.close_capture_browsers(profile=invalid)
        with patch('secretary.browser_reader.existing_session',return_value=None) as session:
            self.assertEqual(self.service.close_capture_browsers(profile=self.web.name),{'closed':0})
            session.assert_called_once_with(self.web)
        with patch('secretary.browser_reader.existing_session',return_value={'endpoint':'http://127.0.0.1:1234'}), \
             patch('secretary.browser_session.owned_processes',return_value=[{'pid':11,'endpoint':'http://127.0.0.1:4321'}]):
            self.assertEqual(self.service.close_capture_browsers(profile=self.web.name),{'closed':0})

    def test_reset_requires_current_idle_profile_and_confirmation(self):
        self.file('Default/Cookies')
        plan=self.storage.preview()
        req=self.request(plan)
        for invalid in [dict(req,confirmed=False),dict(req,profile='../files'),dict(req,confirm_profile=self.chat.name)]:
            with self.assertRaises(ValueError):self.storage.reset_browser(invalid)
        self.usage.return_value='running'
        with self.assertRaises(ValueError):self.storage.reset_browser(req)
        self.usage.return_value='idle'
        self.file('Default/History')
        with self.assertRaises(ValueError):self.storage.reset_browser(req)
        self.assertTrue(self.web.exists())
        plan=self.storage.preview()
        self.storage.reset_browser(self.request(plan))
        self.assertFalse(self.web.exists())
        self.assertTrue(self.chat.exists())
        with self.assertRaises(ValueError):self.storage.reset_browser(self.request(plan,self.chat))

    def test_links_and_backup_folders_are_never_removed(self):
        valuable=self.root/'outside'
        valuable.mkdir()
        marker=valuable/'keep'
        marker.write_bytes(b'safe')
        with self.assertRaises(ValueError):self.service.backups.configure({'folder':str(self.web/'cache')})
        try:(self.web/'component_crx_cache').symlink_to(valuable,target_is_directory=True)
        except OSError:self.skipTest('links not supported')
        plan=self.storage.preview()
        self.assertFalse(plan['items'])
        with self.assertRaises(ValueError):self.storage.reset_browser(self.request(plan))
        self.assertTrue(marker.exists())

    def test_reset_rejected_during_capture(self):
        req=self.request(self.storage.preview())
        self.service.captures['fixture']=True
        try:
            with self.assertRaises(ValueError):self.storage.reset_browser(req)
            self.assertFalse(self.storage.preview()['items'])
        finally:self.service.captures.clear()

    def test_budget_change_and_reopen_during_maintenance(self):
        path=self.file('Default/Cache/data',70*bs.MIB)
        self.storage.configure_browser({'limit':64})
        self.usage.side_effect=lambda base:'idle' if base==self.web else 'running'
        self.assertEqual(bs.maintain(self.service),70*bs.MIB)
        self.assertFalse(path.exists())
        path=self.file('Default/Cache/data',70*bs.MIB)
        self.usage.side_effect=['running','idle','running']
        self.assertEqual(bs.maintain(self.service),0)
        self.assertTrue(path.exists())

    def test_shared_backup_folder_inside_profile_is_protected(self):
        cache=self.file('Default/Cache/file',70*bs.MIB)
        self.storage.configure_browser({'limit':64})
        with patch.object(self.service.backups,'folders',return_value=[self.web/'Default/Cache']):
            plan=self.storage.preview()
            self.assertFalse(plan['items'])
            self.assertEqual(bs.maintain(self.service),0)
            with self.assertRaises(ValueError):self.storage.reset_browser(self.request(plan))
            self.assertTrue(cache.exists())


class ProfileUsageTest(unittest.TestCase):
    def test_lock_alone_is_not_evidence_of_a_live_browser(self):
        with tempfile.TemporaryDirectory() as tmp, patch('secretary.browser_reader.chrome_executable',return_value='chrome'), \
             patch('secretary.browser_session.owned_processes',return_value=[]) as processes:
            profile=Path(tmp)
            self.assertEqual(storage_copies.usage(profile),'idle')
            lock=profile/'SingletonLock'
            lock.touch()
            self.assertEqual(storage_copies.usage(profile),'locked')
            with patch('secretary.browser_reader.saved_session',return_value={'confirmed':True}):
                self.assertEqual(storage_copies.usage(profile),'running')
            processes.return_value=[{'pid':17}]
            self.assertEqual(storage_copies.usage(profile),'running')
            processes.side_effect=OSError()
            self.assertEqual(storage_copies.usage(profile),'unknown')
            self.assertTrue(lock.exists())
