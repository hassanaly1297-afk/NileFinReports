"""Manual batch ratio calculations, with explicit input context and no imputation."""
import csv
import io
import re
from pathlib import Path
from . import analysis, core, panel, collection
from .i18n import label, translator

CONTEXT=('ticker','year','statement_type','currency','unit','source_note')
FIELDS=CONTEXT+panel.FIELDS
RESULT=FIELDS+panel.RATIOS
AR_SHEETS = {
    'Financial Data': 'البيانات المالية',
    'Financial Ratios': 'النسب المالية',
    'Read me': 'دليل المصنف',
    'Missing Data': 'البيانات الناقصة',
}

def arabic_headers():
    columns={label('ar',key):key for key in FIELDS}
    if len(columns)!=len(FIELDS) or any(k==v for k,v in columns.items()):
        raise ValueError('Incomplete Arabic batch headers')
    return columns

def normalise_categories(row):
    # Arabic category values are accepted as an exact alias; preserve original
    # provenance strings and all financial digits.
    row=dict(row)
    for key,allowed in (('statement_type',core.TYPES),('unit',panel.SCALE)):
        v=row.get(key)
        for item in allowed:
            if v==label('ar',item):
                row[key]=item
                break
    return row



def calculate(rows):
    out=[]; seen=set()
    for n,row in enumerate(rows,2):
        if n>10001:raise ValueError('Maximum 10,000 batch rows')
        if set(row)!=set(FIELDS):raise ValueError('Use the exact batch template columns')
        if not any(row.values()):continue
        row=normalise_categories(row)
        if any(not isinstance(v,str) or len(v)>2000 for v in row.values()):raise ValueError(f'Invalid row {n}')
        t=core.ticker(row['ticker']);year=core.year_value(row['year']);scope=core.statement_type(row['statement_type'])
        currency=row['currency'];unit=row['unit']
        if not re.fullmatch('[A-Z]{3}',currency) or unit not in panel.SCALE or not row['source_note'].strip():
            raise ValueError(f'Row {n}: currency, unit and source note required')
        key=(t,year,scope)
        if key in seen:raise ValueError(f'Row {n}: duplicate company/year/scope')
        seen.add(key)
        values={k:row[k].strip() for k in panel.FIELDS}
        if not any(values.values()):raise ValueError(f'Row {n}: provide at least one financial figure')
        for k,v in values.items():
            if v and not re.fullmatch(r'-?[0-9]{1,30}(\.[0-9]{1,15})?',v):
                raise ValueError(f'Row {n}: {k} must be an ungrouped signed decimal')
        res=analysis.ratios(values)
        out.append({**row,'ticker':t,'year':year,**values,**{k:res[k] for k in panel.RATIOS}})
    if not out:raise ValueError('No input rows')
    return out


def from_text(text):
    """Paste TSV copied from Excel or a CSV file with the canonical headers."""
    if not text.strip():raise ValueError('Paste the header and at least one data row')
    text=text.lstrip('\ufeff')
    delimiter='\t' if '\t' in text.splitlines()[0] else ','
    reader=csv.DictReader(io.StringIO(text),delimiter=delimiter)
    if reader.fieldnames is not None and len(reader.fieldnames)==len(FIELDS) and set(reader.fieldnames)==set(arabic_headers()):
        reader.fieldnames=[arabic_headers()[k] for k in reader.fieldnames]
    if reader.fieldnames is None or len(reader.fieldnames)!=len(FIELDS) or set(reader.fieldnames)!=set(FIELDS):
        raise ValueError('Headers must match the template')
    return calculate(reader)


def from_file(path,trusted=False):
    p=Path(path)
    if p.stat().st_size>25_000_000:raise ValueError('Input exceeds 25 MB')
    if p.suffix.lower()=='.csv':return from_text(p.read_text(encoding='utf-8-sig'))
    if p.suffix.lower()=='.xlsx':
        from .excel_import import rows
        return calculate(rows(p,trusted=trusted,columns=FIELDS,numeric_fields=set(panel.FIELDS)|{'year'},
                              input_sheet='Financial Data',
                              allowed_sheets=('Financial Data','Financial Ratios','Read me','Missing Data'),
                              column_aliases=arabic_headers(),alternative_input_sheet=AR_SHEETS['Financial Data'],
                              alternative_allowed_sheets=tuple(AR_SHEETS.values())))
    raise ValueError('Use CSV or trusted XLSX')


