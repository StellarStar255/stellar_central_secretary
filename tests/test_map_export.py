import base64
import io
import unittest
import zipfile

from PIL import Image
from pypdf import PdfReader

from secretary.map_export import Downloads


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.downloads = Downloads()
        out = io.BytesIO()
        Image.new('RGB', (2400, 1680), 'white').save(out, 'PNG')
        self.png = base64.b64encode(out.getvalue()).decode()

    def send(self, index, job=None, fmt='pdf'):
        return self.downloads.prepare(dict(job=job, page=index, total=101, format=fmt, image=self.png,
            lines=[['陶艺', 40, 90, 18, 36, 1, '陶艺'], ['Studio', 60, 130, 15, 43, 2, 'Studio'],
                   [f'Clay {index}', 80, 170, 13, 47, 0, '']]))

    def test_volumes(self):
        for fmt in ('pdf', 'png'):
            result = {}
            for index in range(101):
                result = self.send(index, result.get('job'), fmt)
            file = self.downloads.discard(result['url'].split('/')[-1])
            self.addCleanup(file.close)
            with zipfile.ZipFile(file.path) as bundle:
                names = bundle.namelist()
                if fmt == 'png':
                    self.assertEqual(len(names), 101)
                    self.assertTrue(names[-1].startswith('002/'))
                    continue
                self.assertEqual(len(names), 2)
                for i, name in enumerate(names):
                    reader = PdfReader(io.BytesIO(bundle.read(name)))
                    self.assertEqual(len(reader.pages), [100, 1][i])
                    self.assertEqual(reader.outline[0].title, '陶艺')
                    self.assertEqual(reader.outline[1][0].title, 'Studio')
                    for j, page in enumerate(reader.pages):
                        self.assertEqual(page.extract_text().splitlines(), ['陶艺', 'Studio', f'Clay {100*i+j}'])

    def test_cancel_and_out_of_order(self):
        job = self.send(0)['job']
        path = self.downloads.entries[job][0].path.parent
        self.downloads.prepare(dict(job=job, cancel=True))
        self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            self.send(1, job)
        with self.assertRaises(ValueError):
            self.send(2, self.send(0)['job'])
        self.assertFalse(self.downloads.entries)
