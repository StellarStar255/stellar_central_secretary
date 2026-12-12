"""Package high-resolution map pages for the web and native download handlers."""
import base64
import io
import secrets
import threading
import zipfile

from PIL import Image
from contextlib import nullcontext

MEDIA = {'pdf': 'application/pdf', 'png': 'image/png', 'zip': 'application/zip'}


def package(body):
    kind = body.get('format')
    pages = body.get('pages')
    if kind not in ('png', 'pdf') or not isinstance(pages, list) or not 1 <= len(pages) <= 100:
        raise ValueError('无效的知识库筛选选项')
    output = io.BytesIO()
    writer = None
    if kind == 'pdf':
        from pypdf import PdfWriter
        writer = PdfWriter()
    if kind == 'png' and len(pages) > 1:
        kind = 'zip'
    with zipfile.ZipFile(output, 'w') if kind == 'zip' else nullcontext() as bundle:
        for index, encoded in enumerate(pages, 1):
            if not isinstance(encoded, str):
                raise ValueError('无效的知识库筛选选项')
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(raw), formats=['PNG']) as image:
                if image.size != (2400, 1680):
                    raise ValueError('无效的知识库筛选选项')
                if writer is not None:
                    page = io.BytesIO()
                    image.convert('RGB').save(page, 'PDF', resolution=204, quality=95, subsampling=0)
                    page.seek(0)
                    writer.append(page)
                elif kind == 'zip':
                    bundle.writestr(f'Knowledge-map-{index:03}.png', raw)
                else:
                    return kind, raw
    if writer is not None:
        writer.write(output)
    return kind, output.getvalue()


class Downloads:
    """Keep short-lived, unguessable local URLs for native Save As dialogs."""
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}

    def prepare(self, body):
        kind, content = package(body)
        name = secrets.token_hex(16) + '.' + kind
        with self.lock:
            while self.entries and sum(map(len, self.entries.values())) + len(content) > 72 * 1024 * 1024:
                self.entries.pop(next(iter(self.entries)))
            self.entries[name] = content
        timer = threading.Timer(300, self.discard, args=(name,))
        timer.daemon = True
        timer.start()
        return {'url': '/api/library/export/' + name}

    def discard(self, name):
        with self.lock:
            return self.entries.pop(name, None)
