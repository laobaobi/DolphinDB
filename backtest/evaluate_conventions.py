"""在共同股票与日期上比较独立的口径改动。使用团队五组与收益评价实现。"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from formation_prior import open_session, prior_flows, prior_labels
from start_convention_audit import TARGET


ROOT = Path(__file__).resolve().parents[1]
TEAM = ROOT / '.upstream' / 'team'
OUTPUT = ROOT / 'outputs' / 'convention_audit_20261130'
SOURCE = 'dfs://demo_level2_stock_db'
ADJUSTED = 'dfs://cuhk_group2_preprocessed'
KEY = ['trade_date', 'security_id']
FLOW_IDS = ('F02', 'F03', 'F09', 'F10', 'F16', 'F18', 'F20')
ALIASES = {
    'cancel': {'cx_close_minus_open_count_share': ('cancel_reference', 'cancel_alternative')},
    'snapshot': dict(gj_cash3s_mean='alt_cash_mean', gj_cash3s_ir='alt_cash_ir', gj_cash3s_skew='alt_cash_skew',
                     gj_ask_beta_last_corr='alt_ask_last', gj_ask_beta_imb_corr='alt_ask_imb',
                     gj_ask_beta_ratio_corr='alt_ask_ratio', gj_bid_beta_mid_corr='alt_bid_mid',
                     gj_bid_beta_imb_corr='alt_bid_imb'),
}


def indexed(frame):
    frame = frame.copy()
    frame['trade_date'] = pd.to_datetime(frame.trade_date).dt.normalize()
    return frame.set_index(KEY).sort_index()


def rolling(frame, days, columns):
    wide = frame[list(columns)].unstack('security_id').reindex(days.rename('trade_date'))
    return wide.rolling(5, min_periods=5).mean().stack(future_stack=True)


def neutralize(frame, field, control, pooled):
    group = [frame.index.get_level_values('trade_date')] if pooled else [
        frame.index.get_level_values('trade_date'), frame.exchange]
    terms = frame[[field, control]]
    centered = terms - terms.groupby(group).transform('mean')
    products = pd.DataFrame({'cov': centered[field] * centered[control], 'var': centered[control].pow(2)})
    sums = products.groupby(group).transform('sum')
    return centered[field] - centered[control] * sums['cov'] / sums['var'].replace(0, np.nan)


def inputs(db, family, spine, days):
    if family == 'flow':
        windows = prior_flows(pd.DataFrame({'factor_id': FLOW_IDS}), signal_lag=0)
        short = indexed(windows[5])[list(FLOW_IDS)]
        long = indexed(windows[10])[list(FLOW_IDS)].add_suffix('_d10')
        panel = short.join(long, how='inner', validate='one_to_one')
        pairs = {factor: (factor, f'{factor}_d10') for factor in FLOW_IDS}
        return panel, pairs

    db.upload({'saPath': TARGET, 'saTable': {'cancel': 'cancel_cutoff_daily',
                                           'snapshot': 'snapshot_convention_daily_v2'}[family]})
    raw = indexed(db.run('select * from loadTable(saPath,saTable)'))
    if raw.index.has_duplicates or not raw.reset_index().groupby('exchange').trade_date.nunique().eq(len(days)).all():
        raise ValueError('逐日口径复核尚未完成或出现重复股票日')
    if set(raw.exchange) != {'SH', 'SZ'}:
        raise ValueError('逐日口径复核缺少市场')
    if family == 'cancel':
        raw = raw[spine.quoted.reindex(raw.index).eq(True)]
        pairs = ALIASES['cancel']
    else:
        pairs = {factor: (factor, alias) for factor, alias in ALIASES['snapshot'].items()}
    columns = [column for pair in pairs.values() for column in pair]
    return rolling(raw, days, columns), pairs


def evaluate(db, family):
    sys.path.insert(0, str(TEAM))
    from backtest_five_day_factors import is_a_share, read_prices, summarize_factor

    spine, days = prior_labels(control_lag=0)
    spine = indexed(spine)[['exchange', 'r5', 'quoted']]
    if family == 'flow':
        long_risk, _ = prior_labels(control_lag=0, control_window=10)
        spine = spine.join(indexed(long_risk).r10, validate='one_to_one')
    labels, _ = read_prices(db, SOURCE, ADJUSTED, '2025-03-01', '2025-03-31', 'a_share')
    panel, pairs = inputs(db, family, spine, days)
    panel = panel.join(spine.drop(columns='quoted'), how='inner', validate='one_to_one')
    panel = panel[is_a_share(panel.index.get_level_values('security_id').to_series()).to_numpy()]
    manifest = pd.read_csv(ROOT / 'outputs/team_5day_close_20261130/factor_metrics.csv').set_index('factor_id')
    plot_dir = ROOT / 'tmp' / 'convention_audit_plots'
    plot_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for factor, (old, new) in pairs.items():
        original = json.loads(manifest.loc[factor, 'params_json'])
        sign = original['direction_multiplier']
        specs = {'reference': (old, 'r5', False), 'changed': (new, 'r5', False)}
        if family == 'flow':
            specs.update(control_10d=(old, 'r10', False), pooled_control=(old, 'r5', True))
        needed = {item for field, control, _ in specs.values() for item in (field, control)}
        paired = panel.dropna(subset=sorted(needed)).copy()
        if original['market'] != 'ALL':
            paired = paired[paired.exchange == original['market']]
        scored = pd.DataFrame({name: sign * neutralize(paired, field, control, pooled)
                               for name, (field, control, pooled) in specs.items()}).dropna()
        scored.index.names = ['date', 'asset']
        analyzed = scored[labels.reindex(scored.index).notna()]
        for name in specs:
            record = dict(key=f'{factor}_{name}', owner='bzy', factor_id=factor, parameter_id=name, params_json='{}')
            result, _ = summarize_factor(record, scored[name], labels, 20, plot_dir)
            expected = 10 if family == 'flow' else 15
            if result.get('ic_days') != expected:
                raise ValueError(f'{factor} {name}: expected {expected} evaluation days, got {result.get("ic_days")}')
            corr = analyzed.groupby(level='date').apply(
                lambda x: x.reference.rank().corr(x[name].rank()), include_groups=False).mean()
            rows.append(dict(factor_id=factor, variant=name, direction=sign, market=original['market'],
                             ic_days=result['ic_days'], paired_samples=result['paired_samples'],
                             rank_ic=result['ic_mean'], icir=result['icir'],
                             spread_bp=result['q5_q1_mean'] * 10000, rank_corr=float(corr)))
    result = pd.DataFrame(rows)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    result.to_json(OUTPUT / f'{family}.json', orient='records', force_ascii=False, indent=2, double_precision=15)
    print(result.to_string(index=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('family', choices=('cancel', 'flow', 'snapshot'))
    args = parser.parse_args()
    with open_session() as db:
        evaluate(db, args.family)


if __name__ == '__main__':
    main()
