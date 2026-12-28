"""Geometry-aware financial candidates.

All associations are *review candidates*, not approved amounts. Coordinates
are top-left origin in the original page's points (native) or pixels (OCR).
Bar charts are recognized only when independent structural cues coexist:
multiple aligned metric labels, two rotated numeric values and a change-
percentage per metric. Unlabelled intermediate charts remain boundaries.
"""
from __future__ import annotations

import re
import math
from statistics import median

from .analysis import NUMBER, matching_label, normalize


def box_union(items):
    boxes = [item['bbox'] for item in items]
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def center(item):
    x0, y0, x1, y1 = item['bbox']
    return ((x0+x1)/2, (y0+y1)/2)


def size(item):
    x0, y0, x1, y1 = item['bbox']
    return x1-x0, y1-y0


def field_label(text):
    match = matching_label(text)
    if match:
        # Only a complete title, not a narrative containing a financial term.
        tail = normalize(text)[match[1]:].strip(' :.-–')
        if not tail:
            return match[0]
    return None


def horizontal_cells(words):
    """Group nearby horizontal words; do not merge distant chart columns."""
    horizontal = [w for w in words if 0 < size(w)[1] and size(w)[0] > 0
                  and not w.get('vertical')]
    lines = []
    for word in sorted(horizontal, key=lambda w: center(w)[1]):
        _, y = center(word)
        if lines and abs(y-lines[-1][0]) <= .55*max(size(word)[1], lines[-1][1]):
            lines[-1][2].append(word)
        else:
            lines.append([y,size(word)[1],[word]])
    results = []
    for _, _, group in lines:
        cells = []
        for w in sorted(group,key=lambda item:item['bbox'][0]):
            if cells:
                last=cells[-1][-1]
                gap=w['bbox'][0]-last['bbox'][2]
                # Compare with the shorter word height to avoid oversized
                # illustrations spanning otherwise independent columns.
                if -min(size(w)[0],size(last)[0])*.2 <= gap <= 1.2*min(size(w)[1],size(last)[1]):
                    cells[-1].append(w)
                    continue
            cells.append([w])
        result=[]
        for cell in cells:
            text=' '.join(w['text'] for w in cell)
            field=field_label(text)
            if field is None and any('؀'<=c<='ۿ' for c in text):
                # Right-to-left labels can be emitted in physical rather than
                # logical word order; keep original text and the alternate.
                field=field_label(' '.join(w['text'] for w in reversed(cell)))
            result.append({'text':text,'bbox':box_union(cell),'field':field})
        results.append(result)
    return results


def chart_headings(words):
    """Find a local grid of financial chart headings and neighboring titles."""
    charts=[]
    for row in horizontal_cells(words):
        titles=[x for x in row if re.fullmatch(r'[^\W\d_]+(?:[ -][^\W\d_]+){0,5}',x['text'],re.UNICODE)]
        known=[i for i,t in enumerate(titles) if t['field']]
        if len(known)<2:
            continue
        first,last=known[0],known[-1]
        interior=titles[first:last+1]
        if len(interior)<2 or len(interior)>12:
            continue
        spacings=[center(b)[0]-center(a)[0] for a,b in zip(interior,interior[1:])]
        pitch=median(spacings)
        if pitch<=0 or max(spacings)>pitch*1.8 or min(spacings)<pitch*.35:
            continue
        # Adjacent unrecognized titles can constrain an edge (e.g. EBITDA).
        # Distant decorative text must not extend a chart cell.
        for i in range(first-1,max(-1,first-3),-1):
            if .6*pitch<=center(interior[0])[0]-center(titles[i])[0]<=1.5*pitch:
                interior.insert(0,titles[i])
            else: break
        for i in range(last+1,min(len(titles),last+3)):
            if .6*pitch<=center(titles[i])[0]-center(interior[-1])[0]<=1.5*pitch:
                interior.append(titles[i])
            else: break
        for i,title in enumerate(interior):
            if not title['field']:
                continue
            cx,cy=center(title)
            left=(center(interior[i-1])[0]+cx)/2 if i else cx-pitch/2
            right=(center(interior[i+1])[0]+cx)/2 if i+1<len(interior) else cx+pitch/2
            charts.append({**title,'plot_bounds':[left,cy-1.9*pitch,right,title['bbox'][1]],'pitch':pitch})
    return charts


