import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import ctypes.util
import pytest

from nilefinreports import secure_pdf, recognition, globaldb

FIX=Path(__file__).parent/'fixtures'
LINUX=sys.platform=='linux' and ctypes.util.find_library('seccomp') is not None

@pytest.mark.skipif(not LINUX,reason='Linux seccomp required')
def test_syscall_allowlist_enforced(tmp_path):
    secret=tmp_path/'private.txt'; secret.write_text('DO NOT READ',encoding='utf8')
    destination=tmp_path/'new.txt'
    code='''import json,os,socket,sys,ctypes
from nilefinreports.secure_pdf import restrict
private,dest=sys.argv[1:]; restrict()
results={}
for name,fn in [('read',lambda:open(private).read()),('write',lambda:open(dest,'w')),('socket',lambda:socket.socket()),('unix_socket',lambda:socket.socket(socket.AF_UNIX)),('listdir',lambda:os.listdir(os.path.dirname(private))),('exec',lambda:os.execv('/bin/true',['true'])),('fork',lambda:os.fork())]:
    try: fn(); results[name]=False
    except OSError as e: results[name]=e.errno==1
print(json.dumps(results))'''
    proc=subprocess.run([sys.executable,'-c',code,str(secret),str(destination)],capture_output=True,text=True,check=True,timeout=10)
    assert all(json.loads(proc.stdout).values()),proc.stdout
    assert not destination.exists()
    assert secret.read_text()=='DO NOT READ'

@pytest.mark.skipif(not LINUX or not shutil.which('tesseract') or not ctypes.util.find_library('tesseract'),reason='Restricted OCR requirements unavailable')
def test_secure_ocr_legacy_fixture():
    pytest.importorskip('pypdfium2'); pytest.importorskip('PIL')
    langs=subprocess.check_output(['tesseract','--list-langs'],text=True).splitlines()
    if not {'eng','ara','fas'}.issubset(langs): pytest.skip('Language packs unavailable')
    r=secure_pdf.extract(FIX/'synthetic_scan.pdf',2,250,'eng+ara')
    assert r['restricted_worker'] and r['page_methods']==['ocr','ocr']
    assert r['sha256']==hashlib.sha256((FIX/'synthetic_scan.pdf').read_bytes()).hexdigest()
    assert {(x['page'],x['field']):x['number_tokens'] for x in r['candidates']}=={
        (1,'assets'):['1,250','1,000'],(1,'liabilities'):['750'],(1,'equity'):['500'],(1,'net_income'):['120'],
        (2,'assets'):['1250'],(2,'liabilities'):['750'],(2,'equity'):['500'],(2,'net_income'):['120']}

@pytest.mark.skipif(not LINUX or not ctypes.util.find_library('tesseract'),reason='Restricted OCR requirements unavailable')
def test_secure_native_and_corrupt(tmp_path):
    pytest.importorskip('pypdfium2'); pytest.importorskip('PIL'); pytest.importorskip('reportlab')
    from reportlab.pdfgen import canvas
    path=tmp_path/'native.pdf'; c=canvas.Canvas(str(path)); c.drawString(50,750,'Total assets 1000'); c.save()
    r=secure_pdf.extract(path,1,200,'eng')
    assert r['page_methods']==['native_text'] and r['candidates'][0]['number_tokens']==['1000']
    bad=tmp_path/'bad.pdf'; bad.write_bytes(b'%PDF-1.7\nnot a valid pdf')
    with pytest.raises(ValueError,match='Restricted worker failed'): secure_pdf.extract(bad,1,200,'eng')

@pytest.mark.skipif(not LINUX,reason='Linux only')
def test_secure_invalid(tmp_path):
    p=tmp_path/'bad.pdf';p.write_bytes(b'not PDF')
    with pytest.raises(ValueError,match='Invalid PDF'): secure_pdf.extract(p)
    with pytest.raises(ValueError,match='Invalid extraction options'): secure_pdf.extract(p,0)
    with pytest.raises(ValueError,match='Invalid extraction options'): secure_pdf.extract(p,1,200,'invalid')


def test_tsv_headers_and_size():
    header='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
    row='5\t1\t1\t1\t1\t1\t10\t20\t30\t40\t99\t123\n'
    assert recognition.parse_tsv(row.encode())==recognition.parse_tsv((header+row).encode())
    assert recognition.parse_tsv(row.encode())[0][0]['bbox']==[10,20,40,60]
    with pytest.raises(ValueError): recognition.parse_tsv(b'a'*4000001)

@pytest.mark.parametrize('raw,expected',[('29 984 446 222','29984446222'),('( 23 103 562 055 )','-23103562055'),('١٬٢٣٤٫٥٠','1234.50'),('۱۲۳ ۴۵۶٫۷۵','123456.75'),('−1,250.5','-1250.5'),('1 2',None),('1,234 567',None),('2025/12/31',None),('—',None),('12,34',None),('(11 -3)',None)])
def test_numeric_cell(raw,expected):
    from nilefinreports.tables import numeric_cell
    assert numeric_cell(raw)==expected

def test_table_actual_cells(tmp_path):
    pytest.importorskip('pdfplumber');pytest.importorskip('reportlab')
    from reportlab.pdfgen import canvas
    from nilefinreports.tables import extract
    p=tmp_path/'table.pdf';c=canvas.Canvas(str(p))
    for x in (50,220,390): c.line(x,650,x,720)
    for y in (650,685,720): c.line(50,y,390,y)
    c.drawString(55,700,'Net sales');c.drawString(225,700,'29 984 446 222')
    c.drawString(55,665,'Cost of sales');c.drawString(225,665,'(23 103 562 055)');c.save()
    r=extract(p,trusted=True); cells=r['pages'][0]['tables'][0]['numeric_cells']
    assert {(x['row'],x['column'],x['value']) for x in cells}=={(0,1,'29984446222'),(1,1,'-23103562055')}
    assert all(x['status']=='candidate' and len(x['bbox'])==4 for x in cells)


def test_dated_sample_asof(tmp_path):
    from nilefinreports.retrieval import answer
    path=Path(__file__).parents[1]/'examples/global_seed_dated.csv'
    with globaldb.database(tmp_path/'global.sqlite') as c:
        assert globaldb.ingest(c,globaldb.csv_rows(path))==90
        assert c.execute('select count(*) from global_facts where filed<>\'\'').fetchone()[0]==90
        assert answer(c,'AAPL','revenue','2021-09-25','2023-11-02')['status']=='not_found'
        r=answer(c,'AAPL','revenue','2021-09-25','2023-11-03')
        assert r['evidence'][0]['value']=='365817000000'
        assert r['evidence'][0]['filed']=='2023-11-03'
