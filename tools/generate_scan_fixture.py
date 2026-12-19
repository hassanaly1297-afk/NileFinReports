"""Generate synthetic scanned financial lines, not real company figures."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

p=argparse.ArgumentParser()
p.add_argument('font',help='Path to an Arabic-capable font, e.g. DejaVu Sans')
p.add_argument('--output',default='tests/fixtures/synthetic_scan.pdf')
a=p.parse_args()
font=ImageFont.truetype(a.font,50)
images=[]
for lines, direction in [([ 'Total assets 1,250 1,000','Total liabilities 750','Total equity 500','Net profit 120'], 'ltr'), (['إجمالي الأصول ١٢٥٠','إجمالي الالتزامات ٧٥٠','إجمالي حقوق الملكية ٥٠٠','صافي الربح ١٢٠'], 'rtl')]:
    image=Image.new('RGB',(1700,800),'white'); draw=ImageDraw.Draw(image)
    for i,line in enumerate(lines):
        draw.text((100 if direction=='ltr' else 1600,100+i*130),line, font=font,fill='black',direction=direction,anchor='la' if direction=='ltr' else 'ra')
    images.append(image)
Path(a.output).parent.mkdir(parents=True,exist_ok=True)
images[0].save(a.output,'PDF',resolution=150,save_all=True,append_images=images[1:])
for image in images: image.close()
