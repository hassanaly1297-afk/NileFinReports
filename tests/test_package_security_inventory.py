import hashlib
import importlib.util
from pathlib import Path
from zipfile import ZipFile

import pytest

spec=importlib.util.spec_from_file_location('package_security_inventory',Path(__file__).resolve().parents[1]/'tools'/'package_security_inventory.py')
inventory=importlib.util.module_from_spec(spec);spec.loader.exec_module(inventory)


def fixture(tmp_path, paths, manifest=None):
    archive=tmp_path/'candidate.zip'
    if manifest is None:
        manifest=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in paths.items())
    with ZipFile(archive,'w') as z:
        for name,data in paths.items(): z.writestr(name,data)
        z.writestr('SHA256SUMS.txt',manifest)
    return archive


def test_package_inventory_verifies_exact_hash_and_binary_format(tmp_path):
    blob=b'\x7fELF'+b'controlled fixture'
    a=fixture(tmp_path,{'runtime/NileFinReports':blob,'START FOR LINUX.sh':b'echo example'})
    result=inventory.inspect(a)
    assert result['archive_sha256']==hashlib.sha256(a.read_bytes()).hexdigest()
    assert result['files_verified']==2
    assert result['native_files']==[{'path':'runtime/NileFinReports','format':'ELF','bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()}]
    assert result['native_vulnerability_scan'].startswith('NOT_VERIFIED')


@pytest.mark.parametrize('path',['runtime/_internal/PIL/_imaging.so','runtime/pillow-13.0.0.dist-info/METADATA','runtime/_internal/Pillow.libs/native.so','runtime/_internal/reportlab/pdfbase.py','runtime/_internal/pdfplumber/a.py'])
def test_removed_components_not_hidden_in_archive(tmp_path,path):
    a=fixture(tmp_path,{'runtime/NileFinReports':b'\x7fELFx',path:b'stale'})
    with pytest.raises(ValueError,match='Removed Pillow'):inventory.inspect(a)


@pytest.mark.parametrize('path',['../escape','runtime/../../escape','runtime/..\\escape','/etc/hosts','C:/file','runtime/no.'])
def test_unsafe_archive_names_rejected(tmp_path,path):
    a=fixture(tmp_path,{'runtime/NileFinReports':b'\x7fELFx',path:b'unsafe'})
    with pytest.raises(ValueError,match='Unsafe archive path'):inventory.inspect(a)


def test_modified_file_fails_manifest_check(tmp_path):
    a=fixture(tmp_path,{'runtime/NileFinReports':b'\x7fELFmodified'},manifest='a'*64+'  runtime/NileFinReports\n')
    with pytest.raises(ValueError,match='differs from manifest'):inventory.inspect(a)


def test_directory_entry_cannot_bypass_path_policy(tmp_path):
    a=fixture(tmp_path,{'runtime/NileFinReports':b'\x7fELFx','../escape/':b''})
    with pytest.raises(ValueError,match='directory entry'):inventory.inspect(a)
