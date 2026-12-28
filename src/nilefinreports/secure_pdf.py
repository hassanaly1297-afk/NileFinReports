"""Linux restricted PDF worker: no new filesystem opens, sockets or execution.

Loads trusted installed runtime and language models before reading the document.
Not a general-purpose OS sandbox: Linux kernel/library vulnerabilities remain.
No automatic fallback to unrestricted parsing.
"""
import ctypes
import ctypes.util
import hashlib
import json
import os
from pathlib import Path
import subprocess
import stat
import sys
import tempfile

MAX_BYTES=25_000_000
MAX_OUTPUT=16_000_000


def restrict():
    if sys.platform!='linux': raise RuntimeError('Linux seccomp required')
    lib=ctypes.util.find_library('seccomp')
    if not lib:
        raise RuntimeError('seccomp unavailable')
    s=ctypes.CDLL(lib,use_errno=True)
    s.seccomp_init.argtypes=[ctypes.c_uint32]; s.seccomp_init.restype=ctypes.c_void_p
    s.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p]; s.seccomp_syscall_resolve_name.restype=ctypes.c_int
    s.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]; s.seccomp_rule_add.restype=ctypes.c_int
    s.seccomp_load.argtypes=[ctypes.c_void_p]; s.seccomp_load.restype=ctypes.c_int
    s.seccomp_release.argtypes=[ctypes.c_void_p]; s.seccomp_release.restype=None
    s.seccomp_attr_set.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint32]; s.seccomp_attr_set.restype=ctypes.c_int
    ctx=s.seccomp_init(0x00050001)
    if not ctx: raise RuntimeError('seccomp initialization failed')
    try:
        # Default-deny filter. TSYNC applies to all existing runtime threads.
        if s.seccomp_attr_set(ctx,4,1): raise RuntimeError('Cannot synchronize seccomp across threads')
        for name in ('read','write','readv','writev','close','fstat','lseek','mmap','mmap2','munmap','mprotect','mremap','madvise','brk','futex','futex_time64','clock_gettime','clock_gettime64','clock_nanosleep','nanosleep','getrandom','getpid','gettid','getuid','geteuid','getgid','getegid','getrusage','sched_yield','sched_getaffinity','getcpu','rt_sigaction','rt_sigprocmask','rt_sigreturn','sigaltstack','exit','exit_group','restart_syscall','rseq','arch_prctl'):
            nr=s.seccomp_syscall_resolve_name(name.encode())
            if nr>=0 and s.seccomp_rule_add(ctx,0x7fff0000,nr,0): raise RuntimeError('seccomp rule failed: '+name)
        if s.seccomp_load(ctx): raise RuntimeError('seccomp load failed')
    finally: s.seccomp_release(ctx)


class Tess:
    def __init__(self,lang):
        lib=ctypes.util.find_library('tesseract')
        if not lib: raise RuntimeError('libtesseract unavailable')
        self.lib=ctypes.CDLL(lib)
        P=ctypes.c_void_p; I=ctypes.c_int; S=ctypes.c_char_p
        for name,args,restype in [('TessBaseAPICreate',[],P),('TessBaseAPIInit3',[P,S,S],I),('TessBaseAPISetPageSegMode',[P,I],None),('TessBaseAPISetImage',[P,P,I,I,I,I],None),('TessBaseAPIGetTsvText',[P,I],P),('TessDeleteText',[P],None),('TessBaseAPIDelete',[P],None),('TessBaseAPISetVariable',[P,S,S],ctypes.c_bool)]:
            f=getattr(self.lib,name); f.argtypes=args; f.restype=restype
        self.handle=self.lib.TessBaseAPICreate()
        if not self.handle: raise RuntimeError('Tesseract initialization failed')
        if self.lib.TessBaseAPIInit3(self.handle,None,lang.encode()):
            self.close(); raise RuntimeError('Tesseract language data unavailable')
        self.lib.TessBaseAPISetPageSegMode(self.handle,6)
    def read(self,image,*,psm=None):
        from .recognition import parse_tsv
        if psm is not None:self.lib.TessBaseAPISetPageSegMode(self.handle,psm)
        rgb=image.convert('RGB'); w,h=rgb.size
        data=ctypes.create_string_buffer(rgb.tobytes()); rgb.close()
        self.lib.TessBaseAPISetImage(self.handle,data,w,h,3,w*3)
        p=self.lib.TessBaseAPIGetTsvText(self.handle,0)
        if not p: raise RuntimeError('Tesseract returned no output')
        try: return parse_tsv(ctypes.string_at(p))
        finally: self.lib.TessDeleteText(p)
    def close(self):
        if self.handle: self.lib.TessBaseAPIDelete(self.handle); self.handle=None


