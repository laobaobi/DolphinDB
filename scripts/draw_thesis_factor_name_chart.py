from paths import BUILD, DATA, FONT_DIR

import csv
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from thesis_factors import CLUSTERS, FACTORS


OUTPUT = BUILD / '50因子簇_原名与论文名.png'
ORIGINAL_LABELS = {
    'F02': '大单方向波动',
    'F12': '首小时方向波动',
    'long_sell': '长卖单占比',
    'cx_count_per_active_minute': '每活跃分钟撤单笔数',
    'njy_003': '引入主动买卖特征的改进大单因子',
    'njy_004': '原始改进大单因子对主动方向因子的回归残差',
    'lc_020': '2.0 β=0.1',
    'lc_011': '3.0 分钟增强',
    'lc_014': '分钟增强与耐心成交两项合成',
    'lc_013': '3.0 委托冲击',
    'gj_cash_imb_mean': '十档卖金额减买金额 · 均值',
    'gj_ask_cash_ir': '十档卖金额 · IR',
    'gj_depth_k_ir': '二十档委托量的峰度 · IR',
    'gj_depth_s_kurt': '二十档委托量的偏度 · 峰度',
    'gj_anchor_corr': '买卖十档均价各自相对一档比值的相关性',
    'gj_below_bid': '最新价低于买一的比例',
    'gj_ask_beta_ratio_corr': '十档卖斜率和总委买卖量比相关性',
    'gj_bid_beta_mid_corr': '十档买斜率和中间价相关性',
    'gj_bid_beta_imb_corr': '十档买斜率和十档金额不平衡比例相关性',
    'gj_ask_r2_skew': '十档卖回归 R² · 偏度',
    'alt_ask_ratio': '反向卖斜率与总委买卖量比',
    'alt_bid_mid': '反向买斜率与中间价',
    'alt_ask_last': '反向卖斜率与最新成交价',
}

PAGE = '#f1f4f6'
INK = '#172632'
MUTED = '#4c6170'
ACCENT = '#17695f'
RULE = '#b3c6c7'
MARGIN, GAP, COLUMN = 70, 42, 1620
NAME_WIDTH = 1175
WIDTH = 2 * MARGIN + GAP + 2 * COLUMN


def font(name, size):
    return ImageFont.truetype(str(FONT_DIR / name), size)


TITLE = font('msyhbd.ttc', 58)
SUBTITLE = font('msyh.ttc', 30)
CLUSTER_FONT = font('msyhbd.ttc', 34)
ROOT_FONT = font('msyhbd.ttc', 29)
FACTOR_FONT = font('msyh.ttc', 29)
CODE = font('consola.ttf', 20)
SMALL = font('msyh.ttc', 25)


def read_records(path):
    with (DATA / path).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def identifiers():
    choices = read_records('level2_factor_lineage_live_20261201/50项因子指标.csv')
    archive = read_records('bzy_github_20261128/bzy/qualified_factors.csv')
    live = read_records('team_live_5day_20261201/factor_metrics.csv')
    names = {row['factor_id']: row['name'] for row in archive}
    names.update(ORIGINAL_LABELS)
    owners = {(row['factor_id'], row['parameter_id']): row['owner'] for row in live}
    assert [row['factor_id'] for row in choices] == list(FACTORS)
    clusters = list(dict.fromkeys(row['cluster_name'] for row in choices))
    assert len(clusters) == len(CLUSTERS) == 16
    result = {name: [] for name in CLUSTERS}
    for row in choices:
        factor = row['factor_id']
        title = FACTORS[factor][0]
        owner = owners.get((factor, row['parameter_id']))
        if owner is None and factor.startswith('alt_'):
            owner = 'bzy'
        assert owner in {'bzy', 'njy', 'lc'}, (factor, row['parameter_id'])
        old = names.get(factor, factor)
        cluster = CLUSTERS[clusters.index(row['cluster_name'])]
        role = row['role'] == '基础代表'
        result[cluster].append((factor, old, title, owner, role))
    assert all(sum(role for *_, role in rows) == 1 and rows[0][-1] for rows in result.values())
    assert sum(len(rows) for rows in result.values()) == 50
    return result


def wrapped_label(old, title, typeface):
    full = f'{old}（{title}）'
    if typeface.getlength(full) <= NAME_WIDTH:
        return [full]
    return [old, f'（{title}）']


def card_height(rows):
    return 88 + sum(22 + len(wrapped_label(old, title, ROOT_FONT if native else FACTOR_FONT)) * 39
                    for _, old, title, _, native in rows)


