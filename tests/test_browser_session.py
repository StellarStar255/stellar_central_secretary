import json,os,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from secretary import browser_reader,browser_session

class BrowserSessionTest(unittest.TestCase):
 def test_attach_preserves_persistent_browser_settings(self):
  pw=Mock();session={'websocket':'ws://127.0.0.1:9371/devtools/browser/fixture'}
  browser=browser_reader.connect_browser(pw,session)
  self.assertIs(browser,pw.chromium.connect_over_cdp.return_value)
  pw.chromium.connect_over_cdp.assert_called_once_with(session['websocket'],timeout=15000,no_defaults=True)
  browser_reader.connect_browser(pw,session,timeout=3000)
  pw.chromium.connect_over_cdp.assert_called_with(session['websocket'],timeout=3000,no_defaults=True)

 def test_transient_cdp_timeout_retries_same_browser_and_cleanup_stays_bounded(self):
  from playwright.sync_api import Error
  pw=Mock();session={'websocket':'ws://127.0.0.1:9371/devtools/browser/fixture'}
  connect=pw.chromium.connect_over_cdp
  timeout=Error(': Timeout 15000ms exceeded.\nCall log:\n - <ws connected>')
  connected=object()
  connect.side_effect=[timeout,connected]
  self.assertIs(browser_reader.connect_browser(pw,session),connected)
  self.assertEqual([call.kwargs['timeout'] for call in connect.call_args_list],[15000,30000])
  self.assertTrue(all(call.args==(session['websocket'],) for call in connect.call_args_list))
  connect.reset_mock();connect.side_effect=timeout
  with self.assertRaisesRegex(RuntimeError,'专用 Chrome 未及时就绪'):
   browser_reader.connect_browser(pw,session,timeout=3000)
  self.assertEqual(connect.call_count,1)

 def test_interrupted_conversation_navigation(self):
  from playwright.sync_api import Error
  target='https://chatgpt.com/c/fixture';page=Mock();page.is_closed.return_value=False
  aborted=Error('net::ERR_ABORTED')
  for current in (target,'https://auth.openai.com/log-in','about:blank'):
   page.reset_mock();page.url=current;page.goto.side_effect=[aborted,None]
   browser_reader.open_conversation(page,target,threading.Event())
   self.assertEqual(page.goto.call_count,2 if current=='about:blank' else 1)
   page.goto.assert_called_with(target,wait_until='commit',timeout=45000)
  page.url='about:blank'
  page.goto.side_effect=Error('net::ERR_CONNECTION_CLOSED')
  with self.assertRaisesRegex(RuntimeError,'网络连接断开'):
   browser_reader.open_conversation(page,target,threading.Event())
  page.goto.side_effect=aborted
  with self.assertRaisesRegex(RuntimeError,'会话页面加载被中断'):
   browser_reader.open_conversation(page,target,threading.Event())

 def test_disconnect_at_target_retries_and_cancellation_stops_navigation(self):
  from playwright.sync_api import Error
  target='https://chatgpt.com/c/original'
  page=Mock(url=target);page.is_closed.return_value=False
  page.goto.side_effect=[Error('net::ERR_CONNECTION_RESET'),None]
  browser_reader.open_conversation(page,target,threading.Event())
  self.assertEqual(page.goto.call_count,2)
  stop=threading.Event()
  page.goto.reset_mock();page.goto.side_effect=Error('net::ERR_ABORTED')
  page.wait_for_timeout.side_effect=lambda _ms:stop.set()
  with self.assertRaises(browser_reader.CaptureCancelled):
   browser_reader.open_conversation(page,target,stop)
  self.assertEqual(page.goto.call_count,1)
  self.assertFalse(browser_reader.login_url('https://chatgpt.com/c/author-login'))
  self.assertTrue(browser_reader.login_url('https://chatgpt.com/api/auth/signin'))

 def test_recovers_changed_nonce_only_from_exact_owned_profile(self):
  with tempfile.TemporaryDirectory() as root:
   profile=Path(root);old={'endpoint':'http://127.0.0.1:9371','websocket':'ws://127.0.0.1:9371/devtools/browser/old','confirmed':True}
   (profile/'.reader-session.json').write_text(json.dumps(old))
   fresh={**old,'websocket':'ws://127.0.0.1:9371/devtools/browser/fresh'};fresh.pop('confirmed')
   with patch.object(browser_session,'owned_processes',return_value=[{'pid':123,'endpoint':old['endpoint']}]),patch.object(browser_reader,'debug_info',return_value=fresh),patch.object(browser_reader,'subprocess') as processes:
    session=browser_reader.existing_session(profile)
    self.assertEqual(session['websocket'],fresh['websocket']);self.assertFalse(session['confirmed']);processes.Popen.assert_not_called()
   self.assertEqual(json.loads((profile/'.reader-session.json').read_text())['websocket'],fresh['websocket'])

 def test_recovers_missing_record_and_rejects_unrelated_port(self):
  with tempfile.TemporaryDirectory() as root:
   profile=Path(root);fresh={'endpoint':'http://127.0.0.1:9372','websocket':'ws://127.0.0.1:9372/devtools/browser/fresh'}
   with patch.object(browser_session,'owned_processes',return_value=[{'pid':123,'endpoint':fresh['endpoint']}]),patch.object(browser_reader,'debug_info',return_value=fresh):self.assertIsNotNone(browser_reader.existing_session(profile))
   (profile/'.reader-session.json').write_text(json.dumps({**fresh,'websocket':'old','confirmed':True}))
   with patch.object(browser_session,'owned_processes',return_value=[]),patch.object(browser_reader,'debug_info',return_value=fresh):self.assertIsNone(browser_reader.existing_session(profile))

 def test_process_discovery_requires_current_user_exact_profile_and_loopback(self):
  if os.name=='nt':self.skipTest('POSIX process fixture')
  with tempfile.TemporaryDirectory(prefix='profile with spaces ') as root:
   uid=os.getuid();chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
   base=f'{uid} 123 {chrome} --user-data-dir={root} --remote-debugging-address=127.0.0.1 --remote-debugging-port=9371'
   rows=[base,base.replace('123','124',1).replace(root,root+'-other'),base.replace(str(uid)+' ',str(uid+1)+' ',1),base.replace('127.0.0.1','0.0.0.0')]
   with patch.object(browser_session.subprocess,'run',side_effect=[Mock(stdout='123\n124\n'),Mock(stdout='\n'.join(rows))]):
    self.assertEqual(browser_session.owned_processes(root,chrome),[{'pid':123,'endpoint':'http://127.0.0.1:9371'}])

 def test_quoted_profile_arguments_and_active_port_nonce(self):
  self.assertEqual(browser_session.argument('--user-data-dir="C:\\Users\\Example Person\\profile" --remote-debugging-port=123','user-data-dir'),'C:\\Users\\Example Person\\profile')
  with tempfile.TemporaryDirectory() as root:
   profile=Path(root);(profile/'DevToolsActivePort').write_text('9371\n/devtools/browser/fresh\n')
   fresh={'endpoint':'http://127.0.0.1:9371','websocket':'ws://127.0.0.1:9371/devtools/browser/fresh'}
   self.assertEqual(browser_session.active_port_session(profile,Mock(return_value=fresh)),fresh)
   self.assertIsNone(browser_session.active_port_session(profile,Mock(return_value={**fresh,'websocket':fresh['websocket']+'-other'})))

 def test_start_reuses_recovered_browser_without_launching_another(self):
  with tempfile.TemporaryDirectory() as root:
   profile=Path(root);session={'endpoint':'http://127.0.0.1:9371','websocket':'ws://127.0.0.1:9371/devtools/browser/fresh','confirmed':False}
   with patch.object(browser_session,'discover',return_value=session),patch.object(browser_reader.subprocess,'Popen') as start:
    self.assertEqual(browser_reader.start_or_reuse_browser('about:blank',profile,threading.Event())['websocket'],session['websocket']);start.assert_not_called()

if __name__=='__main__':unittest.main()
