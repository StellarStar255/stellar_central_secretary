import io
import unittest

from PIL import Image

from secretary import image_formats


class ViewerImageTest(unittest.TestCase):
    def test_web_formats_keep_original_bytes_and_model_size_limit(self):
        for kind, media in [('PNG', 'image/png'), ('JPEG', 'image/jpeg'),
                            ('GIF', 'image/gif'), ('WEBP', 'image/webp')]:
            with self.subTest(kind=kind):
                stream = io.BytesIO()
                Image.new('RGB', (64, 3600), 'teal').save(stream, kind)
                raw = stream.getvalue()
                self.assertEqual(image_formats.viewer_image(raw), (raw, media))
                with Image.open(io.BytesIO(image_formats.preview(raw))) as model:
                    self.assertEqual((model.format, model.height), ('JPEG', 2560))

    def test_compatible_conversion_keeps_full_dimensions(self):
        stream = io.BytesIO()
        Image.new('RGB', (3200, 48), 'orange').save(stream, 'TIFF')
        data, media = image_formats.viewer_image(stream.getvalue())
        self.assertEqual(media, 'image/jpeg')
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.size, (3200, 48))
