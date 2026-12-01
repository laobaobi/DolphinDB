"""提交五日评价并导出快照研究的因子清单、覆盖与评价明细。"""

import argparse
from datetime import datetime

import numpy as np
import pandas as pd

from gtja_snapshot_research import CATALOG, DATABASE, FACTORS, HERE, TRADING_DAYS
from publish_research import open_session
from run_cancel import prices

OUT = HERE.parent / 'output' / '国泰君安快照'
COLUMNS = ['factor_id', 'category', 'name', 'paper_direction', 'expression']


def price_labels():
    panel, days = prices()
    wide = panel.set_index(['trade_date', 'security_id']).unstack('security_id').reindex(days)
    quoted = (wide['open_price'].gt(0) & wide['close_price'].gt(0)
              & wide['total_qty'].gt(0) & wide['total_amount'].gt(0))
    closing = wide['close_price'].where(quoted)
    clean = wide['pre_close'].sub(closing.shift()).abs().le(.005) & closing.gt(0)
    control = closing.div(closing.shift(5)).sub(1).where(clean.rolling(5).sum().eq(5))
    label = closing.div(wide['open_price']).sub(1).shift(-1)
    packed = pd.concat({'r5': control.stack(), 'forward_return': label.stack()}, axis=1)
    packed.index.names = ['trade_date', 'security_id']
    packed = packed.dropna(how='all').reset_index()
    following = pd.Series(days[1:], index=days[:-1])
    packed['return_date'] = packed['trade_date'].map(following).where(packed['forward_return'].notna())
    for key in ('trade_date', 'return_date'):
        dt = packed[key]
        packed[key] = dt.dt.strftime('%Y-%m-%d').astype(object).where(dt.notna(), None)
    packed['security_id'] = packed['security_id'].astype(object)
    return packed, days


def catalog_frame():
    return pd.DataFrame([(f, *entry) for f, entry in FACTORS.items()], columns=COLUMNS)


def prepare_evaluation(db):
    labels, days = price_labels()
    catalog = catalog_frame().astype(object)
    db.upload({'gjPath': DATABASE, 'gjPrices': labels, 'gjMetaUpload': catalog,
               'gjDayText': list(days.strftime('%Y-%m-%d')), 'gjTables': list(CATALOG)})
    db.run((HERE / 'gtja_snapshot_evaluation.dos').read_text(encoding='utf-8'))
    db.run('''
        gjLabels=select date(trade_date) as trade_date,symbol(security_id) as security_id,r5,
                        date(return_date) as return_date,forward_return from gjPrices
        gjMeta=select symbol(factor_id) as factor_id,symbol(category) as category,name,
                     paper_direction,expression from gjMetaUpload
        gjDays=date(gjDayText)
    ''')
    db.run('gjCreateCategories(gjPath,gjTables)')


def start_evaluation(db, prepare=True):
    if prepare:
        prepare_evaluation(db)
    tag = datetime.now().strftime('%m%d%H%M%S')
    return db.run(f'submitJob("bzy_gtja_eval_{tag}","BZY GTJA five-day evaluation",gjFinish,gjPath,gjDays,gjLabels,gjMeta)')


def summarize(daily):
    rows = []
    groups = daily.groupby(['factor_id', 'market'])
    for factor, (category, name, direction, _) in FACTORS.items():
        for scope in ('ALL', 'SH', 'SZ'):
            if (factor, scope) not in groups.groups:
                rows.append(dict(factor_id=factor, category=category, name=name, market=scope,
                                 paper_direction=direction, n_days=0, qualified=False))
                continue
            part = groups.get_group((factor, scope))
            rank_ic = part['rank_ic']
            avg = rank_ic.mean()
            std = rank_ic.std(ddof=1)
            ir = avg/std if std > 0 else np.nan
            spread = part['spread'].mean()*10000
            rows.append(dict(factor_id=factor, category=category, name=name, market=scope,
                             paper_direction=direction, n_days=len(part), n_rank_days=rank_ic.count(),
                             min_stocks=part['n_paired'].min(), n_avg=part['n_paired'].mean(),
                             rank_ic=avg, rank_ic_std=std, icir=ir, q5_q1_bp=spread,
                             n_same_sign=rank_ic.mul(np.sign(avg)).gt(0).sum(),
                             match_paper_direction=bool(avg > 0 if direction == '+' else avg < 0),
                             qualified=bool(len(part)==15 and abs(avg)>.03 and abs(ir)>.5 and avg*ir>0)))
    return pd.DataFrame(rows)


