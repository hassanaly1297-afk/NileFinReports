"""Local, opt-in OCR. Render and OCR in a time-limited child process (not a sandbox)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def executable():
    # An explicitly bundled executable is preferred over system installations.
    if getattr(sys,'frozen',False):
        bundled=Path(sys.executable).resolve().parent/'ocr'
        binary=bundled/('tesseract.exe' if os.name=='nt' else 'tesseract')
        if binary.is_file() and (bundled/'tessdata').is_dir():
            os.environ['TESSDATA_PREFIX']=str(bundled/'tessdata')
            return str(binary)
    path = shutil.which('tesseract')
    if not path and os.name == 'nt':
        # Common per-user and system locations, no PATH modification.
        bases = [Path(os.environ[k]) for k in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA') if os.environ.get(k)]
        candidates = [base / 'Tesseract-OCR' / 'tesseract.exe' for base in bases]
        if os.environ.get('LOCALAPPDATA'):
            candidates.append(Path(os.environ['LOCALAPPDATA'])/'Programs'/'Tesseract-OCR'/'tesseract.exe')
        path = next((str(p) for p in candidates if p.is_file()),None)
    if not path:
        raise ValueError('Install Tesseract OCR with eng and ara language data')
    return path


def available_languages():
    from .process_guard import child_environment
    exe=executable()
    try:
        result=subprocess.run([exe,'--list-langs'],stdin=subprocess.DEVNULL,capture_output=True,
                              env=child_environment(),timeout=10,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:raise ValueError('Cannot inspect Tesseract language data') from exc
    if result.returncode or len(result.stdout)>64000:raise ValueError('Cannot inspect Tesseract language data')
    import re
    return sorted({line.strip() for line in result.stdout.decode('utf-8','replace').splitlines()
                   if re.fullmatch(r'[a-z][a-z0-9_]{1,20}',line.strip())})


def extract(path, max_pages=20, language='ara+eng', dpi=250, *, trusted=False, hybrid=False, start_page=1):
    from .document_policy import require_trusted
    from .process_guard import child_environment
    require_trusted(trusted)
    if type(start_page) is not int or start_page < 1: raise ValueError('Invalid starting page')
    if type(hybrid) is not bool: raise ValueError("hybrid must be boolean")
    if type(max_pages) is not int or not 1 <= max_pages <= 100:
        raise ValueError('OCR page limit: 1–100')
    if language not in ('eng', 'ara', 'ara+eng', 'eng+ara', 'fas', 'fas+ara') or dpi not in (150, 200, 250, 300):
        raise ValueError('Unsupported language or resolution')
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.stat().st_size > 25_000_000:
        raise ValueError('Expected PDF file up to 25 MB')
    exe = executable()
    langs=available_languages()
    required=set(language.split('+'))
    if not required <= set(langs):
        raise ValueError('Missing Tesseract language data: '+', '.join(sorted(required-set(langs))))
    python = sys.executable
    # pythonw is appropriate for the launcher but console Python is needed by child workers.
    if os.name=='nt' and Path(python).name.lower()=='pythonw.exe':
        candidate=Path(python).with_name('python.exe')
        if candidate.is_file():python=str(candidate)
    with tempfile.TemporaryDirectory(prefix='nilefin-ocr-') as directory:
        output = Path(directory) / 'result.json'
        try:
            run = subprocess.run([python, '-m', 'nilefinreports.ocr', str(path), str(output), exe,
                                  str(max_pages), language, str(dpi), str(int(hybrid)), str(start_page)], timeout=min(600, 40 + 55*max_pages),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                 check=False, env=child_environment())
        except subprocess.TimeoutExpired as exc:
            raise ValueError('OCR timed out') from exc
        if run.returncode or not output.exists():
            raise ValueError('OCR failed: ' + run.stderr.decode('utf-8', 'replace')[-500:])
        if output.stat().st_size>64*1024**2:
            raise ValueError('OCR output exceeds 64 MiB limit')
        return json.loads(output.read_text(encoding='utf-8'))


def worker(path, output, exe, max_pages, language, dpi, hybrid=False, start_page=1):
    from .process_guard import deny_network, ocr_resource_limits
    resource_limits=ocr_resource_limits()
    network_denied=deny_network()
    import pypdfium2 as pdfium
    from .recognition import recognize
    from .raster import Raster, bounded_scale
    from .core import inspect_pdf
    info = inspect_pdf(path)
    if not info['pdf_header']:
        raise ValueError('Not a PDF')
    texts = []
    methods=[]
    rows = []
    doc = pdfium.PdfDocument(path)
    try:
        total = len(doc)
        if not 1<=start_page<=total: raise ValueError('Starting page exceeds document length')
        for index in range(start_page-1, min(start_page-1+max_pages,total)):
            page = doc[index]
            bitmap = None
            try:
                w, h = page.get_size()
                if hybrid:
                    from .layout_extraction import pdfium_candidates
                    textpage=page.get_textpage()
                    try:
                        native=textpage.get_text_range()
                        found=pdfium_candidates(textpage) if len(native)<=200000 else []
                        if found:
                            texts.append(native); methods.append('native_text')
                            for row in found:
                                # Preserve all exact literal occurrences, not an inferred row/cell association.
                                evidence=[]
                                for token in row['number_tokens']:
                                    matches=[]
                                    searcher=textpage.search(token)
                                    try:
                                        while len(matches)<50:
                                            match=searcher.get_next()
                                            if match is None: break
                                            offset,length=match
                                            rects=[textpage.get_charbox(j) for j in range(offset,offset+length)]
                                            if rects:
                                                matches.append([min(r[0] for r in rects),min(r[1] for r in rects),max(r[2] for r in rects),max(r[3] for r in rects)])
                                    finally: searcher.close()
                                    evidence.append({'token':token,'page_occurrences_pdf_points_bottom_left':matches})
                                rows.append({**row,'page':index+1,'sha256':info['sha256'],'native_occurrences':evidence,'method':'native_text','status':'candidate'})
                            continue
                    finally: textpage.close()
                scale = dpi / 72
                if not 0 < w*h*scale**2 <= 16_000_000:
                    raise ValueError(f'Page {index+1} exceeds OCR pixel limit')
                bitmap = page.render(scale=bounded_scale(w,h,scale))
                image = Raster.from_bitmap(bitmap)
                png = Path(output).parent / 'page.ppm'
                image.save_pnm(png)
                text, found = recognize(exe, png, language, image.width, image.height, raster=image)
                texts.append(text); methods.append('ocr')
                for row in found:
                    rows.append({**row, 'page': index+1, 'sha256': info['sha256']})
            finally:
                if bitmap is not None:
                    bitmap.close()
                page.close()
    finally:
        doc.close()
    result = {**info, 'network_denied':network_denied, 'resource_limits':resource_limits, 'method': 'hybrid' if hybrid else 'tesseract_ocr', 'page_methods':methods, 'language': language, 'dpi': dpi, 'total_pages': total,
              'pages_processed': len(texts), 'start_page':start_page, 'truncated': start_page!=1 or len(texts) < total,
              'pages_without_text': [i+start_page for i,t in enumerate(texts) if not t.strip()],
              'page_texts': texts, 'candidates': rows, 'warning': 'OCR can misread numbers and column order. Verify every candidate against the original page.'}
    encoded=json.dumps(result, ensure_ascii=False).encode('utf-8')
    if len(encoded)>64*1024**2: raise ValueError('OCR output exceeds 64 MiB limit')
    Path(output).write_bytes(encoded)


if __name__ == '__main__':
    try:
        _, source, out, binary, count, lang, resolution, *options = sys.argv
        worker(source, out, binary, int(count), lang, int(resolution),bool(options and options[0]=='1'),int(options[1]) if len(options)>1 else 1)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
