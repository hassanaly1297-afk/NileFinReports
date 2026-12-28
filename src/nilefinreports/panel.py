"""Unbalanced panel exports from explicit reviewer attestations, not OCR guesses."""
from decimal import Decimal,localcontext
from datetime import date
from pathlib import Path
import json,re
from . import analysis,core,collection
from .globaldb import numeric
from .i18n import label, translator
FIELDS=tuple(analysis.LABELS)+('prior_assets','prior_equity')
RATIOS=tuple(k for k in analysis.ratios({}) if k!='warning')
KEYS=('ticker','year','statement_type','currency')
SCALE={'units':1,'thousands':1000,'millions':1000000}

def build(packets):
    if not isinstance(packets,list) or not 1<=len(packets)<=10000:raise ValueError('Provide 1–10,000 manual evidence packets')
    rows=[];long=[];seen=set()
    for p in packets:
        if not isinstance(p,dict) or p.get('status')!='manual_transcription':raise ValueError('Only manual transcriptions; OCR candidates excluded')
        t=core.ticker(p['ticker']);y=core.year_value(p['year']);k=core.statement_type(p['statement_type'])
        c=p['currency']; unit=p['unit'];digest=p.get('sha256','')
        if not isinstance(c,str) or not re.fullmatch('[A-Z]{3}',c) or unit not in SCALE or not re.fullmatch('[0-9a-f]{64}',digest):
            raise ValueError('Currency, unit and document SHA-256 required')
        end=p.get('fiscal_end','')
        if end and (date.fromisoformat(end).isoformat()!=end or date.fromisoformat(end).year!=y):raise ValueError('Fiscal end must match fiscal year')
        key=(t,y,k)
        if key in seen:raise ValueError('Duplicate firm/year/scope; reconcile revisions before export')
        seen.add(key);fig=p['figures']; pages=p.get('document_pages')
        if type(pages) is not int or pages<1 or not isinstance(fig,dict) or not fig or set(fig)-set(FIELDS):raise ValueError('Invalid document pages or figures')
        vals={}
        for field,item in fig.items():
            if not isinstance(item,dict) or type(item.get('page')) is not int or not 1<=item['page']<=pages or not isinstance(item.get('note'),str) or not item['note'].strip():
                raise ValueError('Page and evidence note required for each field')
            value=Decimal(numeric(item['value']))
            with localcontext() as ctx:
                ctx.prec=150;val=format(value*SCALE[unit],'f')
            vals[field]=val
            long.append(dict(ticker=t,year=y,statement_type=k,currency=c,fiscal_end=end,field=field,value_in_units=val,original_unit=unit,
                             document_sha256=digest,page=item['page'],evidence=item['note'],status='manual_transcription'))
        ratios=analysis.ratios(vals)
        rows.append(dict(zip(KEYS,(t,y,k,c)), fiscal_end=end, **{f:vals.get(f) for f in FIELDS},**{f:ratios.get(f) for f in RATIOS},
                         document_sha256=digest,original_unit=unit,observed_fields=len(vals),
                         status='manual_transcription',point_in_time=False))
    return {'panel':sorted(rows,key=lambda x:(x['ticker'],x['year'],x['statement_type'])),
            'evidence':sorted(long,key=lambda x:(x['ticker'],x['year'],x['statement_type'],x['field'])),
            'warning':'Unbalanced annual reviewer-attested panel. No imputation, no automatic approval, no independent validation or first-known filing date. Compare fiscal dates, currencies, scope and restatements before modelling.'}

def export(data,destination,kind,*,lang='en'):
    dest=Path(destination)
    if dest.exists():raise ValueError('Refusing to overwrite output')
    if kind=='json':
        with dest.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    elif kind=='csv':
        # Single CSV long data retains the source on every value; JSON retains both views.
        rows=data['evidence'];fields=list(rows[0]);text=collection.csv_text(rows,fields)
        with dest.open('x',encoding='utf-8',newline='') as f:f.write(text)
    elif kind=='xlsx':
        try:from openpyxl import Workbook
        except ImportError as exc:raise ValueError('Install research extra for Excel') from exc
        from openpyxl.styles import Font,PatternFill,Alignment
        from openpyxl.utils import get_column_letter
        wb=Workbook();wb.remove(wb.active)
        tr=translator(lang);ar=lang=='ar'
        for name,rows in [('Panel',data['panel']),('Evidence',data['evidence'])]:
            ws=wb.create_sheet(tr(name,'اللوحة البحثية' if name=='Panel' else 'الأدلة')); keys=list(rows[0]);ws.append([label(lang,k) for k in keys] if ar else keys)
            ws.sheet_view.rightToLeft=ar
            for row in rows:
                ws.append([label(lang,row.get(k)) if ar and k in ('statement_type','original_unit','field','status','point_in_time') else row.get(k) for k in keys])
                # All input strings remain literal, preventing Excel formula injection.
                for cell in ws[ws.max_row]:
                    if isinstance(cell.value,str):cell.data_type='s'
            for cell in ws[1]:cell.fill=PatternFill('solid',fgColor='13576B');cell.font=Font(bold=True,color='FFFFFF');cell.alignment=Alignment(wrap_text=True)
            ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
            for i,k in enumerate(keys,1):ws.column_dimensions[get_column_letter(i)].width=42 if k in ('document_sha256','evidence') else 20
        info=wb.create_sheet(tr('Read me'));info.sheet_view.rightToLeft=ar;info.append([tr('Scope','النطاق'),tr(data['warning'],'لوحة سنوية غير متوازنة لقيم راجعها المستخدم. دون تعويض للقيم المفقودة أو اعتماد آلي أو تحقق مستقل أو تاريخ إتاحة أول. قارن تواريخ الفترات والعملات ونوع القوائم والتعديلات قبل النمذجة.')]);info.column_dimensions['B'].width=95;info['B1'].alignment=Alignment(wrap_text=True)
        with dest.open('xb') as f:wb.save(f)
    else:raise ValueError('Unknown export format')
    return {'path':str(dest),'panel_rows':len(data['panel']),'evidence_rows':len(data['evidence'])}
