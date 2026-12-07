"""Verify real detail-page gestures and HTTP validation using temporary paths."""
import os, sys, tempfile, threading, subprocess
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch, Mock
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secretary.local_http import LocalHTTPServer
from secretary.server import Service, handler
from secretary import local_paths

with tempfile.TemporaryDirectory() as root:
    service = Service(root)
    service.archive.configure('codex', False)
    folder = Path(root)/'中文 Project'
    folder.mkdir()
    file = folder/'example.command'
    file.write_text('must not execute')
    missing = folder/'missing'
    text = f'快速并发测试代码：\n{folder}\n文件：\n{file}\n不存在：\n{missing}\n网页：https://example.com/page\n<script>alert(1)</script>'
    item, _ = service.archive.add('Local folder example', text)
    service.archive.update(item, summary='Preserved summary', state='ready')
    before = service.archive.get(item)
    conversation, _ = service.archive.add('Conversation paths', f'用户：\n{folder}\n\n助手：\n位置是 `{folder}`', url='https://example.com/conversation')
    server = LocalHTTPServer(('127.0.0.1', 0), handler(service))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        run = Mock()
        with patch.object(local_paths, 'subprocess', SimpleNamespace(run=run, SubprocessError=subprocess.SubprocessError)), patch('secretary.attachment_editor.launch') as launch, sync_playwright() as pw:
            executable = os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform == 'darwin' else None)
            browser = pw.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
            try:
                page = browser.new_page(viewport={'width': 1200, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                page.locator(f'#recent-items [data-id="{item}"]').click()
                paths = page.locator('.archived-body .local-path')
                expect(paths).to_have_count(3)
                assert page.locator('.archived-body').inner_text() == text, 'Displayed paths and line breaks must match the archive'
                paths.nth(0).click()
                assert run.call_count == 0 and launch.call_count == 0, 'A single click must not open anything'
                paths.nth(0).dblclick()
                expect(page.locator('#toast')).to_have_text('已打开本地文件夹')
                if sys.platform == 'darwin':
                    assert run.call_args.args[0] == ['/usr/bin/open', '-a', 'Finder', str(folder.resolve())]
                else:
                    assert launch.call_args.args == (folder,) and launch.call_args.kwargs == {'reveal': False}
                paths.nth(1).focus()
                page.keyboard.press('Enter')
                expect(page.locator('#toast')).to_have_text('已在文件夹中定位文件')
                assert launch.call_args.args == (file,) and launch.call_args.kwargs == {'reveal': True}
                opens = run.call_count + launch.call_count
                paths.nth(2).dblclick()
                expect(page.locator('#toast')).to_contain_text('本地路径不存在')
                assert run.call_count + launch.call_count == opens
                # A forged path must fail through the real authenticated HTTP route.
                rejected = page.evaluate('''async id => {
                    try { await api('/api/items/'+id+'/open-local-path',{path:'/tmp/unrecorded'}); return false }
                    catch(error) { return error.message }
                }''', item)
                assert '正文' in rejected and run.call_count + launch.call_count == opens
                after = service.archive.get(item)
                for key in ('text', 'summary', 'title', 'tags', 'state', 'updated'):
                    assert after[key] == before[key], key
                page.screenshot(path='/tmp/secretary-local-paths.png')
                page.reload()
                page.locator(f'#recent-items [data-id="{item}"]').click()
                expect(page.locator('.archived-body .local-path')).to_have_count(3)
                page.locator('#detail-dialog .dialog-head button').click()
                page.locator(f'#recent-items [data-id="{conversation}"]').click()
                expect(page.locator('.reader-message .local-path')).to_have_count(2)
                assert not errors, errors
                page.locator('#detail-dialog .dialog-head button').click()
                page.evaluate("""() => {conversations=[{id:'path-fixture',title:'Path fixture',dialogueActive:true,updated:1,messages:[{id:'old-q',role:'user',text:'Earlier question',knowledgeQuestion:true},{id:'old-a',role:'assistant',text:'Earlier answer'}]}];activeId='path-fixture';saveChats();renderChat();renderSidebar()}""")
                page.locator('#message-input').fill('Project location\n'+str(folder));page.locator('#send-button').click()
                card=page.locator('#messages .archive-card').last
                expect(card).to_contain_text('Project location');expect(page.locator('#messages')).to_contain_text('本地位置已保存')
                count=run.call_count+launch.call_count;card.dblclick();expect(page.locator('#toast')).to_have_text('已打开本地文件夹')
                assert run.call_count+launch.call_count==count+1
                expect(page.locator('#detail-dialog')).not_to_be_visible()
                saved=next(value for value in service.archive.list() if value['title']=='Project location')
                expect(page.locator('#recent-items [data-id="'+saved['id']+'"]').first).to_be_visible()
                page.reload();recent=page.locator('#recent-items [data-id="'+saved['id']+'"]');expect(recent).to_be_visible()
                count=run.call_count+launch.call_count;recent.dblclick();expect(page.locator('#toast')).to_have_text('已打开本地文件夹')
                assert run.call_count+launch.call_count==count+1
                # One click remains a normal detail view.
                recent.click();expect(page.locator('#detail-dialog')).to_be_visible()
                # An explicitly chosen web link overrides the card shortcut until cleared.
                link=f'http://127.0.0.1:{server.server_port}/api/status?custom=location'
                def save_link(value):
                    page.locator('#edit-link').click()
                    page.locator('#archive-url').fill(value)
                    page.locator('#link-editor [type=submit]').click()
                    expect(page.locator('#link-dialog')).to_be_hidden()
                    page.locator('#detail-dialog .dialog-head button').last.click()
                    page.evaluate('refresh()')
                def opens_custom_link(control):
                    before=run.call_count+launch.call_count
                    with page.expect_popup() as popup:
                        control.dblclick()
                    popup.value.wait_for_load_state()
                    assert popup.value.url==link
                    popup.value.close()
                    assert run.call_count+launch.call_count==before
                save_link(link)
                opens_custom_link(recent)
                opens_custom_link(card)
                page.locator('#library-open').click()
                page.locator('#search').fill('custom=location')
                row=page.locator('#items [data-id="'+saved['id']+'"]')
                expect(row).to_be_visible()
                opens_custom_link(row)
                page.locator('#library-dialog .dialog-head button').last.click()
                recent.click()
                save_link('')
                count=run.call_count+launch.call_count
                recent.dblclick()
                expect(page.locator('#toast')).to_have_text('已打开本地文件夹')
                assert run.call_count+launch.call_count==count+1
                assert service.archive.get(saved['id'])['text']=='Project location\n'+str(folder)
                assert not errors,errors
                print('PASS: source preserved; existing paths survive reload; single click selects; double-click opens Finder; Enter reveals file without execution; missing and forged paths rejected; conversation paths render; no page errors')
            finally:
                browser.close()
    finally:
        service.close()
        server.shutdown()
        server.server_close()
