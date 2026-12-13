import tempfile
import threading
import os
import sys
import time
from http.server import ThreadingHTTPServer
import unittest
from unittest.mock import patch
from secretary.desktop_status import presentation
from secretary.server import Service


class DesktopStatusTest(unittest.TestCase):
    def test_start_ready_busy_error_and_update(self):
        self.assertEqual(presentation({})['title'], '启动中')
        state={'application':'stellar-central-secretary', 'runtime':{}}
        self.assertEqual(presentation(state)['badge'], None)
        state['runtime']={'reading':2,'processing':1,'answering':1}
        busy=presentation(state)
        self.assertIn('读取会话 2 项',busy['detail'])
        self.assertIn('整理资料 1 项',busy['detail'])
        self.assertIn('回答问题 1 项',busy['detail'])
        self.assertEqual(busy['badge'],'读取')
        self.assertEqual(presentation({**state,'error':'offline'})['icon'],'error')
        self.assertEqual(presentation({**state,'update':{'phase':'installing'}})['badge'],'升级')

    def test_question_counts_and_failures_clear_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            service=Service(temp)
            service.archive.add('天文','银河研究的完整正文')
            entered=threading.Event();finish=threading.Event();errors=[]
            def model(*args):
                entered.set();finish.wait(5);raise RuntimeError('model failure')
            def ask():
                try:service.ask('银河研究')
                except RuntimeError as exc:errors.append(str(exc))
            try:
                with patch('secretary.server.ai.run',side_effect=model):
                    worker=threading.Thread(target=ask);worker.start()
                    self.assertTrue(entered.wait(3))
                    self.assertEqual(service.runtime()['answering'],1)
                    finish.set();worker.join(5)
                self.assertEqual(errors,['model failure'])
                self.assertEqual(service.runtime()['answering'],0)
            finally:
                finish.set();service.close()


