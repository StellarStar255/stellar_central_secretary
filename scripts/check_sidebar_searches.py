"""Frequent searches in a synthetic library, across tabs and display sizes."""
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secretary.local_http import LocalHTTPServer
from secretary.server import Service, handler


def check(context, base):
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(base)
    side = page.locator('#sidebar-frequent')
    chips = side.locator('.frequent-term > button:first-child')
    strip = page.locator('#library-frequent')
    dialog = page.locator('#library-dialog')
    search = page.locator('#search')
    expect(page.locator('#count')).to_have_text('6')
    expect(page.locator('#sidebar-searches')).to_be_hidden()
    page.locator('#library-open').click()
    for term in ('Birch', 'Cedar'):
        search.fill(term)
        search.press('Enter')
        expect(strip.get_by_role('button', name=term, exact=True)).to_be_visible()
    page.locator('#kind-filter').select_option('link')
    expect(page.locator('#library-clear-filters')).to_be_visible()
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(chips).to_have_text(['Birch', 'Cedar'])
    chips.last.hover()
    side.locator('.term-pin').last.click()
    expect(chips).to_have_text(['Cedar', 'Birch'])
    expect(dialog).to_be_hidden()
    page.reload()
    expect(chips.first).to_have_text('Cedar')
    page.locator('#library-open').click()
    page.locator('#kind-filter').select_option('link')
    page.keyboard.press('Escape')
    page.locator('#message-input').fill('Unsent draft')
    chips.first.click()
    expect(search).to_have_value('Cedar')
    expect(page.locator('#kind-filter')).to_have_value('')
    expect(page.locator('#items .library-row')).to_have_count(1)
    expect(strip.locator('[aria-pressed]').first).to_have_attribute('title', re.compile(' · 2\\n'))
    expect(strip.locator('.term-pin.pinned')).to_have_count(1)
    peer = context.new_page()
    peer.goto(base)
    expect(peer.locator('#sidebar-frequent .term-pin.pinned')).to_have_count(1)
    strip.locator('.term-pin').first.click()
    expect(peer.locator('#sidebar-frequent .term-pin.pinned')).to_have_count(0)
    page.keyboard.press('Escape')
    expect(page.locator('#message-input')).to_have_value('Unsent draft')
    chips.first.hover()
    side.locator('.frequent-term button:last-child').first.click()
    expect(chips).to_have_count(1)
    expect(peer.locator('#sidebar-frequent .frequent-term')).to_have_count(1)
    expect(dialog).to_be_hidden()
    peer.close()
    # A long first term must not push the second behind the More button.
    page.evaluate('''localStorage.setItem("stellar.library-search-history-usage",JSON.stringify(
        ["Spring garden notes","Iris"].map((value,position)=>({value,position,times:[Date.now()]}))))''')
    page.set_viewport_size({'width':1280,'height':760})
    page.reload()
    expect(chips).to_have_text(['Spring garden notes','Iris'])
    for height in (760, 700, 640, 920):
        page.set_viewport_size({'width':1280,'height':height})
        expect(page.locator('#sidebar-search-more')).to_be_hidden()
        expect(chips.last).to_be_in_viewport(ratio=1)
    chips.last.click()
    expect(search).to_have_value('Iris')
    page.keyboard.press('Escape')
    page.set_viewport_size({'width':1280,'height':950})
    page.evaluate("""() => {
      const values=['Maple','Cedar','Garden','Iris','Sun','Orchid','Birch','Pine','Lavender'.repeat(10),'Primrose'.repeat(10),'Wildflower'.repeat(18)];
      localStorage.setItem('stellar.library-search-history-usage',JSON.stringify(
        values.map((value,position)=>({value,position,times:[Date.now()]}))));
    }""")
    page.reload()
    expect(chips).to_have_count(11)
    page.set_viewport_size({'width':1280,'height':820})
    expect(page.locator('#sidebar-search-more')).to_be_visible()
    if os.environ.get('SIDEBAR_SCREENSHOT'):
        page.locator('#sidebar').screenshot(path=os.environ['SIDEBAR_SCREENSHOT'])
    for height in (990, 830, 740, 680, 580, 920):
        page.set_viewport_size({'width': 1280, 'height': height})
        page.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))')
        assert page.evaluate("""() => {
          const strip=document.querySelector('#sidebar-frequent');
          const viewport=strip.parentElement,rect=viewport.getBoundingClientRect();
          return rect.height>=58 && (rect.height+6)%32===0 && !strip.querySelector('[inert]') &&
            rect.bottom<=document.querySelector('.sidebar-bottom').getBoundingClientRect().top+1 &&
            viewport.scrollWidth<=viewport.clientWidth && document.querySelector('#sidebar-search-more').hidden===(viewport.scrollHeight<=viewport.clientHeight) &&
            (viewport.scrollHeight<=viewport.clientHeight || document.querySelector('.sidebar-bottom').getBoundingClientRect().top-rect.bottom<32);
        }"""), height
    page.set_viewport_size({'width':1280,'height':740})
    expect(page.locator('#sidebar-search-more')).to_be_visible()
    chips.last.focus()
    expect(chips.last).to_be_in_viewport()
    chips.last.click()
    expect(search).to_have_value('Wildflower'*18)
    page.keyboard.press('Escape')
    page.locator('#sidebar-search-more').click()
    page.locator('#frequent-all .frequent-term > button:first-child').last.click()
    expect(search).to_have_value('Wildflower'*18)
    expect(page.locator('#frequent-dialog')).to_be_hidden()
    page.locator('#library-search-toggle').click()
    page.locator('#library-search-clear').click()
    expect(strip).to_be_hidden()
    page.keyboard.press('Escape')
    expect(page.locator('#sidebar-searches')).to_be_hidden()
    # A pinned term survives the rolling window, without keeping old counts.
    page.evaluate("""() => {
      const old=Date.now()-31*86400000;
      localStorage.setItem('stellar.library-search-history-usage',JSON.stringify([
        {value:'Cedar',times:[old],pinned:true},{value:'Birch',times:[old]}]));
    }""")
    page.set_viewport_size({'width':390, 'height':920})
    page.reload()
    page.locator('#sidebar-toggle').click()
    expect(chips).to_have_text(['Cedar'])
    expect(chips.first).to_have_attribute('title', re.compile(' · 0$'))
    chips.first.click()
    expect(page.locator('#items .library-row')).to_have_count(1)
    expect(page.locator('#sidebar')).to_be_hidden()
    expect(strip.locator('.term-pin.pinned')).to_have_count(1)
    expect(strip.locator('[aria-pressed]')).to_have_attribute('title', re.compile(' · 1\\n'))
    page.keyboard.press('Escape')
    page.set_viewport_size({'width':1280, 'height':1150})
    page.locator('#settings-open').click()
    page.locator('#ui-language').select_option('en')
    expect(page.locator('#sidebar-search-title')).to_have_text('Frequent searches')
    expect(page.locator('#group-open')).to_have_text('Federated search')
    expect(side.locator('.term-pin')).to_have_attribute('aria-label','Unpin · Cedar')
    page.locator('#ui-language').select_option('ar')
    expect(page.locator('html')).to_have_attribute('dir','rtl')
    page.keyboard.press('Escape')
    page.evaluate("document.documentElement.style.setProperty('--ui-font-size','24px')")
    expect(chips.first).to_be_visible()
    expect(chips.first).to_have_text('Cedar')
    assert page.evaluate("""() => {
      const side=document.querySelector('#sidebar');
      return side.scrollWidth<=side.clientWidth &&
        side.querySelector('.sidebar-bottom').getBoundingClientRect().bottom<=innerHeight;
    }""")
    assert not errors, errors
    print('PASS: sidebar searches, pin, reload, cross-tab changes, filters, overflow and clear')


with tempfile.TemporaryDirectory() as folder:
    service = Service(folder)
    service.archive.configure('codex', False)
    for name in ('Birch', 'Cedar', 'Maple', 'Iris', 'Orchid', 'Pine'):
        service.archive.add(name, 'Illustrated field guide to '+name)
    server = LocalHTTPServer(('127.0.0.1', 0), handler(service))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None
            browser = pw.chromium.launch(executable_path=os.environ.get('CHROME_PATH') or chrome, headless=True)
            try:
                check(browser.new_context(viewport={'width':1280,'height':950},color_scheme='dark'),
                      f'http://127.0.0.1:{server.server_port}')
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        service.close()
