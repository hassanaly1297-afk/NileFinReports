import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest
from nilefinreports.raster import Raster
from nilefinreports import core, globaldb, reviewdb, cell_pdf


def test_registry_database_is_not_modified_by_global_commands(tmp_path):
    db=tmp_path/'registry.sqlite'
    with core.database(db):pass
    original=hashlib.sha256(db.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='separate global database'):
        with globaldb.database(db):pass
    assert hashlib.sha256(db.read_bytes()).hexdigest()==original
    with sqlite3.connect(db) as con:
        assert not con.execute("select name from sqlite_master where name='global_facts'").fetchall()


def test_mixed_registry_and_global_database_rejected(tmp_path):
    db=tmp_path/'mixed.sqlite'
    with globaldb.database(db) as c:c.execute('CREATE TABLE companies(id TEXT)')
    with pytest.raises(ValueError,match='registry or review'):
        with globaldb.database(db):pass


def test_conflict_quarantine_and_explicit_reconciliation(tmp_path):
    with reviewdb.database(tmp_path/'review.sqlite') as con:
        ctx=reviewdb.context('ABC','consolidated','EGP','units','https://example.org/report.pdf')
        for ident in ('a'*64,'b'*64,'c'*64):
            candidate={'bbox':[.1,.2,.3,.25]}
            con.execute('INSERT INTO review_cells VALUES (?,?,?,?,?,?)',(ident,ident,1,reviewdb.dump(ctx),reviewdb.dump(candidate),'{}'))
        con.commit()
        def accept(id,field,val,revision=0):
            return reviewdb.decide(con,id,revision,'accepted','Reviewer','Checked original',value=val,field=field,period='2025',currency='EGP',unit='units',confirmed=True)
        accept('a'*64,'assets','100')
        accept('b'*64,'assets','99')
        accept('c'*64,'equity','40')
        r=reviewdb.approved(con)
        assert r['withheld_count']==2 and r['conflicts'][0]['cell_ids']==['a'*64,'b'*64]
        assert [x['cell_id'] for x in r['figures']]==['c'*64]
        assert not r['point_in_time']
        # A matching number is still a duplicate attestation, not permission to double count.
        accept('b'*64,'assets','100',1)
        assert reviewdb.approved(con)['withheld_count']==2
        reviewdb.decide(con,'b'*64,2,'rejected','Reviewer','Duplicate source reconciled',confirmed=True)
        r=reviewdb.approved(con)
        assert r['withheld_count']==0 and len(r['figures'])==2
        assert len(reviewdb.get(con,'b'*64)['history'])==3


@pytest.mark.parametrize('tokens,expected', [(['(1,234.50)'],'-1234.50'),(['−123'],'-123'),(['1','234'],None),(['123X'],None),([],None),(['١٢٣٫٤٥'],'123.45'),(['1,23'],None)])
def test_english_cell_strict_grammar(tokens,expected):
    class Engine:
        def read(self,img):
            assert img.width>40 and img.height>20
            return [[{'text':t} for t in tokens]]
    with Raster.new('RGB',(40,20),'white') as image:
        assert cell_pdf.english_cell(Engine(),image)==expected


def test_external_source_command_ignores_wrong_pythonpath(tmp_path):
    root=Path(__file__).resolve().parents[1]
    spec=importlib.util.spec_from_file_location('completion',root/'tools/external_completion.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    fake=tmp_path/'nilefinreports';fake.mkdir();(fake/'__init__.py').write_text('raise RuntimeError("wrong package")')
    env={**os.environ,'PYTHONPATH':str(tmp_path)}
    r=subprocess.run(m.source_command(root,'--version'),cwd=tmp_path,env=env,capture_output=True,text=True,check=True)
    from nilefinreports import __version__
    assert r.stdout.strip()==__version__
    assert len(m.source_identity(root))==64