def worker(max_pages,dpi,lang,start_page=1):
    import resource
    import codecs
    for encoding in ('utf-16-le','utf-16-be','utf-8','latin-1'): codecs.lookup(encoding)
    import pypdfium2 as pdfium
    os.environ['OPENBLAS_NUM_THREADS']='1'
    os.environ['OMP_NUM_THREADS']='1'
    from .raster import Raster, bounded_scale
    from .recognition import combine_groups, chart_ocr_candidates
    from .layout_extraction import pdfium_candidates
    # All imports and model initialisation precede reading untrusted bytes.
    os.environ['OMP_THREAD_LIMIT']='1'
    # Preserve tighter sandbox/runner limits; never attempt to relax them.
    from .process_guard import cap_resource
    cap_resource(resource.RLIMIT_CORE,0)
    cap_resource(resource.RLIMIT_AS,2*1024**3)
    cap_resource(resource.RLIMIT_CPU,120)
    tess=Tess(lang)
    alternate=Tess('fas+ara') if 'ara' in lang and lang!='fas+ara' else None
    # Probe installed library and Python code paths before disabling opens.
    with Raster.new('RGB',(16,16),'white') as img:
        tess.read(img)
        tess.read(img,psm=11);tess.lib.TessBaseAPISetPageSegMode(tess.handle,6)
        if alternate: alternate.read(img)
    # The worker owns only its input/output/error descriptors. Close any other inherited handles.
    for fd in os.listdir('/proc/self/fd'):
        if int(fd)>2:
            try: os.close(int(fd))
            except OSError: pass
    cap_resource(resource.RLIMIT_FSIZE,MAX_OUTPUT)
    restrict()
    data=sys.stdin.buffer.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES or not data.startswith(b'%PDF-'): raise ValueError('Invalid PDF or size')
    digest=hashlib.sha256(data).hexdigest()
    doc=pdfium.PdfDocument(data); rows=[]; methods=[]; texts=[]
    try:
        total=len(doc)
        if not 1<=start_page<=total: raise ValueError('Starting page exceeds document length')
        for i in range(start_page-1,min(total,start_page-1+max_pages)):
            page=doc[i]
            try:
                tpage=page.get_textpage()
                try:
                    native=tpage.get_text_range()
                    found=pdfium_candidates(tpage) if len(native)<=200000 else []
                finally: tpage.close()
                if len(native)>200000: raise ValueError('Page text exceeds budget')
                if found:
                    methods.append('native_text'); texts.append(native[:200000]); rows.extend({**r,'page':i+1,'sha256':digest} for r in found); continue
                w,h=page.get_size(); scale=dpi/72
                if not 0<w*h*scale**2<=16_000_000: raise ValueError('Page exceeds pixel budget')
                bitmap=page.render(scale=bounded_scale(w,h,scale))
                try:
                    image=Raster.from_bitmap(bitmap)
                    try:
                        groups=tess.read(image); other=[]; iw,ih=image.size
                        if alternate:
                            scaled=image.autocontrast().resize((max(1,int(iw*.8)),max(1,int(ih*.8))))
                            try:
                                other=alternate.read(scaled); aw,ah=scaled.size
                                for group in other:
                                    for word in group:
                                        word['bbox']=[round(v*d) for v,d in zip(word['bbox'],(iw/aw,ih/ah,iw/aw,ih/ah))]
                            finally: scaled.close()
                        text,found=combine_groups(groups,other,lang,iw,ih)
                        try:
                            found.extend(chart_ocr_candidates(None,None,lang,iw,ih,raster=image,primary=groups,read_strip=lambda r:tess.read(r,psm=11)))
                        finally:tess.lib.TessBaseAPISetPageSegMode(tess.handle,6)
                    finally: image.close()
                finally: bitmap.close()
                methods.append('ocr'); texts.append(text)
                rows.extend({**r,'page':i+1,'sha256':digest} for r in found)
            finally: page.close()
        return {'sha256':digest,'total_pages':total,'pages_processed':len(methods),'start_page':start_page,'page_methods':methods,'page_texts':texts,'candidates':rows,'restricted_worker':True,'warning':'Candidate values only. Review source, column, period and currency.'}
    finally:
        doc.close(); tess.close()
        if alternate: alternate.close()


