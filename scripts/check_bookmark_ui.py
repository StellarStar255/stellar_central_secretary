"""Exercise explicit web bookmarks and legacy text archives in a temporary library."""
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secretary.local_http import LocalHTTPServer
from secretary.server import Service, handler
from secretary.links import bookmark_url

url = 'https://catalog.example.invalid/books/series_(two)?edition=2&sort=title#notes'
body = '归档：\n\n周末书单\n' + url
for plain in ['curl ' + url, '归档：\ncurl ' + url, '记录：\n```\n' + url + '\n```',
              '归档：\n' + url + '\nhttps://example.invalid/', '归档：\nhttps://a:b@example.invalid/']:
    assert not bookmark_url(plain)

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    service = Service(folder)
    service.archive.configure('codex', False)
    legacy_url = url.replace('edition=2','edition=1')
    legacy, _ = service.archive.add('原有书目', body.replace('周末', '昨日').replace(url,legacy_url))
    with service.archive.db() as db:
        db.execute("UPDATE items SET kind='note',url='' WHERE id=?", (legacy,))
    server = LocalHTTPServer(('127.0.0.1', 0), handler(service))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    executable = os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None)
    browser = pw.chromium.launch(headless=True, executable_path=executable)
    try:
        context = browser.new_context()
        context.route('https://catalog.example.invalid/**', lambda route: route.fulfill(body='Fixture'))
        base = f'http://127.0.0.1:{server.server_port}'
        context.grant_permissions(['clipboard-read','clipboard-write'],origin=base)
        page = context.new_page()
        page.goto(base)
        with patch('secretary.server.fetch_page', side_effect=AssertionError('Unexpected fetch')) as fetch:
            page.locator('#message-input').fill(body)
            page.locator('#send-button').click()
            card = page.locator('#messages .archive-card').last
            expect(card).to_contain_text('周末书单')
            link = page.locator('#messages .user .message-body a')
            expect(link).to_have_attribute('href', url)
            for theme in ('dark', 'light'):
                page.emulate_media(color_scheme=theme)
                link.hover()
                expect(link).to_have_css('text-decoration-line', 'underline')
            page.mouse.move(0, 0)
            link.focus()
            page.keyboard.press('Tab')
            page.keyboard.press('Shift+Tab')
            expect(link).to_be_focused()
            expect(link).to_have_css('text-decoration-line', 'underline')
            for entry in [card, page.locator('#recent-items .recent-item').first]:
                with page.expect_popup() as opened:
                    entry.dblclick(delay=50)
                opened.value.wait_for_load_state()
                assert opened.value.url == url
                opened.value.close()
            card.click()
            expect(page.get_by_role('link',name='打开原链接')).to_have_attribute('href',url)
            page.locator('#copy-url').click()
            assert page.evaluate('navigator.clipboard.readText()') == url
            page.reload()
            page.locator('#library-open').click()
            page.locator('#kind-filter').select_option('link')
            rows = page.locator('#items .library-row')
            expect(rows).to_have_count(2)
            old = rows.filter(has_text='原有书目')
            with page.expect_popup() as opened:
                old.dblclick(delay=50)
            opened.value.wait_for_load_state()
            assert opened.value.url == legacy_url
            opened.value.close()
            old.click()
            expect(page.locator('#preview-original')).to_have_attribute('href',legacy_url)
            page.locator('#preview-full').click()
            expect(page.get_by_role('link',name='打开原链接')).to_have_attribute('href',legacy_url)
            fetch.assert_not_called()
        with service.archive.db() as db:
            assert db.execute("SELECT count(*) FROM items WHERE kind='link' AND url=? AND text=?", (url,body)).fetchone()[0] == 1
            assert db.execute("SELECT url FROM items WHERE id=?", (legacy,)).fetchone()[0] == ''
        print('PASS: persisted bookmark, chat and recent double-click, copy, legacy link filter, preview and detail')
    finally:
        browser.close()
        server.shutdown()
        server.server_close()
        service.close()
