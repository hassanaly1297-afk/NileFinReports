import json
from pathlib import Path
import pytest
from nilefinreports import core, workspace, workspace_backup, report_library, collection
from nilefinreports.launcher import workspace_lock

PDF=b'%PDF-1.4\nexample\n%%EOF\n'

def test_whole_workspace_restore_and_rebase(tmp_path):
    src=tmp_path/'بحث'; workspace.prepare(src)
    (src/'launcher.json').write_text(json.dumps({'report_folder':str(tmp_path),'theme':'light'}))
    with core.database(src/'reports.sqlite') as con:
        core.add_company(con,'ABC','شركة','Example')
        root=report_library.managed_root(src/'reports.sqlite')
        digest=report_library.import_pdf(con,root,'ABC 2024 consolidated annual.pdf',PDF)
        collection.decide(con,digest,'ABC',2024,'consolidated','annual','reviewed','Reviewer','Original checked')
        con.execute('CREATE TABLE report_folders(root TEXT PRIMARY KEY,added_at TEXT)')
        con.execute('INSERT INTO report_folders VALUES (?,?)',(str(tmp_path),'today'))
    snap=tmp_path/'backup'; target=tmp_path/'restored'
    assert workspace_backup.backup(src,snap)['integrity']=='ok'
    assert workspace_backup.verify(snap)['files']
    assert workspace_backup.restore(snap,target)['integrity']=='ok'
    with core.database(target/'reports.sqlite') as con:
        got=collection.local_rows(con)[0]
        assert got['status']=='reviewed' and got['sha256']==digest and got['root']==str(target/'imported-reports')
        assert collection.fetch_local(con,digest,target/'imported-reports')==PDF
        assert con.execute('SELECT COUNT(*) FROM report_folders').fetchone()[0]==0
    assert json.loads((target/'launcher.json').read_text())=={'theme':'light'}
    assert collection.open_bytes(next((src/'imported-reports').rglob('*.pdf')))[0]==digest
    with pytest.raises(ValueError):workspace_backup.restore(snap,target)


def test_corruption_and_manifest_tampering_do_not_create_destination(tmp_path):
    src=tmp_path/'source';workspace.prepare(src)
    snap=tmp_path/'backup';workspace_backup.backup(src,snap)
    with (snap/'global.sqlite').open('ab') as out:out.write(b'bad')
    with pytest.raises(ValueError,match='fingerprint'):workspace_backup.restore(snap,tmp_path/'failed')
    assert not (tmp_path/'failed').exists()
    manifest=snap/workspace_backup.MANIFEST;obj=json.loads(manifest.read_text())
    obj['files']['../outside']={'bytes':1,'sha256':'a'*64};manifest.write_text(json.dumps(obj))
    with pytest.raises(ValueError):workspace_backup.verify(snap)


def test_offline_lock_and_destination_inside_source(tmp_path):
    src=tmp_path/'source';workspace.prepare(src)
    with workspace_lock(src):
        with pytest.raises(ValueError,match='already open'):workspace_backup.backup(src,tmp_path/'backup')
    with pytest.raises(ValueError):workspace_backup.backup(src,src/'backup')
    assert not (tmp_path/'backup').exists()
