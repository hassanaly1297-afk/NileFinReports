"""Bounded raster processing of decoded PDFium pixels; no general image decoder.

OCR receives only PNM files generated from our own uint8 raster; no third-party
image arithmetic or TIFF input.  This module deliberately keeps transforms
small, deterministic and usable inside the existing restricted PDF worker.
"""
from pathlib import Path
import numpy as np

MAX_PIXELS = 16_000_000


def _dimensions(size):
    w, h = size
    if type(w) is not int or type(h) is not int or w < 1 or h < 1 or w*h > MAX_PIXELS:
        raise ValueError('Raster exceeds pixel budget')
    return w, h


def _resize_axis(a, n, axis):
    """Windowed sinc (Lanczos-3), separable, antialiased when reducing."""
    old = a.shape[axis]
    if old == n: return a
    scale = min(1., n/old)
    center = (np.arange(n, dtype=np.float64)+.5)*old/n-.5
    radius = min(32, int(np.ceil(3/scale)))
    # Limit enlargement/reduction work, aggregate along one axis at a time.
    if old/n > 10:
        # Stage very large reductions to preserve filter support at reasonable cost.
        return _resize_axis(_resize_axis(a, max(n, old//5), axis), n, axis)
    base = np.floor(center).astype(np.int64)
    shape = list(a.shape); shape[axis] = n
    total = np.zeros(shape, dtype=np.float32)
    norm = np.zeros(n, dtype=np.float64)
    weight_shape = [1]*a.ndim; weight_shape[axis] = n
    for offset in range(-radius+1, radius+1):
        idx = base+offset
        distance = (center-idx)*scale
        weight = np.where((np.abs(distance)<3)&(idx>=0)&(idx<old), np.sinc(distance)*np.sinc(distance/3), 0.)
        total += np.take(a,np.clip(idx,0,old-1),axis=axis).astype(np.float32)*weight.astype(np.float32).reshape(weight_shape)
        norm += weight
    return np.rint(np.clip(total/norm.reshape(weight_shape),0,255)).astype(np.uint8)


class Raster:
    def __init__(self, pixels):
        pixels=np.asarray(pixels)
        if pixels.dtype != np.uint8 or pixels.ndim not in (2,3) or (pixels.ndim==3 and pixels.shape[2]!=3):
            raise ValueError('Only grayscale or RGB uint8 rasters are supported')
        _dimensions((pixels.shape[1],pixels.shape[0]))
        self.pixels=np.ascontiguousarray(pixels)

    @classmethod
    def from_bitmap(cls, bitmap):
        # Inspect declared dimensions before creating/copying the pixel view.
        _dimensions((bitmap.width,bitmap.height))
        array=bitmap.to_numpy()
        if array.shape[:2] != (bitmap.height,bitmap.width):
            raise ValueError('PDF raster shape mismatch')
        # PDFium exposes BGR by default. Discard any fourth alpha/padding byte
        # only after rendering against a white background.
        if bitmap.mode in ('BGR','BGRA','BGRX'):
            array=array[:,:,:3][:,:,::-1]
        elif bitmap.mode in ('RGB','RGBA','RGBX'):
            array=array[:,:,:3]
        elif bitmap.mode!='L':
            raise ValueError('Unsupported PDF raster mode')
        return cls(array.copy())

    @classmethod
    def new(cls, mode, size, color='white'):
        w,h=_dimensions(size)
        if isinstance(color,str):
            color={'white':255,'black':0}[color]
        shape=(h,w) if mode=='L' else (h,w,3)
        if mode not in ('L','RGB'):raise ValueError('Unsupported raster mode')
        a=np.zeros(shape,dtype=np.uint8);a[:]=color
        return cls(a)

    @classmethod
    def coerce(cls,image):
        if isinstance(image,cls):return image
        # Accept only already-decoded in-memory pixel buffers, not image paths.
        return cls(np.asarray(image,dtype=np.uint8).copy())

    @property
    def height(self):return self.pixels.shape[0]
    @property
    def width(self):return self.pixels.shape[1]
    @property
    def size(self):return self.width,self.height

    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def close(self):pass
    def __array__(self,dtype=None,copy=None):
        return np.asarray(self.pixels,dtype=dtype).copy() if copy else np.asarray(self.pixels,dtype=dtype)
    def tobytes(self):return self.pixels.tobytes()

    def convert(self,mode):
        if mode=='L':
            if self.pixels.ndim==2:return Raster(self.pixels.copy())
            rgb=self.pixels.astype(np.uint32)
            return Raster(((rgb[:,:,0]*299+rgb[:,:,1]*587+rgb[:,:,2]*114+500)//1000).astype(np.uint8))
        if mode=='RGB':
            if self.pixels.ndim==3:return Raster(self.pixels.copy())
            return Raster(np.repeat(self.pixels[:,:,None],3,axis=2))
        raise ValueError('Unsupported raster mode')

    def gray(self):return self.convert('L')
    def autocontrast(self):
        gray=self.gray()
        lo,hi=int(gray.pixels.min()),int(gray.pixels.max())
        if lo==hi:return gray
        return Raster(((gray.pixels.astype(np.uint32)-lo)*255//(hi-lo)).astype(np.uint8))

    def resize(self,size):
        w,h=_dimensions(size)
        # Choose axis order to avoid oversized intermediate rasters.
        if self.height*w <= h*self.width:
            result=_resize_axis(_resize_axis(self.pixels,w,1),h,0)
        else:
            result=_resize_axis(_resize_axis(self.pixels,h,0),w,1)
        return Raster(result.copy())

    def rotate90(self,k):
        return Raster(np.rot90(self.pixels,k).copy())

    def expand(self,border,fill=255):
        if type(border) is not int or not 0<=border<=100:raise ValueError('Invalid raster border')
        _dimensions((self.width+2*border,self.height+2*border))
        padding=((border,border),(border,border))
        if self.pixels.ndim==3:padding+=((0,0),)
        return Raster(np.pad(self.pixels,padding,constant_values=fill))

    def crop(self,box):
        x,y,x2,y2=box
        if not 0<=x<x2<=self.width or not 0<=y<y2<=self.height:raise ValueError('Crop outside raster')
        return Raster(self.pixels[y:y2,x:x2].copy())

    def thumbnail(self,bounds):
        w,h=bounds;ratio=min(1,w/self.width,h/self.height)
        if ratio<1:self.pixels=self.resize((max(1,round(self.width*ratio)),max(1,round(self.height*ratio)))).pixels

    def save_pnm(self,path):
        # Strict P5/P6 header; pixel bytes are generated within our OCR worker.
        mode=b'P5' if self.pixels.ndim==2 else b'P6'
        header=mode+f'\n{self.width} {self.height}\n255\n'.encode('ascii')
        Path(path).write_bytes(header+self.tobytes())


def blank_raster(width,height):
    return Raster.new('RGB',(width,height),'white')


def bounded_scale(width,height,scale):
    """Allow theoretical budget boundary while accounting for PDFium rounding."""
    import math
    if not 0<width*height*scale*scale<=MAX_PIXELS:raise ValueError('Page exceeds pixel budget')
    if math.ceil(width*scale)*math.ceil(height*scale)>MAX_PIXELS:
        # One-pixel safety margin for rounded raster dimensions.
        scale=min((math.floor(width*scale)-1e-7)/width,(math.floor(height*scale)-1e-7)/height)
    if scale<=0 or math.ceil(width*scale)*math.ceil(height*scale)>MAX_PIXELS:raise ValueError('Page exceeds pixel budget')
    return scale
