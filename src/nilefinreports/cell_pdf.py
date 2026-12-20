"""Explicit cell selection, processed under the existing Linux seccomp policy."""
import base64
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from .digits import validate_regions
from .secure_pdf import MAX_BYTES, MAX_OUTPUT, open_regular, restrict, Tess
from .process_guard import child_environment
from .recognition import decimal_token


def worker(regions,dpi,previews=False):
    import resource
    import codecs
    for encoding in ('utf-16-le','utf-16-be','utf-8','latin-1'): codecs.lookup(encoding)
    import pypdfium2 as pdfium
    from .digits import GlyphRecognizer
    os.environ['OMP_THREAD_LIMIT']='1'
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(2*1024**3,2*1024**3))
    resource.setrlimit(resource.RLIMIT_CPU,(120,120))
    resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_OUTPUT,MAX_OUTPUT))
    model=GlyphRecognizer()
    # Load OCR and prime the image/numpy operations before filtering system calls.
    from PIL import Image, ImageOps
    tess=Tess('fas+ara')
    tess.lib.TessBaseAPISetPageSegMode(tess.handle,7)
    # Never erase punctuation or letters: that can turn a negative, decimal,
    # or uncertain amount into a plausible but incorrect unsigned integer.
    english=Tess('eng')
    english.lib.TessBaseAPISetPageSegMode(english.handle,7)
    # Do not whitelist away punctuation or letters; strict numeric grammar below.
    with Image.new('RGB',(40,20),'white') as blank:
        model.read(blank);tess.read(blank)
        unsigned_cell(tess,blank);grouped_cell(tess,blank);english_cell(english,blank)
    for fd in os.listdir('/proc/self/fd'):
        if int(fd)>2:
            try:os.close(int(fd))
            except OSError:pass
    restrict()
    data=sys.stdin.buffer.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES or not data.startswith(b'%PDF-'):raise ValueError('Invalid PDF or size')
    digest=hashlib.sha256(data).hexdigest(); doc=pdfium.PdfDocument(data);rows=[]; page_previews={}
    try:
        for p in sorted({r['page'] for r in regions}):
            if p>len(doc):raise ValueError('Selected page does not exist')
            page=doc[p-1]
            try:
                w,h=page.get_size(); scale=dpi/72
                if not 0<w*h*scale**2<=16_000_000:raise ValueError('Page exceeds pixel budget')
                bitmap=page.render(scale=scale)
                try:
                    image=bitmap.to_pil()
                    try:
                        if previews:
                            page_previews[str(p)]=raster(image,600,850)
                        for r in regions:
                            if r['page']!=p:continue
                            box=[round(v*d) for v,d in zip(r['bbox'],(image.width,image.height,image.width,image.height))]
                            with image.crop(box) as cell:
                                result=model.read(cell)
                                other=unsigned_cell(tess,cell)
                                rows.append({**r,'sha256':digest,'pixel_bbox':box,'glyph_candidate':result['value'],'glyph_details':result['glyphs'],'abstention_reason':result['reason'],'tesseract_candidate':other,'tesseract_english_candidate':english_cell(english,cell),'tesseract_grouped_candidate':grouped_cell(tess,cell),'agreement':result['value'] is not None and result['value']==other,'status':'candidate','review_required':True,**({'preview':raster(cell,800,180)} if previews else {})})
                    finally:image.close()
                finally:bitmap.close()
            finally:page.close()
        return {'sha256':digest,'restricted_worker':True,'scope':'Reviewer-selected unsigned Arabic-Indic integer cells; signs, decimals, periods and units require source review. Not automatically approved.','template_count':model.template_count,'font_names':model.font_names,'cells':rows,**({'page_previews':page_previews} if previews else {})}
    finally:doc.close();tess.close();english.close()


