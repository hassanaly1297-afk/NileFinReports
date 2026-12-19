"""Reviewer-guided Arabic-Indic cell recognition, using installed-font glyph templates.

No accounting values or reference answers are used to construct the templates.
The result is a candidate, not automatic approval; manual cell mapping is required.
"""
import glob
import math
from pathlib import Path


def validate_regions(regions):
    from .analysis import LABELS
    if not isinstance(regions,list) or not 1<=len(regions)<=40:
        raise ValueError('Provide 1–40 cell regions')
    result=[]; ids=set()
    for r in regions:
        if not isinstance(r,dict) or set(r)!={'page','field','period','bbox'}:
            raise ValueError('Each cell requires page, field, period and bbox')
        page,field,period,bbox=(r[k] for k in ('page','field','period','bbox'))
        if type(page) is not int or not 1<=page<=500 or not isinstance(field,str) or field not in LABELS or not isinstance(period,str) or not period.isascii() or not period.isdigit() or len(period)!=4 or not 1900<=int(period)<=2100:
            raise ValueError('Invalid cell identity')
        if not isinstance(bbox,list) or len(bbox)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=1 for x in bbox):
            raise ValueError('Invalid normalized cell coordinates')
        x,y,x2,y2=bbox
        if not 0<x2-x<=.5 or not 0<y2-y<=.1:
            raise ValueError('Select a single numeric cell, not a page or row')
        key=(page,field,period)
        if key in ids: raise ValueError('Duplicate cell identity')
        ids.add(key);result.append(dict(r))
    return result


class GlyphRecognizer:
    def __init__(self):
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont, ImageOps
        self.np=np;self.Image=Image;self.ImageOps=ImageOps
        # Read only system-installed fonts before applying the worker sandbox.
        patterns=('truetype/noto/NotoNaskhArabic-*.ttf','truetype/noto/NotoSansArabic-*.ttf','opentype/fonts-hosny-amiri/Amiri-*.ttf','truetype/dejavu/DejaVuSans*.ttf','opentype/freefont/FreeSerif*.otf')
        fonts=sorted({p for pattern in patterns for p in glob.glob('/usr/share/fonts/'+pattern)})[:128]
        templates=[]; self.font_names=[]
        for path in fonts:
            try: font=ImageFont.truetype(path,64)
            except OSError: continue
            self.font_names.append(Path(path).name)
            for digits in ('٠١٢٣٤٥٦٧٨٩','۰۱۲۳۴۵۶۷۸۹'):
                fs=[]
                for i,char in enumerate(digits):
                    with Image.new('L',(100,100)) as image:
                        ImageDraw.Draw(image).text((10,10),char,font=font,fill=255)
                        a=np.array(image)>100
                    if a.any(): fs.append((i,*self.feature(a)))
                if len(fs)==10:
                    height=max(v[3] for v in fs)
                    templates.extend((d,v,aspect,h/height) for d,v,aspect,h in fs)
        if not templates: raise ValueError('Install supported Arabic fonts locally (Noto Naskh/Sans Arabic or Amiri)')
        self.X=np.array([x[1] for x in templates]);self.A=np.array([x[2] for x in templates]);self.H=np.array([x[3] for x in templates]);self.D=np.array([x[0] for x in templates]);self.template_count=len(templates)

    def feature(self,a):
        np=self.np;ys,xs=np.nonzero(a);a=a[ys.min():ys.max()+1,xs.min():xs.max()+1];h,w=a.shape
        with self.Image.fromarray((a*255).astype('uint8')) as image:
            with image.resize((16,24),self.Image.Resampling.BILINEAR) as resized:
                vector=np.array(resized).astype(float).ravel()/255
        return vector,w/h,h

    def read(self,image):
        np=self.np
        # Current scope: unsigned integer cells, Arabic-Indic/Persian glyphs only.
        # Explicitly abstain when segmentation is uncertain; never infer missing glyphs.
        if image.width>1800 or image.height>300 or min(image.size)<4:
            raise ValueError('Cell exceeds pixel budget or is too small')
        with self.ImageOps.grayscale(image) as gray: b=np.array(gray)<145
        b[b.sum(1)>b.shape[1]*.55,:]=False
        cols=b.any(0); groups=np.flatnonzero(np.diff(np.r_[False,cols,False])).reshape(-1,2);segments=[]
        for left,right in groups:
            v=b[:,left:right]
            if v.sum()<3: continue
            segments.append(self.feature(v))
        if not 1<=len(segments)<=18: return {'value':None,'glyphs':[],'reason':'empty or excessive segments'}
        height=max(v[2] for v in segments);out=[]
        for vector,aspect,h in segments:
            score=((self.X-vector)**2).mean(1)+.12*np.log(self.A/aspect)**2+.15*(self.H-h/height)**2
            best=np.array([min(score[self.D==i]) for i in range(10)]); ids=np.argsort(best)
            out.append({'digit':int(ids[0]),'distance':round(float(best[ids[0]]),6),'runner_up':int(ids[1]),'margin':round(float(best[ids[1]]-best[ids[0]]),6)})
        # Distances are NOT calibrated probabilities; weak or ambiguous glyphs abstain.
        if any(x['distance']>.25 or x['margin']<.015 for x in out):
            return {'value':None,'glyphs':out,'reason':'ambiguous glyph shape'}
        return {'value':''.join(str(x['digit']) for x in out),'glyphs':out,'reason':None}
