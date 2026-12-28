"""Human-reviewable extraction and ratio calculations; no fabricated missing values."""
import re
import unicodedata
import json
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from .core import inspect_pdf

LABELS = {
 'assets': ('total assets','إجمالي الأصول','اجمالي الاصول','مجموع الأصول'),
 'liabilities': ('total liabilities','إجمالي الالتزامات','اجمالي الالتزامات','مجموع الالتزامات'),
 'equity': ('total equity','إجمالي حقوق الملكية','اجمالي حقوق الملكية','مجموع حقوق الملكية'),
 'current_assets': ('total current assets','إجمالي الأصول المتداولة','مجموع الأصول المتداولة'),
 'current_liabilities': ('total current liabilities','إجمالي الالتزامات المتداولة','مجموع الالتزامات المتداولة'),
 'revenue': ('revenue','operating revenue','net sales','الإيرادات','صافي المبيعات','صافي إيرادات النشاط'),
 'net_income': ('net profit','net profits for the year','net income','profit for the year','صافي الربح','صافي أرباح'),
 'gross_profit': ('gross profit','مجمل الربح','مجمل ربح النشاط'),
 'cost_of_sales': ('cost of sales','تكلفة المبيعات'),
 'investing_cash_flow': ('net cash from investing activities','صافي التدفقات النقدية من أنشطة الاستثمار'),
 'financing_cash_flow': ('net cash from financing activities','صافي التدفقات النقدية من أنشطة التمويل'),
 'opening_cash': ('cash and cash equivalents at beginning','النقدية وما في حكمها أول الفترة'),
 'closing_cash': ('cash and cash equivalents at end','النقدية وما في حكمها آخر الفترة'),
 'dividends': ('dividends paid','توزيعات الأرباح المدفوعة'),
 'retained_earnings': ('retained earnings','الأرباح المحتجزة'),
 'operating_cash_flow': ('net cash from operating activities','net cash generated from operating activities','صافي التدفقات النقدية من أنشطة التشغيل')}
DIGITS=str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫','01234567890123456789,.')
NUMBER=re.compile(r'(?<![\w.,])(?:\([-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\)|[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?![\w.,])')

def normalize(text):
    text=unicodedata.normalize('NFKC',text).translate(DIGITS).lower()
    text=''.join(c for c in text if unicodedata.category(c) not in ('Mn','Cf') and c!='ـ')
    return ' '.join(text.translate(str.maketrans('أإآ','ااا')).split())


def label_normalize(text):
    return normalize(text).replace('ى','ي').replace('ة','ه')


_ORDERED_LABELS = tuple(sorted(((label_normalize(a),f) for f,aa in LABELS.items() for a in aa),key=lambda x:-len(x[0])))


def matching_label(text, *, allow_ambiguous=False):
    """Match the most specific label and never conflate subtotals with totals."""
    line=label_normalize(text)
    if any(t in line for t in ('before income tax','before tax','قبل الضريب','قبل الضرائب','before taxes')): return None
    for alias,field in _ORDERED_LABELS:
        if not line.startswith(alias) or (len(line)>len(alias) and line[len(alias)].isalnum()): continue
        suffix=line[len(alias):].lstrip(' :–-')
        if field in ('assets','liabilities','equity','current_assets','current_liabilities'):
            # Do not assign parent-only equity, noncurrent subtotals, or combined totals.
            if not allow_ambiguous and suffix.startswith(('and equity','and liabilities','of parent','attributable','of the parent','non-current','noncurrent','current','غير ','الغير ','المتداوله','والالتزامات','وحقوق الملكيه','للشركه','للمساهمين','المنسوبه')):
                return None
        return field,len(alias)
    return None

def candidates(pages):
    results=[]
    for page, text in enumerate(pages,1):
        lines=text.splitlines()
        for index,raw in enumerate(lines):
            match=matching_label(raw)
            if match:
                field,offset=match
                tail=label_normalize(raw)[offset:]
                nums=NUMBER.findall(tail)
                # Space-separated thousands groups are common in real financial statements.
                # These alternative candidates may cross columns; preserve original tokens.
                grouped=[]
                for m in re.finditer(r'(?<![\w.,])(?:\(-?\d{1,3}(?: \d{3}){2,}\)|-?\d{1,3}(?: \d{3}){2,})(?![\w.,])',tail):
                    val=m.group().replace(' ','')
                    if val not in grouped:grouped.append(val)
                if nums:
                    results.append({'field':field,'page':page,'line':raw.strip(),'number_tokens':nums+grouped,'status':'candidate',**({'space_group_alternatives':grouped,'grouping_warning':'Unselected alternatives; verify column boundaries and signs.'} if grouped else {})})
                elif not tail.strip(' :–-'):
                    # A common annual-report layout places a bare metric title
                    # above consecutive, explicitly year-labelled values.
                    # Preserve both periods and abstain from selecting one.
                    evidence=[];values=[];years=set()
                    for following in lines[index+1:index+5]:
                        row=re.fullmatch(r'(19\d{2}|20\d{2}|2100)\s*:\s*(.+)',normalize(following))
                        if not row or not NUMBER.fullmatch(row[2]) or row[1] in years:break
                        years.add(row[1]);values.append(row[2]);evidence.append(following.strip())
                    if len(values)>=2:
                        results.append({'field':field,'page':page,'line':'\n'.join([raw.strip(),*evidence]),
                                        'number_tokens':values,'status':'candidate','period_hint':'Explicit year-labelled alternatives; verify source and units.'})
    return results

