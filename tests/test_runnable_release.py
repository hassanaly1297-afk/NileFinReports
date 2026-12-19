import csv
import sqlite3
from pathlib import Path
import pytest
from nilefinreports import core,globaldb,reviewdb,workspace
from nilefinreports.cli import main
from nilefinreports.excel_import import rows


def test_empty_and_demo_workspace(tmp_path):
    paths=workspace.prepare(tmp_path/'empty')
    with core.database(paths['registry']) as c:
        assert c.execute('SELECT count(*) FROM companies').fetchone()[0]==0
        core.add_company(c,'USER','شركة','User Company')
    with globaldb.database(paths['global']) as c: assert globaldb.summary(c)['facts']==0
    with reviewdb.database(paths['review']) as c: assert not reviewdb.list_cells(c)
    assert workspace.prepare(tmp_path/'empty')==paths
    with pytest.raises(ValueError,match='fresh'): workspace.prepare(tmp_path/'empty',True)
    with core.database(paths['registry']) as c: assert c.execute('SELECT ticker FROM companies').fetchone()[0]=='USER'
    demo=workspace.prepare(tmp_path/'demo',True)
    with globaldb.database(demo['global']) as c: assert globaldb.summary(c)['facts']==176
    with core.database(demo['registry']) as c: assert c.execute('SELECT count(*) FROM companies').fetchone()[0]==2


def test_verified_backup_restore(tmp_path):
    src=Path(workspace.prepare(tmp_path/'workspace')['registry']);backup=tmp_path/'backup.sqlite';restored=tmp_path/'restored.sqlite'
    with core.database(src) as c: core.add_company(c,'TEST','شركة','Test')
    workspace.copy_verified(src,backup,'registry');workspace.copy_verified(backup,restored,'registry')
    with core.database(restored) as c: assert c.execute('SELECT ticker FROM companies').fetchone()[0]=='TEST'
    with pytest.raises(FileExistsError): workspace.copy_verified(backup,restored,'registry')
    with pytest.raises(ValueError,match='Wrong database type'): workspace.copy_verified(backup,tmp_path/'wrong','global')
    assert not (tmp_path/'wrong').exists()
    with pytest.raises(ValueError): workspace.copy_verified(tmp_path/'absent',tmp_path/'out','registry')
    assert not (tmp_path/'absent').exists()


def test_registry_rejects_global_and_review(tmp_path):
    for name,fn in [('global',globaldb.database),('review',reviewdb.database)]:
        p=tmp_path/name
        with fn(p): pass
        before=p.read_bytes()
        with pytest.raises(ValueError,match='separate registry'):
            with core.database(p): pass
        assert p.read_bytes()==before


def test_cli_workspace_copy(tmp_path,capsys):
    assert main(['workspace',str(tmp_path/'new'),'--demo','--init-only'])==0
    assert 'global.sqlite' in capsys.readouterr().out
    assert main(['copy-db',str(tmp_path/'new/global.sqlite'),str(tmp_path/'back.sqlite'),'--kind','global'])==0
    assert 'integrity' in capsys.readouterr().out


def workbook(path,formula=False):
    from openpyxl import Workbook
    sample=Path(__file__).parents[1]/'examples/global_seed_dated.csv'
    r=next(globaldb.csv_rows(sample))
    w=Workbook();s=w.active;s.append(list(globaldb.FIELDS));s.append([r[k] for k in globaldb.FIELDS])
    if formula:
        r['value']='=1+1';s.append([r[k] for k in globaldb.FIELDS])
    w.save(path)
    return r


def test_xlsx_roundtrip(tmp_path):
    f=tmp_path/'input.xlsx';r=workbook(f)
    with pytest.raises(ValueError,match='trusted-document'): list(rows(f))
    assert list(rows(f,trusted=True))==[r]
    assert main(['--db',str(tmp_path/'global.sqlite'),'global-import',str(f),'--format','xlsx','--trusted-document'])==0
    with globaldb.database(tmp_path/'global.sqlite') as c: assert globaldb.summary(c)['facts']==1


def test_xlsx_formula_rejects_whole_import(tmp_path):
    f=tmp_path/'bad.xlsx';workbook(f,True)
    with globaldb.database(tmp_path/'global.sqlite') as c:
        with pytest.raises(ValueError,match='Formula'):
            globaldb.ingest(c,rows(f,trusted=True))
        assert globaldb.summary(c)['facts']==0


def test_export_no_overwrite(tmp_path):
    p=tmp_path/'out.csv';p.write_text('original')
    with core.database(tmp_path/'r.sqlite') as c:
        with pytest.raises(FileExistsError):core.export_csv(c,p)
    assert p.read_text()=='original'


def test_workspace_rejects_mixed_store(tmp_path):
    with globaldb.database(tmp_path/'reports.sqlite'):pass
    with pytest.raises(ValueError,match='Wrong database type'):workspace.prepare(tmp_path)
    assert not (tmp_path/'global.sqlite').exists()
