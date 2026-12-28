"""CVE-2026-137940: remove the vulnerable dependency, not its audit finding."""
import hashlib
import io
from pathlib import Path
import tomllib

import numpy as np
import pytest

from nilefinreports.raster import Raster, bounded_scale
from nilefinreports.pdfwriter import Canvas


def test_all_supported_source_extras_are_pillow_free():
    root=Path(__file__).resolve().parents[1]
    metadata=tomllib.loads((root/'pyproject.toml').read_text())['project']
    names=['pillow','pdfplumber','reportlab']
    dependencies=metadata['dependencies']+sum(metadata['optional-dependencies'].values(),[])
    assert not any(any(req.lower().startswith(name) for name in names) for req in dependencies)
    assert 'pypdfium2>=5.16.1,<6' in metadata['optional-dependencies']['pdf']
    assert 'numpy>=1.26,<3' in metadata['optional-dependencies']['ocr']


def test_raster_transform_uses_uint8_and_bounds(tmp_path):
    pixels=np.array([[[255,0,0],[0,255,0]],[[0,0,255],[255,255,255]]],dtype=np.uint8)
    image=Raster(pixels)
    assert image.gray().pixels.tolist()==[[76,150],[29,255]]
    assert image.rotate90(1).pixels.tolist()==np.rot90(pixels).tolist()
    assert image.crop([0,0,1,1]).size==(1,1)
    assert image.expand(2).size==(6,6)
    assert image.resize((3,3)).size==(3,3)
    target=tmp_path/'raster.ppm';image.save_pnm(target)
    assert target.read_bytes()==b'P6\n2 2\n255\n'+pixels.tobytes()
    with pytest.raises(ValueError,match='pixel budget'):Raster.new('L',(10000,10000))
    with pytest.raises(ValueError,match='uint8'):Raster(np.zeros((2,2),dtype=np.int32))
    with pytest.raises(ValueError,match='Crop'):image.crop([-1,0,2,2])
    with pytest.raises(ValueError,match='pixel budget'):bounded_scale(10000,10000,1)


def test_rounding_safe_border_pixel_budget():
    # 1920x1080 at 200 dpi: exact area 16M but PDFium ceils to 16,002,000.
    import math
    scale=bounded_scale(1920,1080,200/72)
    assert math.ceil(1920*scale)*math.ceil(1080*scale)<=16_000_000
    assert scale>.999*(200/72)


def test_pdf_export_escaped_literal_and_valid_page_objects():
    from pypdf import PdfReader
    dest=io.BytesIO()
    c=Canvas(dest);c.setTitle('Report (safe)')
    text='literal ) Tj ET /S /JavaScript ('
    c.drawString(50,750,text)
    c.line(20,25,100,25);c.showPage()
    c.drawString(50,750,'Next page');c.save()
    doc=PdfReader(dest)
    assert len(doc.pages)==2
    assert text in doc.pages[0].extract_text()
    assert doc.pages[1].extract_text().strip()=='Next page'
    assert '/OpenAction' not in doc.trailer['/Root']


@pytest.mark.parametrize('name,digest',[
    ('independent_cell_scan.pdf','6b1d60d3460bbc41703570692fea912c9f2a7b1fc4bd7ef1e6650ae77662549d'),
    ('independent_digit_scan.pdf','ae4ff5163370fd9e76ed5f52dbf764307fe2c38abcafc2bd59b69f5fb1178121'),
    ('independent_english_scan.pdf','c7798a8d2f9bc073bb74b5ce9eb2f7dbca448c135094a06946fc91e3e6a80b79'),
])
def test_independent_fixture_hashes(name,digest):
    p=Path(__file__).with_name('fixtures')/name
    assert hashlib.sha256(p.read_bytes()).hexdigest()==digest


def test_bitmap_pixel_budget_checked_before_native_pixel_view():
    class Oversized:
        width=10000;height=10000
        def to_numpy(self):pytest.fail('Must validate dimensions first')
    with pytest.raises(ValueError,match='pixel budget'):Raster.from_bitmap(Oversized())


def test_incomplete_restricted_worker_response_is_rejected():
    from nilefinreports.secure_pdf import validate_response
    response={'restricted_worker':True,'sha256':'a'*64,'total_pages':2,'pages_processed':1,'page_texts':[''], 'page_methods':['ocr'],'candidates':[]}
    with pytest.raises(ValueError,match='page count'):validate_response(response,'a'*64,2)
