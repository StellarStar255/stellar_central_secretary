"""Native macOS occlusion, suspended resume and stale callback checks."""
import argparse
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from AppKit import (NSApplication, NSWindowOcclusionStateVisible, NSEventMaskAny,
                    NSWindowAnimationBehaviorNone, NSWorkspace, NSColorSpace, NSBitmapImageRep)
from Foundation import NSDate, NSDefaultRunLoopMode
from WebKit import WKContentWorld
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secretary.desktop_window import create_window


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(b'<body style="background:#126db1"><h1>Blue garden</h1></body>')

    def log_message(self, *args):
        pass


def pump(seconds=.02):
    app = NSApplication.sharedApplication()
    end = NSDate.dateWithTimeIntervalSinceNow_(seconds)
    while end.timeIntervalSinceNow() > 0:
        event = app.nextEventMatchingMask_untilDate_inMode_dequeue_(NSEventMaskAny, end, NSDefaultRunLoopMode, True)
        if event:
            app.sendEvent_(event)
        app.updateWindows()


def wait(check, timeout=6):
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, check
        pump()


def main(seconds, switch_apps):
    app = NSApplication.sharedApplication()
    original = NSWorkspace.sharedWorkspace().frontmostApplication()
    app.setActivationPolicy_(0)
    app.finishLaunching()
    app.activateIgnoringOtherApps_(True)
    server = HTTPServer(('127.0.0.1', 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window, view, delegate = create_window(f'http://127.0.0.1:{server.server_port}')
    window.setFrameAutosaveName_('')
    window.setAnimationBehavior_(NSWindowAnimationBehaviorNone)
    preview = delegate.preview

    def show():
        window.makeKeyAndOrderFront_(None)
        app.activateIgnoringOtherApps_(True)
        wait(lambda: preview.visible)

    def hide():
        window.orderOut_(None)
        wait(lambda: not preview.visible)
        wait(lambda: not preview.cover.isHidden())
        assert preview.cover.image() is not None

    def restored():
        try:
            wait(lambda: preview.cover.isHidden())
        except AssertionError as exc:
            raise AssertionError(
                f'Cover still present: visible={preview.visible}, active={app.isActive()}, '
                f'generation={preview.generation}, timer={preview.timer}'
            ) from exc
        assert preview.timer is None and preview.cover.image() is None

    def client_script(script):
        result = []
        view.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(
            script, None, WKContentWorld.defaultClientWorld(),
            lambda value, error: result.append(error))
        wait(lambda: result)
        assert result == [None], result

    try:
        show()
        wait(lambda: delegate.loaded)
        pump(.3)
        if switch_apps:
            original.activateWithOptions_(2)
            wait(lambda: not preview.visible and not preview.cover.isHidden())
        else:
            hide()
        bitmap = NSBitmapImageRep.imageRepWithData_(preview.cover.image().TIFFRepresentation())
        pixel = bitmap.colorAtX_y_(100, 100).colorUsingColorSpace_(NSColorSpace.sRGBColorSpace())
        assert pixel.blueComponent() > .55 and pixel.redComponent() < .2, pixel
        print('Captured', preview.cover.image().size(), flush=True)
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            pump(.25)
            assert not preview.visible and preview.cover.image() is not None

        assert not (window.occlusionState() & NSWindowOcclusionStateVisible)
        start = time.monotonic()
        show()
        restored()
        print('Restored after', round(time.monotonic()-start, 3), flush=True)
        assert time.monotonic()-start < 1.5
        pump(.7)
        for _ in range(5):
            window.orderOut_(None)
            wait(lambda: not preview.visible)
            show()
            restored()
        hide()
        window.setContentSize_((840, 610))
        assert preview.cover.frame() == view.frame()
        show()
        restored()
        # Hold the renderer's frame callback so we can inspect the cover
        # independently of WebKit timing or the speed of the machine.
        client_script("window.realRAF = window.requestAnimationFrame; window.requestAnimationFrame = cb => { window.resumeFrame = cb }; true")
        hide()
        show()
        client_script("if (!window.resumeFrame) throw Error('Frame callback missing'); true")
        assert not preview.cover.isHidden() and preview.timer is not None
        assert preview.cover.hitTest_((100, 100)) is None
        client_script("window.previousFrame = window.resumeFrame; true")
        hide()
        show()
        client_script("if (window.resumeFrame === window.previousFrame) throw Error('No new frame request'); true")
        client_script("window.requestAnimationFrame = window.realRAF; window.previousFrame(); true")
        pump(.2)
        assert not preview.cover.isHidden(), 'late callback removed the new cover'
        restored()
        client_script("window.resumeFrame(); true")
        pump(.1)
        assert preview.cover.isHidden()
        hide()
        view.reload()
        restored()
        print('PASS: native preview, rapid switches, resize, stale frames, timeout and navigation')
    finally:
        window.orderOut_(None)
        if original:
            original.activateWithOptions_(2)
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=.2)
    parser.add_argument('--switch-apps', action='store_true',
                        help='Return to the previous app using Stage Manager instead of hiding the window')
    args = parser.parse_args()
    main(args.seconds, args.switch_apps)
