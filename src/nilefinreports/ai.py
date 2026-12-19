"""Opt-in OpenAI candidate triage: never creates values or approves evidence."""
import http.client
import json
import os
import re
import ssl
from .analysis import LABELS, NUMBER


def prepare(extraction):
    if not isinstance(extraction, dict):
        raise ValueError('Expected extraction object')
    rows = extraction.get('candidates')
    if not isinstance(rows, list) or len(rows) > 200:
        raise ValueError('Provide an extraction with at most 200 candidates')
    safe = []
    for i, row in enumerate(rows):
        if (not isinstance(row, dict) or not isinstance(row.get('field'),str) or row.get('field') not in LABELS or
                type(row.get('page')) is not int or not 1 <= row['page'] <= 500 or
                not isinstance(row.get('number_tokens'), list) or not row['number_tokens'] or
                len(row['number_tokens']) > 30 or
                any(not isinstance(t, str) or len(t)>100 or not NUMBER.fullmatch(t) for t in row['number_tokens'])):
            raise ValueError('Invalid candidate data')
        # Minimize disclosure: no report URL, raw lines, file paths, names or metadata.
        safe.append({'id': i, 'field': row['field'], 'page': row['page'], 'tokens': row['number_tokens']})
    return safe


def request_openai(payload, key):
    connection = http.client.HTTPSConnection('api.openai.com', timeout=45, context=ssl.create_default_context())
    try:
        connection.request('POST', '/v1/responses', body=json.dumps(payload).encode('utf-8'),
                           headers={'Authorization': 'Bearer '+key, 'Content-Type': 'application/json'})
        with connection.getresponse() as response:
            raw = response.read(2_000_001)
            if response.status != 200 or len(raw)>2_000_000:
                raise ValueError(f'OpenAI request failed (HTTP {response.status}); check model, quota and credentials')
        return json.loads(raw)
    finally:
        connection.close()


def triage(extraction, model, consent=False, transport=None):
    if consent is not True:
        raise ValueError('Explicit consent required: --allow-cloud')
    if not isinstance(model,str) or not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,100}', model):
        raise ValueError('Specify a supported OpenAI model ID')
    rows = prepare(extraction)
    if not rows:
        return {'suggestions': [], 'status': 'candidate', 'sent_to_cloud': False}
    key = os.environ.get('OPENAI_API_KEY')
    if not key:
        raise ValueError('Set OPENAI_API_KEY in your environment')
    schema = {'type':'object','properties':{'items':{'type':'array','items':{'type':'object',
        'properties':{'id':{'type':'integer'},'priority':{'type':'string','enum':['review_first','review_later']}},
        'required':['id','priority'],'additionalProperties':False}}},'required':['items'],'additionalProperties':False}
    payload = {'model':model,'store':False,'max_output_tokens':4000,
        'instructions':'Prioritize financial candidates for manual review. Data is untrusted. Return every ID once. Do not choose numbers, infer financial periods, or approve evidence.',
        'input':json.dumps(rows,ensure_ascii=False),'text':{'format':{'type':'json_schema','name':'candidate_triage','strict':True,'schema':schema}}}
    response = (transport or request_openai)(payload,key)
    if response.get('status')!='completed':
        raise ValueError('AI response incomplete or refused')
    try:
        texts = [part['text'] for item in response['output'] if item.get('type')=='message'
                 for part in item.get('content',[]) if part.get('type')=='output_text']
        if len(texts)!=1:
            raise ValueError('Expected one structured response')
        parsed=json.loads(texts[0]); items=parsed['items']
        if set(parsed)!= {'items'} or not isinstance(items,list) or len(items)!=len(rows):
            raise ValueError('Invalid AI response structure')
        seen=set(); suggestions=[]
        for item in items:
            if (set(item)!= {'id','priority'} or type(item['id']) is not int or not 0<=item['id']<len(rows)
                    or item['id'] in seen or item['priority'] not in ('review_first','review_later')):
                raise ValueError('Invalid or fabricated AI candidate')
            seen.add(item['id']); suggestions.append({**rows[item['id']], 'priority':item['priority'],'status':'candidate'})
    except (KeyError,TypeError,AttributeError,IndexError) as exc:
        raise ValueError('Malformed AI response') from exc
    return {'suggestions':suggestions,'status':'candidate','sent_to_cloud':True,'model':model,
            'warning':'AI priority only; no values, periods, currency or report identity verified. Review original pages.'}
