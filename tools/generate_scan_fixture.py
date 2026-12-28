"""Copy historical independently generated bilingual synthetic fixture, or generate a fresh Latin fixture."""
import argparse
from pathlib import Path
from shutil import copyfile
from nilefinreports.raster import Raster
from nilefinreports.pdfwriter import raster_pdf
from fixture_raster import text

p=argparse.ArgumentParser()
p.add_argument('font',nargs='?',help='Optional locally installed font for a fresh Latin-only fixture')
p.add_argument('--output',default='synthetic_scan.pdf')
a=p.parse_args()
destination=Path(a.output)
destination.parent.mkdir(parents=True,exist_ok=True)
if destination.exists():raise SystemExit('Destination exists; refusing to overwrite')
if a.font is None:
    source=Path(__file__).resolve().parents[1]/'tests/fixtures/synthetic_scan.pdf'
    copyfile(source,destination)
else:
    image=Raster.new('RGB',(1700,800),'white')
    for i,line in enumerate(['Total assets 1,250 1,000','Total liabilities 750','Total equity 500','Net profit 120']):
        text(image,(100,100+i*130),line,size=50,font_path=a.font)
    raster_pdf(destination,[image],resolution=150)