def draw_card(draw, x, y, number, name, rows):
    h = card_height(rows)
    draw.rounded_rectangle((x, y, x + COLUMN, y + h), 20, fill='white', outline='#d5dfe4', width=2)
    draw.text((x + 32, y + 20), f'3.{number}  {name}', fill=INK, font=CLUSTER_FONT)
    draw.text((x + COLUMN - 29, y + 41), f'{len(rows)} 项', anchor='rm', fill=MUTED, font=SMALL)
    draw.line((x + 32, y + 72, x + COLUMN - 32, y + 72), fill='#e5ebee', width=2)
    row_y = y + 82
    branch_x = x + 48
    if len(rows) > 1:
        rows_before_last = rows[:-1]
        last_mid = row_y + sum(
            22 + len(wrapped_label(old, title, ROOT_FONT if native else FACTOR_FONT)) * 39
            for _, old, title, _, native in rows_before_last
        ) + 26
        draw.line((branch_x, row_y + 26, branch_x, last_mid), fill=RULE, width=3)
    for factor, old, title, owner, native in rows:
        typeface = ROOT_FONT if native else FACTOR_FONT
        lines = wrapped_label(old, title, typeface)
        line_y = row_y + 25
        if native:
            draw.ellipse((branch_x - 7, line_y - 7, branch_x + 7, line_y + 7), fill=ACCENT)
        else:
            draw.line((branch_x, line_y, branch_x + 24, line_y), fill=RULE, width=3)
            draw.ellipse((branch_x + 23, line_y - 3, branch_x + 29, line_y + 3), fill=ACCENT)
        label_x = x + (70 if native else 90)
        for offset, line in enumerate(lines):
            draw.text((label_x, row_y + 5 + 39 * offset), line, font=typeface, fill=ACCENT if native else INK)
        code = owner.upper() if old == factor else f'{owner.upper()}  {factor}'
        assert CODE.getlength(code) <= COLUMN - 1220, code
        draw.text((x + COLUMN - 35, line_y + 1), code, anchor='rm', font=CODE, fill=MUTED)
        row_y += 22 + len(lines) * 39
    return h


def main():
    clusters = list(identifiers().items())
    heights = [card_height(rows) + 21 for _, rows in clusters]
    columns_end = min(range(1, len(clusters)), key=lambda index: abs(sum(heights[:index]) - sum(heights[index:])))
    total_height = 269 + max(sum(heights[:columns_end]), sum(heights[columns_end:])) + 88
    image = Image.new('RGB', (WIDTH, total_height), PAGE)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, WIDTH, 12), fill=ACCENT)
    draw.text((MARGIN, 48), '沪深 A 股 Level 2 交易行为 · 50 项因子谱系', font=TITLE, fill=INK)
    draw.text((MARGIN, 132), '16 个因子簇，按论文第 3 章排列 · 16 个原生因子 / 34 个改造因子', font=SUBTITLE, fill=MUTED)
    draw.ellipse((MARGIN + 2, 202, MARGIN + 18, 218), fill=ACCENT)
    draw.text((MARGIN + 33, 187), '原生因子', font=SMALL, fill=ACCENT)
    draw.line((MARGIN + 185, 210, MARGIN + 219, 210), fill=RULE, width=3)
    draw.ellipse((MARGIN + 216, 207, MARGIN + 222, 213), fill=ACCENT)
    draw.text((MARGIN + 236, 187), '改造因子', font=SMALL, fill=MUTED)
    draw.text((WIDTH - MARGIN, 211), '原名（论文名）  ·  成员与数据库编号', anchor='rm', font=SMALL, fill=MUTED)
    owner_counts = Counter(row[3] for _, rows in clusters for row in rows)
    assert owner_counts == {'bzy': 39, 'njy': 7, 'lc': 4}
    for start, end, x in [(0, columns_end, MARGIN), (columns_end, len(clusters), MARGIN + COLUMN + GAP)]:
        y = 247
        for number in range(start, end):
            name, rows = clusters[number]
            y += draw_card(draw, x, y, number + 1, name, rows) + 21
    note = '原中文名未查到的条目以原数据库编号列示。BZY 39 项 · NJY 7 项 · LC 4 项。'
    draw.text((MARGIN, total_height - 68), note, font=SMALL, fill=MUTED)
    image.save(OUTPUT, dpi=(240, 240), optimize=True)
    print(f'{len(clusters)} clusters, {sum(owner_counts.values())} factors, {image.width} × {image.height} px')


if __name__ == '__main__':
    main()
