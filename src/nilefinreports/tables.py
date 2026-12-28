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


def _words(textpage,height):
    """Group native characters in PDF reading order, splitting on whitespace
    and physical discontinuities. Retain actual coordinate evidence."""
    count=textpage.count_chars()
    if count>100_000:raise ValueError('Page exceeds character limit')
    words=[];text=[];boxes=[]
    def flush():
        if text and boxes:
            words.append({'text':''.join(text),'bbox':[min(b[0] for b in boxes),height-max(b[3] for b in boxes),max(b[2] for b in boxes),height-min(b[1] for b in boxes)]})
        text.clear();boxes.clear()
    for i in range(count):
        ch=textpage.get_text_range(i,1)
        if not ch or ch.isspace():flush();continue
        try:box=textpage.get_charbox(i)
        except (ValueError,RuntimeError):flush();continue
        if boxes:
            prev=boxes[-1]; h=max(1,box[3]-box[1],prev[3]-prev[1])
            if abs((box[1]+box[3])-(prev[1]+prev[3]))>h or min(abs(box[0]-prev[2]),abs(prev[0]-box[2]))>h*.7:flush()
        text.append(ch);boxes.append(box)
    flush()
    return words


def _grid_tables(page,textpage,height):
    # PDFium path geometry supports ruled tables without a secondary image
    # decoder. Curves, complex nested objects and unruled tables are not
    # inferred as complete grids; the raw word evidence is still available.
    import ctypes
    import pypdfium2.raw as raw
    vertical=[];horizontal=[]
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH],max_depth=1):
        count=raw.FPDFPath_CountSegments(obj)
        if not 2<=count<=200:continue
        matrix=obj.get_matrix();first=None;last=None
        for i in range(count):
            seg=raw.FPDFPath_GetPathSegment(obj,i)
            kind=raw.FPDFPathSegment_GetType(seg)
            x,y=ctypes.c_float(),ctypes.c_float()
            if not raw.FPDFPathSegment_GetPoint(seg,x,y):break
            point=matrix.on_point(x.value,y.value)
            if kind==raw.FPDF_SEGMENT_MOVETO:first=point;last=point;continue
            if kind!=raw.FPDF_SEGMENT_LINETO or last is None:last=None;continue
            pairs=[(last,point)]
            if raw.FPDFPathSegment_GetClose(seg) and first is not None:pairs.append((point,first))
            for (x1,y1),(x2,y2) in pairs:
                if abs(x1-x2)<=1 and abs(y1-y2)>=4:vertical.append(((x1+x2)/2,min(y1,y2),max(y1,y2)))
                elif abs(y1-y2)<=1 and abs(x1-x2)>=4:horizontal.append(((y1+y2)/2,min(x1,x2),max(x1,x2)))
            last=point
        if len(vertical)+len(horizontal)>500:
            return []
    # Connect perpendicular intersecting rulings. A connected component may
    # not represent a table; require at least two columns/rows and explicit
    # four-edge coverage for each cell.
    segments=vertical+horizontal
    parent=list(range(len(segments)))
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    for i,(x,y1,y2) in enumerate(vertical):
        for j,(y,x1,x2) in enumerate(horizontal,len(vertical)):
            if x1-1<=x<=x2+1 and y1-1<=y<=y2+1:
                parent[root(i)]=root(j)
    from collections import defaultdict
    groups=defaultdict(list)
    for i,seg in enumerate(segments):groups[root(i)].append((i<len(vertical),seg))
    def rounded_unique(values):
        result=[]
        for value in sorted(values):
            if not result or value-result[-1]>1:result.append(value)
        return result
    tables=[]
    for component in groups.values():
        vv=[s for v,s in component if v];hh=[s for v,s in component if not v]
        xx=rounded_unique(s[0] for s in vv);yy=rounded_unique(s[0] for s in hh)[::-1]
        if not 2<=len(xx)<=60 or not 2<=len(yy)<=200 or (len(xx)-1)*(len(yy)-1)>1000:continue
        def covered(segs,position,lo,hi):
            intervals=sorted((a,b) for p,a,b in segs if abs(p-position)<=1)
            reach=lo
            for a,b in intervals:
                if a<=reach+1 and b>reach:reach=b
                if reach>=hi-1:return True
            return False
        rows=[];cells=[];numeric=[]
        for ri,(top,bottom) in enumerate(zip(yy,yy[1:])):
            row=[]
            for ci,(left,right) in enumerate(zip(xx,xx[1:])):
                if not all((covered(vv,left,bottom,top),covered(vv,right,bottom,top),covered(hh,top,left,right),covered(hh,bottom,left,right))):
                    row.append(None);continue
                content=textpage.get_text_bounded(left,bottom,right,top).strip()
                box=[left,height-top,right,height-bottom];row.append(content);cells.append(box)
                value=numeric_cell(content)
                if value is not None:numeric.append({'row':ri,'column':ci,'text':content,'value':value,'bbox':box,'status':'candidate'})
            rows.append(row)
        if len(cells)>=2:
            tables.append({'bbox':[xx[0],height-yy[0],xx[-1],height-yy[-1]],'rows':rows,'cell_boxes':cells,'numeric_cells':numeric})
    return tables


def extract(path,max_pages=20, *, trusted=False):
    from .document_policy import require_trusted
    require_trusted(trusted)
    import pypdfium2 as pdfium
    if type(max_pages) is not int or not 1<=max_pages<=100: raise ValueError('Page limit: 1–100')
    p=Path(path)
    if not p.is_file() or p.stat().st_size>25_000_000: raise ValueError('Expected PDF <=25 MB')
    info=inspect_pdf(p)
    if not info['pdf_header']: raise ValueError('Invalid PDF header')
    result=[]
    doc=pdfium.PdfDocument(p)
    try:
        total=len(doc)
        for idx in range(min(total,max_pages)):
            page=doc[idx]
            try:
                w,h=page.get_size();text=page.get_textpage()
                try:result.append({'page':idx+1,'width':w,'height':h,'words':_words(text,h),'tables':_grid_tables(page,text,h)})
                finally:text.close()
            finally:page.close()
    finally:doc.close()
    return {**info,'pages':result,'total_pages':total,'truncated':len(result)<total,'status':'candidate','coordinate_system':'PDF points from top-left','warning':'Ruled grid cells and raw word evidence are candidates; unruled tables may require manual review. Scans require OCR. Review period, currency, unit and note references.'}
