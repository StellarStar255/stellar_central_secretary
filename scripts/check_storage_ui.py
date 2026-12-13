"""Storage cleanup requires an explicit selection and keeps active/original files."""
import base64,os,re,sys,tempfile,threading,time,json
from pathlib import Path
from shutil import copyfile
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
from secretary.server import Service,handler
from secretary.local_http import LocalHTTPServer
from playwright.sync_api import sync_playwright,expect

class StorageTestServer(LocalHTTPServer):
 request_queue_size=32

def check_attachment_cycle(page,service):
 url=page.url.rstrip('/')
 headers={'X-Knowledge-Token':page.request.get(url+'/api/status').json()['token']}
 def post(path,body):
  response=page.request.post(url+path,data=body,headers=headers)
  assert response.ok,(path,response.status)
  return response.json()
 cache="JSON.parse(localStorage.getItem('stellar.storage-usage'))"
 def after_scan(action):
  previous=page.evaluate(cache)['scanned_at']
  result=action()
  page.wait_for_function("([previous,revision])=>{const value="+cache+
                         ";return value.scanned_at>previous && value.revision===revision}",
                         arg=[previous,service.storage.revision()],timeout=12000)
  return result
 payload=os.urandom(8*1024**2)
 original_before=service.storage.overview()['groups']['originals']['bytes']
 item=after_scan(lambda:post('/api/ingest',{'filename':'fixture.bin','data':base64.b64encode(payload).decode(),'archive_only':True}))['item']
 assert service.storage.overview()['groups']['originals']['bytes']==original_before+len(payload)
 total=page.evaluate(cache)['total_bytes']
 assert total>=original_before+len(payload)
 expect(page.locator('#sidebar-storage-size')).to_have_text(f'{total/1_000_000:.2f}'.rstrip('0').rstrip('.')+' MB')
 item_url='/api/items/'+item['id']
 deleted=after_scan(lambda:post(item_url+'/delete-attachment',{'confirmed':True,'expected_updated':item['updated']}))
 assert service.storage.overview()['groups']['originals']['bytes']==original_before
 after_scan(lambda:post(item_url+'/deleted-attachments/'+deleted['recovery_id']+'/restore',{}))
 assert (service.archive.root/'files'/item['id']).read_bytes()==payload
 before_backup=page.evaluate(cache)['total_bytes']
 after_scan(lambda:post('/api/backups/create',{'folder':str(service.backups.folder)}))
 assert page.evaluate(cache)['total_bytes']>before_backup
 scanned_at=page.evaluate(cache)['scanned_at']
 for _ in range(3):page.evaluate('()=>refresh()')
 assert page.evaluate(cache)['scanned_at']==scanned_at

def check_sidebar_recovery(browser, url):
 context=browser.new_context(viewport={'width':390,'height':640})
 try:
  page=context.new_page()
  page.goto(url)
  page.locator('#sidebar-toggle').click()
  footer=page.locator('#sidebar-storage')
  expect(footer).to_be_in_viewport()
  value=page.locator('#sidebar-storage-size')
  amount=re.compile(r'[\d.,]+ [KMG]?B')
  expect(value).to_have_text(amount)
  key='stellar.storage-usage'
  saved=json.loads(page.evaluate('(key)=>localStorage.getItem(key)',key))
  peer=context.new_page()
  peer.goto(url)
  expect(peer.locator('#sidebar-storage-size')).to_have_text(value.inner_text())
  # A background tab's rounded clock can lag the scan timestamp slightly.
  peer.evaluate('()=>{const clock=Date.now.bind(Date);Date.now=()=>clock()-500}')
  page.evaluate("""([key,saved])=>localStorage.setItem(key,JSON.stringify({
   ...saved,total_bytes:12345,scanned_at:Date.now()/1000
  }))""",[key,saved])
  expect(peer.locator('#sidebar-storage-size')).to_have_text('12.35 KB')
  peer.close()
  for invalid in (dict(saved,scanned_at=time.time()+86400),dict(saved,library='/another-library'),dict(saved,scanned_at=time.time()-90000)):
   page.evaluate('([key,value])=>localStorage.setItem(key,value)',[key,json.dumps(dict(invalid,total_bytes=987654321))])
   with page.expect_response('**/api/storage/overview'):
    page.reload()
   expect(value).to_have_text(amount)
   expect(value).not_to_have_text('987.65 MB')

  page.evaluate('(key)=>localStorage.removeItem(key)',key)
  page.route('**/api/storage/overview',lambda route:route.fulfill(status=503,json={'error':'Storage temporarily unavailable'}))
  page.reload()
  expect(value).to_have_text('—')
  page.unroute('**/api/storage/overview')
  # Let the next normal status poll retry after a minute, without waiting in real time.
  with page.expect_response('**/api/storage/overview'):
   page.evaluate('''()=>{const clock=Date.now.bind(Date);Date.now=()=>clock()+61000;return refresh()}''')
  expect(value).to_have_text(amount)
  page.locator('#sidebar-toggle').click()
  footer.click()
  expect(page.locator('[data-storage-total]')).to_have_text(re.compile(r'知识库与备份 · [\d.,]+ [KMG]?B'))
  expect(footer).to_have_text(page.locator('[data-storage-total]').inner_text())
  page.route('**/api/storage/preview',lambda route:route.fulfill(status=503,json={'error':'Scan unavailable'}))
  page.locator('[data-storage-refresh]').click()
  expect(page.locator('[data-storage-status]')).to_have_text('Scan unavailable')
  expect(page.locator('[data-storage-clean]')).to_be_disabled()
  page.unroute('**/api/storage/preview')
  page.locator('[data-storage-refresh]').click()
  expect(page.locator('[data-storage-refresh]')).to_be_enabled()
  expect(page.locator('[data-storage-status]')).not_to_have_text('Scan unavailable')
  page.keyboard.press('Escape')
  expect(footer).to_be_focused()
 finally:context.close()

