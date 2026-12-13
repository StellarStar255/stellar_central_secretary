"""Exercise transport failures without installing or accessing a real library."""
import hashlib
import io
import json
import ssl
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from secretary import updater


class TransferTest(unittest.TestCase):
    def setUp(self):
        old=updater._state.copy()
        self.addCleanup(updater._set,**old)
        wait=patch.object(updater.time,'sleep')
        self.sleep=wait.start()
        self.addCleanup(wait.stop)

    def test_handshake_failure_at_each_step_and_single_install(self):
        from test_updater import InlineThread
        content=b'example installer'
        name='archive-macos-arm64.dmg'
        base='https://updates.example.invalid/'
        sums=hashlib.sha256(content).hexdigest()+'  '+name
        release={'tag_name':'v88.2.0','assets':[{'name':n,'browser_download_url':base+n}
                                                for n in [name,'SHA256SUMS.txt']]}
        def timeout():
            return URLError(TimeoutError('The handshake operation timed out'))
        response=io.BytesIO(content)
        response.status=200
        response.headers={'Content-Length':str(len(content))}
        queue=[timeout(),io.BytesIO(json.dumps(release).encode()),
               timeout(),io.BytesIO(sums.encode()),timeout(),response]
        backup=Mock()
        quit_app=Mock()
        with tempfile.TemporaryDirectory() as folder, patch.object(updater.paths,'DATA_DIR',Path(folder)), \
             patch.object(updater,'supported',return_value=True), patch.object(updater,'MAC',True), \
             patch.object(updater.platform,'machine',return_value='arm64'), \
             patch.object(updater.threading,'Thread',InlineThread), patch.object(updater,'_mac_install',return_value=True) as install, \
             patch.object(updater,'_get',side_effect=queue) as get:
            self.assertTrue(updater.check()['available'])
            updater.start(quit_app,before_install=backup)
            self.assertEqual(get.call_count,6)
            self.assertEqual(self.sleep.call_count,3)
            backup.assert_called_once()
            install.assert_called_once()
            quit_app.assert_called_once()
            self.assertEqual(install.call_args.args[0].read_bytes(),content)

    def test_bounded_retry_and_certificate_rejection(self):
        for error,attempts in [(URLError(TimeoutError()),3),(URLError(ssl.SSLCertVerificationError()),1),
                               (HTTPError('',404,'missing',{},None),1),
                               (HTTPError('',503,'busy',{},None),3),
                               (HTTPError('',429,'busy',{'Retry-After':'90'},None),1)]:
            with self.subTest(error=error), patch.object(updater,'_get',side_effect=error) as get:
                result=updater.check()
                self.assertFalse(result['available'])
                self.assertEqual(get.call_count,attempts)
                if attempts==3:self.assertIn('网络',result['error'])

    def test_resumption_and_ignored_or_wrong_range(self):
        content=bytes(range(256))*1024
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                seen.append(self.headers.get('Range'))
                if len(seen)==1:
                    self.send_response(200)
                    self.send_header('Content-Length',str(len(content)))
                    self.end_headers()
                    self.wfile.write(content[:65536])
                    self.close_connection=True
                    return
                if self.path=='/reject' and len(seen)==2:
                    self.send_error(416)
                    return
                partial=self.path in ('/resume','/wrong') and len(seen)==2
                self.send_response(206 if partial else 200)
                if partial:
                    start=65536 if self.path=='/resume' else 55
                    self.send_header('Content-Range',f'bytes {start}-{len(content)-1}/{len(content)}')
                payload=content[65536:] if partial else content
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with tempfile.TemporaryDirectory() as temp:
            dest=Path(temp)/'setup.bin'
            for mode in ('resume','ignore','wrong','reject'):
                with self.subTest(mode=mode):
                    seen.clear()
                    updater._download(f'http://127.0.0.1:{server.server_port}/{mode}',dest)
                    self.assertEqual(seen,[None,'bytes=65536-']+([None] if mode in ('wrong','reject') else []))
                    self.assertEqual(dest.read_bytes(),content)
                    self.assertEqual(list(dest.parent.iterdir()),[dest])
