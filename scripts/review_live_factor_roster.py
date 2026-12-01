"""统一重评数据库中的团队五日因子和已复核的反向斜率备选。"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backtest'))
from evaluate_conventions import TEAM, TARGET, indexed, neutralize, rolling
from formation_prior import open_session, prior_labels

sys.path.insert(0, str(TEAM))
from backtest_five_day_factors import correlations, discover, is_a_share, load_factor, read_prices, summarize_factor


OUT = ROOT / 'outputs' / 'team_live_5day_20261201'
START = '2025-03-01'
END = '2025-03-31'
SOURCE = 'dfs://demo_level2_stock_db'
ADJUSTED = 'dfs://cuhk_group2_preprocessed'
REVERSED = {'alt_ask_ratio': 'gj_ask_beta_ratio_corr', 'alt_ask_last': 'gj_ask_beta_last_corr',
            'alt_bid_mid': 'gj_bid_beta_mid_corr'}


def reverse_scores(db):
    spine, calendar = prior_labels(control_lag=0)
    spine = indexed(spine)[['exchange', 'r5']]
    db.upload({'rvPath': TARGET})
    names = [*REVERSED, *REVERSED.values()]
    daily = indexed(db.run('select trade_date,security_id,' + ','.join(names) +
                           ' from loadTable(rvPath,"snapshot_convention_daily_v2")'))
    if daily.index.has_duplicates or daily.index.get_level_values(0).nunique() != len(calendar):
        raise ValueError('反向斜率日值覆盖不完整')
    panel = rolling(daily, calendar, names).join(spine, validate='one_to_one')
    panel = panel[is_a_share(panel.index.get_level_values('security_id').to_series()).to_numpy()]
    for variant, base in REVERSED.items():
        sample = panel.dropna(subset=[variant, base, 'r5'])
        score = (-neutralize(sample, variant, 'r5', False)).dropna().sort_index()
        score.index.names = ['date', 'asset']
        config = dict(formation_days=5, market='ALL', source=TARGET, base=base,
                      slope_direction='price_on_quantity', direction_multiplier=-1)
        yield dict(key=f'bzy:{variant}:reversed_slope', factor_id=variant, owner='bzy',
                   parameter_id='reversed_slope', params_json=json.dumps(config, ensure_ascii=False)), score


def main(db):
    OUT.mkdir(parents=True, exist_ok=True)
    plots = ROOT / 'private' / 'team_live_5day_plots'
    plots.mkdir(parents=True, exist_ok=True)
    records, _ = discover(db, START, END)
    labels, _ = read_prices(db, SOURCE, ADJUSTED, START, END, 'a_share')
    variants = list(reverse_scores(db))
    metrics = []
    ranked = {}
    for i, (record, values) in enumerate([(record, None) for record in records] + variants, 1):
        if values is None:
            values = load_factor(db, record, START, END, 'a_share')
        result, rank = summarize_factor(record, values, labels, 20, plots)
        metrics.append(result)
        if not rank.empty:
            ranked[record['key']] = rank.astype('float32')
        if i % 10 == 0 or i == len(records) + len(variants):
            print(f'{i}/{len(records) + len(variants)} 已复评', flush=True)
    table = pd.DataFrame(metrics)
    table.to_csv(OUT / 'factor_metrics.csv', index=False, encoding='utf-8-sig')
    matrices = correlations(ranked, 20)
    for name in ('factor_rank_correlation', 'factor_correlation_days'):
        matrices[name].to_csv(OUT / f'{name}.csv', encoding='utf-8-sig')
    valid = table.query('status == "ok" and ic_days == 15')
    passed = valid[(valid.ic_mean.abs() > .03) & (valid.icir.abs() > .50) & (valid.ic_p < .05)]
    print(f'参评 {len(table)} 个版本，15 日口径有效 {len(valid)} 个，三项门槛通过 {len(passed)} 个', flush=True)
    print(valid.loc[valid.ic_mean < 0, ['factor_id', 'parameter_id', 'ic_mean', 'icir', 'ic_t']].to_string(index=False), flush=True)


if __name__ == '__main__':
    with open_session() as session:
        main(session)
