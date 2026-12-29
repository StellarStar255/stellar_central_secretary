"""Local HEIF decoding; compatible derivatives never replace original bytes."""
import io
from pathlib import Path
from PIL import Image,ImageOps
from pillow_heif import register_heif_opener

register_heif_opener(thumbnails=False)
HEIF_MEDIA={'HEIF':'image/heic'}

# These formats need a browser-compatible rendering even in older archives.
CONVERTED_MEDIA={'.heic':'image/heic','.heif':'image/heic','.hif':'image/heic',
                 '.bmp':'image/bmp','.tif':'image/tiff','.tiff':'image/tiff'}

def converted_media(name):return CONVERTED_MEDIA.get(Path(name).suffix.lower())

def is_heif(name):return converted_media(name)=='image/heic'

def is_image(name):return Path(name).suffix.lower() in (*CONVERTED_MEDIA,'.png','.jpg','.jpeg','.webp','.gif')

def preview(data):
    """Bounded JPEG for OCR and model inputs."""
    return _render(data,viewer=False)[0]

def viewer_image(data):
    """Keep native web formats intact, including transparency and animation."""
    return _render(data,viewer=True)

def _render(data,*,viewer):
    if len(data)>50*1024**2:raise ValueError('图片原件超过 50 MB，无法生成预览')
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.width*source.height>40_000_000:raise ValueError('图片尺寸超过 4000 万像素')
            if viewer and source.format in ('PNG','JPEG','GIF','WEBP'):
                return data,Image.MIME[source.format]
            image=ImageOps.exif_transpose(source)
            if not viewer:image.thumbnail((2560,2560))
            if image.mode in ('RGBA','LA'):
                rgba=image.convert('RGBA');image=Image.new('RGB',rgba.size,'white');image.paste(rgba,mask=rgba.getchannel('A'))
            else:image=image.convert('RGB')
            output=io.BytesIO();image.save(output,'JPEG',quality=95 if viewer else 90,subsampling=0 if viewer else -1)
            return output.getvalue(),'image/jpeg'
    except (OSError,Image.UnidentifiedImageError) as error:
        raise ValueError('图片无法解码，原件已保留') from error
