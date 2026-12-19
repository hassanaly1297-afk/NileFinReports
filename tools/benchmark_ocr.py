"""Regression on legacy synthetic scan; separate non-tuned synthetic stress cases."""
import json,tempfile
from pathlib import Path
from nilefinreports import ocr
from PIL import Image,ImageDraw,ImageFont,ImageFilter
ROOT=Path(__file__).resolve().parents[1]
(ROOT/'qa').mkdir(exist_ok=True)
legacy=[(1,'assets',['1,250','1,000']),(1,'liabilities',['750']),(1,'equity',['500']),(1,'net_income',['120']),(2,'assets',['1250']),(2,'liabilities',['750']),(2,'equity',['500']),(2,'net_income',['120'])]
def score(result,expected):
    rows=[]
    for page,field,tokens in expected:
        observed=[r['number_tokens'] for r in result['candidates'] if r['page']==page and r['field']==field]
        rows.append({'page':page,'field':field,'expected':tokens,'observed':observed,'exact':observed==[tokens]})
    return {'rows':rows,'exact_rows':sum(r['exact'] for r in rows),'total_rows':len(rows),'sha256':result['sha256']}
result=ocr.extract(ROOT/'tests/fixtures/synthetic_scan.pdf',2,'eng+ara',250,trusted=True)
report={'legacy_synthetic_tuned':score(result,legacy),'real_pdf_ocr':{'tested':0,'reason':'PDF bytes could not be downloaded in local execution environment; web cover inspection is not OCR validation.'}}
font_path=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
if font_path.exists():
    font=ImageFont.truetype(str(font_path),42); images=[]; expected=[]
    sets=[(['Total assets 83,219.50','Total liabilities (4,875)','Total equity 78,344.50','Net profit −920.25'],'ltr',[['83,219.50'],['(4,875)'],['78,344.50'],['−920.25']]),(['إجمالي الأصول ٩٨٧٦','إجمالي الالتزامات ٣٢١٠','إجمالي حقوق الملكية ٦٦٦٦','صافي الربح ٤٥٦'],'rtl',[['9876'],['3210'],['6666'],['456']]),(['إجمالي الأصول ۹۸۷۶','إجمالي الالتزامات ۳۲۱۰','إجمالي حقوق الملكية ۶۶۶۶','صافي الربح ۴۵۶'],'rtl',[['9876'],['3210'],['6666'],['456']])]
    for i,(lines,di,values) in enumerate(sets,1):
        im=Image.new('RGB',(1700,800),(238,238,238));draw=ImageDraw.Draw(im)
        for j,line in enumerate(lines):draw.text((100 if di=='ltr' else 1600,100+j*130),line,font=font,fill=(35,35,35),direction=di,anchor='la' if di=='ltr' else 'ra')
        if i==3: im=im.filter(ImageFilter.GaussianBlur(0.7))
        images.append(im)
        expected.extend((i,f,v) for f,v in zip(['assets','liabilities','equity','net_income'],values))
    out=ROOT/'tests/fixtures/stress_scan.pdf';images[0].save(out,'PDF',resolution=150,save_all=True,append_images=images[1:])
    report['separate_synthetic_stress']=score(ocr.extract(out,3,'eng+ara',250,trusted=True),expected)
    for im in images:im.close()
(ROOT/'qa/ocr-accuracy-v2.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print({k:(v.get('exact_rows'),v.get('total_rows')) for k,v in report.items()})
