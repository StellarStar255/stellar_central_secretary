"""Exercise storage warnings, settings, cleanup and profile-specific reset in a scratch library."""
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from secretary.server import Service,handler
from secretary.local_http import LocalHTTPServer
from secretary import storage_copies


def exercise(page,root):
    chat,web=[root/n for n in storage_copies.PROFILES]
    footer=page.locator('#sidebar-storage')
    expect(footer).to_have_attribute('data-warning','')
    expect(page.locator('#sidebar-storage-size')).not_to_contain_text('GB')
    page.evaluate("""()=>{
      const key=Object.keys(localStorage).find(k=>k.startsWith('stellar.storage-history.'));
      const [row]=JSON.parse(localStorage[key]);
      delete row.scope;
      row.day='2000-01-01';
      row.total+=row.groups.browser_data+row.groups.browser_cache;
      localStorage[key]=JSON.stringify([row]);
    }""")
    footer.click()
    panel=page.locator('[data-browser-storage]')
    expect(panel).to_be_visible()
    dialog=page.locator('#storage-dialog')
    box=dialog.bounding_box()
    inside=(box['x']+12,box['y']+80)
    page.mouse.click(*inside)
    expect(dialog).to_be_visible()
    page.mouse.move(*inside)
    page.mouse.down()
    page.mouse.move(5,100)
    page.mouse.up()
    expect(dialog).to_be_visible()
    page.mouse.click(5,100)
    expect(dialog).to_be_hidden()
    expect(footer).to_be_focused()
    footer.click()
    expect(panel.locator('.profile-card')).to_have_count(2)
    expect(panel.locator('.profile-alert')).to_be_visible()
    expect(page.locator('[data-storage-overview]')).not_to_contain_text('浏览器')
    expect(page.locator('[data-storage-history] p')).to_have_count(2)
    expect(page.locator('[data-storage-history] p').first).not_to_contain_text('GB')
    offline=web/'Default/Service Worker/CacheStorage/catalog/data'
    clear=panel.locator('[data-offline-profile="web-browser-profile"]')
    expect(clear).to_be_visible()
    retry=panel.locator('[data-retry-profile="web-browser-profile"]')
    def refresh():
        page.locator('[data-storage-refresh]').click()
        expect(page.locator('[data-storage-refresh]')).to_be_enabled()
    for state,reason in [('unknown','无法核实'),('locked','检测到浏览器锁'),('running','请先关闭')]:
        storage_copies.usage.side_effect=lambda path:'idle' if path==chat else state
        refresh()
        expect(clear).to_be_disabled()
        expect(clear).to_contain_text('6 B')
        expect(clear).to_have_css('cursor','not-allowed')
        expect(clear).to_have_attribute('title',re.compile(reason))
        expect(retry).to_be_enabled()
        assert clear.evaluate("el=>el.parentElement.contains(document.getElementById(el.getAttribute('aria-describedby')))")
    retry.click()
    modal=page.locator('#storage-confirm-dialog')
    expect(modal).to_contain_text('标签页')
    page.keyboard.press('Escape')
    expect(retry).to_be_visible()
    retry.click()
    modal.locator('[value=clean]').click()
    expect(panel).to_contain_text('未能自动关闭')
    storage_copies.usage.side_effect=None
    retry.click()
    modal.locator('[value=clean]').click()
    expect(clear).to_be_enabled()
    expect(retry).to_have_count(0)
    assert offline.exists()
    page.locator('[data-storage-select-all]').click()
    expect(page.locator('[data-storage-id]:checked')).to_have_count(1)
    page.locator('[data-storage-select-all]').click()
    clear.click()
    confirm=page.locator('#storage-confirm-dialog')
    expect(confirm).to_contain_text('Cookie')
    page.mouse.click(5,100)
    expect(confirm).to_be_hidden()
    expect(dialog).to_be_visible()
    assert offline.exists()
    pending=[]
    page.route('**/api/storage/clean',lambda route:pending.append(route),times=1)
    clear.click()
    confirm.locator('[value=clean]').click()
    expect(clear).to_be_disabled()
    expect(clear).to_contain_text('正在清理')
    expect(clear).to_have_css('cursor','wait')
    other=panel.locator('[data-offline-profile="browser-live-profile"]')
    expect(other).to_have_css('cursor','not-allowed')
    pending[0].fulfill(status=409,json={'error':'清理预览已失效，请重新预览'})
    row=panel.locator('.offline-actions .profile-alert')
    expect(row).to_contain_text('清理预览已失效')
    assert offline.exists()
    expect(clear).to_be_disabled()
    expect(clear).to_have_css('cursor','not-allowed')
    row.get_by_role('button',name='重新扫描').click()
    expect(clear).to_be_enabled()
    # A locked file is reported in a successful response, not an HTTP error.
    def locked(route):
        overview=page_data['overview']
        route.fulfill(json={'overview':overview,'removed':[],'failed':['web-browser-profile']})
    page_data=page.evaluate("() => api('/api/storage/preview',{})")
    page.route('**/api/storage/clean',locked,times=1)
    clear.click()
    confirm.locator('[value=clean]').click()
    expect(row).to_contain_text('部分文件被占用')
    assert offline.exists()
    row.get_by_role('button',name='重新扫描').click()
    expect(clear).to_be_enabled()
    clear.click()
    confirm.locator('[value=clean]').click()
    expect(clear).to_be_disabled()
    expect(clear).to_contain_text('0 B')
    assert not offline.exists() and (web/'Default/Cookies').read_bytes()==b'preserve'
    expect(panel.locator('.profile-alert')).to_be_visible()
    site=panel.locator('details').filter(has_text='garden.example.invalid')
    site.locator('summary').click()
    expect(site.locator('bdi')).to_have_text('garden.example.invalid')
    for width in (390,1120):
        page.set_viewport_size({'width':width,'height':810})
        assert page.locator('#storage-dialog').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
    offline_limit=panel.locator('#browser-offline-limit')
    expect(offline_limit).to_have_value('0')
    offline_limit.select_option('512')
    panel.locator('#browser-cache-limit').select_option('128')
    panel.get_by_role('button',name='保存设置').click()
    expect(panel.locator('[role=status]')).to_have_text('已保存')
    page.locator('[data-storage-refresh]').click()
    expect(panel.locator('#browser-cache-limit')).to_have_value('128')
    expect(offline_limit).to_have_value('512')
    expect(page.locator('[data-storage-id]:checked')).to_have_count(0)
    page.locator('label').filter(has_text='浏览器模型').locator('input').check()
    page.locator('[data-storage-clean]').click()
    page.locator('#storage-confirm-dialog [value=clean]').click()
    expect(page.locator('[data-storage-result]')).to_contain_text('已清理项目')
    expect(footer).not_to_have_attribute('data-warning','')
    assert (chat/'Default/Cookies').exists() and not (chat/'OptGuideOnDeviceModel/weights').exists()
    button=panel.locator('[data-reset-profile="web-browser-profile"]')
    button.click()
    modal=page.locator('#browser-reset-dialog')
    expect(modal).to_contain_text('需要重新登录')
    expect(modal.locator('.danger-button')).to_be_disabled()
    modal.locator('input').fill('RESET')
    page.mouse.click(5,100)
    expect(modal).to_be_hidden()
    expect(dialog).to_be_visible()
    assert web.exists()
    button.click()
    expect(modal.locator('.danger-button')).to_be_disabled()
    modal.locator('input').fill('RESET')
    modal.locator('.danger-button').click()
    expect(panel.locator('.profile-card')).to_have_count(1)
    expect(page.locator('[data-storage-result]')).to_contain_text('重置完成')
    assert not web.exists() and (chat/'Default/Cookies').read_bytes()==b'preserve'


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp,patch.object(storage_copies,'usage',return_value='idle'):
        root=Path(tmp)
        service=Service(root)
        chat,web=[root/name for name in storage_copies.PROFILES]
        for path in (chat,web):
            (path/'Default').mkdir(parents=True)
            (path/'Default/Cookies').write_bytes(b'preserve')
            (path/'Local State').write_text('{}')
        (chat/'OptGuideOnDeviceModel').mkdir()
        with (chat/'OptGuideOnDeviceModel/weights').open('wb') as f:f.truncate(1000000001)
        cache=web/'Default/Service Worker/CacheStorage/catalog'
        cache.mkdir(parents=True)
        (cache/'data').write_bytes(b'cached')
        site=web/'Default/IndexedDB/https_garden.example.invalid_0.indexeddb.leveldb'
        site.mkdir(parents=True)
        (site/'data').write_bytes(b'sample')
        server=LocalHTTPServer(('127.0.0.1',0),handler(service))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None))
                page=browser.new_page()
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                exercise(page,root)
                assert not errors,errors
                browser.close()
                print('PASS: alert, site details, cache settings, narrow layout, cleanup, reset cancellation and isolation')
        finally:
            server.shutdown()
            server.server_close()
            service.close()