def open_regular(path):
    """Resolve directories by descriptor, rejecting symlinks at every component.
    Linux-only; no filesystem parsing of untrusted PDF content in the parent.
    """
    p=Path(path)
    if not p.name or '..' in p.parts: raise ValueError('Use a regular PDF path without parent traversal')
    p=p.absolute()
    directory=os.open(p.anchor,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
    try:
        for part in p.parts[1:-1]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=directory)
            os.close(directory);directory=child
        return os.open(p.name,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=directory)
    finally: os.close(directory)


def validate_response(result,digest,max_pages,start_page=1):
    if not isinstance(result,dict) or result.get('restricted_worker') is not True or result.get('sha256')!=digest:
        raise ValueError('Invalid worker response')
    total=result.get('total_pages');count=result.get('pages_processed')
    texts=result.get('page_texts');methods=result.get('page_methods');rows=result.get('candidates')
    if type(total) is not int or type(count) is not int or total<start_page or count!=min(total-start_page+1,max_pages) or result.get("start_page",1)!=start_page: raise ValueError('Invalid worker page count')
    if not isinstance(texts,list) or len(texts)!=count or any(not isinstance(t,str) for t in texts) or sum(map(len,texts))>4_000_000:
        raise ValueError('Invalid worker text')
    if not isinstance(methods,list) or len(methods)!=count or any(m not in ('native_text','ocr') for m in methods): raise ValueError('Invalid worker methods')
    if not isinstance(rows,list) or len(rows)>100000: raise ValueError('Invalid worker candidates')
    from .analysis import LABELS
    for row in rows:
        if not isinstance(row,dict) or row.get('status')!='candidate' or row.get('sha256')!=digest or type(row.get('page')) is not int or not start_page<=row['page']<start_page+count or not isinstance(row.get('field'),str) or row['field'] not in LABELS:
            raise ValueError('Invalid worker candidate')
        tokens=row.get('number_tokens')
        if not isinstance(tokens,list) or not tokens or any(not isinstance(t,str) or len(t)>1000 for t in tokens): raise ValueError('Invalid worker numeric tokens')
    return result


def extract(path,max_pages=20,dpi=250,language='ara+eng',*,start_page=1):
    if sys.platform!='linux': raise ValueError('Restricted PDF mode requires Linux seccomp')
    if type(start_page) is not int or start_page<1 or type(max_pages) is not int or not 1<=max_pages<=20 or dpi not in (150,200,250,300) or language not in ('eng','ara','fas','ara+eng','eng+ara','fas+ara'): raise ValueError('Invalid extraction options')
    from .process_guard import child_environment
    # Open non-blocking and refuse special files before reading (FIFO/device denial).
    fd=open_regular(path)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size>MAX_BYTES:
            raise ValueError('Expected regular PDF file within size limit')
        with os.fdopen(fd,'rb',closefd=False) as stream:
            data=stream.read(MAX_BYTES+1)
    finally:
        os.close(fd)
    if len(data)>MAX_BYTES or not data.startswith(b'%PDF-'): raise ValueError('Invalid PDF or size')
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            run=subprocess.run([sys.executable,'-m','nilefinreports.secure_pdf',str(max_pages),str(dpi),language,str(start_page)],input=data,stdout=out,stderr=err,timeout=180,env=child_environment(),close_fds=True)
        except subprocess.TimeoutExpired as exc: raise ValueError('Restricted worker timed out') from exc
        out.seek(0); payload=out.read(MAX_OUTPUT+1); err.seek(0); diagnostic=err.read(4096)
    if run.returncode or len(payload)>MAX_OUTPUT: raise ValueError('Restricted worker failed: '+diagnostic.decode('utf-8','replace')[-500:])
    try: result=json.loads(payload)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc: raise ValueError('Malformed restricted worker output') from exc
    return validate_response(result,hashlib.sha256(data).hexdigest(),max_pages,start_page)


if __name__=='__main__':
    try:
        result=worker(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3],int(sys.argv[4]) if len(sys.argv)>4 else 1); print(json.dumps(result,ensure_ascii=False))
    except Exception as exc:
        print(str(exc),file=sys.stderr); sys.exit(2)
