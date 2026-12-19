"""Conservative standalone XBRL instance reader. Dimensional and compound-unit facts skipped."""
from pathlib import Path
import re
from .globaldb import numeric
X='{http://www.xbrl.org/2003/instance}'

def verify_sec_entity(entity_id,identities):
    # Never allow a caller to relabel one SEC issuer as another.
    if not entity_id.startswith('SEC:'): return
    cik=entity_id[4:]
    if not re.fullmatch(r'[0-9]{10}',cik) or not identities:
        raise ValueError('Missing or invalid SEC issuer identity')
    for scheme,identifier in identities:
        if scheme not in ('http://www.sec.gov/CIK','https://www.sec.gov/CIK') or not re.fullmatch(r'[0-9]{1,10}',identifier) or identifier.zfill(10)!=cik:
            raise ValueError('SEC issuer mismatch')


def read_instance(path,*,entity_id,name,source,accession,filed='',ticker='',country='',market=''):
    if not all((entity_id,name,source,accession)): raise ValueError('Provide entity ID, name, source and accession')
    if Path(path).stat().st_size>25_000_000: raise ValueError('XML exceeds 25 MB')
    try:
        from defusedxml.ElementTree import iterparse
        from defusedxml.common import DefusedXmlException
    except ImportError as exc: raise ValueError('Install .[structured] for safe XML') from exc
    try:
        # Preserve the in-scope namespace for each unit measure; a prefix itself
        # is not a currency identifier. DefusedXML rejects DTD/entity expansion.
        namespaces=[{}]; pending={}; measure_units={}
        stream=iterparse(path,events=('start-ns','start','end'),forbid_dtd=True,forbid_entities=True,forbid_external=True)
        for event,node in stream:
            if event=='start-ns': pending[node[0]]=node[1]
            elif event=='start':
                namespaces.append({**namespaces[-1],**pending}); pending.clear()
            else:
                if node.tag==X+'measure' and node.text:
                    prefix,sep,local=node.text.strip().partition(':')
                    ns=namespaces[-1].get(prefix if sep else '')
                    local=local if sep else prefix
                    if ns and re.fullmatch(r'[A-Za-z_][\w.-]*',local):
                        measure_units[node]=local if ns in ('http://www.xbrl.org/2003/iso4217','http://www.xbrl.org/2003/instance') else '{'+ns+'}'+local
                namespaces.pop()
        root=stream.root
    except (DefusedXmlException, __import__('xml.etree.ElementTree',fromlist=['ParseError']).ParseError) as exc: raise ValueError('Unsafe or invalid XBRL XML') from exc
    if root.tag!=X+'xbrl': raise ValueError('Expected XBRL instance, not inline HTML')
    contexts={}; units={}; ids=set()
    for node in root.findall(X+'context')+root.findall(X+'unit'):
        key=node.get('id')
        if not key or key in ids: raise ValueError('Duplicate or missing context/unit ID')
        ids.add(key)
    for c in root.findall(X+'context'):
        ent=c.find(X+'entity'); period=c.find(X+'period')
        if ent is None or period is None or ent.find(X+'segment') is not None or c.find(X+'scenario') is not None: continue
        identifier=ent.find(X+'identifier')
        if identifier is None or not identifier.text: continue
        start=period.findtext(X+'startDate',''); end=period.findtext(X+'instant') or period.findtext(X+'endDate')
        if end: contexts[c.get('id')]=(start,end,identifier.get('scheme',''),identifier.text)
    identities={v[2:] for v in contexts.values()}
    if len(identities)>1: raise ValueError('Multiple reporting entities in XBRL')
    verify_sec_entity(entity_id,identities)
    for u in root.findall(X+'unit'):
        measures=u.findall(X+'measure')
        if len(measures)==1 and len(u)==1 and measures[0] in measure_units: units[u.get('id')]=measure_units[measures[0]]
    for i,node in enumerate(root):
        ctx=node.get('contextRef'); unit=node.get('unitRef')
        if ctx not in contexts or unit not in units or node.text is None or len(node): continue
        if node.get('{http://www.w3.org/2001/XMLSchema-instance}nil') in ('true','1'): continue
        try: value=numeric(node.text.strip())
        except ValueError: continue
        tax,concept=node.tag[1:].split('}',1) if node.tag.startswith('{') else ('unqualified',node.tag)
        start,end,scheme,identifier=contexts[ctx]
        yield dict(entity_id=entity_id,name=name,country=country,market=market,ticker=ticker,taxonomy=tax,concept=concept,unit=units[unit],start=start,end=end,filed=filed,form='XBRL',scope='unknown',accession=accession,value=value,source=source,locator=f'element:{i};id:{node.get("id", "")};context:{ctx};entity:{scheme}:{identifier};unit:{unit}',status='structured_candidate')
