"""Extract raw word coordinates and detected table cells from born-digital PDFs.
No inferred values or automatic choice of year, unit or accounting basis.
"""
from pathlib import Path
import re
from decimal import Decimal
from .analysis import normalize
from .core import inspect_pdf


def numeric_cell(text):
    """Parse a single detected table cell, not an entire row. Strict grouping.
    Space-grouped thousands are supported only within the cell boundary.
    Dashes, years, note references and ambiguous tokens are not inferred.
    """
    if not isinstance(text,str): return None
    token=normalize(text).replace('−','-').replace('–','-').replace('—','-')
    if not token: return None
    negative=False
    if token.startswith('(') and token.endswith(')'):
        negative=True; token=token[1:-1].strip()
    elif token.startswith('-'):
        negative=True; token=token[1:].strip()
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,3}(?: [0-9]{3})+)(?:\.[0-9]+)?',token) or len(token)>100:
        return None
    value=Decimal(token.replace(',','').replace(' ',''))
    return format(-value if negative else value,'f')


def extract(path,max_pages=20, *, trusted=False):
    from .document_policy import require_trusted
    require_trusted(trusted)
    import pdfplumber
    if type(max_pages) is not int or not 1<=max_pages<=100: raise ValueError('Page limit: 1–100')
    p=Path(path)
    if not p.is_file() or p.stat().st_size>25_000_000: raise ValueError('Expected PDF <=25 MB')
    info=inspect_pdf(p)
    if not info['pdf_header']: raise ValueError('Invalid PDF header')
    result=[]
    with pdfplumber.open(p) as doc:
        for idx,page in enumerate(doc.pages[:max_pages],1):
            if len(page.chars)>100_000: raise ValueError('Page exceeds character limit')
            words=[{'text':w['text'],'bbox':[w[k] for k in ('x0','top','x1','bottom')]} for w in page.extract_words()]
            tables=[]
            for t in page.find_tables():
                raw=t.extract(); cells=[]
                for ri,row in enumerate(t.rows):
                    for ci,box in enumerate(row.cells):
                        if box is None or ri>=len(raw) or ci>=len(raw[ri]): continue
                        text=raw[ri][ci]; value=numeric_cell(text)
                        if value is not None: cells.append({'row':ri,'column':ci,'text':text,'value':value,'bbox':list(box),'status':'candidate'})
                tables.append({'bbox':list(t.bbox),'rows':raw,'cell_boxes':[list(c) for c in t.cells],'numeric_cells':cells})
            result.append({'page':idx,'width':page.width,'height':page.height,'words':words,'tables':tables})
        total=len(doc.pages)
    return {**info,'pages':result,'total_pages':total,'truncated':len(result)<total,'status':'candidate','coordinate_system':'PDF points from top-left','warning':'Raw cells and strict numeric cell candidates; labels and note references require review. Scans require OCR. Review period, currency, unit and note references.'}