def make_chart_candidate(heading,numbers,coordinate_space,source):
    """Require exactly two absolute values and a distinct percent-change bar."""
    ordered=sorted(numbers,key=lambda w:center(w)[0])
    amounts=[w for w in ordered if NUMBER.fullmatch(normalize(w['text']))]
    percent=[w for w in ordered if re.fullmatch(r'[-−]?\d+(?:\.\d+)?\s*%',normalize(w['text']))]
    if len(amounts)!=2 or len(percent)!=1 or len(ordered)!=3:
        return None
    # A change bar is last and gaps are wide enough to be different bars.
    if ordered[-1] is not percent[0]:
        return None
    if any(center(b)[0]-center(a)[0]<heading['pitch']*.06 for a,b in zip(ordered,ordered[1:])):
        return None
    return {'field':heading['field'],'line':heading['text']+' | '+' | '.join(w['text'] for w in ordered),
            'number_tokens':[normalize(w['text']) for w in amounts],
            'numeric_evidence':[{'token':w['text'],'bbox':w['bbox'],'coordinate_space':coordinate_space} for w in ordered],
            'layout_evidence':{'heading_bbox':heading['bbox'],'plot_bounds':heading['plot_bounds'],
                               'coordinate_space':coordinate_space,'source':source,
                               'change_percent':percent[0]['text']},
            'period_hint':'Two spatially associated values; verify the legend order, fiscal periods and units.',
            'status':'candidate','review_required':True}


def chart_candidates(words,coordinate_space='pdf_points_top_left'):
    out=[]
    for heading in chart_headings(words):
        x0,y0,x1,y1=heading['plot_bounds']
        nums=[w for w in words if w.get('vertical') and x0<center(w)[0]<x1 and y0<center(w)[1]<y1
              and (NUMBER.fullmatch(normalize(w['text'])) or re.fullmatch(r'[-−]?\d+(?:\.\d+)?\s*%',normalize(w['text'])))]
        row=make_chart_candidate(heading,nums,coordinate_space,'rotated_native_chart_labels')
        if row: out.append(row)
    return out


def table_row_candidates(words, coordinate_space='pdf_points_top_left'):
    """Associate strict label cells and separate numeric columns on one line.

    Use no fuzzy label matching, unit inference or current-year selection.
    Note references or split thousands remain alternative tokens and require
    review rather than being silently treated as statement amounts.
    """
    out=[]
    for row in horizontal_cells(words):
        labels=[c for c in row if c['field']]
        if len(labels)!=1 or len(row)<2 or len(row)>12:continue
        label=labels[0]
        if label is not row[0] and label is not row[-1]:continue
        others=[c for c in row if c is not label]
        if not all(NUMBER.fullmatch(normalize(c['text'])) for c in others):continue
        vals=[normalize(c['text']) for c in others]
        out.append({'field':label['field'],'line':' | '.join(c['text'] for c in row),
                    'number_tokens':vals,'numeric_evidence':[{'token':c['text'],'bbox':c['bbox'],
                                                            'coordinate_space':coordinate_space} for c in others],
                    'layout_evidence':{'heading_bbox':label['bbox'],'coordinate_space':coordinate_space,
                                       'source':'aligned_native_row'},
                    'period_hint':'Physical column order only; verify dates, note references, currency and units.',
                    'review_required':True,'status':'candidate'})
    return out


_UNIT_RE=re.compile(r'\b(EGP|USD|EUR|GBP|SAR|AED|LE|L\.E\.)(?:\s+)(mn|mio|bn|million(?:s)?|billion(?:s)?|thousand(?:s)?|000s?)\b',re.I)