def workbook(rows=None,*,lang="en"):
    try:from openpyxl import Workbook
    except ImportError as exc:raise ValueError('Install research extra for Excel support') from exc
    from openpyxl.styles import Font,PatternFill
    from openpyxl.utils import get_column_letter
    tr=translator(lang);ar=lang=='ar'
    sheet_name=lambda name:AR_SHEETS[name] if ar else name
    headers=lambda fields:[label(lang,k) for k in fields] if ar else list(fields)
    def values(row,fields):
        return [label(lang,row[k]) if ar and k in ('statement_type','unit') else row[k] if row[k] is not None else '' for k in fields]
    wb=Workbook();ws=wb.active;ws.title=sheet_name('Financial Data' if rows is None else 'Financial Ratios')
    fields=FIELDS if rows is None else RESULT;ws.append(headers(fields))
    for i,c in enumerate(ws[1],1):
        c.fill=PatternFill('solid',fgColor='144A65');c.font=Font(bold=True,color='FFFFFF')
        ws.column_dimensions[get_column_letter(i)].width=28
    if rows is None:
        for i in range(1,len(fields)+1):
            for j in range(2,102):ws.cell(j,i).number_format='@'
    else:
        for r in rows:
            ws.append(values(r,fields))
            for cell in ws[ws.max_row]:
                if isinstance(cell.value,str):cell.data_type='s' # never evaluate source notes
        guide=wb.create_sheet(sheet_name('Read me'))
        for text in (
            tr('Manual inputs only; no independent validation.'),
            tr('Ratios use same-period, same-currency and same-unit data supplied by the user.'),
            tr('Blank outputs mean unavailable or zero denominator. Rate ratios are decimals (0.10 = 10%).'),
            tr('Do not compare currencies, fiscal dates or statement scope without reconciliation.')):
            guide.append([text])
        guide.column_dimensions['A'].width=105
        raw=wb.create_sheet(sheet_name('Financial Data'))
        raw.append(headers(FIELDS))
        missing=wb.create_sheet(sheet_name('Missing Data'))
        missing.append(headers(['ticker','year','statement_type','field']))
        for r in rows:
            raw.append(values(r,FIELDS))
            for cell in raw[raw.max_row]:
                if isinstance(cell.value,str):cell.data_type='s'
            for key in panel.FIELDS:
                if r[key] in ('',None):missing.append([r['ticker'],r['year'],label(lang,r['statement_type']) if ar else r['statement_type'],label(lang,key) if ar else key])
        for sheet in (raw,missing):
            for i,cell in enumerate(sheet[1],1):
                cell.fill=PatternFill('solid',fgColor='144A65');cell.font=Font(bold=True,color='FFFFFF')
                sheet.column_dimensions[get_column_letter(i)].width=28
            sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
        guide.append([tr('Reimport this workbook: only the Financial Data sheet is read; ratios are recalculated, not trusted.')])
    ws.freeze_panes='A2';ws.auto_filter.ref=f'A1:{get_column_letter(len(fields))}{ws.max_row}'
    for sheet in wb.worksheets:sheet.sheet_view.rightToLeft=ar
    buf=io.BytesIO();wb.save(buf);return buf.getvalue()


def export(rows,output):
    p=Path(output)
    if p.suffix.lower()=='.xlsx':
        payload=workbook(rows)
        with p.open('xb') as f:f.write(payload)
    elif p.suffix.lower()=='.csv':
        # Values are validated signed decimals; quote textual formula-like metadata.
        with p.open('x',encoding='utf-8',newline='') as f:f.write(collection.csv_text(rows,RESULT))
    else:raise ValueError('Choose CSV or XLSX output')
    return len(rows)
