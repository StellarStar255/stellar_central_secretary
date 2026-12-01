"""Regression: attach to windowless Chrome, then read a conversation and a web page.

Uses a temporary profile and synthetic local content; no accounts or AI calls.
"""
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from secretary import browser_reader as reader, capture_browser, web_reader

BODY = '''<!doctype html><meta charset="utf-8"><title>Capture regression</title><main>
<article data-testid="conversation-turn-1" data-turn="user">
<div data-message-author-role="user">Why did the conversation capture fail?</div></article>
<article data-testid="conversation-turn-2" data-turn="assistant">
<div data-message-author-role="assistant">The browser connection must preserve the persistent context settings before reading this synthetic conversation.</div></article>
</main>'''

VISIBILITY_BODY = '''<!doctype html><meta charset="utf-8"><main>
<p role="status">Loading conversation until the tab renders.</p>
<template>'''+BODY.split('<main>', 1)[1].rsplit('</main>', 1)[0]+'''</template>
<script>
  function render() {
    if (document.hidden) return;
    document.querySelector('main').replaceChildren(document.querySelector('template').content);
  }
  document.addEventListener('visibilitychange', render);
  render();
</script></main>'''


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        data = (VISIBILITY_BODY if self.path == '/visibility' else BODY).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


with tempfile.TemporaryDirectory() as temp:
    profile = Path(temp)/'profile'
    port = reader.free_loopback_port()
    proc = subprocess.Popen([
        reader.chrome_executable(), '--user-data-dir='+str(profile),
        '--remote-debugging-address=127.0.0.1', '--remote-debugging-port='+str(port),
        '--no-first-run', '--no-default-browser-check', '--no-startup-window',
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Fixture)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for _ in range(100):
            try:
                session = reader.debug_info('http://127.0.0.1:'+str(port))
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('Temporary Chrome did not start')
        with sync_playwright() as pw:
            try:
                pw.chromium.connect_over_cdp(session['websocket'], timeout=15000)
            except Exception as error:
                assert 'Browser.setDownloadBehavior' in str(error), str(error)
                print('PASS: reproduced original download-behavior protocol error', flush=True)
            else:
                print('INFO: this Chrome supports the old download override', flush=True)
            browser = reader.connect_browser(pw, session)
            assert browser.contexts and not browser.contexts[0].pages

        # Deliver an unrelated page event while the worker is requesting its tab.
        with sync_playwright() as pw:
            browser = reader.connect_browser(pw, session)
            cdp = browser.new_browser_cdp_session()
            send = cdp.send
            unrelated = 'about:blank#unrelated-user-tab'
            def interleaved(method, params=None):
                if method == 'Target.createTarget':
                    with browser.contexts[0].expect_page() as intervening:
                        send(method, {'url': unrelated, 'background': True})
                    assert intervening.value.url == unrelated
                return send(method, params)
            with patch.object(browser, 'new_browser_cdp_session', return_value=cdp), patch.object(cdp, 'send', side_effect=interleaved):
                owned = capture_browser.create_task_page(browser, {}, True)
            assert owned.url != unrelated, 'Capture took the unrelated tab'
            owned.close()
            other = next(p for p in browser.contexts[0].pages if p.url == unrelated)
            other.close()

        # Exercise a real interrupted navigation, login redirect, and retry with
        # local responses inside the temporary profile.
        with sync_playwright() as pw:
            browser = reader.connect_browser(pw, session)
            page = capture_browser.create_task_page(browser, {}, True)
            target = 'https://chatgpt.com/c/regression-fixture'
            login = 'https://auth.openai.com/log-in'
            visits = []
            def fixture(route):
                if route.request.url == target:
                    visits.append(target)
                    if len(visits) == 1:
                        return route.abort('aborted')
                    if len(visits) == 2:
                        return route.fulfill(content_type='text/html', body=f'<script>location.replace("{login}")</script>')
                    return route.fulfill(content_type='text/html', body=BODY)
                return route.fulfill(content_type='text/html', body='<main>Fixture sign in</main>')
            page.route('**/*', fixture)
            stop = threading.Event()
            reader.open_conversation(page, target, stop)
            page.wait_for_url(login, timeout=5000)
            def confirm_login(login_page):
                assert login_page.url == login
                assert login_page.locator('main').inner_text() == 'Fixture sign in'
                reader.open_conversation(login_page, target, stop)
            result = reader.read_from_browser(pw, session, target, lambda *_: None, stop,
                        capture_page=page, on_login_required=confirm_login, browser=browser, scope='loaded')
            assert len(visits) == 3 and result['message_count'] == 2
            page.evaluate("history.replaceState(null, '', '/c/different')")
            try:
                reader.collect_messages(page, stop, scope='loaded', target=target)
            except RuntimeError as error:
                assert '已离开目标会话' in str(error)
            else:
                raise AssertionError('Captured content from a different conversation')
            page.close()

        reader.save_session(profile, dict(session, confirmed=True))
        target = f'http://127.0.0.1:{server.server_port}/conversation'
        # Only replace the production ChatGPT URL allowlist for this local fixture.
        with patch.object(reader, 'conversation_url', side_effect=lambda url: url):
            result = capture_browser.read_managed(
                target, profile, lambda *args: None, threading.Event(), 30,
                threading.Event(), True, True, scope='recent')
        assert result['message_count'] == 2 and result['partial']
        assert 'persistent context settings' in result['text']

        with sync_playwright() as pw:
            browser = reader.connect_browser(pw, session)
            foreground = browser.contexts[0].new_page()
            foreground.bring_to_front()
            hidden_target = f'http://127.0.0.1:{server.server_port}/visibility'
            baseline = capture_browser.create_task_page(browser, {}, True)
            baseline.goto(hidden_target)
            assert baseline.evaluate('document.hidden'), 'Fixture must start in a hidden tab'
            assert not reader.snapshot(baseline)['messages']
            baseline.close()
        with patch.object(reader, 'conversation_url', side_effect=lambda url: url):
            result = capture_browser.read_managed(
                hidden_target, profile, lambda *args: None, threading.Event(), 30,
                threading.Event(), True, False, scope='loaded')
        assert result['message_count'] == 2
        with sync_playwright() as pw:
            browser = reader.connect_browser(pw, session)
            foreground = next(page for page in browser.contexts[0].pages if page.url == 'about:blank')
            assert foreground.evaluate('!document.hidden'), 'Capture switched the selected tab'
            captured = next(page for page in browser.contexts[0].pages if page.url == hidden_target)
            assert captured.evaluate('document.hidden'), 'Focus emulation leaked after capture'
            captured.close()
            foreground.close()

        confirmed = threading.Event()
        def notify(state, message):
            if state == 'waiting_login':
                confirmed.set()
        result = web_reader.read(target, profile, notify, threading.Event(),
                                 login_complete=confirmed, background=True,
                                 close_new_tabs=True, language='en')
        assert 'persistent context settings' in result['text']
        with sync_playwright() as pw:
            browser = reader.connect_browser(pw, session, timeout=3000)
            assert not browser.contexts[0].pages, 'Only task-owned tabs should be closed'
        print('PASS: windowless Chrome connected; hidden conversation loaded without switching tabs; focus restored; webpage extracted; owned tabs cleaned up')
    finally:
        proc.terminate()
        proc.wait(timeout=15)
        server.shutdown()
        server.server_close()
