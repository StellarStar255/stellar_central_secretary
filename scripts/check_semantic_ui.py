"""Real browser/HTTP integration with deterministic local embedding and answer fixtures."""
import json,os,sys,tempfile,threading
from pathlib import Path
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from secretary.server import Service,handler
from secretary.local_http import LocalHTTPServer
from playwright.sync_api import sync_playwright,expect

requests=[];fail=False;malformed=False;answers=[]
class Embeddings(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));requests.append((self.path,body))
  if fail:
   self.send_response(503);self.end_headers();return
  assert self.path=='/api/embed' and body['truncate'] is False
  vectors=[[1.,0.,0.] if any(word in text for word in ('battery','省电','节能')) else [0.,1.,0.] for text in body['input']]
  if malformed:vectors=[[10**400] for _ in body['input']]
  encoded=json.dumps({'embeddings':vectors}).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(encoded)));self.end_headers();self.wfile.write(encoded)

def model(prompt,backend,**kwargs):
 payload=json.loads(prompt.split('\n',1)[1])
 if 'passages' not in payload:return json.dumps({'queries':['battery' if 'battery' in payload['question'] else '节能']})
 answers.append(payload);return '关闭后台应用可以延长续航。[1]'

with tempfile.TemporaryDirectory() as root:
 embeddings=ThreadingHTTPServer(('127.0.0.1',0),Embeddings);threading.Thread(target=embeddings.serve_forever,daemon=True).start()
 service=Service(root);service.archive.configure('codex',False)
 item,_=service.archive.add('Travel memo','Improve battery life by closing background applications.')
 server=LocalHTTPServer(('127.0.0.1',0),handler(service));threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with patch('secretary.ai.run',side_effect=model),sync_playwright() as p:
   browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),headless=True)
   page=browser.new_page(viewport={'width':1280,'height':950});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
   page.goto(f'http://127.0.0.1:{server.server_port}');expect(page.locator('#model-label')).to_have_text('ChatGPT · Codex')
   page.locator('#settings-open').click();expect(page.locator('#semantic-progress')).to_contain_text('已保留索引')
   page.locator('#semantic-url').fill(f'http://127.0.0.1:{embeddings.server_port}')
   page.locator('#semantic-test').click();expect(page.locator('#semantic-test-result')).to_contain_text('向量维度：3')
   # Delay the old settings poll until after the new configuration is saved.
   old_status=[]
   page.route('**/api/semantic',lambda route:old_status.append(route),times=1)
   with page.expect_request(lambda req:req.url.endswith('/api/semantic')):
    page.evaluate('()=>{window.delayedSemanticPoll=StellarSemantic.refresh()}')
   for _ in range(100):
    if old_status:break
    page.wait_for_timeout(10)
   poll_route,=old_status
   poll_response=poll_route.fetch()
   page.locator('#semantic-enabled').check();page.locator('#semantic-save').click()
   expect(page.locator('#semantic-progress')).to_contain_text('已建立语义索引')
   poll_route.fulfill(response=poll_response)
   page.evaluate('window.delayedSemanticPoll')
   expect(page.locator('#semantic-enabled')).to_be_checked(timeout=500)
   expect(page.locator('#semantic-progress')).to_contain_text('1 / 1',timeout=15000)
   page.locator('#semantic-settings details summary').click()
   page.locator('#semantic-score').fill('0.50')
   held_save=[]
   page.route('**/api/semantic/settings',lambda route:held_save.append(route),times=1)
   with page.expect_request(lambda req:req.url.endswith('/api/semantic/settings')):
    page.locator('#semantic-save').click()
   save_route,=held_save
   saved=save_route.fetch()
   page.locator('#semantic-score').fill('0.55')
   save_route.fulfill(response=saved)
   expect(page.locator('#semantic-save')).to_be_enabled()
   expect(page.locator('#semantic-score')).to_have_value('0.55',timeout=500)
   page.locator('#semantic-save').click()
   expect(page.locator('#semantic-save')).to_be_enabled()
   assert service.semantic.status()['config']['min_score']==0.55
   page.locator('#semantic-settings').scroll_into_view_if_needed();page.screenshot(path='/tmp/secretary-semantic-settings.png')
   page.locator('#settings-dialog .dialog-head button').click()
   page.locator('#library-open').click();page.locator('#search').fill('如何省电')
   page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-hits')).to_contain_text('Improve battery life')
   # Deliver a real completed semantic response after the user switches filters.
   held=[]
   page.route('**/api/library/meaning?*',lambda route:held.append(route),times=1)
   with page.expect_request(lambda req:'/api/library/meaning?' in req.url):
    page.locator('#library-meaning-search').click()
   route,=held
   response=route.fetch()
   page.locator('#kind-filter').select_option('file')
   expect(page.locator('#library-meaning-hits')).to_be_empty()
   with page.expect_event('requestfinished',predicate=lambda req:'/api/library/meaning?' in req.url):
    route.fulfill(response=response)
   expect(page.locator('#library-meaning-hits')).to_be_empty()
   page.locator('#kind-filter').select_option('')
   page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-hits')).to_contain_text('Improve battery life')
   # A refresh can finish while a response with the old passage is still in flight.
   held.clear()
   page.route('**/api/library/meaning?*',lambda route:held.append(route),times=1)
   with page.expect_request(lambda req:'/api/library/meaning?' in req.url):
    page.locator('#library-meaning-search').click()
   route,=held
   response=route.fetch()
   service.archive.update(item,text='Intermediate battery revision.')
   page.evaluate('refresh()')
   route.fulfill(response=response)
   expect(page.locator('#library-meaning-search')).to_be_enabled()
   expect(page.locator('#library-meaning-hits')).to_be_empty()
   service.semantic.wake.set()
   page.wait_for_function("async()=>{const s=await (await fetch('/api/semantic')).json();return s.indexed===s.total&&s.indexed>0}")
   page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-hits')).to_contain_text('Intermediate battery revision.')
   # Keep the query unchanged while another window edits the visible evidence.
   service.archive.update(item,text='Updated battery guide for long journeys.')
   page.evaluate('refresh()')
   expect(page.locator('#library-meaning-hits')).to_be_empty()
   service.semantic.wake.set()
   page.wait_for_function("async()=>{const s=await (await fetch('/api/semantic')).json();return s.indexed===s.total&&s.indexed>0}")
   page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-hits')).to_contain_text('Updated battery guide')
   malformed=True;page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-settings')).to_be_visible()
   expect(page.locator('#library-meaning-hits')).to_be_empty()
   malformed=False;page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-hits')).to_contain_text('Updated battery guide')
   fail=True;page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-settings')).to_be_visible()
   expect(page.locator('#library-meaning-hits')).to_be_empty()
   page.locator('#search').fill('Travel memo');expect(page.locator('#items .library-row')).to_have_count(1)
   expect(page.locator('#library-meaning-status')).to_be_empty()
   fail=False;page.keyboard.press('Escape')
   if page.locator('#library-dialog').is_visible():page.locator('#library-dialog .dialog-head button').click()
   page.locator('[data-suggestion="ask"]').click()
   assert service.archive.retrieve('如何省电')==[]
   page.locator('#message-input').fill('如何省电');page.locator('#send-button').click()
   expect(page.locator('.source')).to_have_count(1)
   assert answers[-1]['passages'][0]['text'].startswith('Updated battery')
   assert page.locator('.source').get_attribute('data-id')==item
   page.screenshot(path='/tmp/secretary-semantic-answer.png')
   fail=True
   page.locator('#message-input').fill('battery 用法');page.locator('#send-button').click()
   expect(page.locator('.source')).to_have_count(2)
   expect(page.locator('#messages')).to_contain_text('语义检索暂不可用，已使用关键词检索。')
   assert answers[-1]['passages'][0]['text'].startswith('Updated battery')
   fail=False
   page.locator('#settings-open').click();page.locator('#semantic-rebuild').click()
   expect(page.locator('#semantic-progress')).to_contain_text('1 / 1',timeout=15000)
   page.locator('#ui-language').select_option('en');expect(page.locator('#semantic-settings h3')).to_have_text('Local semantic search')
   expect(page.locator('#semantic-progress')).to_contain_text('Indexed passages',timeout=10000)
   page.locator('#semantic-enabled').uncheck();page.locator('#settings-save').click()
   expect(page.locator('#settings-dialog')).not_to_be_visible()
   assert service.semantic.status()['config']['enabled'] is False
   assert len(service.archive.export())==1
   # Verify the visible order and recheck a completed response after its only favorite is trashed.
   extra,_=service.archive.add('Second memo','More battery tips')
   service.archive.set_flags(extra,{'favorite':True})
   service.archive.mark_viewed(item)
   service.semantic.save(dict(service.semantic.status()['config'],enabled=True))
   page.wait_for_function("async()=>{const s=await (await fetch('/api/semantic')).json();return s.indexed===2}")
   page.locator('#library-open').click();page.locator('#search').fill('如何省电')
   titles=page.locator('#library-meaning-hits article button:first-child')
   for sort,expected in [('created',['Second memo','Travel memo']),('viewed',['Travel memo','Second memo'])]:
    page.locator('#sort-filter').select_option(sort)
    page.locator('#library-meaning-search').click()
    expect(titles).to_have_text(expected)
   service.archive.mark_viewed(extra)
   page.evaluate('refresh()')
   expect(titles).to_have_count(0)
   page.locator('#library-meaning-search').click()
   expect(titles).to_have_text(['Second memo','Travel memo'])
   page.locator('#favorite-filter').select_option('1')
   page.locator('#library-meaning-search').click()
   expect(titles).to_have_text(['Second memo'])
   held.clear()
   page.route('**/api/library/meaning?*',lambda route:held.append(route),times=1)
   with page.expect_request(lambda req:'/api/library/meaning?' in req.url):
    page.locator('#library-meaning-search').click()
   route,=held
   response=route.fetch()
   service.trash_item(extra,service.archive.get(extra)['updated'])
   route.fulfill(response=response)
   expect(page.locator('#library-meaning-search')).to_be_enabled()
   expect(titles).to_have_count(0)
   page.locator('#library-meaning-search').click()
   expect(page.locator('#library-meaning-search')).to_be_enabled()
   expect(titles).to_have_count(0)
   assert not errors,errors
   browser.close()
   print('PASS: embedding HTTP contract, connection test, background backfill, semantic-only cross-language retrieval, source citation, service-failure keyword fallback, rebuild, English UI and main-settings save; model/embedding outputs are fixtures')
 finally:
  server.shutdown();server.server_close();service.close();embeddings.shutdown();embeddings.server_close()