@unittest.skipUnless(sys.platform=='darwin' and os.environ.get('SECRETARY_DESKTOP_TEST')=='1', 'Opt-in native macOS UI test')
class NativeDesktopTest(unittest.TestCase):
    def test_real_menu_dock_status_reopen_and_quit(self):
        from AppKit import NSApplication
        from secretary.desktop_macos import run
        from secretary.server import handler
        with tempfile.TemporaryDirectory() as temp:
            service=Service(temp)
            server=ThreadingHTTPServer(('127.0.0.1',0),handler(service))
            address=f'http://127.0.0.1:{server.server_port}'
            service.chat_history({'conversations':[{'id':'shared-fixture','title':'共享历史记录','updated':1,'messages':[{'id':'m1','role':'user','text':'两种模式都能看到这条记录'}]}],'activeId':'shared-fixture'})
            errors=[]
            def wait_for(check):
                deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    if check():return
                    time.sleep(.1)
                raise AssertionError('Native UI state timeout: '+str(service.desktop))
            def verify():
                try:
                    wait_for(lambda:service.desktop.get('state')=='ready')
                    self.assertTrue(service.desktop['menu_bar'])
                    self.assertEqual(service.desktop['activation_policy'],0)
                    self.assertEqual(service.desktop['dock_badge'],'')
                    with service.lock:service.busy.add('fixture')
                    wait_for(lambda:service.desktop.get('dock_badge')=='整理')
                    self.assertEqual(service.desktop['label'],'')
                    with service.lock:service.busy.clear();service.captures['fixture']=threading.Event()
                    wait_for(lambda:service.desktop.get('dock_badge')=='读取')
                    with service.lock:service.captures.clear()
                    wait_for(lambda:service.desktop.get('state')=='ready')
                    delegate=NSApplication.sharedApplication().delegate()
                    delegate.performSelectorOnMainThread_withObject_waitUntilDone_('openDesktop:',None,True)
                    wait_for(lambda:service.desktop.get('window_visible'))
                    from PyObjCTools.AppHelper import callAfter
                    def evaluate(script):
                        done=threading.Event();result=[]
                        def invoke():
                            def complete(value,error):
                                result.append((value,error));done.set()
                            delegate.window_controller[1].evaluateJavaScript_completionHandler_(script,complete)
                        callAfter(invoke)
                        self.assertTrue(done.wait(10),'WebKit JavaScript timeout')
                        self.assertIsNone(result[0][1],str(result[0][1]));return result[0][0]
                    deadline=time.monotonic()+20
                    while time.monotonic()<deadline:
                        if evaluate("document.readyState==='complete' && document.querySelector('#model-label')?.textContent==='ChatGPT · Codex'"):break
                        time.sleep(.2)
                    else:raise AssertionError('Desktop page did not load')
                    self.assertEqual(evaluate("document.querySelector('#interface-toggle').textContent"),'切到网页模式')
                    wait_for(lambda:evaluate("""Boolean(document.querySelector('[data-message="m1"]'))"""))
                    self.assertEqual(evaluate("currentChat()?.title"),'共享历史记录')
                    self.assertTrue(evaluate("""(() => {
                        const message = document.querySelector('[data-message="m1"]');
                        if (!message) return false;
                        addMessage(currentChat(), 'assistant', 'Fixture archive receipt');
                        return message === document.querySelector('[data-message="m1"]');
                    })()"""))
                    self.assertTrue(evaluate("typeof refresh==='function' && typeof crypto.randomUUID==='function'"))
                    self.assertTrue(evaluate("document.querySelector('#settings-dialog').contains(document.querySelector('#interface-toggle')) && !document.querySelector('#sidebar').contains(document.querySelector('#interface-toggle'))"))
                    self.assertTrue(evaluate("window.__stellarDesktop===true"))
                    evaluate("history.replaceState({},'', '/'); undefined")
                    self.assertTrue(evaluate("window.__stellarDesktop===true && !location.search"))
                    # Route Command-W through the native menu and responder chain.
                    def close_with_shortcut():
                        from AppKit import NSEvent, NSEventTypeKeyDown, NSEventModifierFlagCommand
                        app=NSApplication.sharedApplication()
                        # A concurrently launched Chrome can take focus between the
                        # visibility check and AppKit's menu dispatch.
                        window=delegate.window_controller[0]
                        if app.keyWindow()!=window:
                            window.makeKeyAndOrderFront_(None)
                            app.activateIgnoringOtherApps_(True)
                            return None
                        event=NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                            NSEventTypeKeyDown,(0,0),NSEventModifierFlagCommand,0,
                            delegate.window_controller[0].windowNumber(),None,'w','w',False,13)
                        return app.mainMenu().performKeyEquivalent_(event)
                    def send_shortcut():
                        def attempt():
                            done=threading.Event()
                            result=[]
                            def invoke():
                                try:result.append(close_with_shortcut())
                                finally:done.set()
                            callAfter(invoke)
                            self.assertTrue(done.wait(5),'AppKit dispatch timeout')
                            self.assertTrue(result,'AppKit dispatch failed')
                            if result[0] is None:return False
                            self.assertTrue(result[0],'Command-W not handled')
                            return True
                        wait_for(attempt)
                    evaluate("document.querySelector('#sidebar-storage').click(); undefined")
                    wait_for(lambda:evaluate("Boolean(document.querySelector('[data-storage-total]')?.textContent)"))
                    self.assertTrue(evaluate("document.querySelector('#storage-dialog').open && document.querySelector('[data-storage-total]').textContent===document.querySelector('#sidebar-storage').textContent"))
                    send_shortcut()
                    wait_for(lambda:not evaluate("document.querySelector('#storage-dialog').open"))
                    self.assertTrue(delegate.window_controller[0].isVisible())
                    evaluate("document.querySelector('#library-dialog').showModal(); document.querySelector('#detail-dialog').showModal(); StellarImageViewer.open([{name:'photo.png',src:'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZV8AAAAASUVORK5CYII='}]); undefined")
                    wait_for(lambda:evaluate("document.querySelector('#image-viewer img').naturalWidth > 0"))
                    self.assertTrue(evaluate("""(() => {
                        const stage = document.querySelector('.image-viewer-stage');
                        const label = document.querySelector('[data-viewer="zoom"]');
                        stage.dispatchEvent(new WheelEvent('wheel', {deltaX:25, deltaY:40, cancelable:true}));
                        if(label.textContent !== '100%' || getComputedStyle(stage.querySelector('img')).cursor !== 'none')return false;
                        const gesture = (type,scale) => stage.dispatchEvent(Object.assign(new Event(type,{cancelable:true}),{scale}));
                        gesture('gesturestart',1);
                        gesture('gesturechange',1.5);
                        gesture('gestureend',1.5);
                        return label.textContent === '150%';
                    })()"""))
                    for closed,remaining in [('image-viewer',['detail-dialog','library-dialog']),('detail-dialog',['library-dialog']),('library-dialog',[])]:
                        send_shortcut()
                        wait_for(lambda:not evaluate("document.getElementById("+repr(closed)+").open"))
                        self.assertTrue(delegate.window_controller[0].isVisible())
                        for name in remaining:self.assertTrue(evaluate("document.getElementById("+repr(name)+").open"))
                    # Opening order, rather than DOM order, decides which dialog closes.
                    evaluate("document.querySelector('#settings-dialog').showModal(); document.querySelector('#detail-dialog').showModal(); undefined")
                    send_shortcut()
                    wait_for(lambda:not evaluate("document.querySelector('#detail-dialog').open"))
                    self.assertTrue(evaluate("document.querySelector('#settings-dialog').open"))
                    send_shortcut()
                    wait_for(lambda:not evaluate("document.querySelector('#settings-dialog').open"))
                    send_shortcut()
                    wait_for(lambda:not service.desktop.get('window_visible'))
                    self.assertEqual(service.desktop['state'],'ready')
                    delegate.performSelectorOnMainThread_withObject_waitUntilDone_('openMain:',None,True)
                    wait_for(lambda:service.desktop.get('window_visible'))
                    evaluate("document.querySelector('#settings-open').click(); undefined")
                    self.assertTrue(evaluate("document.querySelector('#settings-dialog').open && !document.querySelector('#interface-toggle').hidden"))
                    evaluate("document.querySelector('#interface-toggle').click(); undefined")
                    wait_for(lambda:service.desktop.get('mode')=='browser')
                    self.assertFalse(service.desktop['window_visible'])
                    service.switch_interface('desktop')
                    wait_for(lambda:service.desktop.get('mode')=='desktop' and service.desktop.get('window_visible'))
                    self.assertEqual(service.archive.settings()['interface_mode'],'desktop')
                    service.archive.set_language('en')
                    wait_for(lambda:service.desktop.get('language')=='en')
                    wait_for(lambda:evaluate("document.documentElement.lang==='en'"))
                    self.assertTrue(any(str(item.title())=='Switch to desktop window' for item,_ in delegate.localized_items))
                    self.assertEqual(evaluate("document.querySelector('#settings-save').textContent"),'Save settings')
                    delegate.performSelectorOnMainThread_withObject_waitUntilDone_('requestQuit:',None,True)
                except BaseException as exc:
                    errors.append(exc)
                    server.shutdown()
            thread=threading.Thread(target=verify,daemon=True)
            try:
                with patch('secretary.desktop_macos.webbrowser.open') as opened:
                    thread.start();run(address,service=service,server=server,open_browser=False)
                    thread.join(5)
                    if errors:raise errors[0]
                    opened.assert_called_once_with(address)
            finally:
                server.server_close();service.close()
