"""Position-aware OCR candidates. Never select accounting periods or approve values."""
import csv
import io
import re
import subprocess
import unicodedata
from collections import defaultdict
from decimal import Decimal
from .analysis import normalize, NUMBER, LABELS, matching_label, pre_tax_label


def decimal_token(value):
    """Strict single number; reject ambiguous space-separated groups and dates."""
    value=normalize(value).replace('−','-').replace('—','-').replace('–','-')
    if not NUMBER.fullmatch(value):
        raise ValueError('Invalid or ambiguous numeric token')
    if value.startswith('('):
        value='-'+value[1:-1].lstrip('-')
    return str(Decimal(value.replace(',','')))


def read_tsv(binary, image, language, *, psm=6):
    from .process_guard import child_environment
    result=subprocess.run([binary,str(image),'stdout','-l',language,'--psm',str(psm),'-c','tessedit_create_tsv=1'],
                          stdin=subprocess.DEVNULL,capture_output=True,env=child_environment(),timeout=25,check=False)
    if result.returncode or len(result.stdout)>4_000_000:
        raise ValueError('Tesseract TSV failed or exceeded output limit')
    return parse_tsv(result.stdout)


def parse_tsv(data):
    if len(data)>4_000_000: raise ValueError('TSV output limit')
    groups=defaultdict(list)
    text=data.decode('utf-8','replace')
    if not text.startswith('level\t'):
        # Some versions omit a header, but plaintext means TSV was not produced.
        if not text or not re.match(r'^[1-5]\t[0-9]+\t',text):
            raise ValueError('Tesseract did not produce TSV; check installation')
        text='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'+text
    for row in csv.DictReader(io.StringIO(text),delimiter='\t',quoting=csv.QUOTE_NONE):
        if None in row or any(v is None for v in row.values()): raise ValueError('Malformed Tesseract TSV row')
        if row['level']!='5' or not row['text'].strip(): continue
        x,y,w,h=(int(row[k]) for k in ('left','top','width','height'))
        groups[tuple(row[k] for k in ('block_num','par_num','line_num'))].append({
            'text':row['text'],'bbox':[x,y,x+w,y+h],'confidence':float(row['conf'])})
    return list(groups.values())


def line_box(words):
    return [min(w['bbox'][0] for w in words), min(w['bbox'][1] for w in words),
            max(w['bbox'][2] for w in words), max(w['bbox'][3] for w in words)]


def row_field(text):
    match=matching_label(text)
    return match[0] if match else None


def numeric_words(words):
    values=[]
    for i,word in enumerate(words):
        t=normalize(word['text']).replace('—','−').replace('–','−')
        # Tesseract sometimes attaches a stray sentence dot to an integer.
        # Never strip a decimal fraction or a date; retain the source glyphs.
        item=word
        if re.fullmatch(r'[-−]?\d{1,15}\.',t):
            t=t[:-1]; item={**word,'ocr_punctuation_repair':'trailing_integer_dot'}
        if NUMBER.fullmatch(t):
            if i and normalize(words[i-1]['text']) in ('-','−') and not t.startswith(('(','-','−')):
                sign=words[i-1]; gap=word['bbox'][0]-sign['bbox'][2]
                if 0<=gap<=max(8,word['bbox'][3]-word['bbox'][1]):
                    t=normalize(sign['text'])+t; item={**word,'bbox':line_box([sign,word]),'confidence':min(sign['confidence'],word['confidence'])}
            values.append({**item,'token':t,'value':decimal_token(t)})
    return values


