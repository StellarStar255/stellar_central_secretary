"""Validate desktop pairing controls against an isolated HTTPS companion."""
import ipaddress,json,os,secrets,socket,ssl,sys,tempfile,threading,urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from secretary.server import Service,handler
from playwright.sync_api import sync_playwright,expect
def check_checkbox(control):
 box=control.bounding_box()
 caption=control.locator('..').locator('span').bounding_box()
 assert 12<=box['width']<=22 and abs(box['y']+box['height']/2-caption['y']-caption['height']/2)<2,(box,caption)
 gap=max(caption['x']-box['x']-box['width'],box['x']-caption['x']-caption['width'])
 assert 4<=gap<=14,(box,caption)

def check_tutorial(page):
 for width in (390,1280):
  page.set_viewport_size({'width':width,'height':900})
  next_top=page.locator('#memory-setup summary').bounding_box()['y']
  for link in ('#tutorial-open','#tutorial-whats-new'):
   box=page.locator(link).bounding_box()
   assert box['y']+box['height']+8<=next_top and 0<=box['x']<=width-box['width'],(box,next_top)

class FixtureServer(ThreadingHTTPServer):request_queue_size=128
with tempfile.TemporaryDirectory() as root:
 service=Service(root);service.archive.configure('codex',False)
 server=FixtureServer(('127.0.0.1',0),handler(service));threading.Thread(target=server.serve_forever,daemon=True).start();enable=service.mobile.enable
 try:
  with patch('secretary.mobile.addresses',return_value=['127.0.0.1','100.65.0.9','fd7a:115c:a1e0::9']),patch.object(service.mobile,'enable',side_effect=lambda **kwargs:enable(bind='127.0.0.1',advertise=False)),sync_playwright() as p:
   browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None),headless=True)
   page=browser.new_page(viewport={'width':1280,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f'http://127.0.0.1:{server.server_port}');page.locator('#settings-open').click();check_tutorial(page);page.locator('#mobile-open').click();expect(page.locator('#mobile-state')).to_have_text('手机连接已关闭')
   page.locator('#mobile-enable').click();expect(page.locator('#mobile-qr')).to_be_visible();expect(page.locator('#mobile-state')).to_have_text('手机连接已开启')
   qr=page.locator('#mobile-qr').bounding_box()
   assert qr['width']>=360 and abs(qr['width']-qr['height'])<1,qr
   page.set_viewport_size({'width':390,'height':844})
   qr=page.locator('#mobile-qr').bounding_box()
   assert 0<=qr['x'] and qr['x']+qr['width']<=390 and abs(qr['width']-qr['height'])<1,qr
   page.set_viewport_size({'width':1280,'height':900})
   expect(page.locator('#mobile-address')).to_contain_text('Tailscale · https://100.65.0.9:')
   expect(page.locator('#mobile-address')).to_contain_text('Tailscale · https://[fd7a:115c:a1e0::9]:')
   manager=service.mobile;credential=secrets.token_urlsafe(48);context=ssl.create_default_context(cafile=str(manager.root/'certificate.pem'));context.check_hostname=False
   http=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context))
   body={'secret':manager.invite['secret'],'name':'Fixture iPhone','credential':credential};url='https://127.0.0.1:'+str(manager.server.server_port)
   with http.open(urllib.request.Request(url+'/pair',data=json.dumps(body).encode()),timeout=5) as r:pending=json.load(r)
   expect(page.locator('#mobile-pending')).to_contain_text(pending['code']);expect(page.locator('#mobile-pending')).to_contain_text('Fixture iPhone')
   page.locator('[data-approve]').click();expect(page.locator('#mobile-devices')).to_contain_text('Fixture iPhone')
   expect(page.locator('#mobile-devices')).to_contain_text('配对时间')
   expect(page.locator('#mobile-qr-expiry')).to_be_empty()
   nodes=dict(desktop='100.64.5.2',hosts=[dict(ip='100.64.5.3',name='Relay fixture',recommended=True,user='sample',ssh_port=2200,alias='fixture')],phones=[dict(ip='100.64.5.4',name='Phone fixture')])
   with patch('secretary.download_relay.discover',return_value=nodes),patch('secretary.download_relay.deploy',return_value={"listen":40123,"bytes_per_second":2097152}) as deploy:
    page.locator('#smart-relay summary').click()
    check_checkbox(page.locator('#relay-recommend'))
    page.locator('#relay-discover').click()
    expect(page.locator('#relay-host')).to_have_value('100.64.5.3')
    deploy.assert_not_called()
    expect(page.locator('#relay-user')).to_have_value('sample')
    expect(page.locator('#relay-port')).to_have_value('2200')
    deploy.side_effect=ValueError('SSH 密钥登录失败，请检查用户名或改用密码')
    page.locator('#relay-install').click()
    expect(page.locator('#relay-password')).to_be_visible()
    deploy.reset_mock();deploy.side_effect=None
    page.locator('#relay-password').fill(secrets.token_hex(16))
    page.locator('#relay-install').click()
    expect(page.locator('#relay-info')).to_contain_text('100.64.5.3:40123')
    expect(page.locator('#relay-password')).to_have_value('')
    expect(page.locator('#relay-speed')).to_contain_text('2.00 MiB/s')
    assert manager.relay_config(pending['id'])=='100.64.5.3:40123'
    for width in (390,1280):
     page.set_viewport_size({'width':width,'height':900})
     check_checkbox(page.locator('#relay-enabled'))
     assert page.locator('#mobile-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
    # Reopening in another language must refresh dynamic messages without resetting authentication.
    for language in ('en','de','zh'):
     page.locator('#mobile-dialog .dialog-head button').click()
     page.locator('#ui-language').select_option(language)
     page.wait_for_function('lang=>StellarI18n.language===lang',arg=language)
     page.set_viewport_size({'width':320,'height':840})
     if language=='en':
      page.locator('#ui-font-size').press('End')
      page.locator('#memory-setup summary').click()
     expect(page.locator('#ui-font-size')).to_have_value('24')
     expect(page.locator('#memory-config')).to_be_visible()
     assert page.locator('.settings-scroll').evaluate('el=>el.scrollWidth<=el.clientWidth'),language
     page.locator('#mobile-open').click()
     if language=='en':
      expect(page.locator('#relay-help')).to_contain_text('Used once')
      expect(page.locator('#relay-result')).to_contain_text('Relay enabled')
     if language=='zh':
      expect(page.locator('#relay-result')).to_contain_text('中继已启用')
     expect(page.locator('#relay-auth')).to_have_value('password')
     check_checkbox(page.locator('#relay-enabled'))
     assert page.locator('#mobile-dialog').evaluate('el=>el.scrollWidth<=el.clientWidth'),language
     if language=='zh':
      page.locator('#mobile-dialog .dialog-head button').click()
      page.locator('#ui-font-size-reset').click()
      expect(page.locator('#ui-font-size')).to_have_value('14')
      page.locator('#mobile-open').click()
     page.set_viewport_size({'width':1280,'height':900})
    page.locator('#relay-enabled').uncheck()
    expect(page.locator('#relay-manage')).to_be_enabled()
    assert manager.relay_config(pending['id']) is None
    page.locator('#relay-auth').select_option('key')
    page.locator('#relay-repair').click()
    expect(page.locator('#relay-manage')).to_be_enabled()
    page.once('dialog',lambda dialog:dialog.accept())
    page.locator('#relay-remove').click()
    expect(page.locator('#relay-setup')).to_be_visible()
    assert [call.args[0]['action'] for call in deploy.call_args_list]==['install','repair','remove']
   page.locator('[data-rename]').click();editor=page.locator('#mobile-device-editor');nickname=page.locator('#mobile-device-nickname')
   nickname.fill('试用版 <iPhone>');editor.locator('[type="submit"]').click()
   expect(page.locator('.mobile-device-name strong')).to_have_text('试用版 <iPhone>');expect(editor).not_to_be_visible()
   assert manager.device(credential)==pending['id']
   page.locator('[data-rename]').click();expect(nickname).to_have_value('试用版 <iPhone>')
   nickname.fill('');editor.locator('[type="submit"]').click();expect(page.locator('.mobile-device-name strong')).to_have_text('Fixture iPhone')
   assert manager.device(credential)
   page.screenshot(path='/tmp/stellar-mobile-desktop.png')
   page.locator('[data-revoke]').click();expect(page.locator('#mobile-devices')).to_contain_text('尚未配对手机');assert manager.device(credential) is None
   page.locator('#mobile-invite').click();expect(page.locator('#mobile-qr')).to_be_visible()
   old_port=manager.server.server_port;manager.stop();enable(bind='127.0.0.1',advertise=False);assert manager.server.server_port==old_port
   # A free saved port is reused; force a real conflict to test migration and
   # stale-QR invalidation rather than relying on random ephemeral port changes.
   manager.stop()
   with socket.socket() as occupied:
    occupied.setsockopt(socket.SOL_SOCKET,getattr(socket,"SO_EXCLUSIVEADDRUSE",socket.SO_REUSEADDR),1);occupied.bind(('127.0.0.1',old_port));occupied.listen()
    enable(bind='127.0.0.1',advertise=False);assert manager.server.server_port!=old_port
   expect(page.locator('#mobile-qr')).not_to_be_visible(timeout=10000);expect(page.locator('#mobile-qr-expiry')).to_have_text('二维码已失效，请刷新')
   page.locator('#mobile-invite').click();expect(page.locator('#mobile-qr')).to_be_visible()
   service.archive.set_company_mode(True)
   expect(page.locator('#mobile-company')).to_be_visible()
   for control in page.locator('#mobile-company input[type=checkbox]').all():check_checkbox(control)
   expect(page.locator('#mobile-qr')).not_to_be_visible()
   expect(page.locator('#mobile-enable')).not_to_be_visible()
   expect(page.locator('#mobile-normal-hint')).not_to_be_visible()
   with patch('secretary.company_network.local_interfaces',side_effect=lambda:iter([ipaddress.ip_interface('127.0.0.1/8')])):
    lan=page.locator('#mobile-company input[value=lan]')
    lan.check()
    expect(page.locator('#mobile-state')).to_have_text('手机连接已开启')
    expect(page.locator('#mobile-address')).not_to_contain_text('Tailscale')
    assert manager.routes=={'lan'}
    page.locator('#mobile-invite').click();expect(page.locator('#mobile-qr')).to_be_visible()
    lan.uncheck()
    expect(page.locator('#mobile-state')).to_have_text('手机连接已关闭')
    expect(page.locator('#mobile-qr')).not_to_be_visible()
   service.archive.set_company_mode(False)
   expect(page.locator('#mobile-company')).not_to_be_visible()
   expect(page.locator('#mobile-state')).to_have_text('手机连接已开启')
   expect(page.locator('#mobile-address')).to_contain_text('Tailscale')
   page.locator('#mobile-disable').click();expect(page.locator('#mobile-state')).to_have_text('手机连接已关闭');expect(page.locator('#mobile-qr')).not_to_be_visible()
   page.locator('#mobile-dialog .dialog-head button').click();page.locator('#ui-language').select_option('en');check_tutorial(page);page.locator('#mobile-open').click();expect(page.locator('#mobile-state')).to_have_text('Phone connection is off')
   page.set_viewport_size({'width':390,'height':844});assert page.locator('#mobile-dialog').bounding_box()['width']<=390
   assert not errors,errors;browser.close()
  print('PASS: opt-in desktop mobile controls, QR, matching approval digits, device revocation, disable, language and narrow layout')
 finally:server.shutdown();server.server_close();service.mobile.stop(disable=True);service.close()