def chart_context(rows,words,text):
    """Expose literal context; never coerce uncertain periods or units."""
    units=list(dict.fromkeys(m.group() for m in _UNIT_RE.finditer(text)))
    for row in rows:
        plot=row.get('layout_evidence',{}).get('plot_bounds')
        if not plot:continue
        heading=row['layout_evidence']['heading_bbox']
        pitch=plot[2]-plot[0]
        lower=heading[3];upper=lower+.32*pitch
        legend=[w for w in words if not w.get('vertical') and lower<center(w)[1]<upper]
        # Only record literal years; no claim of agreement with current/prior values.
        years=[]
        for word in sorted(legend,key=lambda w:center(w)[0]):
            t=normalize(word['text'])
            if re.fullmatch(r'(?:19|20)\d{2}',t) and t not in years:years.append(t)
        if len(years)==2 and any('%' in w['text'] or 'change' in w['text'].lower() for w in legend):
            row['layout_evidence']['observed_period_legend']=years
        if units:row['layout_evidence']['page_currency_unit_literals']=units[:10]
    return rows


def pdfium_words(textpage,text,height):
    """Search literal words against PDFium's own character indices, preserving
    bounding boxes even when generated spaces/newlines differ from stream order.
    Limit work on pathological pages.
    """
    words=[]
    vocabulary=set(re.findall(r'[^\s]+',text))
    if len(vocabulary)>1200:
        return words
    seen=set()
    for token in sorted(vocabulary):
        if len(token)>80 or not any(ch.isalnum() for ch in token):
            continue
        search=textpage.search(token,match_case=True,match_whole_word=True)
        try:
            while len(words)<5000:
                occurrence=search.get_next()
                if occurrence is None: break
                offset,length=occurrence
                if occurrence in seen:continue
                seen.add(occurrence)
                rects=[textpage.get_charbox(j) for j in range(offset,offset+length)]
                if not rects:continue
                box=[min(r[0] for r in rects),height-max(r[3] for r in rects),
                     max(r[2] for r in rects),height-min(r[1] for r in rects)]
                width=box[2]-box[0];h=box[3]-box[1]
                if width<=0 or h<=0:continue
                # Use the actual PDF text transform where available. Bounding
                # aspect ratio alone misses rotated one-/two-digit amounts
                # (particularly wide digits), and can misclassify narrow
                # horizontal numbers. Older PDFium builds retain the fallback.
                vertical=len(token)>1 and h>1.6*width
                try:
                    import pypdfium2 as pdfium
                    angles=[pdfium.raw.FPDFText_GetCharAngle(textpage,j) for j in range(offset,offset+length)]
                    valid=[a for a in angles if math.isfinite(a) and a>=0]
                    if valid:vertical=sum(abs(math.sin(a))>.8 for a in valid)>len(valid)/2
                except (AttributeError,TypeError): pass
                words.append({'text':token,'bbox':box,'vertical':vertical})
        finally: search.close()
    return words


def pdfium_candidates(textpage):
    """Flat and positional candidates from the same trusted native text page."""
    from .analysis import candidates
    text=textpage.get_text_range()
    if len(text)>200000:return []
    result=candidates([text])
    # Geometry is worthwhile when at least two full metric labels coexist.
    # Native source text can omit line associations in chart/table layouts.
    normalized=normalize(text)
    from .analysis import LABELS
    if sum(any(normalize(alias) in normalized for alias in aliases) for aliases in LABELS.values())<2:
        return result
    _,height=textpage.parent.get_size()
    words=pdfium_words(textpage,text,height)
    geometry=chart_context(chart_candidates(words),words,text)+table_row_candidates(words)
    for row in geometry:
        same=next((r for r in result if r['field']==row['field'] and r['number_tokens']==row['number_tokens']),None)
        if same:
            same.update({k:v for k,v in row.items() if k not in ('line','page')})
        else: result.append(row)
    return result