def report(db):
    db.upload({'gjPath': DATABASE})
    tables = set(db.run('getTables(database(gjPath))'))
    needed = set(CATALOG) | {'快照日值', '五日评价', '因子字典'}
    if not needed.issubset(tables):
        raise ValueError(f'缺少预期表，等待作业写入 {needed-tables}')
    metrics = db.run('select * from loadTable(gjPath,"五日评价") where factor_date between 2025.03.10:2025.03.28')
    if metrics.duplicated(['factor_date', 'factor_id', 'market']).any() or not set(metrics['factor_id']) <= FACTORS.keys():
        raise ValueError('日度评价出现重复键或不属于本项目的因子')
    raw = db.run(f'''select count(*) as stock_days,sum(n_slots) as slots,
        sum(n_full_slots) as complete_books,sum(n_cash_slots) as consecutive_cash_slots
        from loadTable(gjPath,"快照日值") where trade_date between {TRADING_DAYS} group by exchange,trade_date''')
    values = []
    for category, items in CATALOG.items():
        db.upload({'gjCategory': category})
        part = db.run('''select count(*) as stock_days from loadTable(gjPath,gjCategory)
            where factor_date between 2025.03.10:2025.03.31 group by factor_id,exchange''')
        if not set(part['factor_id']) <= {entry[0] for entry in items}:
            raise ValueError(f'{category} 表的因子与字典不匹配')
        values.append(part.assign(category=category))
    stored = pd.concat(values, ignore_index=True)
    count_meta = db.run('exec count(*) from loadTable(gjPath,"因子字典") where trade_date=2025.03.03')
    if count_meta != len(FACTORS) or raw.groupby('exchange')['trade_date'].nunique().to_dict() != {'SH': 21, 'SZ': 21}:
        raise ValueError('元数据或逐日快照覆盖不完整')

    summary = summarize(metrics)
    total = summary.loc[summary['market'].eq('ALL')]
    passing = total.loc[total['qualified']].sort_values('icir', key=abs, ascending=False)
    out = OUT / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    out.mkdir(parents=True)
    for name, frame in [('因子字典', catalog_frame()), ('评价汇总', summary), ('逐日评价', metrics),
                        ('快照覆盖', raw), ('分类表回查', stored), ('沪深合并达标', passing)]:
        frame.to_csv(out / f'{name}.csv', index=False, encoding='utf-8-sig')
    lines = [
        '# 国泰君安快照因子五日测算', '',
        '按研报表 1 建立盘口价量、买卖价差相关因子、订单不平衡相关因子和订单簿斜率相关因子四张表。'
        '每张表保存 5 日原始值、按市场去除过去 5 日收益暴露后的残差、因子编号和次日收益标签。', '',
        '沿用 QUANT 项目 21 个交易日和沪深股票池。用 2025/03/10–03/28 的收盘信号评价次日开盘到收盘收益。'
        '研报使用 20 日平滑、周度选股和多年样本，本次结果用于项目内同口径比较。', '',
        '每股将连续竞价快照对齐至 3 秒槽，同槽取最新。累计成交额仅在相邻 3 秒槽之间作差。有效十档要求对应十档价量均为正。'
        '日统计和日内相关至少用 100 个有效快照。前 5 日收益控制项排除停牌或开收盘行情无法连贯的路径。', '',
        '原文未明确的计算约定为十档均价采用挂单量加权。全部买卖价格取 `wtavg_buy_price` 和 `wtavg_sell_price`。'
        '买卖比例取 `total_buy_qty / total_sell_qty`。越出一档指同一时刻的 `last_price` 与买一卖一比较。', '',
        '斜率为十档委托股数对报价做带截距的线性回归所得系数，残差为十档回归 RMSE。'
        '快照偏度为标准化三阶中心矩，峰度为未扣 3 的四阶矩。日内 IR 指均值除以标准差。', '',
        '评价 IC 为日均逐日截面 Spearman Rank IC，ICIR 为均值除以日度 Rank IC 的样本标准差，未年化。'
        'Q5−Q1 是最高分组减最低分组的平均日收益差。数值筛选采用完整 15 日、|IC| > 0.03 和 |ICIR| > 0.5，保留因子原方向。', '',
        '| 研报类别 | 字典项数 | 沪深合并有评价 | 沪深合并达标 | 存库股票日因子值 |',
        '|---|---:|---:|---:|---:|',
    ]
    for category, items in CATALOG.items():
        subset = total.loc[total['category'].eq(category)]
        n_rows = stored.loc[stored['category'].eq(category), 'stock_days'].sum()
        lines.append(f'| {category} | {len(items)} | {subset.n_days.gt(0).sum()} | {subset.qualified.sum()} | {n_rows:,} |')
    lines.extend(['', '## 沪深合并表现', '', '| 因子 | Rank IC | ICIR | Q5−Q1（bp） | 同向天数 | 与研报方向一致 |',
                  '|---|---:|---:|---:|---:|---|'])
    for row in passing.itertuples():
        lines.append(f'| {row.name} | {row.rank_ic:+.4f} | {row.icir:+.4f} | {row.q5_q1_bp:+.2f} | {row.n_same_sign}/15 | '
                     f'{"是" if row.match_paper_direction else "否"} |')
    lines.extend(['', '沪深分市场结果、日度五组收益和因子回查行数见同目录 CSV。', ''])
    (out / 'README.md').write_text('\n'.join(lines), encoding='utf-8')
    print('REPORT', out, flush=True)
    print(total.groupby('category').agg(factors=('factor_id', 'size'), evaluated=('n_days', lambda x: x.gt(0).sum()),
                                       qualified=('qualified', 'sum')).to_string(), flush=True)
    print(passing[['factor_id', 'name', 'rank_ic', 'icir', 'q5_q1_bp', 'match_paper_direction']].head(16).to_string(index=False), flush=True)
    return out, summary, raw, stored


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    with open_session() as session:
        report(session)
