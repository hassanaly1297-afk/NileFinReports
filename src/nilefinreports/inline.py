"""Offline, conservative numeric Inline XBRL reader for well-formed XHTML.
Unsupported transforms, dimensions, fractions and compound units are not inferred.
Not a taxonomy/DTS validation engine. Full validation requires Arelle separately.
"""
from pathlib import Path
from decimal import Decimal, localcontext
import re
from .globaldb import numeric
from .xbrl import X, verify_sec_entity
IX={'http://www.xbrl.org/2013/inlineXBRL','http://www.xbrl.org/2008/inlineXBRL'}

def read_inline(path,*,entity_id,name,source,accession,filed='',ticker='',country='',market=''):
    if not all((entity_id,name,source,accession)): raise ValueError('Missing identity/provenance')
    if Path(path).stat().st_size>25_000_000: raise ValueError('Inline document exceeds 25 MB')
    try: from lxml import etree as E
    except ImportError as exc: raise ValueError("Install .[structured] for iXBRL") from exc
    try: tree=E.parse(str(path),E.XMLParser(resolve_entities=False,load_dtd=False,no_network=True,huge_tree=False))
    except E.XMLSyntaxError as exc: raise ValueError('Invalid XHTML') from exc
    if tree.docinfo.doctype: raise ValueError('DTD prohibited')
    root=tree.getroot(); contexts={}; units={}; ids=set(); entities=set()
    def qname(node,text):
        if not text or not re.fullmatch(r'[A-Za-z_][\w.-]*:[A-Za-z_][\w.-]*',text): raise ValueError('Invalid QName')
        prefix,local=text.split(':'); ns=node.nsmap.get(prefix)
        if not ns: raise ValueError('Unknown QName prefix')
        return ns,local
    for c in root.iter(X+'context'):
        key=c.get('id')
        if not key or key in ids: raise ValueError('Duplicate context/unit ID')
        ids.add(key)
        ent=c.find(X+'entity'); period=c.find(X+'period')
        if ent is None or period is None: continue
        identifier=ent.find(X+'identifier')
        if identifier is None or not identifier.text: continue
        entities.add((identifier.get('scheme'),identifier.text))
        if ent.find(X+'segment') is not None or c.find(X+'scenario') is not None: continue
        start=period.findtext(X+'startDate',''); end=period.findtext(X+'instant') or period.findtext(X+'endDate')
        if end: contexts[key]=(start,end)
    if len(entities)>1: raise ValueError('Multiple reporting entities')
    verify_sec_entity(entity_id,entities)
    for u in root.iter(X+'unit'):
        key=u.get('id')
        if not key or key in ids: raise ValueError('Duplicate context/unit ID')
        ids.add(key); ms=u.findall(X+'measure')
        if len(ms)==1 and len(u)==1:
            ns,local=qname(ms[0],ms[0].text)
            units[key]=local if ns in ('http://www.xbrl.org/2003/iso4217','http://www.xbrl.org/2003/instance') else '{'+ns+'}'+local
    if not any(isinstance(n.tag,str) and any(n.tag.startswith('{'+ns+'}') for ns in IX) for n in root.iter()): raise ValueError('No Inline XBRL elements')
    for i,n in enumerate(root.iter()):
        if not isinstance(n.tag,str) or not any(n.tag=='{'+ns+'}nonFraction' for ns in IX): continue
        ctx=n.get('contextRef'); unit=n.get('unitRef')
        if ctx not in contexts or unit not in units or n.get('{http://www.w3.org/2001/XMLSchema-instance}nil') in ('1','true') or len(n): continue
        if n.get('continuedAt') or n.get('sign','') not in ('','-'): continue
        raw=(n.text or '').strip(); fmt=n.get('format')
        if fmt:
            ns,transform=qname(n,fmt)
            if not ns.startswith('http://www.xbrl.org/inlineXBRL/transformation/'): continue
            if transform in ('num-dot-decimal','numdotdecimal'):
                if not re.fullmatch(r'(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?',raw): continue
                raw=raw.replace(',','')
            elif transform in ('num-comma-decimal','numcommadecimal'):
                if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?',raw): continue
                raw=raw.replace('.','').replace(',','.')
            elif transform in ('fixed-zero','zerodash') and raw in ('-','–','—'): raw='0'
            else: continue
        if not re.fullmatch(r'\d+(?:\.\d+)?',raw): continue
        scale=n.get('scale','0')
        if not re.fullmatch(r'-?\d{1,2}',scale) or abs(int(scale))>30: continue
        try:
            with localcontext() as c:
                c.prec=150; value=numeric(Decimal(raw).scaleb(int(scale))*(-1 if n.get('sign')=='-' else 1))
            tax,concept=qname(n,n.get('name'))
        except ValueError: continue
        start,end=contexts[ctx]
        yield dict(entity_id=entity_id,name=name,country=country,market=market,ticker=ticker,taxonomy=tax,concept=concept,unit=units[unit],start=start,end=end,filed=filed,form='iXBRL',scope='unknown',accession=accession,value=value,source=source,locator=f'element:{i};id:{n.get("id", "")};context:{ctx};unit:{unit};scale:{scale};decimals:{n.get("decimals", "")}',status='structured_candidate')
