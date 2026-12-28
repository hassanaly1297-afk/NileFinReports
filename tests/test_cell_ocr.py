import ctypes.util
import glob
import hashlib
import json
import sys
from pathlib import Path
import pytest
from nilefinreports.digits import validate_regions, GlyphRecognizer
from nilefinreports import cell_pdf, bulk


def region(**changes):
    return {'page':1,'field':'assets','period':'2025','bbox':[.1,.2,.4,.25],**changes}

@pytest.mark.parametrize('value',[[],[region(page=True)],[region(page=501)],[region(field='other')],[region(period='٢٠٢٥')],[region(bbox=[0,0,1,1])],[region(bbox=[0,.2,float('nan'),.25])],[region(bbox=[.4,.2,.1,.25])],[region(),region()]])
def test_reject_unsafe_regions(value):
    with pytest.raises(ValueError):validate_regions(value)


def test_region_response_is_candidate_only():
    r=region();digest='a'*64
    row={**r,'sha256':digest,'status':'candidate','review_required':True,'glyph_candidate':'123','tesseract_candidate':'12'}
    result={'restricted_worker':True,'sha256':digest,'cells':[row]}
    assert cell_pdf.validate_result(result,[r],digest)==result
    for change in ({'status':'approved'},{'period':'2024'},{'review_required':False},{'glyph_candidate':'1e2'},{'bbox':[0,0,.1,.01]}):
        with pytest.raises(ValueError):cell_pdf.validate_result({**result,'cells':[dict(row,**change)]},[r],digest)


def test_glyph_blank_and_synthetic():
    from nilefinreports.raster import Raster
    fonts=glob.glob('/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf')
    if not fonts:pytest.skip('Local Arabic font is not installed')
    model=GlyphRecognizer()
    import pypdfium2 as pdfium
    with Raster.new('RGB',(500,64),'white') as image:
        assert model.read(image)['value'] is None
    doc=pdfium.PdfDocument(Path(__file__).with_name('fixtures')/'independent_digit_scan.pdf')
    page=doc[0];bitmap=page.render()
    try:
        result=model.read(Raster.from_bitmap(bitmap));assert result['value']=='1234567890',result
    finally:bitmap.close();page.close();doc.close()
    with Raster.new('RGB',(1801,30),'white') as image:
        with pytest.raises(ValueError,match='pixel budget'):model.read(image)


@pytest.mark.skipif(sys.platform!='linux' or not ctypes.util.find_library('seccomp') or not ctypes.util.find_library('tesseract'),reason='Linux restricted worker required')
def test_cell_pdf_real_process_and_provenance(tmp_path):
    from nilefinreports.raster import Raster
    fonts=glob.glob('/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf')
    if not fonts:pytest.skip('Local Arabic font is not installed')
    p=tmp_path/'image.pdf';reg=region(bbox=[.1,.2,.45,.3])
    p.write_bytes((Path(__file__).with_name('fixtures')/'independent_cell_scan.pdf').read_bytes())
    result=cell_pdf.extract(p,[reg],180)
    assert result['restricted_worker'] is True and result['sha256']==hashlib.sha256(p.read_bytes()).hexdigest()
    row=result['cells'][0];assert row['review_required'] and row['status']=='candidate'
    assert row['glyph_candidate']=='123456',row
    assert row['period']=='2025' and row['bbox']==reg['bbox']
    with pytest.raises(ValueError,match='Restricted cell worker failed'):cell_pdf.extract(p,[region(page=2)],180)


def test_invalid_pdf_before_worker(tmp_path):
    p=tmp_path/'bad';p.write_bytes(b'not a pdf')
    if sys.platform=='linux':
        with pytest.raises(ValueError,match='Invalid PDF'):cell_pdf.extract(p,[region()])
        with pytest.raises(ValueError,match='DPI'):cell_pdf.extract(p,[region()],1000)
    else:
        with pytest.raises(ValueError,match='Linux'):cell_pdf.extract(p,[region()])


def test_companyfacts_budget_still_rejects_unsafe_archive(tmp_path):
    import zipfile,stat
    p=tmp_path/'archive.zip'
    with zipfile.ZipFile(p,'w') as z:
        i=zipfile.ZipInfo('CIK0000000001.json');i.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(i,'target')
    with pytest.raises(ValueError,match='Unsafe archive member'):list(bulk.companyfacts_zip(p))
    assert bulk.MAX_COMPANYFACTS_EXPANDED>bulk.MAX_TOTAL
    assert bulk.MAX_COMPANYFACTS_MEMBER<bulk.MAX_MEMBER
