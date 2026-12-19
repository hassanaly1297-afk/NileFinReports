import importlib.util
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('release_gate',Path(__file__).resolve().parents[1]/'tools/release_gate.py')
gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)

def make_manifest(root):
    (root/'SHA256SUMS.txt').write_text(''.join(f'{d}  {n}\n' for n,d in gate.manifest(root).items()))

def test_manifest_detects_changes_and_added_files(tmp_path):
    (tmp_path/'README.md').write_text('example');make_manifest(tmp_path)
    assert gate.verify(tmp_path)['pass']
    (tmp_path/'README.md').write_text('modified');(tmp_path/'other.txt').write_text('new')
    report=gate.verify(tmp_path)
    assert not report['pass'] and report['changed']==['README.md'] and report['unexpected']==['other.txt']
    (tmp_path/'README.md').unlink()
    assert gate.verify(tmp_path)['missing']==['README.md']

def test_manifest_rejects_duplicate(tmp_path):
    (tmp_path/'SHA256SUMS.txt').write_text(('a'*64+'  a\n')*2)
    with pytest.raises(ValueError):gate.verify(tmp_path)

def test_public_audit_refuses_private_files_and_patterns(tmp_path):
    (tmp_path/'data').mkdir();(tmp_path/'data'/'private.sqlite').write_bytes(b'data')
    (tmp_path/'config.txt').write_text('key=gh'+'p_'+'a'*36)
    assert len(gate.public_audit(tmp_path)['findings'])==2

def test_gate_rejects_output_inside_package(tmp_path):
    with pytest.raises(ValueError):gate.run(tmp_path,tmp_path/'qa',True)

def test_gate_stops_before_running_tampered_code(tmp_path):
    root=tmp_path/'package';root.mkdir();(root/'README.md').write_text('original');make_manifest(root)
    (root/'README.md').write_text('tampered')
    output=tmp_path/'out'; result=gate.run(root,output,True)
    assert not result['local_acceptance_pass'] and not result['stable_pass']
    assert not (output/'tests.txt').exists()


def test_gate_refuses_wrong_external_manifest_hash(tmp_path):
    root=tmp_path/'package';root.mkdir();(root/'README.md').write_text('original');make_manifest(root)
    result=gate.run(root,tmp_path/'out',True,'0'*64)
    assert result['checks']['manifest']['pass']
    assert not result['checks']['expected_manifest']['pass']
    assert not result['local_acceptance_pass']
    assert result['binding']['identity_authenticated'] is False
    assert not (tmp_path/'out'/'tests.txt').exists()


def test_gate_refuses_stale_evidence_directory(tmp_path):
    root=tmp_path/'package';root.mkdir();out=tmp_path/'out';out.mkdir();(out/'junit.xml').write_text('<testsuite/>')
    with pytest.raises(ValueError,match='stale evidence'):gate.run(root,out,True)
    assert gate.MIN_TESTS>=329


def test_checkpoint_reuses_only_verified_success(tmp_path,monkeypatch):
    import os,sys
    root=tmp_path/'root';root.mkdir();(root/'tests').mkdir()
    (root/'tests'/'test_sample.py').write_text('def test_sample(): assert 2+2==4\n')
    out=tmp_path/'out';out.mkdir();monkeypatch.setattr(gate,'MIN_TESTS',1)
    first=gate.test_batches(root,out,dict(os.environ),{'manifest':'abc'},30)
    assert first['pass'] and not first['batches'][0]['reused']
    second=gate.test_batches(root,out,dict(os.environ),{'manifest':'abc'},30)
    assert second['pass'] and second['batches'][0]['reused']
    (out/'test-batches'/'test_sample.log').write_text('tampered')
    third=gate.test_batches(root,out,dict(os.environ),{'manifest':'abc'},30)
    assert third['pass'] and not third['batches'][0]['reused']
    (root/'tests'/'test_sample.py').write_text('def test_sample(): assert False\n')
    fourth=gate.test_batches(root,out,dict(os.environ),{'manifest':'abc'},30)
    assert not fourth['pass'] and not fourth['batches'][0]['reused']


def test_checkpoint_timeout_does_not_reuse_old_xml(tmp_path,monkeypatch):
    import os,subprocess
    root=tmp_path/'root';root.mkdir();(root/'tests').mkdir();(root/'tests'/'test_sample.py').write_text('def test_sample(): pass\n')
    out=tmp_path/'out';out.mkdir();monkeypatch.setattr(gate,'MIN_TESTS',1)
    stage=out/'test-batches';stage.mkdir();(stage/'test_sample.xml').write_text('<testsuite><testcase name="stale"/></testsuite>')
    def timeout(*a,**kw):raise subprocess.TimeoutExpired('pytest',1)
    monkeypatch.setattr(gate.subprocess,'run',timeout)
    result=gate.test_batches(root,out,dict(os.environ),{'manifest':'abc'},1)
    assert not result['pass'] and result['cases']==0 and result['batches'][0]['exit_code']==124
