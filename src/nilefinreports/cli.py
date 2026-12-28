import argparse
import http.client
import json
import sqlite3
from collections import Counter
from . import core, __version__, network, analysis, ocr, ai, evidence, registry, local_ai, exports, tables, finance
from pathlib import Path
from . import globaldb, connectors
from .dashboard import serve

def main(argv=None):
    p=argparse.ArgumentParser(prog='nilefin',description='Financial report registry and coverage tracker')
    p.add_argument('--db',default='reports.sqlite'); p.add_argument('--version',action='version',version=__version__)
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('init')
    a=sub.add_parser('workspace'); a.add_argument('directory'); a.add_argument('--demo',action='store_true'); a.add_argument('--init-only',action='store_true'); a.add_argument('--port',type=int,default=8765); a.add_argument('--local-root',help='Authorize an explicitly selected report folder')
    a=sub.add_parser('copy-db',help='Verified backup or restore into a new file'); a.add_argument('source'); a.add_argument('destination'); a.add_argument('--kind',choices=('registry','global','review'),required=True)
    for cmd in ('backup-workspace','restore-workspace'):
        a=sub.add_parser(cmd,help='Offline verified workspace copy; destination must not exist');a.add_argument('source');a.add_argument('destination')
    a=sub.add_parser('verify-workspace-backup');a.add_argument('source')
    for cmd in ('import-companies','import-reports','export-csv','inspect-pdf'):
        sub.add_parser(cmd).add_argument('path')
    a=sub.add_parser('add-company'); a.add_argument('ticker'); a.add_argument('name_ar'); a.add_argument('name_en')
    for cmd in ('add-report','review'):
        a=sub.add_parser(cmd); a.add_argument('ticker'); a.add_argument('year',type=int); a.add_argument('kind',choices=core.TYPES); a.add_argument('url')
        if cmd=='add-report': a.add_argument('source')
        else: a.add_argument('status',choices=('reviewed','rejected')); a.add_argument('note')
    for cmd in ('coverage','export-html'):
        a=sub.add_parser(cmd)
        if cmd=='export-html': a.add_argument('directory')
        a.add_argument('--start',type=int,default=2021); a.add_argument('--end',type=int,default=2025)
    a=sub.add_parser('discover-html'); a.add_argument('path'); a.add_argument('base_url')
    a=sub.add_parser('discover-web'); a.add_argument('url')
    a=sub.add_parser('discover-batch'); a.add_argument('path')
    sub.add_parser('backup').add_argument('path')
    sub.add_parser('review-history')
    for cmd in ('exclude-slot','restore-slot'):
        a=sub.add_parser(cmd); a.add_argument('ticker'); a.add_argument('year',type=int); a.add_argument('kind',choices=core.TYPES)
        if cmd=='exclude-slot': a.add_argument('reason')
    a=sub.add_parser('download-pdf'); a.add_argument('url'); a.add_argument('destination')
    a=sub.add_parser('extract-pdf'); a.add_argument('path'); a.add_argument('--max-pages',type=int,default=100); a.add_argument('--output')
    a=sub.add_parser('ocr-pdf'); a.add_argument('path'); a.add_argument('--max-pages',type=int,default=20); a.add_argument('--language',default='ara+eng'); a.add_argument('--dpi',type=int,default=250); a.add_argument('--hybrid',action='store_true'); a.add_argument('--output')
    a=sub.add_parser('secure-pdf'); a.add_argument('path'); a.add_argument('--max-pages',type=int,default=20); a.add_argument('--language',default='ara+eng'); a.add_argument('--dpi',type=int,default=250); a.add_argument('--output')
    a=sub.add_parser('secure-cells'); a.add_argument('path'); a.add_argument('regions'); a.add_argument('--dpi',type=int,default=180); a.add_argument('--output',required=True)
    a=sub.add_parser('ai-triage'); a.add_argument('path'); a.add_argument('--model',required=True); a.add_argument('--allow-cloud',action='store_true'); a.add_argument('--output')
    a=sub.add_parser('review-figures'); a.add_argument('pdf'); a.add_argument('path'); a.add_argument('--output',required=True)
    a=sub.add_parser('ratios'); a.add_argument('path')
    sub.add_parser('import-r22').add_argument('path')
    sub.add_parser('inventory')
    a=sub.add_parser('compare'); a.add_argument('path'); a.add_argument('--output',required=True)
    a=sub.add_parser('check-report'); a.add_argument('ticker'); a.add_argument('year',type=int); a.add_argument('kind',choices=core.TYPES); a.add_argument('url')
    a=sub.add_parser('export-coverage'); a.add_argument('path'); a.add_argument('--format',choices=('csv','json','xlsx','pdf'),required=True); a.add_argument('--start',type=int,default=2021); a.add_argument('--end',type=int,default=2025)
    a=sub.add_parser('extract-tables'); a.add_argument('path'); a.add_argument('--max-pages',type=int,default=20); a.add_argument('--output',required=True)
    a=sub.add_parser('triage'); a.add_argument('path'); a.add_argument('--provider',choices=('rules','ollama','openai'),default='rules'); a.add_argument('--model',default=''); a.add_argument('--allow-cloud',action='store_true'); a.add_argument('--fallback',action='store_true'); a.add_argument('--output',required=True)
    a=sub.add_parser('dashboard'); a.add_argument('--port',type=int,default=8765); a.add_argument('--global-db'); a.add_argument('--review-db'); a.add_argument('--local-root',help='Explicitly authorize a local folder for catalog and download')
    a=sub.add_parser('global-import'); a.add_argument('path'); a.add_argument('--format',choices=('csv','xlsx','sec-json','xbrl','ixbrl','sec-fsds','sec-bulk'),required=True); a.add_argument('--ticker',default=''); a.add_argument('--country',default=''); a.add_argument('--market',default=''); a.add_argument('--source'); a.add_argument('--entity-id'); a.add_argument('--name'); a.add_argument('--accession'); a.add_argument('--filed',default='')
    a=sub.add_parser('global-sec-resume'); a.add_argument('path'); a.add_argument('--start',type=int,default=2021); a.add_argument('--end',type=int,default=2025); a.add_argument('--max-companies',type=int,default=100); a.add_argument('--all-fields',action='store_true')
    a=sub.add_parser('global-snapshot-import'); a.add_argument('path')
    a=sub.add_parser('global-snapshot-search'); a.add_argument('digest'); a.add_argument('cik'); a.add_argument('--limit',type=int,default=100)
    a=sub.add_parser('global-snapshot-quality'); a.add_argument('digest'); a.add_argument('--start',type=int,default=2021); a.add_argument('--end',type=int,default=2025)
    a=sub.add_parser('global-sec'); a.add_argument('cik'); a.add_argument('--contact',required=True); a.add_argument('--ticker',default='')
    a=sub.add_parser('global-search'); a.add_argument('--entity',default=''); a.add_argument('--concept',default=''); a.add_argument('--as-of',default=''); a.add_argument('--limit',type=int,default=100)
    sub.add_parser('global-summary')
    a=sub.add_parser('global-quality'); a.add_argument('--start',type=int,default=2021); a.add_argument('--end',type=int,default=2025); a.add_argument('--as-of',default='')
    a=sub.add_parser('global-index-pdf'); a.add_argument('path'); a.add_argument('--source',required=True); a.add_argument('--max-pages',type=int,default=100)
    a=sub.add_parser('global-index-restricted-pdf'); a.add_argument('path'); a.add_argument('--source',required=True); a.add_argument('--max-pages',type=int,default=20); a.add_argument('--language',default='ara+eng'); a.add_argument('--dpi',type=int,default=250)
    a=sub.add_parser('global-doc-search'); a.add_argument('question'); a.add_argument('--limit',type=int,default=5)
    a=sub.add_parser('global-answer'); a.add_argument('entity'); a.add_argument('field'); a.add_argument('period_end'); a.add_argument('--as-of',default='')
    a=sub.add_parser('global-export'); a.add_argument('path')
    a=sub.add_parser('global-analytics-export',help='Verified read-only DuckDB/Parquet snapshot'); a.add_argument('path'); a.add_argument('--format',choices=('duckdb','parquet'),required=True)
    a=sub.add_parser('global-html'); a.add_argument('path'); a.add_argument('--lang',choices=('en','ar'),default='en'); a.add_argument('--entity',default=''); a.add_argument('--concept',default='')
    a=sub.add_parser('financial-models',help='Extended financial models from explicitly reviewed JSON');a.add_argument('path')
    a=sub.add_parser('advanced-ratios'); a.add_argument('path')
    a=sub.add_parser('earnings-quality'); a.add_argument('path'); a.add_argument('--method',choices=('modified-jones','persistence'),required=True)
    a=sub.add_parser('valuation'); a.add_argument('path'); a.add_argument('--method',choices=('cashflows','wacc','dcf','changes'),required=True)
    for name in ('extract-pdf','ocr-pdf','extract-tables','global-index-pdf','review-figures','global-import'):
        sub.choices[name].add_argument('--trusted-document',action='store_true',help='Only for locally reviewed trusted documents; parser is not fully sandboxed')
    a=sub.add_parser('cell-review-intake'); a.add_argument('pdf'); a.add_argument('regions'); a.add_argument('--ticker',required=True); a.add_argument('--kind',choices=core.TYPES,required=True); a.add_argument('--currency',required=True); a.add_argument('--unit',choices=('units','thousands','millions'),required=True); a.add_argument('--source',required=True); a.add_argument('--dpi',type=int,default=180)
    a=sub.add_parser('cell-review-list'); a.add_argument('--limit',type=int,default=100)
    a=sub.add_parser('cell-review-decide'); a.add_argument('id'); a.add_argument('revision',type=int); a.add_argument('decision',choices=('accepted','rejected')); a.add_argument('--reviewer',required=True); a.add_argument('--note',required=True); a.add_argument('--confirm-original',action='store_true'); a.add_argument('--value',default=''); a.add_argument('--field',default=''); a.add_argument('--period',default=''); a.add_argument('--currency',default=''); a.add_argument('--unit',default='')
    a=sub.add_parser('cell-review-export'); a.add_argument('output')
    a=sub.add_parser('scan-folder');a.add_argument('directory');a.add_argument('--limit',type=int,default=25000);a.add_argument('--trusted-text',action='store_true',help='Only locally reviewed PDFs; text parser is not sandboxed')
    a=sub.add_parser('local-documents');a.add_argument('--output')
    a=sub.add_parser('local-review');a.add_argument('sha256');a.add_argument('ticker');a.add_argument('year',type=int);a.add_argument('kind',choices=core.TYPES);a.add_argument('frequency',choices=('annual','quarterly'));a.add_argument('decision',choices=('reviewed','rejected'));a.add_argument('--reviewer',required=True);a.add_argument('--note',required=True)
    a=sub.add_parser('import-research-cases');a.add_argument('path')
    a=sub.add_parser('research-cases');a.add_argument('--output')
    a=sub.add_parser('research-panel');a.add_argument('path');a.add_argument('destination');a.add_argument('--format',choices=('csv','json','xlsx'),required=True)
    a=sub.add_parser('batch-ratios');a.add_argument('path');a.add_argument('destination');a.add_argument('--trusted-document',action='store_true')
    args=p.parse_args(argv)
    try:
        cmd=args.command
        if cmd=='financial-models':
            from .financial_models import analyze
            with Path(args.path).open('rb') as stream:raw=stream.read(1000001)
            if len(raw)>1000000:raise ValueError('Financial model input exceeds 1 MB')
            print(json.dumps(analyze(**json.loads(raw)),ensure_ascii=False,indent=2));return 0
        if cmd=='batch-ratios':
            from . import batch
            count=batch.export(batch.from_file(args.path,args.trusted_document),args.destination)
            print(json.dumps({'rows':count,'destination':args.destination}));return 0
        if cmd in ('scan-folder','local-documents','local-review','import-research-cases','research-cases'):
            from . import collection
            with core.database(args.db) as con:
                if cmd=='scan-folder':result=collection.scan(con,args.directory,args.limit,trusted_text=args.trusted_text)
                elif cmd=='local-review':
                    collection.decide(con,args.sha256,args.ticker,args.year,args.kind,args.frequency,args.decision,args.reviewer,args.note);result={'status':args.decision}
                elif cmd=='import-research-cases':result=collection.import_cases(con,args.path)
                elif cmd=='research-cases':result=collection.research_rows(con)
                else:result=collection.local_rows(con)
            if getattr(args,'output',None):
                with Path(args.output).open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
            else:print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0
        if cmd=='research-panel':
            from . import panel
            if Path(args.path).stat().st_size>50_000_000:raise ValueError('Packet input exceeds 50 MB')
            print(json.dumps(panel.export(panel.build(json.loads(Path(args.path).read_text(encoding='utf-8-sig'))),args.destination,args.format),ensure_ascii=False));return 0
        if cmd in ('backup-workspace','restore-workspace','verify-workspace-backup'):
            from . import workspace_backup as wb
            result=wb.backup(args.source,args.destination) if cmd=='backup-workspace' else wb.restore(args.source,args.destination) if cmd=='restore-workspace' else wb.verify(args.source)
            print(json.dumps(result,ensure_ascii=False,indent=2));return 0
        if cmd=='workspace':
            from .workspace import prepare
            from .launcher import workspace_lock
            with workspace_lock(Path(args.directory).expanduser().resolve()):
                paths=prepare(args.directory,args.demo)
                if args.init_only: print(json.dumps(paths,ensure_ascii=False,indent=2))
                else: serve(paths['registry'],args.port,paths['global'],paths['review'],args.local_root)
            return 0
        if cmd=='copy-db':
            from .workspace import copy_verified
            print(json.dumps(copy_verified(args.source,args.destination,args.kind),ensure_ascii=False,indent=2));return 0
        if cmd.startswith('cell-review-'):
            from . import reviewdb
            db=args.db if args.db!='reports.sqlite' else 'cell-reviews.sqlite'
            with reviewdb.database(db) as con:
                if cmd=='cell-review-intake':
                    with Path(args.regions).open('rb') as stream: raw=stream.read(65537)
                    if len(raw)>65536:raise ValueError('Region JSON exceeds limit')
                    ctx=reviewdb.context(args.ticker,args.kind,args.currency,args.unit,args.source)
                    result=reviewdb.intake(con,args.pdf,json.loads(raw),ctx,args.dpi)
                elif cmd=='cell-review-list': result=reviewdb.list_cells(con,args.limit)
                elif cmd=='cell-review-decide': result=reviewdb.decide(con,args.id,args.revision,args.decision,args.reviewer,args.note,value=args.value,field=args.field,period=args.period,currency=args.currency,unit=args.unit,confirmed=args.confirm_original)
                else:
                    with Path(args.output).open('x',encoding='utf-8') as stream:json.dump(reviewdb.approved(con),stream,ensure_ascii=False,indent=2)
                    result={'exported':args.output}
            print(json.dumps(result,ensure_ascii=False,indent=2));return 0
        if cmd=='global-analytics-export':
            from .analytics import snapshot
            print(json.dumps(snapshot(args.db if args.db!='reports.sqlite' else 'global.sqlite',args.path,args.format),ensure_ascii=False,indent=2));return 0
        if cmd.startswith('global-'):
            # Separate database prevents writing global records into the legacy EGX registry.
            db=args.db if args.db!='reports.sqlite' else 'global.sqlite'
            with globaldb.database(db) as con:
                if cmd=='global-import':
                    if args.format=='csv': rows=globaldb.csv_rows(args.path)
                    elif args.format=='xlsx':
                        from .excel_import import rows as excel_rows
                        rows=excel_rows(args.path,trusted=args.trusted_document)
                    elif args.format=='sec-json': rows=connectors.load_sec(args.path,ticker=args.ticker,country=args.country,market=args.market)
                    elif args.format in ('sec-fsds','sec-bulk'):
                        from .bulk import fsds, companyfacts_zip
                        rows=(fsds if args.format=='sec-fsds' else companyfacts_zip)(args.path)
                    else:
                        from .xbrl import read_instance
                        from .inline import read_inline
                        rows=(read_inline if args.format=='ixbrl' else read_instance)(args.path,entity_id=args.entity_id,name=args.name,source=args.source,accession=args.accession,filed=args.filed,ticker=args.ticker,country=args.country,market=args.market)
                    result={'inserted':globaldb.ingest(con,rows)}
                elif cmd=='global-sec-resume':
                    from .resume import import_archive
                    result=import_archive(con,args.path,args.start,args.end,args.max_companies,not args.all_fields)
                elif cmd.startswith('global-snapshot-'):
                    from . import snapshot
                    if cmd=='global-snapshot-import': result=snapshot.import_snapshot(con,args.path)
                    elif cmd=='global-snapshot-search': result=snapshot.query(con,args.digest,args.cik,args.limit)
                    else: result=snapshot.quality_report(con,args.digest,args.start,args.end)
                elif cmd=='global-sec': result={'inserted':globaldb.ingest(con,connectors.companyfacts(connectors.SECConnector(args.contact).get(args.cik),ticker=args.ticker))}
                elif cmd=='global-search': result=globaldb.search(con,args.entity,args.concept,args.as_of,args.limit)
                elif cmd=='global-summary': result=globaldb.summary(con)
                elif cmd=='global-quality':
                    from .quality import annual_coverage
                    result=annual_coverage(con,args.start,args.end,args.as_of)
                elif cmd=='global-index-pdf':
                    from .docsearch import index_pdf
                    result={'indexed_chunks':index_pdf(con,args.path,args.source,args.max_pages,trusted=args.trusted_document)}
                elif cmd=='global-index-restricted-pdf':
                    from .docsearch import index_restricted_pdf
                    result={'indexed_chunks':index_restricted_pdf(con,args.path,args.source,args.max_pages,args.language,args.dpi)}
                elif cmd=='global-doc-search':
                    from .docsearch import retrieve
                    result=retrieve(con,args.question,args.limit)
                elif cmd=='global-answer':
                    from .retrieval import answer
                    result=answer(con,args.entity,args.field,args.period_end,args.as_of)
                elif cmd=='global-export': globaldb.export(con,args.path); result={'exported':args.path}
                else:
                    with Path(args.path).open('x',encoding='utf-8') as f: f.write(globaldb.render(con,args.lang,args.entity,args.concept))
                    result={'exported':args.path}
            print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
        if cmd=='secure-cells':
            from .cell_pdf import extract
            with Path(args.regions).open('rb') as stream:
                raw=stream.read(65537)
            if len(raw)>65536: raise ValueError('Region JSON exceeds limit')
            result=extract(args.path,json.loads(raw),args.dpi)
            with Path(args.output).open('x',encoding='utf-8') as f: f.write(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
            return 0
        if cmd=='secure-pdf':
            from .secure_pdf import extract
            result=extract(args.path,args.max_pages,args.dpi,args.language)
            output=json.dumps(result,ensure_ascii=False,indent=2)
            if args.output:
                with Path(args.output).open('x',encoding='utf-8') as f: f.write(output+'\n')
            else: print(output)
            return 0
        if cmd=='earnings-quality':
            from . import earnings
            if Path(args.path).stat().st_size>20_000_000: raise ValueError('Input exceeds 20 MB')
            payload=json.loads(Path(args.path).read_text(encoding='utf-8-sig'))
            if not isinstance(payload,dict) or set(payload)!={'rows','comparable'}: raise ValueError('Expected rows and comparable')
            fn=earnings.modified_jones if args.method=='modified-jones' else earnings.persistence
            print(json.dumps(fn(**payload),indent=2)); return 0
        if cmd=='valuation':
            from . import valuation
            if Path(args.path).stat().st_size>2_000_000: raise ValueError('Input exceeds 2 MB')
            data=json.loads(Path(args.path).read_text(encoding='utf-8-sig'))
            fn={'cashflows':valuation.cashflows,'wacc':valuation.wacc,'dcf':valuation.dcf,'changes':valuation.changes}[args.method]
            result=fn(data) if args.method=='cashflows' else fn(**data)
            print(json.dumps(result,indent=2)); return 0
        if cmd=='advanced-ratios':
            from .advanced import metrics
            if Path(args.path).stat().st_size>2_000_000: raise ValueError('Input exceeds 2 MB')
            print(json.dumps(metrics(json.loads(Path(args.path).read_text(encoding='utf-8-sig'))),indent=2)); return 0
        if cmd=='dashboard': serve(args.db,args.port,args.global_db,args.review_db,args.local_root); return 0
        if cmd in ('discover-web','discover-batch','download-pdf','extract-pdf','ocr-pdf','ai-triage','review-figures','ratios'):
            if cmd=='discover-web': result=network.discover(args.url)
            elif cmd=='discover-batch': result=network.discover_many(Path(args.path).read_text(encoding='utf-8-sig').splitlines())
            elif cmd=='download-pdf': result=network.download_pdf(args.url,args.destination)
            elif cmd=='extract-pdf': result=analysis.extract_pdf(args.path,args.max_pages,trusted=args.trusted_document)
            elif cmd=='ocr-pdf': result=ocr.extract(args.path,args.max_pages,args.language,args.dpi,trusted=args.trusted_document,hybrid=args.hybrid)
            elif cmd=='ai-triage':
                if Path(args.path).stat().st_size > 2_000_000: raise ValueError('Extraction JSON exceeds 2 MB')
                result=ai.triage(json.loads(Path(args.path).read_text(encoding='utf-8-sig')),args.model,args.allow_cloud)
            elif cmd=='review-figures':
                if Path(args.path).stat().st_size > 2_000_000: raise ValueError('Review JSON exceeds 2 MB')
                result=evidence.review_packet(args.pdf,json.loads(Path(args.path).read_text(encoding='utf-8-sig')),trusted=args.trusted_document)
            else: result=analysis.ratios(json.loads(Path(args.path).read_text(encoding='utf-8-sig')))
            output=json.dumps(result,ensure_ascii=False,indent=2)
            if cmd in ('extract-pdf','ocr-pdf','ai-triage','review-figures') and args.output:
                with Path(args.output).open('x',encoding='utf-8') as stream: stream.write(output+'\n')
            else: print(output)
            return 0
        if cmd in ('extract-tables','triage','compare'):
            if cmd=='extract-tables': result=tables.extract(args.path,args.max_pages,trusted=args.trusted_document)
            elif cmd=='compare':
                if Path(args.path).stat().st_size>2_000_000: raise ValueError('Input exceeds 2 MB')
                result=finance.compare(json.loads(Path(args.path).read_text(encoding='utf-8-sig')))
            else:
                if Path(args.path).stat().st_size>2_000_000: raise ValueError('Input exceeds 2 MB')
                result=local_ai.dispatch(json.loads(Path(args.path).read_text(encoding='utf-8-sig')),args.provider,args.model,args.allow_cloud,args.fallback)
            with Path(args.output).open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2)
            return 0
        if cmd=='inspect-pdf': print(json.dumps(core.inspect_pdf(args.path),indent=2)); return 0
        if cmd=='discover-html': print('\n'.join(core.discover_html(args.path,args.base_url))); return 0
        with core.database(args.db) as con:
            if cmd=='init': print('Registry initialized')
            elif cmd=='import-r22': print(json.dumps(registry.import_r22(con,args.path),ensure_ascii=False))
            elif cmd=='inventory': print(json.dumps(registry.inventory_rows(con),ensure_ascii=False))
            elif cmd=='check-report': print(json.dumps(registry.check_report(con,args.ticker,args.year,args.kind,args.url),ensure_ascii=False))
            elif cmd=='export-coverage': print(exports.export(con,args.path,args.format,args.start,args.end))
            elif cmd.startswith('import-'): print(f'Processed {core.import_csv(con,args.path,cmd[7:])} rows')
            elif cmd=='backup': core.backup_database(con,args.path)
            elif cmd=='review-history': print(json.dumps([dict(r) for r in con.execute('SELECT * FROM review_history ORDER BY id')],ensure_ascii=False,indent=2))
            elif cmd in ('exclude-slot','restore-slot'): core.set_exclusion(con,args.ticker,args.year,args.kind,getattr(args,'reason',None))
            elif cmd=='add-company': core.add_company(con,args.ticker,args.name_ar,args.name_en)
            elif cmd=='add-report': core.add_report(con,args.ticker,args.year,args.kind,args.url,args.source)
            elif cmd=='review': core.review_report(con,args.ticker,args.year,args.kind,args.url,args.status,args.note)
            elif cmd=='coverage':
                rows=core.coverage(con,args.start,args.end); counts=Counter(r['status'] for r in rows)
                print(json.dumps({'slots':len(rows),**{k:counts[k] for k in ('reviewed','candidate','missing','not_applicable')}},indent=2))
            elif cmd=='export-csv': core.export_csv(con,args.path)
            elif cmd=='export-html': core.export_html(con,args.directory,args.start,args.end)
        return 0
    except (ValueError,TypeError,KeyError,OSError,ImportError,sqlite3.Error,ArithmeticError,http.client.HTTPException) as exc:
        p.exit(2,f'Error: {exc}\n')

if __name__=='__main__': raise SystemExit(main())