def english_cell(engine,image):
    """Independent English-language candidate from a padded, enlarged cell.
    A malformed/ambiguous token is withheld. Never approve or pick by reference.
    """
    from PIL import Image, ImageOps
    with ImageOps.grayscale(image) as gray:
        factor=2 if gray.width<=900 and gray.height<=150 else 1
        with gray.resize((gray.width*factor,gray.height*factor),Image.Resampling.LANCZOS) as enlarged:
            with ImageOps.expand(enlarged,border=12,fill=255) as padded:
                groups=engine.read(padded)
    tokens=[word['text'] for row in groups for word in row]
    if len(tokens)!=1:return None
    try: value=decimal_token(tokens[0])
    except (ValueError,ArithmeticError):return None
    return value if len(value)<=48 and len(value.lstrip('-').replace('.',''))<=30 else None


def unsigned_cell(engine,image):
    """Strict unsigned integer candidate with independent crop preprocessing.

    Do not concatenate distinct OCR words, silently remove punctuation, or
    reinterpret a signed/decimal OCR token as an integer. Conflicting
    original and enlarged readings are withheld rather than guessed.
    """
    from .analysis import normalize
    import re

    invalid=object()

    def parse(groups):
        tokens=[normalize(word['text']) for row in groups for word in row]
        if not tokens:return None
        if len(tokens)!=1:return invalid
        token=tokens[0]
        if not re.fullmatch(r'(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)',token):
            return invalid
        value=token.replace(',','')
        return value if len(value)<=18 else invalid

    from PIL import Image, ImageOps
    original=parse(engine.read(image))
    with ImageOps.grayscale(image) as gray:
        factor=2 if gray.width<=900 and gray.height<=150 else 1
        with gray.resize((gray.width*factor,gray.height*factor),Image.Resampling.LANCZOS) as enlarged:
            with ImageOps.expand(enlarged,border=12,fill=255) as padded:
                alternative=parse(engine.read(padded))
    if original is invalid or alternative is invalid:return None
    if original is not None and alternative is not None and original!=alternative:
        return None
    return original if original is not None else alternative


def grouped_cell(engine,image):
    """Experimental independent raw-line reading of grouped integer cells.

    Require at least two explicit thousands separators. Short fragments,
    decimals, negatives and malformed punctuation are withheld. This is a
    separate candidate, never a replacement for the other OCR evidence.
    """
    import re
    from .analysis import normalize
    from PIL import Image, ImageOps
    engine.lib.TessBaseAPISetPageSegMode(engine.handle,13)
    try:
        with ImageOps.grayscale(image) as gray:
            factor=3 if gray.width<=600 and gray.height<=100 else 1
            with gray.resize((gray.width*factor,gray.height*factor),Image.Resampling.BICUBIC) as enlarged:
                with ImageOps.expand(enlarged,border=30,fill=255) as padded:
                    groups=engine.read(padded)
    finally:
        engine.lib.TessBaseAPISetPageSegMode(engine.handle,7)
    tokens=[normalize(word['text']) for row in groups for word in row]
    if len(tokens)!=1 or not re.fullmatch(r'[0-9]{1,3}(?:,[0-9]{3}){2,5}',tokens[0]):
        return None
    return tokens[0].replace(',','')


def raster(image,max_width,max_height):
    # Return bounded raw grayscale pixels, not document-controlled image bytes.
    with image.convert('L') as gray:
        gray.thumbnail((max_width,max_height))
        return {'width':gray.width,'height':gray.height,'pixels':base64.b64encode(gray.tobytes()).decode('ascii')}