def join_grouped_integers(values, *, integer_table=False):
    """Join geometrically adjacent thousands groups; retain raw OCR tokens.

    Decimal/punctuated values, parenthetical notes and separated columns are
    normally unchanged. An explicitly scaled, dated statement table may
    contain a spurious dot between two thousands groups; its alternative
    integer reading requires a second, unambiguous grouped amount and narrow
    geometric gaps. Raw tokens and the repair flag remain review evidence.
    """
    def adjacent(left,right):
        a,b=left['bbox'],right['bbox']
        digit_width=min((a[2]-a[0])/len(left['token']),(b[2]-b[0])/3)
        gap=b[0]-a[2]
        vertical=max(0,min(a[3],b[3])-max(a[1],b[1]))
        return digit_width>0 and 0<=gap<=digit_width and vertical>=.7*min(a[3]-a[1],b[3]-b[1])
    # A second valid group is required before interpreting a decimal-looking
    # token as a thousands separator. This never rewrites an isolated decimal.
    corroborated=integer_table and any(
        re.fullmatch(r'[1-9][0-9]{0,2}',a['token']) and re.fullmatch(r'[0-9]{3}',b['token']) and adjacent(a,b)
        for a,b in zip(values,values[1:]))
    result=[]; i=0
    while i<len(values):
        first=values[i]; parts=[first]; j=i+1
        dot=corroborated and re.fullmatch(r'[1-9][0-9]{0,2}\.[0-9]{3}',first['token'])
        if re.fullmatch(r'[1-9][0-9]{0,11}',first['token']) or dot:
            while j<len(values) and len(parts)<8:
                left,right=parts[-1],values[j]
                if not re.fullmatch(r'[0-9]{3}',right['token']): break
                if not adjacent(left,right) or sum(len(p['token']) for p in parts)+3>18:
                    break
                parts.append(right);j+=1
        if len(parts)>1:
            merged=''.join(p['token'] for p in parts)
            if dot:merged=merged.replace('.','')
            result.append({**first,'token':merged,'value':decimal_token(merged),
                           'bbox':line_box(parts),'confidence':min(p['confidence'] for p in parts),
                           'grouped_source_tokens':[p['token'] for p in parts],
                           **({'ocr_punctuation_repair':'ambiguous_period_as_thousands_separator'} if dot else {})})
            i=j
        else:
            result.append(first);i+=1
    return result


_DATED_COLUMN=re.compile(r'\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d{2}')
_SCALED_UNIT=re.compile(r'(?:\(\s*000\s*\)|\b(?:thousands|millions|billions)\b)')


def statement_context(groups):
    """Locate an explicit note column and dated statement header, if present."""
    for i,row in enumerate(groups):
        dates=[w for w in row if _DATED_COLUMN.fullmatch(normalize(w['text']))]
        if len(dates)<2:continue
        notes=[w for w in row if normalize(w['text']) in ('note','notes','إيضاح','ايضاح')]
        if len(notes)!=1:continue
        note=notes[0]['bbox']
        # Note references are not monetary values. Only infer the note column
        # from its literal header and clearly separate dated value columns.
        if not all(d['bbox'][0]>=note[2] for d in dates):continue
        following=' '.join(w['text'] for group in groups[i:i+4] for w in group)
        return {'note_bbox':note,'header_bottom':max(w['bbox'][3] for w in row),
                'integer_table':bool(_SCALED_UNIT.search(normalize(following))),
                'observed_dates':[d['text'] for d in dates]}
    return {}


def separate_notes(values, context):
    """Preserve note references separately from amount candidates."""
    note=context.get('note_bbox')
    if not note:return values,[]
    amounts=[]; references=[]
    for v in values:
        a=v['bbox'];cx=(a[0]+a[2])/2
        is_note=(re.fullmatch(r'\(\d{1,3}\)',v['token']) and note[0]<=cx<=note[2]
                 and a[1]>context['header_bottom'])
        (references if is_note else amounts).append(v)
    return amounts,references


def recognize(binary,image,language,width,height,*,raster=None):
    primary=read_tsv(binary,image,language)
    arabic=any(any('\u0600'<=c<='\u06ff' and unicodedata.category(c).startswith('L') for c in w['text']) for row in primary for w in row)
    alternate=[]
    if arabic and 'ara' in language:
        # Persian-trained glyph recognition is empirically better on the legacy fixture.
        # If missing, continue with primary OCR without silently claiming consensus.
        try:
            from pathlib import Path
            if raster is None: raise ValueError('No decoded raster available')
            alt_path=Path(image).with_name('alternate.pgm')
            actual_width,actual_height=raster.size
            scaled=raster.autocontrast().resize((max(1,int(actual_width*.8)),max(1,int(actual_height*.8))))
            scaled.save_pnm(alt_path)
            aw,ah=scaled.size
            alternate=read_tsv(binary,alt_path,'fas+ara')
            for group in alternate:
                for word in group:
                    word['bbox']=[round(v*d) for v,d in zip(word['bbox'],(actual_width/aw,actual_height/ah,actual_width/aw,actual_height/ah))]
        except (ValueError,subprocess.TimeoutExpired): pass
    text, rows = combine_groups(primary,alternate,language,width,height)
    rows.extend(chart_ocr_candidates(binary,image,language,width,height,raster=raster,primary=primary))
    return text, rows


