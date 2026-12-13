import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from secretary.server import Service
from secretary.local_backups import Backups
class BackupCapacityTest(unittest.TestCase):
 def test_directory_change_retains_restore_access_and_limits_count(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(Path(temp)/'data');service.archive.configure('codex',False)
   try:
    ident,_=service.archive.add('Before','retained backup text');old=service.backups.create()
    destination=Path(temp)/'custom snapshots'/'Stellar Secretary Backups'
    status=service.backups.configure({'folder':str(destination),'max_bytes':100*1024**2,'daily_keep':1,'other_keep':1})
    self.assertEqual((status['snapshot_count'],status['used_bytes'],status['last_success'],status['last_verification']),(0,0,None,None))
    service.backups.verify(old['id'])
    self.assertIsNone(service.backups.status()['last_verification'])
    self.assertEqual(service.backups.folder,destination.resolve())
    service.archive.update(ident,title='After');service.backups.create();service.backups.create()
    entries=service.backups.entries();self.assertEqual(len([entry for entry in entries if Path(entry['folder'])==service.backups.folder]),1)
    self.assertTrue(any(entry['id']==old['id'] for entry in entries));service.backups.restore(old['id']);self.assertEqual(service.archive.get(ident)['title'],'Before')
    self.assertLessEqual(service.backups.status()['used_bytes'],100*1024**2)
    again=Backups(service.archive);self.assertEqual(again.folder,service.backups.folder);self.assertTrue(again.status()['last_success'])
    service.backups.configure({'folder':str(service.backups.default)})
    self.assertEqual(service.backups.status()['last_success'],old['created'])
   finally:service.close()
 def test_failure_retains_previous_backup_and_persists_notice(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    service.archive.add('test','text');saved=service.backups.create();path=service.backups.folder/(saved['id']+'.zip');before=path.read_bytes()
    with patch('secretary.local_backups.zipfile.ZipFile',side_effect=OSError('Synthetic full disk')):
     with self.assertRaises(OSError):service.backups.create()
    self.assertEqual(path.read_bytes(),before);self.assertEqual(service.backups.status()['state'],'error')
    self.assertIn('Synthetic full disk',Backups(service.archive).status()['last_error'])
    with self.assertRaises(ValueError):service.backups.configure({'folder':str(Path(temp)/'files'),'max_bytes':100*1024**2})
   finally:service.close()
 def test_byte_cap_prunes_oldest_only_after_new_snapshot_is_complete(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    service.archive.add('capacity','sample text');first=service.backups.create();service.backups.limit=first['size']*2
    service.backups.create();latest=service.backups.create()
    self.assertLessEqual(service.backups.status()['used_bytes'],service.backups.limit)
    self.assertTrue(any(entry['id']==latest['id'] for entry in service.backups.entries()))
    service.backups.limit=1
    with self.assertRaisesRegex(ValueError,'超过容量'):service.backups.create()
    self.assertTrue(any(entry['id']==latest['id'] for entry in service.backups.entries()))
   finally:service.close()

 def test_older_backup_schema_is_migrated_before_restoring_live_database(self):
  import hashlib,json,sqlite3,zipfile
  with tempfile.TemporaryDirectory() as temp:
   service=Service(Path(temp)/'data')
   try:
    ident,_=service.archive.add('Legacy','retained legacy text');saved=service.backups.create();source=service.backups.folder/(saved['id']+'.zip')
    with tempfile.TemporaryDirectory() as work:
     work=Path(work)
     with zipfile.ZipFile(source) as archive:archive.extractall(work)
     with sqlite3.connect(work/'archive.sqlite3') as db:
      db.execute('DROP TRIGGER IF EXISTS library_insert');db.execute('DROP TRIGGER IF EXISTS library_update');db.execute('ALTER TABLE items DROP COLUMN pdf_reads');db.execute('ALTER TABLE chunks DROP COLUMN origin')
     db.close()
     with zipfile.ZipFile(source,'w',zipfile.ZIP_DEFLATED) as archive:
      for file in work.rglob('*'):
       if file.is_file() and file.name!='manifest.json':archive.write(file,str(file.relative_to(work)))
    meta=source.with_suffix('.json');value=json.loads(meta.read_text());value.update(size=source.stat().st_size,sha256=hashlib.sha256(source.read_bytes()).hexdigest());meta.write_text(json.dumps(value))
    service.backups.restore(saved['id']);self.assertEqual(service.archive.get(ident)['title'],'Legacy');self.assertTrue(service.archive.retrieve('legacy'));self.assertEqual(service.archive.get(ident)['pdf_reads'],{})
   finally:service.close()

 def test_restore_chat_read_failure_preserves_live_library(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    archive=service.archive
    ident,_=archive.add('Original','body',filename='note.txt',data=b'original')
    saved=service.backups.create()
    archive.update(ident,title='Current')
    chats=archive.root/'conversations.json'
    chats.write_text('{"conversations":[],"activeId":""}')
    read=Path.read_bytes
    def fail_chat_read(path):
     if path==chats:raise PermissionError('chat file locked')
     return read(path)
    with patch.object(Path,'read_bytes',fail_chat_read),self.assertRaises(PermissionError):
     service.backups.restore(saved['id'])
    self.assertEqual((archive.root/'files'/ident).read_bytes(),b'original')
    self.assertEqual(chats.read_text(),'{"conversations":[],"activeId":""}')
    self.assertEqual(archive.get(ident)['title'],'Current')
   finally:service.close()

 def test_restore_failure_after_file_swap_rolls_back_files_chats_and_records(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    archive=service.archive
    archive.add('First','body')
    chats=archive.root/'conversations.json'
    chats.write_text('{"conversations":[],"activeId":""}')
    saved=service.backups.create()
    ident,_=archive.add('Current','body',filename='current.txt',data=b'latest')
    chats.write_text('{"conversations":[],"activeId":"current"}')
    with patch('secretary.local_backups.shutil.copyfile',side_effect=PermissionError('locked chats')),self.assertRaises(PermissionError):
     service.backups.restore(saved['id'])
    self.assertEqual((archive.root/'files'/ident).read_bytes(),b'latest')
    self.assertEqual(chats.read_text(),'{"conversations":[],"activeId":"current"}')
    self.assertEqual(archive.get(ident)['title'],'Current')
   finally:service.close()

 def test_daily_failure_backoff_and_diagnostic_retention(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    archive=service.archive
    ident,_=archive.add('Original','body',filename='note.txt',data=b'original')
    backups=service.backups
    saved=backups.create()
    original=archive.root/'files'/ident
    original.write_bytes(b'changed')
    for attempt in range(1,4):
     with self.assertRaisesRegex(ValueError,'note.txt'):backups.due()
     retry=backups.status()['daily_retry']
     self.assertEqual(retry['attempts'],attempt)
     backups=Backups(archive)
     backups.due()
     self.assertEqual(len(backups.entries()),2)
     self.assertTrue(any(e['id']==saved['id'] for e in backups.entries()))
     backups._save_state(daily_retry={**retry,'next_attempt':'2000-01-01'})
    original.write_bytes(b'original')
    backups.due()
    self.assertIsNone(backups.status()['daily_retry'])
   finally:service.close()

 def test_manual_upgrade_and_daily_failures_share_one_diagnostic(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    archive=service.archive
    ident,_=archive.add('Original','body',filename='note.txt',data=b'original')
    backups=service.backups
    verified=backups.create()
    (archive.root/'files'/ident).write_bytes(b'changed')
    for reason in ('manual','manual','upgrade','daily','upgrade'):
     with self.assertRaisesRegex(ValueError,'note.txt'):backups.create(reason)
     entries=backups.entries()
     self.assertEqual(len(entries),2)
     failed=[e for e in entries if e['verification']['state']=='failed']
     self.assertEqual([e['reason'] for e in failed],[reason])
     self.assertEqual(len(list(backups.folder.glob('*.zip')))+len(list(backups.folder.glob('*.snapshot'))),2)
    # One new snapshot fits alone, but the diagnostic plus the verified one do not.
    backups.limit=max(e['size'] for e in backups.entries())+1024
    with self.assertRaisesRegex(ValueError,'note.txt'):backups.create('manual')
    self.assertEqual([e['id'] for e in backups.entries()],[verified['id']])
    self.assertEqual(backups.verify(verified['id'])['verification']['state'],'verified')
   finally:service.close()

 def test_failed_restore_keeps_both_snapshots_until_successful_retry(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(Path(temp).resolve())
   try:
    backups=service.backups
    backups.configure({'other_keep':1})
    archive=service.archive
    item,_=archive.add('Selected version','body')
    chats=archive.root/'conversations.json'
    chats.write_text('{"conversations":[],"activeId":"selected"}')
    selected=backups.create('before-restore')
    archive.update(item,title='Before attempt')
    chats.write_text('{"conversations":[],"activeId":"current"}')
    with patch('secretary.restore_transaction.shutil.copyfile',side_effect=PermissionError('locked chats')):
     with self.assertRaisesRegex(PermissionError,'locked chats'):
      backups.restore(selected['id'])
    self.assertEqual(archive.get(item)['title'],'Before attempt')
    self.assertEqual(chats.read_text(),'{"conversations":[],"activeId":"current"}')
    rollback,=[e for e in backups.entries() if e['id']!=selected['id']]
    for entry in (selected,rollback):
     self.assertEqual(backups.verify(entry['id'])['verification']['state'],'verified')
    self.assertFalse(service.storage.preview()['items'])
    backups=Backups(archive)
    backups.limit=max(selected['size'],rollback['size'])*2
    backups.due()
    self.assertEqual(backups.restore_protected(),{selected['id'],rollback['id']})
    self.assertTrue(backups.restore(selected['id'])['ok'])
    self.assertEqual(archive.get(item)['title'],'Selected version')
    self.assertEqual(chats.read_text(),'{"conversations":[],"activeId":"selected"}')
    self.assertFalse(backups.restore_protected())
    latest,=[e for e in backups.entries() if e['reason']=='before-restore']
    self.assertTrue(backups.restore(latest['id'])['ok'])
    self.assertEqual(archive.get(item)['title'],'Before attempt')
    self.assertEqual(chats.read_text(),'{"conversations":[],"activeId":"current"}')
   finally:service.close()

 def test_recent_folder_history_survives_revisit_resave_and_restart(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp).resolve()
   service=Service(root/'library')
   try:
    backups=service.backups
    item,_=service.archive.add('Before','memory')
    for name in 'ABCDEAFG':
     backups.configure({'folder':str(root/name)})
     if name=='A':
      saved=backups.create()
    expected=[str(root/name/'Stellar Secretary Backups') for name in 'CDEAF']
    backups.configure({'other_keep':2})
    self.assertEqual(backups.config['previous_folders'],expected)
    offline=root/'D'
    offline.rename(root/'disconnected')
    reopened=Backups(service.archive)
    reopened.configure({'daily_keep':2})
    self.assertEqual(reopened.config['previous_folders'],expected)
    service.archive.update(item,title='After')
    reopened.restore(saved['id'],folder=expected[-2])
    self.assertEqual(service.archive.get(item)['title'],'Before')
   finally:service.close()

 def test_alias_history_and_retry_share_one_physical_directory(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp).resolve()
   service=Service(root/'library')
   try:
    backups=service.backups
    backups.configure({'folder':str(root/'A')})
    folder=backups.folder
    alias=root/'alias'
    try:alias.symlink_to(folder,target_is_directory=True)
    except OSError:self.skipTest('directory symlinks unavailable')
    retry={'folder':str(alias),'next_attempt':'2999-01-01','attempts':1}
    backups._save_config({**backups.config,'previous_folders':[str(alias)]})
    backups._save_state(state='error',daily_retry=retry)
    backups._save_state(state_folder=str(alias))
    self.assertEqual(backups.status()['state'],'error')
    self.assertEqual(backups.status()['daily_retry'],retry)
    backups.due()
    self.assertFalse(backups.entries())
    backups.configure({'folder':str(root/'B')})
    self.assertEqual(backups.config['previous_folders'],[str(folder)])
   finally:service.close()

 def test_failed_manual_snapshot_cannot_displace_last_good_manual_restore_point(self):
  with tempfile.TemporaryDirectory() as temp:
   service=Service(temp)
   try:
    backups=service.backups
    backups.configure({'other_keep':1})
    item,_=service.archive.add('Original title','saved body')
    good=backups.create('manual')
    chats=service.archive.root/'conversations.json'
    chats.write_bytes(b'{"conversations":[')
    with self.assertRaisesRegex(ValueError,'对话记录无法读取'):
     backups.create('manual')
    chats.unlink()
    service.archive.update(item,title='Later title')
    backups.create('daily')
    self.assertTrue((backups.folder/(good['id']+'.zip')).exists())
    backups.restore(good['id'])
    self.assertEqual(service.archive.get(item)['title'],'Original title')
   finally:service.close()
