"""Bounded, sequential extraction with absolute evidence page numbers.

Each worker is independently time/resource limited. Fail closed without
publishing a partial snapshot if any batch fails or the document changes.
"""
MAX_PAGES=2000
BATCH_PAGES=20

def run(worker, digest, start_page=1, count=None, *, batch_size=BATCH_PAGES):
    if type(start_page) is not int or start_page<1 or (count is not None and (type(count) is not int or not 1<=count<=MAX_PAGES)):
        raise ValueError('Invalid extraction range')
    if not 1<=batch_size<=20: raise ValueError('Invalid extraction batch size')
    current=start_page
    result={'sha256':digest,'start_page':start_page,'pages_processed':0,'candidates':[]}
    end=None
    while end is None or current<=end:
        take=min(batch_size, count-result['pages_processed']) if count is not None else batch_size
        if end is not None: take=min(take,end-current+1)
        chunk=worker(current,take)
        total=chunk.get('total_pages')
        if type(total) is not int or total<current or chunk.get('sha256')!=digest or chunk.get('start_page',1)!=current:
            raise ValueError('Invalid extraction batch identity')
        if end is None:
            end=min(total,start_page+count-1) if count is not None else total
            if end-start_page+1>MAX_PAGES:
                raise ValueError('Selection exceeds 2000 pages; choose a narrower range')
            result['total_pages']=total
        if total!=result['total_pages']: raise ValueError('Document page count changed')
        actual=min(take,end-current+1)
        if actual!=chunk.get('pages_processed'): raise ValueError('Incomplete extraction batch')
        for row in chunk['candidates']:
            if type(row.get('page')) is not int or not current<=row['page']<current+actual:
                raise ValueError('Invalid batch page evidence')
            result['candidates'].append(row)
            if len(result['candidates'])>10000: raise ValueError('Too many candidate rows; narrow the selection')
        result['pages_processed']+=actual
        current+=actual
    return result
