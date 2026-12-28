"""Two isolated desktops, including invitation and read-only library access."""

import os, sys, tempfile, threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secretary.server import Service, handler
from playwright.sync_api import sync_playwright, expect


class Server(ThreadingHTTPServer):
    request_queue_size = 128


with tempfile.TemporaryDirectory() as root, patch(
    "secretary.mobile.addresses", return_value=["127.0.0.1"]
), sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("CHROME_PATH")
        or (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
            if sys.platform == "darwin"
            else None
        )
    )
    servers = []
    errors = []

    def desktop(name):
        service = Service(Path(root) / name)
        service.archive.configure("codex", False)
        service.archive.add(name + " stars", "Celestial chart for " + name)
        if name == "North":
            service.archive.add("Moon.txt", filename="Moon.txt", data=b"Crater atlas")
        service.mobile.enable(bind="127.0.0.1", advertise=False)
        server = Server(("127.0.0.1", 0), handler(service))
        servers.append((server, service))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        page = browser.new_page()
        page.set_default_timeout(7500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        page.goto(f"http://127.0.0.1:{server.server_port}")
        page.locator("#library-open").click()
        page.locator("#group-open").click()
        return page

    try:
        a, b = desktop("North"), desktop("South")
        a.locator("#group-members input").fill("Observatory")
        a.locator("#group-members button").click()
        a.get_by_text("生成一次性邀请").click()
        b.locator("#group-join input").fill(
            a.locator("#group-secret input").input_value()
        )
        b.locator("#group-join button").click()
        expect(b.locator("#group-verify")).to_contain_text("Observatory")
        a.get_by_text("一致，允许读取").click()
        expect(a.locator("#group-inbound")).to_be_empty()
        b.locator("#group-verify button").click()
        b.locator("#group-query input").fill("Celestial")
        b.locator("#group-query button").click()
        expect(b.locator("#group-output article")).to_have_count(2)
        b.get_by_text("North stars", exact=True).click()
        expect(b.locator("#group-output article>div").last).to_contain_text(
            "Celestial chart for North"
        )
        # An incoming approval request must not erase a draft or results.
        b.locator("#group-ai input").fill("Compare the charts")
        b.locator("#group-output input").first.check()
        source = servers[1][1].mobile.federation
        with tempfile.TemporaryDirectory() as extra:
            visitor = Service(extra)
            try:
                visitor.mobile.federation.start(source.invite_code()["code"])
                expect(b.locator("#group-inbound")).to_contain_text("请求读取")
                expect(b.locator("#group-ai input")).to_have_value(
                    "Compare the charts", timeout=1000
                )
                b.get_by_text("拒绝", exact=True).click()
                expect(b.locator("#group-output input").first).to_be_checked()
            finally:
                visitor.close()
        b.locator("#group-output input").last.check()
        with patch("secretary.ai.run", return_value="Celestial [1] [2]") as model:
            b.locator("#group-ai input").fill("Which chart?")
            b.locator("#group-ai form button").click()
            expect(b.locator("#group-ai")).to_contain_text("Celestial [1]")
            prompt = model.call_args.args[0]
            assert (
                "Celestial chart for North" in prompt
                and "Celestial chart for South" in prompt
            )
        b.locator("#group-query input").fill("Moon")
        b.locator("#group-query button").click()
        b.get_by_text("Moon.txt", exact=True).click()
        with b.expect_download() as download:
            b.get_by_text("下载 · Moon.txt").click()
        assert download.value.path().read_bytes() == b"Crater atlas"
        servers[0][1].mobile.stop()
        b.locator("#group-query button").click()
        expect(b.locator("#group-output")).to_contain_text("离线快照")
        expect(b.locator("#group-output input")).to_have_count(0)
        b.set_viewport_size({"width": 390, "height": 844})
        locator = b.locator("#group-search")
        assert locator.evaluate("d => d.scrollWidth <= d.clientWidth")
        b.keyboard.press("Escape")
        expect(locator).not_to_be_visible()
        b.locator("#group-open").click()
        expect(locator).to_be_visible()
        assert not errors, errors
        print("PASS: desktop pairing, search, source detail and cited answer")
    finally:
        browser.close()
        for server, service in servers:
            server.shutdown()
            server.server_close()
            service.close()
