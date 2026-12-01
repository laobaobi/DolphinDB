"""Compare rebuilt thesis content and factor map with the archived deliverables."""

from collections import Counter
from itertools import zip_longest
import re

from docx import Document
from PIL import Image, ImageChops

from paths import BUILD, ROOT
from draw_thesis_factor_name_chart import OUTPUT as CHART, identifiers
from revise_thesis_financial_readings import DESTINATION as THESIS, body_images


def clean(text):
    return re.sub(r'\s+', ' ', text).strip()


def paragraphs(document):
    return [line for p in document.paragraphs if not p.style.name.upper().startswith('TOC')
            and (line := clean(p.text))]


def tables(document):
    return [[tuple(clean(cell.text) for cell in row.cells) for row in table.rows]
            for table in document.tables]


def verify():
    archived = Document(ROOT / 'artifacts' / THESIS.name)
    rebuilt = Document(THESIS)
    before, after = paragraphs(archived), paragraphs(rebuilt)
    for index, (expected, observed) in enumerate(zip_longest(before, after), 1):
        assert expected == observed, (index, expected, observed)
    assert tables(archived) == tables(rebuilt), 'Thesis tables differ'
    assert len(rebuilt.inline_shapes) == len(archived.inline_shapes) == 121
    assert Counter(p.text.split()[0] for p in rebuilt.paragraphs if p.text.startswith('表现解读')) == {'表现解读': 50}
    print(f'Thesis: {len(after)} body paragraphs and {len(rebuilt.tables)} tables match.')
    exact_images = sum(a == b for a, b in zip(body_images(archived), body_images(rebuilt), strict=True))
    print(f'Thesis: {exact_images}/121 embedded images have identical bytes.')
    with Image.open(ROOT / 'artifacts' / CHART.name) as expected, Image.open(CHART) as actual:
        assert actual.size == expected.size == (3422, 2863), 'Unexpected factor-map dimensions'
        identical = ImageChops.difference(expected.convert('RGB'), actual.convert('RGB')).getbbox() is None
    clusters = identifiers()
    assert len(clusters) == 16 and sum(map(len, clusters.values())) == 50
    print(f'Factor map: 50 factors, 16 clusters. Pixel match: {identical}.')


if __name__ == '__main__':
    verify()
