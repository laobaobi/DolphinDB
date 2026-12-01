"""Rebuild the final thesis and factor map from the frozen aggregate inputs."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / 'scripts'
BUILD = ROOT / 'build'
WORK = BUILD / 'work'
sys.path.insert(0, str(SCRIPTS))


def run(command):
    subprocess.run(command, cwd=ROOT, check=True, env={**os.environ, 'PYTHONUTF8': '1'})


def script(name):
    run([sys.executable, str(SCRIPTS / f'{name}.py')])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--word', action='store_true', help='Use Microsoft Word for TOC, pagination and preview PDF.')
    parser.add_argument('--selection', action='store_true', help='Also rerun candidate selection from the frozen 73-version data.')
    args = parser.parse_args()
    for tool in ['pdflatex', 'pdftoppm', *(['powershell'] if args.word else [])]:
        if not shutil.which(tool):
            parser.error(f'{tool} is required and was not found on PATH.')
    from paths import FONT_DIR
    for font in ['msyh.ttc', 'msyhbd.ttc', 'consola.ttf']:
        if not (FONT_DIR / font).is_file():
            parser.error(f'Missing font {font} in {FONT_DIR}. Set LEVEL2_FONT_DIR if needed.')
    WORK.mkdir(parents=True, exist_ok=True)
    for path in (ROOT / 'data' / 'evaluation').glob('*.csv'):
        shutil.copyfile(path, WORK / path.name)
    shutil.copytree(ROOT / 'data' / 'omml', WORK / 'math', dirs_exist_ok=True)
    if args.selection:
        script('build_live_factor_lineage')
    script('thesis_factor_charts')
    run([sys.executable, str(SCRIPTS / 'thesis_figures.py'), '--robustness-only'])
    script('build_level2_factor_thesis')
    script('render_thesis_latex')
    script('revise_thesis_formulas')
    script('revise_thesis_financial_readings')
    script('draw_thesis_factor_name_chart')
    if args.word:
        thesis = BUILD / '沪深A股Level2交易行为因子研究_金融学解读修订版.docx'
        run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
             '-File', str(SCRIPTS / 'render_level2_thesis.ps1'),
             '-InputDocx', str(thesis), '-OutputPdf', str(BUILD / '论文排版预览.pdf'), '-CompactContents'])
    script('verify_reproduction')


if __name__ == '__main__':
    main()