def extract(path,regions,dpi=180,*,previews=False):
    regions=validate_regions(regions)
    if previews and len({r['page'] for r in regions})>6:raise ValueError('Preview mode supports at most six pages per batch')
    if sys.platform!='linux':raise ValueError('Restricted cell mode requires Linux seccomp')
    if dpi not in (150,180,200,250,300):raise ValueError('Unsupported DPI')
    fd=open_regular(path)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size>MAX_BYTES:raise ValueError('Expected bounded regular PDF')
        with os.fdopen(fd,'rb',closefd=False) as stream:data=stream.read(MAX_BYTES+1)
    finally:os.close(fd)
    if len(data)>MAX_BYTES or not data.startswith(b'%PDF-'):raise ValueError('Invalid PDF or size')
    env=child_environment();env.update({'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OMP_THREAD_LIMIT':'1'})
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
        try: run=subprocess.run([sys.executable,'-m','nilefinreports.cell_pdf',json.dumps(regions),str(dpi),str(int(previews))],input=data,stdout=out,stderr=err,timeout=180,env=env,close_fds=True)
        except subprocess.TimeoutExpired as exc:raise ValueError('Restricted cell worker timed out') from exc
        out.seek(0);payload=out.read(MAX_OUTPUT+1);err.seek(0);diagnostic=err.read(4096)
    if run.returncode or len(payload)>MAX_OUTPUT:raise ValueError('Restricted cell worker failed: '+diagnostic.decode('utf-8','replace')[-500:])
    try: result=json.loads(payload)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as exc:raise ValueError('Malformed cell response') from exc
    return validate_result(result,regions,hashlib.sha256(data).hexdigest(),previews=previews)


def validate_raster(obj,max_width,max_height):
    if not isinstance(obj,dict) or set(obj)!={'width','height','pixels'}:raise ValueError('Invalid raster')
    w,h,p=(obj[k] for k in ('width','height','pixels'))
    if type(w) is not int or type(h) is not int or not 1<=w<=max_width or not 1<=h<=max_height or not isinstance(p,str) or len(p)>4*((w*h+2)//3):raise ValueError('Invalid raster dimensions')
    try: raw=base64.b64decode(p,validate=True)
    except (ValueError,TypeError) as exc:raise ValueError('Invalid raster encoding') from exc
    if len(raw)!=w*h:raise ValueError('Invalid raster length')
    return w,h,raw


def validate_result(result,regions,digest,*,previews=False):
    if not isinstance(result,dict) or result.get('restricted_worker') is not True or result.get('sha256')!=digest or not isinstance(result.get('cells'),list) or len(result['cells'])!=len(regions):raise ValueError('Invalid cell response')
    expected={(r['page'],r['field'],r['period']):r for r in regions}
    for row in result['cells']:
        if not isinstance(row,dict):raise ValueError('Invalid cell row')
        try: ref=expected.pop((row['page'],row['field'],row['period']))
        except (KeyError,TypeError) as exc:raise ValueError('Unexpected cell identity') from exc
        if row.get('bbox')!=ref['bbox'] or row.get('sha256')!=digest or row.get('review_required') is not True or row.get('status')!='candidate':raise ValueError('Invalid cell provenance')
        for name in ('glyph_candidate','tesseract_candidate'):
            val=row.get(name)
            if val is not None and (not isinstance(val,str) or not val.isascii() or not val.isdigit() or not 1<=len(val)<=18):raise ValueError('Invalid numeric candidate')
        if 'tesseract_grouped_candidate' in row:
            val=row['tesseract_grouped_candidate']
            if val is not None and (not isinstance(val,str) or not val.isascii() or not val.isdigit() or not 7<=len(val)<=18):raise ValueError('Invalid grouped numeric candidate')
        if 'tesseract_english_candidate' in row:
            import re
            val=row['tesseract_english_candidate']
            if val is not None and (not isinstance(val,str) or not re.fullmatch(r'-?[0-9]{1,30}(\.[0-9]{1,30})?',val) or len(val)>48):raise ValueError('Invalid English numeric candidate')
        if previews: validate_raster(row.get('preview'),800,180)
    if previews:
        pages=result.get('page_previews')
        if not isinstance(pages,dict) or set(pages)!={str(r['page']) for r in regions}:raise ValueError('Missing page raster')
        for page in pages.values():validate_raster(page,600,850)
    return result


if __name__=='__main__':
    try: print(json.dumps(worker(validate_regions(json.loads(sys.argv[1])),int(sys.argv[2]),len(sys.argv)>3 and sys.argv[3]=='1'),ensure_ascii=False))
    except Exception as exc:print(str(exc),file=sys.stderr);sys.exit(2)
