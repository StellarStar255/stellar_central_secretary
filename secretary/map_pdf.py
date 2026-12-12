"""Searchable text and navigable outlines for browser-rendered map pages."""
import io

from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                           NameObject, NumberObject, TextStringObject)


def dictionary(**values):
    return DictionaryObject({NameObject('/' + key): NameObject('/' + value)
                             if isinstance(value, str) and not isinstance(value, TextStringObject)
                             else value for key, value in values.items()})


def stream(writer, data):
    obj = DecodedStreamObject()
    obj.set_data(data.encode('ascii'))
    return writer._add_object(obj.flate_encode())


def search_font(writer, codes):
    # Identity-H uses two-byte character IDs. The mapping also covers non-BMP text.
    mapping = ['/CIDInit /ProcSet findresource begin 12 dict begin begincmap',
               '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
               '/CMapName /MapUnicode def /CMapType 2 def',
               '1 begincodespacerange <0000> <FFFF> endcodespacerange']
    entries = [f'<{code:04X}> <{char.encode("utf-16-be").hex()}>' for char, code in codes.items()]
    for start in range(0, len(entries), 100):
        chunk = entries[start:start+100]
        mapping.extend([f'{len(chunk)} beginbfchar', *chunk, 'endbfchar'])
    mapping.append('endcmap CMapName currentdict /CMap defineresource pop end end')
    info = dictionary(Registry=TextStringObject('Adobe'), Ordering=TextStringObject('Identity'),
                      Supplement=NumberObject(0))
    descriptor = dictionary(Type='FontDescriptor', FontName='MapText', Flags=NumberObject(4),
                            FontBBox=ArrayObject(map(NumberObject, [0, -200, 1000, 800])),
                            ItalicAngle=NumberObject(0), Ascent=NumberObject(800),
                            Descent=NumberObject(-200), CapHeight=NumberObject(700), StemV=NumberObject(80))
    child = dictionary(Type='Font', Subtype='CIDFontType2', BaseFont='MapText',
                       CIDSystemInfo=info, FontDescriptor=writer._add_object(descriptor))
    return writer._add_object(dictionary(Type='Font', Subtype='Type0', BaseFont='MapText',
                              Encoding='Identity-H', DescendantFonts=ArrayObject([writer._add_object(child)]),
                              ToUnicode=stream(writer, '\n'.join(mapping))))


class MapPDF:
    def __init__(self):
        self.writer = PdfWriter()
        self.area = self.topic = self.parent = None

    def append(self, image, lines):
        # Keep native canvas shaping visible and align an invisible, selectable text layer.
        rendered = io.BytesIO()
        image.convert('RGB').save(rendered, 'PDF', resolution=204, quality=95, subsampling=0)
        rendered.seek(0)
        writer = self.writer
        index = len(writer.pages)
        writer.append(rendered)
        page = writer.pages[index]
        scale = float(page.mediabox.width) / 1200
        commands = [f'q {scale:.8f} 0 0 {scale:.8f} 0 0 cm BT 3 Tr']
        codes = {}
        for text, x, y, size, width, level, label in lines:
            if not text:
                continue
            if level == 1 and label != self.area:
                self.parent = writer.add_outline_item(label, index)
                self.area, self.topic = label, None
            elif level == 2 and label != self.topic:
                writer.add_outline_item(label, index, parent=self.parent)
                self.topic = label
            encoded = ''.join(f'{codes.setdefault(c,len(codes)+1):04X}' for c in text)
            stretch = 100 * width / (len(text) * size)
            commands.append(f'/Map {size:d} Tf {stretch:.4f} Tz 1 0 0 1 {x:.3f} {840-y-size*.32:.3f} Tm <{encoded}> Tj')
        if codes:
            commands.append('ET Q')
            page['/Resources'][NameObject('/Font')] = dictionary(Map=search_font(writer, codes))
            page[NameObject('/Contents')] = ArrayObject([page.raw_get('/Contents'), stream(writer, '\n'.join(commands))])

    def write(self, destination):
        self.writer.write(destination)
