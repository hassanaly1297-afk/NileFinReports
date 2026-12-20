"""Position-aware OCR candidates. Never select accounting periods or approve values."""
import csv
import io
import re
import subprocess
import unicodedata
from collections import defaultdict
from decimal import Decimal
from .analysis import normalize, NUMBER, LABELS, matching_label


def decimal_token(value):
    """Strict single number; reject ambiguous space-separated groups and dates."""
    value=normalize(value).replace('−','-').replace('—','-').replace('–','-')
    if not NUMBER.fullmatch(value):
        raise ValueError('Invalid or ambiguous numeric token')
    if value.startswith('('):
        value='-'+value[1:-1].lstrip('-')
    return str(Decimal(value.replace(',','')))


def read_tsv(binary, image, language):
    from .process_guard import child_environment
    result=subprocess.run([binary,str(image),'stdout','-l',language,'--psm','6','-c','tessedit_create_tsv=1'],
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
        if NUMBER.fullmatch(t):
            item=word
            if i and normalize(words[i-1]['text']) in ('-','−') and not t.startswith(('(','-','−')):
                sign=words[i-1]; gap=word['bbox'][0]-sign['bbox'][2]
                if 0<=gap<=max(8,word['bbox'][3]-word['bbox'][1]):
                    t=normalize(sign['text'])+t; item={**word,'bbox':line_box([sign,word]),'confidence':min(sign['confidence'],word['confidence'])}
            values.append({**item,'token':t,'value':decimal_token(t)})
    return values


def join_grouped_integers(values):
    """Join geometrically adjacent thousands groups; retain raw OCR tokens.

    Decimal/punctuated values, parenthetical notes and separated columns are
    left unchanged. Merged output is still a candidate, never reviewed.
    """
    result=[]; i=0
    while i<len(values):
        first=values[i]; parts=[first]; j=i+1
        if re.fullmatch(r'[1-9][0-9]{0,2}',first['token']):
            while j<len(values) and len(parts)<8:
                left,right=parts[-1],values[j]
                if not re.fullmatch(r'[0-9]{3}',right['token']): break
                a,b=left['bbox'],right['bbox']
                digit_width=min((a[2]-a[0])/len(left['token']),(b[2]-b[0])/3)
                gap=b[0]-a[2]
                vertical=max(0,min(a[3],b[3])-max(a[1],b[1]))
                if digit_width<=0 or not 0<=gap<=digit_width or vertical<.7*min(a[3]-a[1],b[3]-b[1]):
                    break
                parts.append(right);j+=1
        if len(parts)>1:
            merged=''.join(p['token'] for p in parts)
            result.append({**first,'token':merged,'value':decimal_token(merged),
                           'bbox':line_box(parts),'confidence':min(p['confidence'] for p in parts),
                           'grouped_source_tokens':[p['token'] for p in parts]})
            i=j
        else:
            result.append(first);i+=1
    return result


def recognize(binary,image,language,width,height):
    primary=read_tsv(binary,image,language)
    arabic=any(any('\u0600'<=c<='\u06ff' and unicodedata.category(c).startswith('L') for c in w['text']) for row in primary for w in row)
    alternate=[]
    if arabic and 'ara' in language:
        # Persian-trained glyph recognition is empirically better on the legacy fixture.
        # If missing, continue with primary OCR without silently claiming consensus.
        try:
            from PIL import Image, ImageOps
            from pathlib import Path
            alt_path=Path(image).with_name('alternate.png')
            with Image.open(image) as original:
                actual_width,actual_height=original.size
                scaled=ImageOps.autocontrast(original.convert('L')).resize((max(1,int(actual_width*0.8)),max(1,int(actual_height*0.8))),Image.Resampling.LANCZOS)
                scaled.save(alt_path)
                aw,ah=scaled.size
            alternate=read_tsv(binary,alt_path,'fas+ara')
            for group in alternate:
                for word in group:
                    word['bbox']=[round(v*d) for v,d in zip(word['bbox'],(actual_width/aw,actual_height/ah,actual_width/aw,actual_height/ah))]
        except (ValueError,subprocess.TimeoutExpired): pass
    return combine_groups(primary,alternate,language,width,height)


def combine_groups(primary,alternate,language,width,height):
    texts=[]; output=[]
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
                conflict=bool(field and other_field and field!=other_field) or (field is None and matching_label(text,allow_ambiguous=True) is not None)
                other_nums=numeric_words(best)
                if not conflict and other_nums and (field or other_field):
                    alt=other_nums; field=field or other_field
        if not field: continue
        primary_numbers=join_grouped_integers(nums)
        alternate_numbers=join_grouped_integers(alt) if alt else []
        selected=alternate_numbers or primary_numbers
        if not selected: continue
        def positions(items):
            return [{**n,'bbox_normalized':[round(v/d,6) for v,d in zip(n['bbox'],(width,height,width,height))]} for n in items]
        output.append({'field':field,'line':text,'number_tokens':[n['token'] for n in selected],
                       'numeric_evidence':positions(selected),'primary_evidence':positions(nums),
                       'alternate_evidence':positions(alternate_numbers),
                       'recognizer':'fas+ara' if alt else language,
                       'agreement':([n['value'] for n in primary_numbers]==[n['value'] for n in alternate_numbers]) if alt else None,
                       'review_required':True,
                       'status':'candidate'})
    return '\n'.join(texts),output
