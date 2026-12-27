import hashlib
import io
from pathlib import Path
import pytest
from reportlab.pdfgen import canvas
from nilefinreports import page_batches, ocr, core, collection, research_ui

def test_batched_full_501_pages_and_offset():
    calls=[]
    def worker(start,count):
        calls.append((start,count))
        return dict(sha256='digest',total_pages=501,start_page=start,pages_processed=min(count,502-start),
                    candidates=[{'page':start}] if start>100 else [])
    result=page_batches.run(worker,'digest')
    assert result['pages_processed']==501 and len(calls)==26
    assert result['candidates'][-1]['page']==501
    assert page_batches.run(worker,'digest',201,2)['pages_processed']==2

def test_incomplete_chunk_fails():
    def worker(start,count):
        return dict(sha256='digest',total_pages=55,start_page=start,pages_processed=count-1,candidates=[])
    with pytest.raises(ValueError,match='Incomplete'):
        page_batches.run(worker,'digest')

def test_actual_scanned_range_after_page_100(tmp_path):
    from PIL import Image,ImageDraw,ImageFont
    if 'eng' not in ocr.available_languages():pytest.skip('English OCR pack unavailable')
    image=Image.new('RGB',(650,170),'white')
    draw=ImageDraw.Draw(image)
    try: font=ImageFont.truetype('DejaVuSans.ttf',46)
    except OSError: font=ImageFont.load_default(size=40)
    draw.text((12,35),'Revenue 12345',font=font,fill='black')
    from reportlab.lib.utils import ImageReader
    p=tmp_path/'scan.pdf'
    c=canvas.Canvas(str(p),pagesize=(325,85))
    for _ in range(105):
        c.drawImage(ImageReader(image),0,0,width=325,height=85)
        c.showPage()
    c.save()
    result=ocr.extract(p,2,'eng',200,trusted=True,hybrid=True,start_page=104)
    assert result['total_pages']==105 and result['pages_processed']==2 and result['start_page']==104
    assert set(result['page_methods'])=={'ocr'}
    assert {r['page'] for r in result['candidates'] if '12345' in r['number_tokens']}=={104,105}
