"""重评冻结的 50 项，保留逐日分组，以同日期及共同股票配对比较五日与十日。"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from review_live_factor_roster import (ROOT, START, END, SOURCE, ADJUSTED, REVERSED,
                                     indexed, neutralize, open_session, prior_labels, reverse_scores)
from backtest_five_day_factors import DATABASES, is_a_share, load_factor, read_prices
from formation_prior import SNAP_DB, CANCEL_DB, GF, prior_flows
from audit_guangfa_long_n1 import CACHE


OUT = ROOT / 'private' / 'evaluation'
SELECTED = ROOT / 'data/level2_factor_lineage_live_20261201/50项因子指标.csv'
LIVE = ROOT / 'data/team_live_5day_20261201/factor_metrics.csv'
LC_MATCH = {'lc_011': 'lc_017', 'lc_020': 'lc_002'}
FLOW = ['F02', 'F03', 'F09', 'F12', 'F16', 'F18', 'F20']


def metrics(factor, labels):
    parts = []
    for date, data in factor.groupby(level='date'):
        ranks = data.rank(pct=True)
        q = pd.cut(ranks, bins=np.linspace(0, 1, 6), labels=range(1, 6))
        evaluated = pd.DataFrame({'value': data, 'q': q, 'ret': labels.reindex(data.index)}).dropna()
        if len(evaluated) < 20 or evaluated.value.nunique() < 2 or evaluated.ret.nunique() < 2:
            continue
        ic = evaluated.value.rank().corr(evaluated.ret.rank())
        result = {'date': date, 'rank_ic': ic, 'n': len(evaluated), 'stocks_ranked': len(ranks)}
        means = evaluated.groupby('q', observed=True).ret.mean()
        result.update({f'q{i}': means.get(i, np.nan) for i in range(1, 6)})
        result['spread'] = result['q5'] - result['q1']
        parts.append(result)
    return pd.DataFrame(parts).set_index('date').sort_index() if parts else pd.DataFrame()


def summarize(frame):
    series = frame.rank_ic
    ir = series.mean() / series.std()
    return dict(days=len(series), first=series.index[0], last=series.index[-1], samples=int(frame.n.sum()),
                stocks_mean=frame.n.mean(), ic=series.mean(), icir=ir, t=ir*np.sqrt(len(series)),
                spread_bp=frame.spread.mean()*10000)


def get_daily(db, path, table, names):
    db.upload({'thPath': path, 'thTable': table})
    return indexed(db.run('select trade_date,security_id,' + ','.join(names) +
                          ' from loadTable(thPath,thTable) where trade_date between 2025.03.03:2025.03.31'))


def roll(frame, calendar, n):
    wide = frame.unstack('security_id').reindex(calendar.rename('trade_date'))
    return wide.rolling(n, min_periods=n).mean().stack(future_stack=True)


def bzy_ten(db, chosen):
    config = chosen.params_json.map(json.loads).to_dict()
    spine_raw, cal = prior_labels(control_lag=0)
    spine = indexed(spine_raw)[['exchange', 'r5', 'quoted']]
    all_ids = set(chosen.index)
    snapshots = sorted(x for x in all_ids if x.startswith('gj_'))
    snap = roll(get_daily(db, SNAP_DB, '快照日值', snapshots), cal, 10)
    cancel_cols = 'cancel_count active_minute_count close_count open_count afternoon_qty cancel_qty good_rows raw_events'.split()
    c = get_daily(db, CANCEL_DB, 'cancel_daily', cancel_cols).join(spine.quoted)
    c = c[c.quoted.eq(True) & (c.good_rows/c.raw_events).ge(.99) & c.cancel_count.gt(0) & c.cancel_qty.gt(0)
          & c.active_minute_count.between(1, 237) & (c.open_count+c.close_count).le(c.cancel_count)
          & c.afternoon_qty.ge(0) & c.afternoon_qty.le(c.cancel_qty)]
    cancel = roll(pd.DataFrame(dict(cx_count_per_active_minute=c.cancel_count/c.active_minute_count,
        cx_close_minus_open_count_share=(c.close_count-c.open_count)/c.cancel_count,
        cx_open_count_share=c.open_count/c.cancel_count, cx_afternoon_vol_share=c.afternoon_qty/c.cancel_qty)), cal, 10)
    auction = roll(get_daily(db, GF, 'order_daily', ['close_sell_fill']), cal, 10)
    cache_days = list(CACHE.glob('2025-03-??_??.parquet'))
    if len(cache_days) != 2*len(cal):
        raise ValueError(f'逐日长单缓存有 {len(cache_days)} 个市场日，预期 {2*len(cal)}')
    volumes = indexed(pd.concat([pd.read_parquet(p) for p in cache_days], ignore_index=True))
    volume = roll(volumes[['long_buy_volume', 'long_sell_volume']], cal, 10).rename(
        columns={'long_buy_volume': 'long_buy', 'long_sell_volume': 'long_sell'})
    flows = indexed(prior_flows(pd.DataFrame({'factor_id': FLOW}), signal_lag=0, windows=(10,))[10])[FLOW]
    tables = [snap, cancel, auction, volume, flows]
    for table in tables:
        joined = table.join(spine[['exchange','r5']], validate='one_to_one')
        # 常规 BZY 发布版先按完整来源截面残差化，再筛选 A 股。成交股数版沿用其审计样本。
        for fid in table.columns.intersection(chosen.index):
            raw = joined.dropna(subset=[fid, 'r5'])
            if config[fid].get('market') in ('SH','SZ'):
                raw = raw[raw.exchange.eq(config[fid]['market'])]
            if fid not in ('long_buy','long_sell'):
                raw = raw[is_a_share(raw.index.get_level_values('security_id').to_series()).to_numpy()]
            score = (config[fid].get('direction_multiplier', 1) * neutralize(raw, fid, 'r5', False)).dropna()
            score = score[is_a_share(score.index.get_level_values('security_id').to_series()).to_numpy()]
            score.index.names = ['date','asset']
            yield fid, score, '同源日值重算'
    from evaluate_conventions import TARGET
    reverse = roll(get_daily(db, TARGET, 'snapshot_convention_daily_v2', [*REVERSED, *REVERSED.values()]), cal, 10)
    reverse = reverse.join(spine[['exchange','r5']], validate='one_to_one')
    reverse = reverse[is_a_share(reverse.index.get_level_values('security_id').to_series()).to_numpy()]
    for fid, base in REVERSED.items():
        score = (-neutralize(reverse.dropna(subset=[fid, base, 'r5']), fid, 'r5', False)).dropna()
        score.index.names = ['date','asset']
        yield fid, score, '同源日值重算'


def lc_ten(db):
    db.upload({'thPath': DATABASES['lc']})
    rows = db.run('''select count(*) as n from loadTable(thPath,"factor_values")
                     where factor_id in [`lc_017,`lc_002],factor_time==15:00:00.000
                     group by factor_id,parameter_id,params_json''')
    for row in rows.to_dict('records'):
        meta = json.loads(row['params_json'])
        if meta.get('window_days', meta.get('window')) != 10:
            continue
        key = row['factor_id']
        source = dict(database=DATABASES['lc'], factor_id=key, parameter_id=row['parameter_id'], key=key)
        yield next(fid for fid, counterpart in LC_MATCH.items() if counterpart == key), load_factor(db, source, START, END, 'a_share'), key


def lc_composition(db):
    from factors.lc.daily_signals import load_daily_signals

    paired = load_daily_signals(db, window='common10', factor_ids=['lc_014','lc_018'], matched_formation=True)
    result = []
    for fid in ('lc_014','lc_018'):
        x = paired[fid].dropna(subset=['factor_value'])
        x = x[is_a_share(x.security_id)].set_index(['factor_date','security_id']).factor_value
        x.index.names = ['date','asset']
        result.append(x.sort_index())
    return result


def njy_ten(panels, chosen, calendar):
    """十日平均等于相邻两个无重叠五日区间的均值，再按项目流程复算残差。"""
    primitives = ['njy_003','njy_008','njy_009','njy_010','njy_015']
    published = {fid: panels[fid] * np.sign(chosen.loc[fid, 'ic_mean']) for fid in primitives}
    composed = ['njy_004','njy_016']

    def residual(frame, y, x):
        valid = frame[[y,x]].dropna()
        center = valid-valid.groupby(level='date').transform('mean')
        slope = (center[x]*center[y]).groupby(level='date').sum() / center[x].pow(2).groupby(level='date').sum()
        return (center[y] - center[x]*slope.reindex(center.index.get_level_values('date')).to_numpy()).dropna()

    grids = pd.concat(published, axis=1)
    for fid,y,x in [('njy_004','njy_015','njy_003'), ('njy_016','njy_003','njy_015')]:
        recomputed = residual(grids,y,x)
        stored = panels[fid] * np.sign(chosen.loc[fid, 'ic_mean'])
        overlap = recomputed.index.intersection(stored.index)
        assert len(overlap) > .98 * len(stored), fid
        np.testing.assert_allclose(recomputed.reindex(overlap), stored.reindex(overlap), atol=1e-9, rtol=0)
    wide = grids.unstack('asset').reindex(calendar)
    ten = ((wide + wide.shift(5))/2).stack(future_stack=True)
    ten.index.names = ['date','asset']
    for fid in primitives:
        yield fid, ten[fid].dropna(), '两段不重叠五日均值'
    yield composed[0], residual(ten,'njy_015','njy_003'), '十日联合重算截面残差'
    yield composed[1], residual(ten,'njy_003','njy_015'), '十日联合重算截面残差'


def common(a, b, labels):
    asset_dates = a.index.intersection(b.index)
    valid_n = labels.reindex(asset_dates).notna().groupby(level='date').sum()
    asset_dates = asset_dates[asset_dates.get_level_values('date').isin(valid_n[valid_n >= 20].index)]
    a_stats, b_stats = metrics(a.loc[asset_dates], labels), metrics(b.loc[asset_dates], labels)
    valid_dates = a_stats.index.intersection(b_stats.index)
    return a_stats.loc[valid_dates], b_stats.loc[valid_dates]


def run(db):
    OUT.mkdir(parents=True, exist_ok=True)
    labels, coverage = read_prices(db, SOURCE, ADJUSTED, START, END, 'a_share')
    coverage.to_csv(OUT/'prices.csv')
    chosen = pd.read_csv(SELECTED).merge(pd.read_csv(LIVE)[['factor_id','parameter_id','owner','params_json']],
        on=['factor_id','parameter_id'], validate='one_to_one').set_index('factor_id')
    variants = {r['factor_id']: score for r,score in reverse_scores(db)}
    panels, daily, markets = {}, [], []
    for i, (fid, r) in enumerate(chosen.iterrows(), 1):
        path = OUT / f'score_{fid}.parquet'
        if path.exists():
            score = pd.read_parquet(path)['factor']
        else:
            record = dict(database=DATABASES[r.owner], factor_id=fid, parameter_id=r.parameter_id, key=fid)
            score = variants[fid] if fid in variants else load_factor(db, record, START, END, 'a_share')
            score.to_frame('factor').to_parquet(path)
        s = 1 if r.ic_mean > 0 else -1
        score = score*s
        panels[fid] = score
        main = metrics(score, labels)
        np.testing.assert_allclose(main.rank_ic.mean(), abs(r.ic_mean), atol=1e-9, rtol=0)
        daily.append(main.assign(factor_id=fid, sign=s))
        parts = score.index.get_level_values('asset').str[-2:]
        if set(parts) == {'SH','SZ'}:
            sz = metrics(score[parts == 'SZ'], labels)
            common_dates = main.index.intersection(sz.index)
            markets.append(dict(factor_id=fid, **{'all_'+k:v for k,v in summarize(main.loc[common_dates]).items()},
                                **{'sz_'+k:v for k,v in summarize(sz.loc[common_dates]).items()}))
        if i%10==0:
            print(f'五日分层与市场对比 {i}/50', flush=True)
    pd.concat(daily).reset_index().to_csv(OUT/'daily.csv', index=False)
    pd.DataFrame(markets).to_csv(OUT/'market.csv', index=False)
    summaries = []
    lc_five, lc_long = lc_composition(db)
    for fid, ten, origin in [*bzy_ten(db, chosen), *lc_ten(db), *njy_ten(panels, chosen, coverage.index),
                             ('lc_014', lc_long, '共同形成名单重算双窗合成')]:
        five = lc_five if fid == 'lc_014' else panels[fid]
        sign = 1 if chosen.loc[fid, 'ic_mean'] > 0 else -1
        a,b = common(five, ten*sign, labels)
        if len(a) < 2:
            continue
        summaries.append(dict(factor_id=fid, origin=origin, **{'d5_'+k:v for k,v in summarize(a).items()},
                              **{'d10_'+k:v for k,v in summarize(b).items()}))
    pd.DataFrame(summaries).to_csv(OUT/'windows.csv', index=False)
    print(f'五日 50 项，市场对照 {len(markets)} 项，窗口对照 {len(summaries)} 项', flush=True)


if __name__ == '__main__':
    with open_session() as db:
        run(db)
