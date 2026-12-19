import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import continue_local as c


def test_discover_exact_quarter_variants(tmp_path):
    for n in ('2026q1.zip','2026q1(1).zip','2026Q1 (2).ZIP','personal.zip','2026q2.zip','2026q1.zip.partial'):(tmp_path/n).write_bytes(b'not processed')
    assert len(c.discover([tmp_path],{'2026q1'})['2026q1'])==3


def test_discover_refuses_whole_drive(tmp_path):
    with pytest.raises(ValueError,match='entire drive'):c.discover([Path(tmp_path.anchor)],{'2026q1'})


def test_download_requires_contact(tmp_path):
    with pytest.raises(ValueError,match='contact email'):c.download('2026q1',tmp_path,'anonymous')


def test_execute_rejects_output_inside_input(tmp_path):
    with pytest.raises(ValueError,match='outside'):c.execute(tmp_path/'db',tmp_path/'plan',[tmp_path],tmp_path/'out')
