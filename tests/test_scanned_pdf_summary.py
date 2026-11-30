import base64
import io
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image
from pdf_fixture import pdf_bytes
from secretary import ai, bundles, pdf_preview
from secretary.server import Service


def attachment(name, data):
    return {'name': name, 'data': base64.b64encode(data).decode()}


class ScanSummaryTest(unittest.TestCase):
    def test_text_only_model_reads_scan_alongside_eight_images(self):
        files = []
        for n in range(8):
            output = io.BytesIO()
            Image.new('RGB', (10, 10), (n, 50, 200)).save(output, 'PNG')
            files.append(attachment(f'image{n}.png', output.getvalue()))
        files.append(attachment('scan.pdf', pdf_bytes(pages=6)))
        with patch('secretary.local_ocr.recognize', return_value='Synthetic ticket'):
            bundle, text = bundles.create('', files)
            source, _, scope = bundles.model_material(bundle, text, backend={'vision': False})
        self.assertIn('[第 5 页]\nSynthetic ticket', source)
        self.assertIn('1–5 页 / 共 6 页', scope)

    def test_unreadable_scan_does_not_block_readable_attachment(self):
        files = [attachment('blank.pdf', pdf_bytes()), attachment('notes.txt', b'Keep the written instructions.')]
        bundle, text = bundles.create('', files)
        with patch('secretary.local_ocr.recognize', return_value=''):
            source, images, scope = bundles.model_material(bundle, text, backend={'vision': False})
        self.assertEqual(images, [])
        self.assertIn('Keep the written instructions.', source)
        self.assertIn('OCR 未识别到文字', scope)
        bundle, text = bundles.create('', files[:1])
        with patch('secretary.local_ocr.recognize', return_value=''), self.assertRaisesRegex(ValueError, 'OCR 未识别到文字'):
            bundles.model_material(bundle, text, backend={'vision': False})

    def test_cancellation_stops_preparing_more_pages(self):
        original = pdf_preview.page_image
        event = threading.Event()
        def cancel_after_page(*args, **kwargs):
            result = original(*args, **kwargs)
            event.set()
            return result
        with ai.cancellation(event), patch.object(pdf_preview, 'page_image', side_effect=cancel_after_page) as render:
            with self.assertRaises(ai.ModelCancelledError):
                pdf_preview.scanned_material(pdf_bytes(pages=6), 'scan.pdf', 'codex')
        self.assertEqual(render.call_count, 1)

    def test_disabled_auto_summary_preserves_idle_state_on_reparse(self):
        with tempfile.TemporaryDirectory() as temp:
            service = Service(temp)
            try:
                service.archive.configure('codex', False)
                body = attachment('scan.pdf', pdf_bytes(pages=3))
                item = service.ingest({'filename': body['name'], 'data': body['data']})['item']
                self.assertEqual(item['state'], 'saved')
                result = service.reextract(item['id'])
                self.assertEqual(result['item']['state'], 'saved')
                service.archive.update(item['id'], state='ready', summary='Existing summary')
                result = service.reextract(item['id'])
                self.assertEqual(result['item']['state'], 'ready')
                self.assertEqual(result['item']['summary'], 'Existing summary')
            finally:
                service.close()
