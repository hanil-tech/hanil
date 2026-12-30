# 개체 편집 시험용 PDF — python3 make-obj.py <폴더>  →  그림2개.pdf (글자 + 빨간 그림 + 파란 그림)
import os, sys, io
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from PIL import Image
out = sys.argv[1]
c = canvas.Canvas(os.path.join(out, '그림2개.pdf'), pagesize=(595, 842))
c.setFont('Helvetica', 14); c.drawString(72, 790, 'OBJECT EDIT TEST - text stays')
def img(col):
    b = io.BytesIO(); Image.new('RGB', (60, 40), col).save(b, 'PNG'); b.seek(0); return ImageReader(b)
c.drawImage(img((220, 30, 30)), 100, 500, width=150, height=100)
c.drawImage(img((30, 60, 220)), 350, 300, width=120, height=80)
c.showPage(); c.save()
print('ok')