with tempfile.TemporaryDirectory() as temp:
 service=Service(Path(temp)/'data');ident,_=service.archive.add('Keep','original',filename='keep.txt',data=b'KEEP')
 expired=[service.uploads.start(name,200_000) for name in ('expired-one.bin','expired-two.bin')]
 active=service.uploads.start('active.bin',10)
 for upload in expired:
  service.uploads.path(upload['id']).write_bytes(b'x'*200_000)
  meta=service.uploads.path(upload['id']).with_suffix('.json');value=json.loads(meta.read_text());value['updated']=time.time()-90000;meta.write_text(json.dumps(value))
 server=StorageTestServer(('127.0.0.1',0),handler(service));threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None))
   try:
    check_sidebar_recovery(browser,f'http://127.0.0.1:{server.server_port}')
    context=browser.new_context();page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    overview_requests=[]
    page.on('request',lambda request:overview_requests.append(request.url) if request.url.endswith('/api/storage/overview') else None)
    page.goto(f'http://127.0.0.1:{server.server_port}')
    footer=page.locator('#sidebar-storage')
    expect(footer).to_contain_text(re.compile(r'知识库与备份 · [\d.,]+ [KMG]?B'))
    footer.click()
    total=page.locator('[data-storage-total]')
    expect(total).to_have_text(re.compile(r'知识库与备份 · [\d.,]+ [KMG]?B'))
    expect(footer).to_have_text(total.inner_text())
    page.keyboard.press('Escape')
    cached=footer.inner_text()
    page.reload()
    expect(footer).to_have_text(cached)
    assert len(overview_requests)==1,overview_requests
    mirror=context.new_page()
    mirror.goto(page.url)
    expect(mirror.locator('#sidebar-storage')).to_have_text(cached)
    # Reopen in English before a slow Chinese preview finishes.
    delayed=[]
    page.route('**/api/storage/preview',lambda route:delayed.append(route))
    with page.expect_request('**/api/storage/preview'):
     footer.click()
    expect(page.locator('[data-storage-status]')).to_have_text('正在扫描存储空间…')
    page.keyboard.press('Escape')
    page.locator('#settings-open').click()
    page.locator('#ui-language').select_option('en')
    expect(page.locator('#settings-title')).to_have_text('Models & settings')
    page.locator('#storage-open').click()
    assert len(delayed)==1
    delayed[0].continue_()
    page.unroute('**/api/storage/preview')
    boxes=page.locator('[data-storage-id]')
    selected=page.locator('[data-storage-id]:checked')
    toggle=page.locator('[data-storage-select-all]')
    clean=page.locator('[data-storage-clean]')
    expect(page.locator('[data-storage-overview]')).to_contain_text('Original files')
    expect(total).to_have_text(footer.inner_text())
    expect(total).to_contain_text('Library & backups')
    expect(boxes).to_have_count(2)
    expect(selected).to_have_count(0)
    expect(clean).to_be_disabled()
    boxes.first.check()
    expect(toggle).to_have_text('Select all')
    toggle.click()
    expect(selected).to_have_count(2)
    expect(toggle).to_have_text('Deselect all')
    expect(clean).to_be_enabled()
    toggle.click()
    expect(selected).to_have_count(0)
    expect(clean).to_be_disabled()
    toggle.click()
    prior_total=total.inner_text()
    (service.archive.root/'example.bin').write_bytes(bytes(2_000_000))
    page.locator('[data-storage-refresh]').click()
    expect(total).not_to_have_text(prior_total)
    expect(footer).to_have_text(total.inner_text())
    expect(mirror.locator('#sidebar-storage-size')).to_have_text(page.locator('#sidebar-storage-size').inner_text())
    expect(boxes).to_have_count(2)
    expect(selected).to_have_count(0)
    toggle.click()
    confirmation=page.get_by_role('dialog',name='Confirm cleanup')
    clean.click()
    expect(confirmation).to_be_visible()
    expect(confirmation).to_contain_text('Selected entries: 2')
    expect(confirmation.get_by_role('button',name='Cancel')).to_be_focused()
    assert all(service.uploads.path(upload['id']).exists() for upload in expired)
    page.keyboard.press('Escape')
    expect(confirmation).to_be_hidden()
    expect(selected).to_have_count(2)
    clean.click()
    confirmation.get_by_role('button',name='Cancel').click()
    expect(confirmation).to_be_hidden()
    assert all(service.uploads.path(upload['id']).exists() for upload in expired)
    clean.click()
    before_cleanup=footer.inner_text()
    confirmation.get_by_role('button',name='Confirm cleanup').click()
    expect(page.locator('[data-storage-result]')).to_have_text('Removed entries: 2')
    expect(page.locator('[data-storage-status]')).to_contain_text('No items eligible for cleanup')
    expect(boxes).to_have_count(0)
    expect(toggle).to_be_hidden()
    expect(footer).not_to_have_text(before_cleanup)
    expect(total).to_have_text(footer.inner_text())
    expect(mirror.locator('#sidebar-storage-size')).to_have_text(page.locator('#sidebar-storage-size').inner_text())
    assert not any(service.uploads.path(upload['id']).exists() for upload in expired)
    assert service.uploads.path(active['id']).exists()
    assert (service.archive.root/'files'/ident).read_bytes()==b'KEEP'
    history=page.locator('[data-storage-history]')
    history.locator('summary').click()
    expect(history).to_contain_text('Storage changes')
    expect(history.locator('p')).to_have_count(1)
    page.evaluate('''()=>{
     const k=Object.keys(localStorage).find(k=>k.startsWith('stellar.storage-history.'));
     const rows=JSON.parse(localStorage[k]);
     rows[0].day='2000-01-01';
     rows[0].groups.originals=0;
     localStorage[k]=JSON.stringify(rows);
    }''')
    page.locator('[data-storage-refresh]').click()
    expect(history.locator('p')).to_have_count(2)
    expect(history).to_contain_text('Original files +4 B')
    history.locator('summary').click()
    backups=service.backups
    old=backups.folder
    snapshot=backups.create()
    backups.create()
    backups.configure({'folder':str(Path(temp)/'shared')})
    for ext in ('.zip','.json'):
     filename=snapshot['id']+ext
     copyfile(old/filename,backups.folder/filename)
    backups.create()
    backups.create()  # Also expose a non-duplicate candidate.
    page.locator('[data-storage-refresh]').click()
    expect(boxes).to_have_count(3)
    locations=page.locator('.cleanup-backup-location')
    expect(locations).to_have_count(2)
    for title,folder in [('Current backup folder',backups.folder),('Previous backup folder',old)]:
     location=locations.filter(has_text=title)
     location.locator('summary').click()
     expect(location.locator('span')).to_have_text(str(folder))
     expect(location.locator('span')).to_be_visible()
    expect(selected).to_have_count(0)
    page.get_by_role('checkbox',name=re.compile('Previous backup folder')).check()
    clean.click()
    confirmation.get_by_role('button',name='Confirm cleanup').click()
    expect(page.locator('[data-storage-result]')).to_have_text('Removed entries: 1')
    expect(locations).to_have_count(0)
    assert not (old/(snapshot['id']+'.zip')).exists()
    service.archive.update(ident,title='changed')
    backups.restore(snapshot['id'],folder=str(backups.folder))
    assert service.archive.get(ident)['title']=='Keep'
    mirror.close()
    page.keyboard.press('Escape')
    page.keyboard.press('Escape')
    check_attachment_cycle(page,service)
    assert not errors,errors
    print('PASS: sidebar cache and retry, narrow layout, cross-tab totals, selection, cleanup confirmation, retained backups and originals')
   finally:browser.close()
 finally:server.shutdown();server.server_close();service.close()
