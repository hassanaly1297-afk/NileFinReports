"""Generate controlled synthetic fixture rasters with installed PDFium fonts.
The separately stored legacy scans remain independent historical test input.
"""
import numpy as np
from nilefinreports.raster import Raster
from nilefinreports.font_raster import FontRasterizer


def text(image,position,value,*,size=46,font_path=None,fill=0,direction='ltr'):
    x,y=position
    # PDFium cannot shape complex RTL Arabic text by itself. Fixture generation
    # for connected Arabic text must use the archived independently generated
    # scans; here we render individual glyphs or Latin lines.
    if direction!='ltr':
        raise ValueError('Use an archived shaped RTL fixture for multi-character Arabic text')
    width=min(image.width-x,max(64,size*len(value)+24));height=min(image.height-y,max(40,size*2))
    with FontRasterizer(font_path) as font:
        layer=font.render(value,size,width,height).pixels
    ink=layer<250
    ys,xs=np.nonzero(ink)
    if not len(xs):return
    layer=layer[ys.min():ys.max()+1,xs.min():xs.max()+1].astype(np.float32)/255
    h,w=layer.shape
    if h+y>image.height or w+x>image.width:raise ValueError('Fixture text out of bounds')
    target=image.pixels[y:y+h,x:x+w]
    if target.ndim==3:layer=layer[:,:,None]
    target[:]=np.rint(target.astype(np.float32)*layer+np.asarray(fill)*(1-layer)).clip(0,255).astype(np.uint8)
