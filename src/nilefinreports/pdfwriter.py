"""Small write-only PDF generator for coverage reports and controlled fixtures.

No PDF reader, embedded input documents, scripts, forms or arbitrary content
streams are accepted. Uses standard Helvetica fonts and optionally a bounded
already-decoded RGB or grayscale raster. Text literal bytes are safely escaped.
"""
from pathlib import Path
import math
import zlib

A4=(595.2756,841.8898)


def _number(value):
    value=float(value)
    if not math.isfinite(value) or abs(value)>1e7:raise ValueError('Invalid PDF coordinate')
    return f'{value:.5f}'.rstrip('0').rstrip('.') or '0'


def _string(value):
    # Built-in Helvetica uses WinAnsi; unsupported glyphs are not silently
    # used in financial figures, and report values here are ASCII identifiers.
    data=str(value).encode('cp1252','replace')
    return b'('+data.replace(b'\\',b'\\\\').replace(b'(',b'\\(').replace(b')',b'\\)').replace(b'\r',b'\\r').replace(b'\n',b'\\n')+b')'


def _stream(data,extra=b''):
    packed=zlib.compress(data)
    return b'<< /Length '+str(len(packed)).encode()+b' /Filter /FlateDecode '+extra+b' >>\nstream\n'+packed+b'\nendstream'


class Canvas:
    def __init__(self,filename,pagesize=A4):
        self.destination=filename
        self.w,self.h=pagesize;_number(self.w);_number(self.h)
        if self.w<=0 or self.h<=0:raise ValueError('Invalid PDF page size')
        self.pages=[];self.commands=[];self.images={};self.font='F1';self.fontsize=12;self.title=''
    def setTitle(self,title):self.title=str(title)
    def setFont(self,font,size):
        self.font={'Helvetica':'F1','Helvetica-Bold':'F2'}[font];self.fontsize=size
    def drawString(self,x,y,text):
        command=f'BT /{self.font} {_number(self.fontsize)} Tf {_number(x)} {_number(y)} Td '.encode()+_string(text)+b' Tj ET'
        self.commands.append(command)
    def line(self,x1,y1,x2,y2):
        self.commands.append(f'{_number(x1)} {_number(y1)} m {_number(x2)} {_number(y2)} l S'.encode())
    def drawImage(self,image,x,y,width=None,height=None):
        from .raster import Raster
        image=Raster.coerce(image)
        name=f'Im{len(self.images)+1}'
        self.images[name]=(image.width,image.height,image.pixels.ndim,image.tobytes())
        if width is None:width=image.width
        if height is None:height=image.height
        self.commands.append(f'q {_number(width)} 0 0 {_number(height)} {_number(x)} {_number(y)} cm /{name} Do Q'.encode())
    def showPage(self):
        self.pages.append((self.commands,self.images));self.commands=[];self.images={}
        self.font='F1';self.fontsize=12
    def save(self):
        if self.commands or not self.pages:self.showPage()
        if len(self.pages)>2000:raise ValueError('Too many generated pages')
        objects=[None,b'<< /Type /Catalog /Pages 2 0 R >>',None,b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>']
        def add(value):
            objects.append(value);return len(objects)-1
        kids=[];seen_images={}
        from hashlib import sha256
        for commands,images in self.pages:
            resources=[]
            for name,(w,h,ndim,pixels) in images.items():
                image_id=(w,h,ndim,sha256(pixels).digest())
                if image_id not in seen_images:
                    cs='DeviceGray' if ndim==2 else 'DeviceRGB'
                    extra=f'/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /{cs} /BitsPerComponent 8'.encode()
                    seen_images[image_id]=add(_stream(pixels,extra))
                resources.append(f'/{name} {seen_images[image_id]} 0 R')
            content=add(_stream(b'\n'.join(commands)))
            res=' '.join(resources)
            kids.append(add(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_number(self.w)} {_number(self.h)}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> /XObject << {res} >> >> /Contents {content} 0 R >>'.encode()))
        objects[2]=f'<< /Type /Pages /Count {len(kids)} /Kids ['.encode()+b' '.join(f'{i} 0 R'.encode() for i in kids)+b'] >>'
        info=add(b'<< /Producer (NileFinReports) /Title '+_string(self.title)+b' >>')
        data=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');offsets=[0]
        for i,obj in enumerate(objects[1:],1):
            offsets.append(len(data));data.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
        xref=len(data);data.extend(f'xref\n0 {len(objects)}\n0000000000 65535 f \n'.encode())
        for off in offsets[1:]:data.extend(f'{off:010d} 00000 n \n'.encode())
        data.extend(f'trailer\n<< /Size {len(objects)} /Root 1 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
        if hasattr(self.destination,'write'):self.destination.write(data)
        else:Path(self.destination).write_bytes(data)


def raster_pdf(filename,images,*,resolution=180):
    if not images:raise ValueError('Missing raster pages')
    first=images[0];c=Canvas(filename,pagesize=(first.width*72/resolution,first.height*72/resolution))
    for image in images:
        if image.size!=first.size:raise ValueError('Inconsistent raster page dimensions')
        c.drawImage(image,0,0,width=c.w,height=c.h);c.showPage()
    c.save()
