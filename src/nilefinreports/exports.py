"""Export registry data, retaining explicit status and escaping spreadsheet formulas."""
import csv
import json
from pathlib import Path
from . import core,registry


def safe_cell(value):
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@','\t','\r','\n')): return "'"+value
    return value


def export(con,path,fmt,start=2021,end=2025):
    path=Path(path)
    if path.exists(): raise ValueError('Destination exists; refusing to overwrite')
    rows=core.coverage(con,start,end)
    prior={(r['ticker'],r['year'],r['statement_type']):r for r in registry.inventory_rows(con)}
    flat=[]
    for row in rows:
        k=(row['ticker'],row['year'],row['statement_type']); inherited=prior.get(k,{})
        flat.append({**{x:row[x] for x in ('ticker','name_ar','name_en','year','statement_type','status')},
                     'inherited_status':inherited.get('prior_status',''),'evidence':inherited.get('evidence',''),
                     'links':'\n'.join(l['url'] for l in row['links'])})
    cols=['ticker','name_ar','name_en','year','statement_type','status','inherited_status','evidence','links']
    if fmt=='json':
        with path.open('x',encoding='utf-8') as f: json.dump(flat,f,ensure_ascii=False,indent=2)
    elif fmt=='csv':
        with path.open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows({k:safe_cell(v) for k,v in r.items()} for r in flat)
    elif fmt=='xlsx':
        from openpyxl import Workbook
        wb=Workbook(); ws=wb.active; ws.title='Coverage'; ws.append(cols)
        for r in flat: ws.append([safe_cell(r[k]) for k in cols])
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for col,width in zip('ABCDEFGHI',(15,42,42,10,20,18,25,75,75)): ws.column_dimensions[col].width=width
        from openpyxl.styles import Font,PatternFill
        for cell in ws[1]: cell.font=Font(color='FFFFFF',bold=True); cell.fill=PatternFill('solid',fgColor='12394D')
        with path.open('xb') as f: wb.save(f)
    elif fmt=='pdf':
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from collections import Counter
        with path.open('xb') as f:
            pdf=canvas.Canvas(f,pagesize=A4)
            pdf.setTitle('NileFinReports coverage summary')
            def header():
                pdf.setFont('Helvetica-Bold',16); pdf.drawString(40,800,'NileFinReports | Coverage summary')
                pdf.setFont('Helvetica',10); pdf.drawString(40,782,'Reviewed = manual evidence; candidate = unverified. No financial figures certified.')
                pdf.drawString(40,765,'Ticker                  Year       Type                         Status')
            header(); y=745
            for r in flat:
                if y<45: pdf.showPage(); header(); y=745
                pdf.drawString(40,y,str(r['ticker'])[:30]); pdf.drawString(170,y,str(r['year'])); pdf.drawString(230,y,r['statement_type']); pdf.drawString(370,y,r['status']); y-=15
            pdf.save()
    else: raise ValueError('Unsupported export format')
    return len(flat)
