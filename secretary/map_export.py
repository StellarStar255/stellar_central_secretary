"""Build map downloads one page at a time in private temporary storage."""
import base64
import io
import secrets
import tempfile
import threading
import zipfile
from pathlib import Path

from PIL import Image

MEDIA = {'pdf': 'application/pdf', 'png': 'image/png', 'zip': 'application/zip'}
VOLUME = 100
INVALID = '无效的知识库筛选选项'


class Export:
    def __init__(self, kind, total):
        if kind not in ('pdf', 'png') or type(total) is not int or total < 1:
            raise ValueError(INVALID)
        self.kind, self.total, self.index = kind, total, 0
        self.folder = tempfile.TemporaryDirectory(prefix='map-export-')
        self.suffix = 'zip' if total > VOLUME or (kind == 'png' and total > 1) else kind
        self.path = Path(self.folder.name) / ('Knowledge-map.' + self.suffix)
        self.bundle = zipfile.ZipFile(self.path, 'w') if self.suffix == 'zip' else None
        self.pdf = None

    def close(self):
        if self.bundle:
            self.bundle.close()
        self.folder.cleanup()

    def append(self, body):
        if self.index != body.get('page') or self.total != body.get('total') or self.kind != body.get('format'):
            raise ValueError(INVALID)
        raw = base64.b64decode(body['image'], validate=True)
        volume = self.index // VOLUME + 1
        self.index += 1
        with Image.open(io.BytesIO(raw), formats=['PNG']) as image:
            if image.size != (2400, 1680):
                raise ValueError(INVALID)
            if self.kind == 'pdf':
                from .map_pdf import MapPDF
                if self.pdf is None:
                    self.pdf = MapPDF()
                self.pdf.append(image, body['lines'])
                if self.index % VOLUME == 0 or self.index == self.total:
                    if self.bundle:
                        part = self.path.with_name(f'Knowledge-map-{volume:03}.pdf')
                        self.pdf.write(part)
                        self.bundle.write(part, part.name)
                        part.unlink()
                    else:
                        self.pdf.write(self.path)
                    self.pdf = None
            elif self.bundle:
                prefix = f'{volume:03}/' if self.total > VOLUME else ''
                self.bundle.writestr(f'{prefix}Knowledge-map-{self.index:03}.png', raw)
            else:
                self.path.write_bytes(raw)
        if self.index == self.total and self.bundle:
            self.bundle.close()


class Downloads:
    """Claim a job exclusively while adding a page or streaming its one-use download."""
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}

    def discard(self, name):
        with self.lock:
            entry = self.entries.pop(name, None)
        if entry:
            job, timer = entry
            timer.cancel()
            return job

    def keep(self, name, job):
        def expire():
            with self.lock:
                if self.entries.get(name) != (job, timer):
                    return
                del self.entries[name]
            job.close()
        timer = threading.Timer(300, expire)
        timer.daemon = True
        with self.lock:
            self.entries[name] = job, timer
        timer.start()

    def prepare(self, body):
        key = body.get('job')
        if key:
            if not isinstance(key, str) or len(key) != 32:
                raise ValueError(INVALID)
            job = self.discard(key)
            if body.get('cancel'):
                if job:
                    job.close()
                return {}
            if not job:
                raise ValueError(INVALID)
        else:
            key = secrets.token_hex(16)
            job = Export(body.get('format'), body.get('total'))
        try:
            job.append(body)
            if job.index == job.total:
                name = key + '.' + job.suffix
                self.keep(name, job)
                return {'url': '/api/library/export/' + name}
            self.keep(key, job)
            return {'job': key}
        except Exception:
            job.close()
            raise
