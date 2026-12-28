"""Isolated migration acceptance, running actual historical code first.

Usage: python tools/migration_acceptance.py OLD_SOURCE NEW_SOURCE
This only uses synthetic review fixtures; never the live user workspace.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

def run_source(source,code,*args):
    env={**os.environ,'PYTHONPATH':str(Path(source).resolve()/'src')}
    return json.loads(subprocess.check_output([sys.executable,'-c',code,*map(str,args)],env=env,cwd=source,text=True))

SEED="""
import json,sys,hashlib
from pathlib import Path
from nilefinreports import __version__,workspace,core,collection,research_ui,globaldb,reviewdb
root=Path(sys.argv[1]); docs=Path(sys.argv[2]);docs.mkdir()
paths=workspace.prepare(root)
pdf=docs/'ABC 2024 consolidated annual.pdf';pdf.write_bytes(b'%PDF-1.4\\nsynthetic migration test\\n%%EOF\\n')
with core.database(paths['registry']) as con:
    core.add_company(con,'ABC','شركة','Example')
    collection.scan(con,docs)
    digest=collection.local_rows(con)[0]['sha256']
    collection.decide(con,digest,'ABC',2024,'consolidated','annual','reviewed','Test','Synthetic fixture manual review')
    research_ui.schema(con)
    research_ui.save_value(con,digest,'revenue','800','EGP','millions',1,'Test','Synthetic fixture input',True)
(root/'launcher.json').write_text(json.dumps({'report_folder':str(docs),'theme':'light'}))
print(json.dumps({'version':__version__,'digest':digest,'pdf_hash':hashlib.sha256(pdf.read_bytes()).hexdigest()}))
"""
MIGRATE="""
import json,sys,hashlib
from pathlib import Path
from nilefinreports import __version__,workspace,workspace_backup,core,collection,research_ui
root,docs,backup,restored=map(Path,sys.argv[1:5])
before=workspace_backup.backup(root,backup)
paths=workspace.prepare(root)
with core.database(paths['registry']) as con:
    packets=research_ui.packets(con); fields=[r[1] for r in con.execute('PRAGMA table_info(report_extractions)')]
    assert len(packets)==1 and packets[0]['figures']['revenue']['value']=='800'
    assert len(collection.local_rows(con))==1 and 'start_page' in fields
workspace_backup.restore(backup,restored)
with core.database(restored/'reports.sqlite') as con:
    assert research_ui.packets(con)==packets
    assert collection.local_rows(con)[0]['status']=='reviewed'
    digest=collection.local_rows(con)[0]['sha256']
    original=collection.fetch_local(con,digest,docs)
    assert hashlib.sha256(original).hexdigest()==digest
assert json.loads((restored/'launcher.json').read_text())['theme']=='light'
assert 'report_folder' not in json.loads((restored/'launcher.json').read_text())
print(json.dumps({'version':__version__,'approved_values_preserved':True,'original_pdf_preserved':True,'schema_migration':True,'backup_restore':True,'external_folder_reauthorization':True,'backup_files':before['files']}))
"""

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('old_source');p.add_argument('new_source');a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='nilefin-migration-') as directory:
        tmp=Path(directory);root=tmp/'workspace';docs=tmp/'external';backup=tmp/'backup';restored=tmp/'restored'
        old=run_source(a.old_source,SEED,root,docs)
        new=run_source(a.new_source,MIGRATE,root,docs,backup,restored)
        print(json.dumps({'old':old,'new':new},indent=2))
