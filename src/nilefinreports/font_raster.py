"""Render trusted, locally installed fonts with the already-required PDFium.

Only used for synthetic glyph templates or controlled fixtures. No font files
from a user PDF are accepted by this function.
"""
import ctypes
from pathlib import Path


class FontRasterizer:
    def __init__(self, path=None):
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
        self.pdfium=pdfium;self.raw=raw;self.doc=pdfium.PdfDocument.new()
        if path is None:
            self.font=raw.FPDFText_LoadStandardFont(self.doc,b'Helvetica')
        else:
            # Local fonts only; enforce budget before allocating their buffer.
            with Path(path).open('rb') as stream:
                data=stream.read(32*1024*1024+1)
            if not 0<len(data)<=32*1024*1024:
                self.doc.close();raise ValueError('Invalid local font size')
            self.buffer=ctypes.create_string_buffer(data)
            self.font=raw.FPDFText_LoadFont(self.doc,ctypes.cast(self.buffer,ctypes.POINTER(ctypes.c_ubyte)),len(data),raw.FPDF_FONT_TRUETYPE,1)
        if not self.font:
            self.doc.close();raise ValueError('PDFium cannot load local font')

    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def close(self):
        if self.font:self.raw.FPDFFont_Close(self.font);self.font=None
        self.doc.close()

    def render(self,text,size=64,width=100,height=100):
        from .raster import Raster, _dimensions
        _dimensions((width,height))
        raw=self.raw; pdf=self.pdfium
        page=self.doc.new_page(width,height)
        try:
            obj=raw.FPDFPageObj_CreateTextObj(self.doc,self.font,size)
            if not obj:raise ValueError('Cannot create font glyph')
            wrapped=pdf.PdfObject(obj,pdf=self.doc)
            chars=(text+'\0').encode('utf-16-le')
            glyphs=(ctypes.c_ushort*(len(chars)//2)).from_buffer_copy(chars)
            if not raw.FPDFText_SetText(obj,glyphs):
                wrapped.close();raise ValueError('Cannot create font text')
            raw.FPDFPageObj_SetFillColor(obj,0,0,0,255)
            raw.FPDFPageObj_Transform(obj,1,0,0,1,2,max(2,height-size-2))
            page.insert_obj(wrapped);page.gen_content()
            bitmap=page.render()
            try:return Raster.from_bitmap(bitmap).gray()
            finally:bitmap.close()
        finally:
            page.close();self.doc.del_page(len(self.doc)-1)
