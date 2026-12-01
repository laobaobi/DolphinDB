"""Compile LaTeX in display mode and crop each equation at its native scale."""

from paths import WORK

from pathlib import Path
import re
import subprocess

from PIL import Image, ImageOps

from thesis_latex_formulas import FORMULAS


DEST = WORK/'latex_formula_revision'
DPI = 440


def render():
    DEST.mkdir(parents=True,exist_ok=True)
    source=DEST/'equations.tex'
    pages=[r'\documentclass[12pt]{article}',r'\usepackage{amsmath,amssymb}',
           r'\usepackage[paperwidth=157mm,paperheight=63mm,margin=3mm]{geometry}',
           r'\pagestyle{empty}',r'\begin{document}']
    for pos,(key,formula) in enumerate(FORMULAS.items()):
        if pos: pages.append(r'\newpage')
        pages.extend(['% '+key,r'\['+formula+r'\]'])
    pages.append(r'\end{document}')
    source.write_text('\n'.join(pages),encoding='ascii')
    result=subprocess.run(['pdflatex','-halt-on-error','-interaction=nonstopmode',source.name],
                          cwd=DEST,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=False)
    report=result.stdout.decode('utf-8',errors='replace')
    if result.returncode or re.search(r'Overfull \\hbox',report):
        raise RuntimeError(report[-5000:])
    subprocess.run(['pdftoppm','-png','-gray','-r',str(DPI),'equations.pdf','math-page'],cwd=DEST,check=True)
    shots=sorted(DEST.glob('math-page-*.png'),key=lambda p:int(p.stem.rsplit('-',1)[1]))
    assert len(shots)==len(FORMULAS),(len(shots),len(FORMULAS))
    for key,shot in zip(FORMULAS,shots,strict=True):
        with Image.open(shot) as page:
            page=page.convert('L')
            box=ImageOps.invert(page).point(lambda x: 255 if x>32 else 0).getbbox()
            assert box and box[0]>4 and box[1]>4 and box[2]<page.width-4 and box[3]<page.height-4,(key,box)
            clean=ImageOps.expand(page.crop(box),border=8,fill='white')
            assert clean.width*2.54/DPI<=14.5,key
            clean.save(DEST/f'{key}.png',optimize=True)
    print(f'{len(FORMULAS)} 组 LaTeX 公式已编译，均在版心内。')


if __name__=='__main__':
    render()
