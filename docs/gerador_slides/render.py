"""Exporta o .pptx para PDF pelo PowerPoint (COM) e renderiza as páginas em PNG com pypdfium2.

Uso: python render.py <deck.pptx> <pasta de saída> [páginas, ex.: 4,5,9-12]
Precisa do PowerPoint instalado (Windows).
"""
import subprocess
import sys
from pathlib import Path

import pypdfium2 as pdfium

deck = Path(sys.argv[1]).resolve()
saida = Path(sys.argv[2]).resolve()
saida.mkdir(parents=True, exist_ok=True)
pdf = saida / (deck.stem + ".pdf")

ps = f"""
$pp = New-Object -ComObject PowerPoint.Application
$p = $pp.Presentations.Open('{deck}', $true, $false, $false)
$p.SaveAs('{pdf}', 32)
$p.Close()
$pp.Quit()
"""
subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], check=True)

paginas = None
if len(sys.argv) > 3:
    paginas = set()
    for parte in sys.argv[3].split(","):
        a, _, b = parte.partition("-")
        paginas.update(range(int(a), int(b or a) + 1))

doc = pdfium.PdfDocument(str(pdf))
for i in range(len(doc)):
    n = i + 1
    if paginas and n not in paginas:
        continue
    doc[i].render(scale=1.5).to_pil().save(saida / f"s{n:02d}.png")
print("páginas:", len(doc))
