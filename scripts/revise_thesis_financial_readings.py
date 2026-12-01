from paths import BUILD, WORK

import csv
import hashlib
import re
import sys
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from statistics import mean

from docx import Document
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph

from thesis_factors import FACTORS
from thesis_financial_readings import READINGS


SOURCE = BUILD / '沪深A股Level2交易行为因子研究_公式修订版.docx'
DESTINATION = BUILD / '沪深A股Level2交易行为因子研究_金融学解读修订版.docx'
REFERENCE = (
    '[14]  ALMGREN R, CHRISS N. Optimal execution of portfolio transactions[J]. '
    'The Journal of Risk, 2001, 3(2): 5–39. https://doi.org/10.21314/JOR.2001.041.'
)


def body_images(document):
    return [
        hashlib.sha256(document.part.related_parts[image_id].blob).hexdigest()
        for image_id in document.element.xpath('.//a:blip/@r:embed')
    ]


def replace_readings(document):
    by_title = {details[0]: factor_id for factor_id, details in FACTORS.items()}
    updated = set()
    factor = None
    for paragraph in document.paragraphs:
        if paragraph.style.name == 'Heading 3':
            match = re.fullmatch(r'3\.\d+\.\d+\s+(?:原生因子|改造因子)\s+(.+)', paragraph.text.strip())
            if match:
                factor = by_title[match[1]]
        if paragraph.text.startswith('表现解读'):
            assert factor in READINGS and factor not in updated, (factor, paragraph.text)
            label, *runs = paragraph.runs
            assert label.text.rstrip() == '表现解读'
            label.text = '表现解读  '
            body = next(run for run in runs if run.text.strip())
            body.text = READINGS[factor]
            for run in runs:
                if run is not body:
                    run._element.getparent().remove(run._element)
            updated.add(factor)
    assert updated == set(READINGS) == set(FACTORS)


def add_reference(document):
    reference = next(p for p in document.paragraphs if p.text.startswith('[13]'))
    node = OxmlElement('w:p')
    if reference._p.pPr is not None:
        node.append(deepcopy(reference._p.pPr))
    reference._p.addnext(node)
    Paragraph(node, reference._parent).add_run(REFERENCE)


def validate():
    source, revised = Document(SOURCE), Document(DESTINATION)
    assert body_images(source) == body_images(revised)
    prefixes = ('五日实证', '金融学含义', '数学公式')
    assert [p.text for p in source.paragraphs if p.text.startswith(prefixes)] == [
        p.text for p in revised.paragraphs if p.text.startswith(prefixes)
    ]
    assert [p.text.removeprefix('表现解读').strip() for p in revised.paragraphs
            if p.text.startswith('表现解读')] == list(READINGS.values())
    assert sum(p.text.startswith('[14]') for p in revised.paragraphs) == 1
    print(f'{len(READINGS)} interpretations, {len(body_images(revised))} unchanged embedded images')


def main():
    if sys.argv[1:] == ['--verify']:
        validate()
        return
    spreads = defaultdict(list)
    with (WORK / 'daily.csv').open(encoding='utf-8-sig', newline='') as stream:
        for record in csv.DictReader(stream):
            spreads[record['factor_id']].append(float(record['spread']))
    for factor, reading in READINGS.items():
        spread = mean(spreads[factor]) * 10000
        assert f'{spread:.1f} 个基点' in reading, (factor, spread)
    document = Document(SOURCE)
    replace_readings(document)
    add_reference(document)
    document.save(DESTINATION)
    validate()


if __name__ == '__main__':
    main()