def extract_pdf(path, max_pages=100, *, trusted=False, start_page=1):
    from .document_policy import require_trusted
    require_trusted(trusted)
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as e: raise ValueError('Install PDF support: pip install .[pdf]') from e
    if max_pages is not None and not 1 <= max_pages <= 500: raise ValueError('max_pages must be 1–500')
    if type(start_page) is not int or start_page < 1: raise ValueError('Invalid starting page')
    if Path(path).stat().st_size > 25_000_000: raise ValueError('PDF exceeds 25 MB limit')
    info=inspect_pdf(path)
    if not info['pdf_header']: raise ValueError('Not a PDF by header')
    try:
        reader=PdfReader(path)
        if reader.is_encrypted: raise ValueError('Encrypted PDF unsupported')
        total=len(reader.pages)
        if start_page>total: raise ValueError('Starting page exceeds document length')
        count=total-start_page+1 if max_pages is None else min(max_pages,total-start_page+1)
        if count>500: raise ValueError('Full selection exceeds 500 pages; specify a smaller page range')
        found=[]; empty=[]
        for i in range(start_page-1,start_page-1+count):
            text=reader.pages[i].extract_text() or ''
            if not text.strip(): empty.append(i+1)
            for row in candidates([text]):
                row['page']=i+1; found.append(row)
    except PdfReadError as e:
        raise ValueError(f'Could not parse PDF: {e}') from e
    return {**info,'total_pages':len(reader.pages),'pages_processed':count,'start_page':start_page,'pages_without_text':empty, 'candidates':found,'warning':'Review source page, year, currency, units, signs and note references. No automatic numeric selection or OCR.'}

def ratios(values):
    """Keep reconciliation exact across the supported decimal exponent range."""
    with localcontext() as context:
        context.prec = 320
        return _ratios(values)


def _ratios(values):
    fields=set(LABELS)|{'prior_assets','prior_equity'}
    if not isinstance(values,dict) or set(values)-fields: raise ValueError('Unknown fields in ratio input')
    numbers={}
    for k,v in values.items():
        if v is None or v=='': continue
        try: n=Decimal(str(v))
        except InvalidOperation as e: raise ValueError(f'Invalid number: {k}') from e
        if not n.is_finite(): raise ValueError(f'Non-finite number: {k}')
        if abs(n.adjusted())>100 or len(n.as_tuple().digits)>100: raise ValueError(f'Number outside supported precision: {k}')
        numbers[k]=n
    def div(a,b):
        if a is None or b is None or b == 0:
            return None
        with localcontext() as context:
            context.prec = 28
            return str(a/b)
    def avg(a,b):
        return (numbers[a]+numbers[b])/2 if a in numbers and b in numbers else None
    g=numbers.get
    difference=g('assets')-g('liabilities')-g('equity') if all(k in numbers for k in ('assets','liabilities','equity')) else None
    return {'current_ratio':div(g('current_assets'),g('current_liabilities')),'liabilities_to_assets':div(g('liabilities'),g('assets')),'net_margin':div(g('net_income'),g('revenue')),'return_on_average_assets':div(g('net_income'),avg('assets','prior_assets')),'return_on_average_equity':div(g('net_income'),avg('equity','prior_equity')),'operating_cash_flow_to_net_income':div(g('operating_cash_flow'),g('net_income')),'gross_margin':div(g('gross_profit'),g('revenue')),'cash_flow_difference':str(g('closing_cash')-g('opening_cash')-g('operating_cash_flow')-g('investing_cash_flow')-g('financing_cash_flow')) if all(k in numbers for k in ('closing_cash','opening_cash','operating_cash_flow','investing_cash_flow','financing_cash_flow')) else None,'balance_sheet_difference':str(difference) if difference is not None else None,'warning':'Use manually reviewed, same-currency, same-unit, comparable period figures. Null denotes unavailable or zero denominator.'}
