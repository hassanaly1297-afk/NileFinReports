"""Manually transcribed figures with source page, document hash and explicit context."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from . import core, analysis


def review_packet(pdf, entry, *, trusted=False):
    """Build a portable evidence packet; never implies independent verification."""
    from .document_policy import require_trusted
    require_trusted(trusted)
    if not isinstance(entry,dict) or set(entry) != {'ticker','year','statement_type','currency','unit','figures'}:
        raise ValueError('Expected ticker, year, statement_type, currency, unit and figures')
    if not isinstance(entry['ticker'],str): raise ValueError('Ticker must be text')
    ticker = core.ticker(entry['ticker'])
    year = core.year_value(entry['year'])
    kind = core.statement_type(entry['statement_type'])
    currency = entry['currency']
    if not isinstance(currency,str) or not re.fullmatch('[A-Z]{3}',currency):
        raise ValueError('Use a three-letter currency code')
    if entry['unit'] not in ('units','thousands','millions'):
        raise ValueError('Unit must be units, thousands or millions')
    pdf = Path(pdf)
    if not pdf.is_file() or pdf.stat().st_size>25_000_000:
        raise ValueError('PDF file exceeds limit or is absent')
    info = core.inspect_pdf(pdf)
    if not info['pdf_header']:
        raise ValueError('Expected PDF file')
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise ValueError('Install PDF support') from exc
    try:
        reader=PdfReader(pdf)
        if reader.is_encrypted:
            raise ValueError('Encrypted PDF unsupported')
        count=len(reader.pages)
    except PdfReadError as exc:
        raise ValueError('Invalid PDF') from exc
    fields=entry['figures']
    if not isinstance(fields,dict) or not fields or set(fields)-set(analysis.LABELS)-{'prior_assets','prior_equity'}:
        raise ValueError('Invalid or missing financial fields')
    clean={}
    for field, item in fields.items():
        if not isinstance(item,dict) or set(item)!= {'value','page','note'}:
            raise ValueError('Each figure requires value, page and note')
        if type(item['page']) is not int or not 1<=item['page']<=count:
            raise ValueError('Page is outside original document')
        if not isinstance(item['note'],str) or not 1<=len(item['note'].strip())<=2000:
            raise ValueError('Provide manual evidence note')
        if not isinstance(item['value'],str) or not re.fullmatch(r'-?\d{1,30}(\.\d{1,15})?',item['value']):
            raise ValueError('Use a decimal string, without grouping separators')
        try: value=str(Decimal(item['value']))
        except InvalidOperation as exc: raise ValueError('Invalid decimal') from exc
        clean[field]={'value':value,'page':item['page'],'note':item['note'].strip()}
    return {'schema_version':1,'ticker':ticker,'year':year,'statement_type':kind,'currency':currency,
            'unit':entry['unit'],'sha256':info['sha256'],'document_pages':count,'figures':clean,
            'ratios':analysis.ratios({k:v['value'] for k,v in clean.items()}),
            'recorded_at':datetime.now(timezone.utc).isoformat(),'status':'manual_transcription',
            'warning':'The reviewer declares values, period, unit and currency. Hash binds bytes, not authenticity. No independent verification.'}
