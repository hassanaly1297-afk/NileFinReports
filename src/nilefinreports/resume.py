"""Resumable SEC bulk import, with per-company atomic checkpoint.
Archive digest and selection are part of the job identity; structured facts remain candidates.
SEC recovery: invalid company records are quarantined; no identity is guessed.
"""
import hashlib
import json
import os
import re
import stat
import zipfile
from decimal import Decimal
from pathlib import Path
from . import bulk, connectors, globaldb
from .quality import ANNUAL, MAP


def import_archive(con,path,start=2021,end=2025,max_companies=100,core_only=True):
    if type(start) is not int or type(end) is not int or not 1900<=start<=end<=2100:raise ValueError('Invalid years')
    if type(max_companies) is not int or not 1<=max_companies<=50000 or type(core_only) is not bool:raise ValueError('Invalid import batch')
    p=Path(path)
    if p.is_symlink() or not p.is_file():raise ValueError('Use a regular local ZIP file')
    # Hash the actual open archive. The user must not edit it during import.
    with p.open('rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size>bulk.MAX_COMPANYFACTS_STORED:raise ValueError('Archive exceeds stored limit')
        h=hashlib.sha256()
        for block in iter(lambda:stream.read(2**20),b''):h.update(block)
        digest=h.hexdigest();stream.seek(0)
        job=hashlib.sha256(f'{digest}:{start}:{end}:{core_only}:v1'.encode()).hexdigest()
        try: z=zipfile.ZipFile(stream)
        except zipfile.BadZipFile as exc:raise ValueError('Invalid ZIP archive') from exc
        with z:
            bulk._check(z,max_total=bulk.MAX_COMPANYFACTS_EXPANDED,max_members=bulk.MAX_COMPANYFACTS_MEMBERS,max_member=bulk.MAX_COMPANYFACTS_MEMBER)
            members=sorted(n for n in z.namelist() if re.fullmatch(r'(?:companyfacts/)?CIK\d{10}\.json',n))
            if not members:raise ValueError('No SEC company facts members')
            if len({Path(n).stem for n in members})!=len(members):raise ValueError('Duplicate CIK members')
            con.execute('''CREATE TABLE IF NOT EXISTS sec_import_jobs(job_id TEXT PRIMARY KEY,digest TEXT NOT NULL,start_year INTEGER NOT NULL,end_year INTEGER NOT NULL,core_only INTEGER NOT NULL,total INTEGER NOT NULL)''')
            con.execute('''CREATE TABLE IF NOT EXISTS sec_import_checkpoints(job_id TEXT NOT NULL REFERENCES sec_import_jobs(job_id),member TEXT NOT NULL,selected INTEGER NOT NULL,inserted INTEGER NOT NULL,PRIMARY KEY(job_id,member))''')
            con.execute('''CREATE TABLE IF NOT EXISTS sec_import_skips(job_id TEXT NOT NULL,member TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(job_id,member),FOREIGN KEY(job_id,member) REFERENCES sec_import_checkpoints(job_id,member))''')
            con.execute('INSERT OR IGNORE INTO sec_import_jobs VALUES (?,?,?,?,?,?)',(job,digest,start,end,int(core_only),len(members)));con.commit()
            def unchanged():
                now=os.fstat(stream.fileno());return (before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(now.st_size,now.st_mtime_ns,now.st_ctime_ns)
            done=selected=inserted=skipped=0
            skipped_members=[]
            for member in members:
                if con.execute('SELECT 1 FROM sec_import_checkpoints WHERE job_id=? AND member=?',(job,member)).fetchone():continue
                if done>=max_companies:break
                if not unchanged():raise ValueError('Archive modified during import; stop and verify it')
                try:
                    with z.open(member) as f:obj=json.load(f,parse_float=Decimal)
                except (ValueError,zipfile.BadZipFile) as exc:
                    raise ValueError('Invalid SEC JSON or ZIP member: '+member) from exc
                expected=Path(member).stem[3:]
                skip_reason=None
                if not isinstance(obj,dict):
                    skip_reason='invalid_company_object'
                else:
                    raw_cik=str(obj.get('cik',''))
                    if not re.fullmatch(r'[0-9]{1,10}',raw_cik):
                        skip_reason='invalid_cik: expected='+expected
                    elif raw_cik.zfill(10)!=expected:
                        skip_reason='cik_mismatch: expected='+expected+'; actual='+raw_cik.zfill(10)
                    elif not isinstance(obj.get('facts'),dict):
                        skip_reason='invalid_facts_object'
                    else:
                        name=obj.get('entityName')
                        if name is None or isinstance(name,str) and not name.strip():
                            skip_reason='missing_entity_name'
                        elif not isinstance(name,str):
                            skip_reason='invalid_entity_name_type'
                count=0
                def chosen():
                    nonlocal count
                    for row in connectors.companyfacts(obj):
                        if not f'{start:04d}-01-01'<=row['end']<=f'{end:04d}-12-31' or row['form'] not in ANNUAL:continue
                        if core_only and (row['concept'] not in MAP or row['taxonomy'] not in ('us-gaap','ifrs-full')):continue
                        count+=1;yield row
                # Recheck under write lock to prevent two concurrent import jobs claiming a company twice.
                con.execute('BEGIN IMMEDIATE')
                try:
                    if con.execute('SELECT 1 FROM sec_import_checkpoints WHERE job_id=? AND member=?',(job,member)).fetchone():
                        con.rollback();continue
                    new=0
                    if not skip_reason:
                        try:
                            new=globaldb.ingest(con,chosen())
                        except (ValueError,KeyError,TypeError,AttributeError) as exc:
                            # ingest rolls back its entire savepoint, including entity rows.
                            # Database/I/O/ZIP failures are deliberately NOT caught here.
                            skip_reason='fact_validation_error: '+type(exc).__name__+': '+str(exc).replace('\n',' ').replace('\r',' ')[:240]
                            count=0
                    if not unchanged():raise ValueError('Archive modified during import; stop and verify it')
                    con.execute('INSERT INTO sec_import_checkpoints VALUES (?,?,?,?)',(job,member,count,new))
                    if skip_reason:
                        con.execute('INSERT INTO sec_import_skips VALUES (?,?,?)',(job,member,skip_reason))
                    con.commit()
                except (ValueError,KeyError,TypeError,AttributeError) as exc:
                    con.rollback();raise ValueError(f'SEC member {member}: {exc}') from exc
                except BaseException:
                    con.rollback();raise
                done+=1;selected+=count;inserted+=new
                if skip_reason:
                    skipped+=1;skipped_members.append({'member':member,'reason':skip_reason})
            finished,total_selected,total_inserted=con.execute('SELECT count(*),coalesce(sum(selected),0),coalesce(sum(inserted),0) FROM sec_import_checkpoints WHERE job_id=?',(job,)).fetchone()
            total_skipped=con.execute('SELECT count(*) FROM sec_import_skips WHERE job_id=?',(job,)).fetchone()[0]
            return dict(skipped_this_run=skipped,total_skipped=total_skipped,skipped_members_this_run=skipped_members,job_id=job,archive_sha256=digest,companies_examined_this_run=done,companies_examined=finished,archive_members=len(members),selected_this_run=selected,inserted_this_run=inserted,total_selected=total_selected,total_inserted=total_inserted,complete=finished==len(members),status='structured_candidate',warning='Examined includes quarantined members; see sec_import_skips. No mismatched CIK is imported. Review quarantined records separately. Archive member count is not complete company count. All new values require scope and original filing verification; no automatic promotion.')