def combine_groups(primary,alternate,language,width,height):
    texts=[]; output=[]; context=statement_context(primary)
    for words in primary:
        text=' '.join(w['text'] for w in words); texts.append(text)
        box=line_box(words); field=row_field(text); nums=numeric_words(words)
        alt=None
        if alternate and any('\u0600'<=c<='\u06ff' and unicodedata.category(c).startswith('L') for c in text):
            # Match physical vertical overlap, never a hardcoded company/row/value.
            def overlap(other):
                b=line_box(other)
                return max(0,min(box[3],b[3])-max(box[1],b[1])) / max(1,min(box[3]-box[1],b[3]-b[1]))
            best=max(alternate,key=overlap)
            if overlap(best)>=0.55:
                other_text=' '.join(w['text'] for w in best); other_field=row_field(other_text)
                conflict=bool(field and other_field and field!=other_field) or (field is None and matching_label(text,allow_ambiguous=True) is not None) or pre_tax_label(text) or pre_tax_label(other_text)
                other_nums=numeric_words(best)
                if not conflict and other_nums and (field or other_field):
                    alt=other_nums; field=field or other_field
        if not field: continue
        amounts,references=separate_notes(nums,context)
        other_amounts,other_references=separate_notes(alt or [],context)
        primary_numbers=join_grouped_integers(amounts,integer_table=context.get('integer_table',False))
        alternate_numbers=join_grouped_integers(other_amounts,integer_table=context.get('integer_table',False))
        selected=alternate_numbers or primary_numbers
        if not selected: continue
        def positions(items):
            return [{**n,'bbox_normalized':[round(v/d,6) for v,d in zip(n['bbox'],(width,height,width,height))]} for n in items]
        output.append({'field':field,'line':text,'number_tokens':[n['token'] for n in selected],
                       'numeric_evidence':positions(selected),'primary_evidence':positions(nums),
                       'alternate_evidence':positions(alternate_numbers),
                       **({'note_evidence':positions(references+other_references)} if references or other_references else {}),
                       **({'observed_statement_dates':context['observed_dates']} if context else {}),
                       'recognizer':'fas+ara' if alt else language,
                       'agreement':([n['value'] for n in primary_numbers]==[n['value'] for n in alternate_numbers]) if alt else None,
                       'review_required':True,
                       'status':'candidate'})
    return '\n'.join(texts),output


