import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from benchmark_concurrent_writers import run

def test_concurrent_retry(tmp_path):
    p=tmp_path/'synthetic.sqlite'
    result=run(p,2,20)
    assert result['pass'] and result['records']==40
    with pytest.raises(FileExistsError):run(p,2,20)
