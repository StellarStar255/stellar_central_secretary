"""Keep a single in-memory frame while macOS suspends the desktop web view."""
from AppKit import (NSImageView, NSImageScaleAxesIndependently, NSView,
                    NSViewWidthSizable, NSViewHeightSizable, NSWindowOcclusionStateVisible)
from Foundation import NSTimer
from WebKit import WKContentWorld, WKSnapshotConfiguration


class SecretaryPreviewImage(NSImageView):
    def hitTest_(self, point):
        return None


class WindowPreview:
    def __init__(self, window, view):
        self.view = view
        self.visible = False
        self.generation = 0
        self.timer = None
        container = NSView.alloc().initWithFrame_(view.frame())
        mask = NSViewWidthSizable | NSViewHeightSizable
        view.setAutoresizingMask_(mask)
        container.addSubview_(view)
        self.cover = SecretaryPreviewImage.alloc().initWithFrame_(view.frame())
        self.cover.setAutoresizingMask_(mask)
        self.cover.setImageScaling_(NSImageScaleAxesIndependently)
        self.cover.setAccessibilityElement_(False)
        self.cover.setHidden_(True)
        container.addSubview_(self.cover)
        window.setContentView_(container)
        window.setInitialFirstResponder_(view)

    def _invalidate(self):
        self.generation += 1
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None

    def clear(self):
        self._invalidate()
        self.cover.setHidden_(True)
        self.cover.setImage_(None)

    def update(self, window):
        visible = bool(window.occlusionState() & NSWindowOcclusionStateVisible)
        if visible == self.visible:
            return
        self.visible = visible
        self._invalidate()
        generation = self.generation
        if not visible:
            if self.cover.image() is not None:
                # Hidden again before the previous restoration completed.
                return
            if self.view.isLoading() or not self.view.URL():
                return
            width, height = self.view.bounds().size
            if min(width, height) <= 0:
                return
            config = WKSnapshotConfiguration.alloc().init()
            config.setAfterScreenUpdates_(False)
            config.setSnapshotWidth_(width * min(1, 1440 / max(width, height)))

            def captured(image, error):
                if generation == self.generation and image is not None and error is None:
                    self.cover.setImage_(image)
                    self.cover.setHidden_(False)

            self.view.takeSnapshotWithConfiguration_completionHandler_(config, captured)
            return

        if self.cover.image() is None:
            return

        def reveal(*args):
            if generation == self.generation:
                self.clear()

        # Never wait indefinitely for a busy, crashed or throttled renderer.
        self.timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(1.5, False, reveal)
        self.view.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
            'await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())));',
            {}, None, WKContentWorld.defaultClientWorld(), reveal)