def chart_ocr_candidates(binary,image,language,width,height,*,raster=None,primary=None,read_strip=None):
    """Recognize rotated text in visibly separated, colored chart bars.

    Geometry and polarity are estimated from the raster; no company, page,
    amount, or fixed coordinate is embedded. Both OCR preprocessing outputs
    are retained on disagreements. This is a candidate-only adjunct to
    ordinary line recognition.
    """
    if raster is None or raster.pixels.ndim!=3:
        return []
    from .layout_extraction import chart_headings, center
    # Reuse actual original-page OCR, and avoid doing extra work on prose.
    primary=primary if primary is not None else read_tsv(binary,image,language)
    words=[word for line in primary for word in line]
    headings=chart_headings(words)
    if not headings:return []
    import numpy as np
    from pathlib import Path
    from .raster import Raster

    results=[]
    for heading in headings[:6]:
        pitch=heading['pitch']
        x0,y0,x1,y1=map(round,heading['plot_bounds'])
        x0=max(0,x0);y0=max(0,y0);x1=min(raster.width,x1);y1=min(raster.height,y1)
        if x1-x0<40 or y1-y0<40:continue
        area=raster.pixels[y0:y1,x0:x1]
        # Colored bars form distinct, wide, vertical components; colored
        # text and small artifacts are rejected by width and occupancy.
        saturation=area.max(axis=2)-area.min(axis=2)
        mask=np.mean(saturation>60,axis=0)>.045
        boundaries=np.flatnonzero(np.diff(np.r_[False,mask,False]))
        runs=[]
        for a,b in zip(boundaries[::2],boundaries[1::2]):
            if runs and a-runs[-1][1]<max(2,.015*pitch):
                runs[-1]=(runs[-1][0],b)
            else:runs.append((a,b))
        bars=[(a,b) for a,b in runs if .07*pitch<=b-a<=.27*pitch]
        if len(bars)!=3:continue
        bar_centers=[(a+b)/2+x0 for a,b in bars]
        gaps=[b-a for a,b in zip(bar_centers,bar_centers[1:])]
        if min(gaps)<.1*pitch or max(gaps)>min(gaps)*1.5:continue
        # Focus each recognition on the narrow central text strip. Include a
        # margin above the colored bar for dark labels printed on white.
        font_height=heading['bbox'][3]-heading['bbox'][1]
        grouped=[]
        for index,(a,b) in enumerate(bars):
            cx=bar_centers[index]
            half=max(5,min(.27*(b-a),1.1*font_height))
            left=max(x0,round(cx-half)); right=min(x1,round(cx+half))
            if right-left<8:break
            strip=raster.pixels[y0:y1,left:right]
            sat=strip.max(axis=2)-strip.min(axis=2)
            rows=np.median(sat,axis=1)>50
            # Select the contiguous bar occupied longest. Remove the top
            # legend/title region without truncating the label above the bar.
            occupied=np.flatnonzero(np.diff(np.r_[False,rows,False]))
            if len(occupied):
                start,end=max(zip(occupied[::2],occupied[1::2]),key=lambda span:span[1]-span[0])
                top=max(0,int(start-max(8*font_height,.55*pitch)))
                bottom=min(len(strip),int(end+2*font_height))
                if bottom-top>30:
                    strip=strip[top:bottom].copy()
                    rows=rows[top:bottom]
                    sat=sat[top:bottom]
                else:top=0
            else:top=0
            gray=strip.astype(np.float32).mean(axis=2)
            # Dark text remains dark on white; light-on-colored chart bars
            # are converted to dark glyphs on white via per-row polarity.
            black=(~rows[:,None] & (gray<100)) | (rows[:,None] & (sat<45) & (gray>190))
            threshold=np.where(black,0,255).astype(np.uint8)
            evidence=[]
            path=Path(image).with_name('chart-strip.pnm') if read_strip is None else None
            for method,buf in [('original',strip),('background_polarity',threshold)]:
                rotated=Raster(buf).rotate90(-1)
                try:
                    if read_strip is not None:
                        candidate_groups=read_strip(rotated)
                    else:
                        rotated.save_pnm(path)
                        candidate_groups=read_tsv(binary,path,language,psm=11)
                except (ValueError,subprocess.TimeoutExpired):
                    continue
                found=[]
                for line in candidate_groups:
                    for word in line:
                        token=normalize(word['text'])
                        is_percent=bool(re.fullmatch(r'[-−]?\d+(?:\.\d+)?%',token))
                        if (index==2 and not is_percent) or (index<2 and not NUMBER.fullmatch(token)):
                            continue
                        if word['confidence']<25:continue
                        a0,b0,a1,b1=word['bbox']
                        # Reject OCR hallucinations over decorative chart art:
                        # the glyph dimension per character must be in the
                        # same scale as the local heading (not a huge logo).
                        if not .3*font_height*len(token)<=a1-a0<=1.8*font_height*len(token) or not .35*font_height<=b1-b0<=2.2*font_height:
                            continue
                        original_bbox=[left+b0,y0+top+len(strip)-a1,left+b1,y0+top+len(strip)-a0]
                        found.append({'token':token,'bbox':original_bbox,'source_text':word['text'],
                                      'confidence':word['confidence'],'preprocess':method})
                # Multiple plausible tokens in one thin strip represent
                # ambiguity; retain them rather than silently picking one.
                evidence.extend(found)
            if not evidence:break
            distinct=list(dict.fromkeys(w['token'] for w in evidence))
            grouped.append({'bar_index':index,'tokens':distinct,'observations':evidence})
        if len(grouped)!=3:continue
        values=list(dict.fromkeys(t for group in grouped[:2] for t in group['tokens']))
        # No percent is ever exposed as an amount.
        results.append({'field':heading['field'],'line':heading['text']+' | '+' | '.join('/'.join(g['tokens']) for g in grouped),
                        'number_tokens':values,'numeric_evidence':[
                            {**w,'coordinate_space':'ocr_pixels_top_left','bar_index':g['bar_index'],
                             'bbox_normalized':[round(v/d,6) for v,d in zip(w['bbox'],(raster.width,raster.height,raster.width,raster.height))]}
                            for g in grouped for w in g['observations']],
                        'layout_evidence':{'heading_bbox':heading['bbox'],'plot_bounds':heading['plot_bounds'],
                                           'coordinate_space':'ocr_pixels_top_left','source':'rotated_chart_strip_ocr',
                                           'bars':grouped},
                        'agreement':False if any(len(g['tokens'])!=1 for g in grouped) else (True if all(len({w['preprocess'] for w in g['observations']})==2 for g in grouped) else None),
                        'period_hint':'Spatially separated chart values. Verify every OCR alternative, legend order, currency and unit.',
                        'review_required':True,'status':'candidate'})
    return results
