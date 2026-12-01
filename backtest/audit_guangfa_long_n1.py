"""只读复核广发长单占比。固定 1 倍标准差，对比订单笔数和成交股数加权。"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from formation_prior import GF, open_session, prior_labels


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEAM = ROOT / '.upstream' / 'team'
CACHE = ROOT / 'private' / 'guangfa_long_n1'
OUTPUT = ROOT / 'outputs' / 'guangfa_long_n1'
PARAMETER = '0997a6d49077f026'
PUBLISHED = 'dfs://cuhk_group2_factors/bzy'
SOURCE = 'dfs://demo_level2_stock_db'
ADJUSTED = 'dfs://cuhk_group2_preprocessed'
FIRST_SIGNAL = pd.Timestamp('2025-03-07')
LAST_SIGNAL = pd.Timestamp('2025-03-27')
KEY = ['trade_date', 'security_id']
SCOPES = {'long_buy': 'ALL', 'long_sell': 'SZ'}
FIELDS = [f'{factor}_{weight}' for factor in SCOPES for weight in ('count', 'volume')]
RAW_QUERY = '''
def gfaRate(orders){
    return select avg(double(islong)) as by_count,
        sum(iif(islong,double(shares),0.0))/sum(double(shares)) as by_volume
        from orders where isValid(islong) group by security_id
}

def gfaPartition(t){
    b=gfaRate(gfOrders(t,true))
    s=gfaRate(gfOrders(t,false))
    b=select security_id,by_count as long_buy_count,by_volume as long_buy_volume from b
    s=select security_id,by_count as long_sell_count,by_volume as long_sell_volume from s
    return fj(b,s,`security_id)
}

def gfaDaily(d, syms, market){
    raw=loadTable("dfs://demo_level2_stock_db","trade")
    // 分区键是交易日和证券代码。同一个股票日的订单完整落在同一分区。
    partitions=sqlDS(<select security_id,channel_no,buy_no,sell_no,trade_time,trade_qty
      from raw where trade_date=d,security_id in syms,exchange=market,
      (market=="SH" or trade_type=="F"),trade_price>0,trade_qty>0,buy_no>0,sell_no>0,
      ((trade_time>=09:30:00.000 and trade_time<11:30:00.000) or
       (trade_time>=13:00:00.000 and trade_time<14:57:00.000))>)
    return mr(partitions,gfaPartition,,unionAll{,false})
}
'''


def published_daily(db, last=LAST_SIGNAL):
    db.upload({'gfaOrderDb': GF, 'gfaLast': last.strftime('%Y-%m-%d')})
    frame = db.run('''select trade_date,security_id,exchange,long_buy,long_sell
        from loadTable(gfaOrderDb,"order_daily")
        where trade_date between 2025.03.03:date(gfaLast),
        isValid(long_buy) or isValid(long_sell)''')
    frame['trade_date'] = pd.to_datetime(frame.trade_date).dt.normalize()
    frame['security_id'] = frame.security_id.astype(str)
    if frame.empty or frame.duplicated(KEY).any():
        raise ValueError('原订单日表为空或存在重复股票日')
    return frame


def get_batch(db, day, market, symbols):
    db.upload({'gfaDate': day.strftime('%Y-%m-%d'), 'gfaSymbols': list(symbols), 'gfaMarket': market})
    frame = db.run('gfaDaily(date(gfaDate),symbol(gfaSymbols),gfaMarket)')
    frame['security_id'] = frame.security_id.astype(str)
    frame['trade_date'] = day
    frame['exchange'] = market
    if frame.duplicated(KEY).any() or not set(frame.security_id).issubset(symbols):
        raise ValueError(f'{day.date()} {market} 批次股票键异常')
    return frame


def check_counts(frame, original):
    checked = original.merge(frame, on=KEY, how='left', validate='one_to_one')
    for factor in SCOPES:
        if not np.allclose(checked[factor], checked[f'{factor}_count'], atol=1e-12, rtol=0, equal_nan=True):
            raise ValueError(f'{factor} 的原订单笔数占比与复算不符')
        rate = checked[f'{factor}_volume']
        if not rate.dropna().between(0, 1).all() or not rate.notna().equals(checked[factor].notna()):
            raise ValueError(f'{factor} 的成交量占比范围或覆盖异常')


def collect(db, original, batch_size):
    CACHE.mkdir(parents=True, exist_ok=True)
    frames = []
    groups = list(original.groupby(['trade_date', 'exchange'], sort=True))
    for index, ((day, market), slice_) in enumerate(groups, 1):
        target = CACHE / f'{day.date()}_{market}.parquet'
        if target.is_file():
            daily = pd.read_parquet(target)
        else:
            symbols = sorted(slice_.security_id)
            parts = [get_batch(db, day, market, symbols[start:start + batch_size])
                     for start in range(0, len(symbols), batch_size)]
            daily = pd.concat(parts, ignore_index=True)
            check_counts(daily, slice_)
            temp = target.with_suffix('.partial')
            daily.to_parquet(temp, index=False)
            temp.replace(target)
        check_counts(daily, slice_)
        frames.append(daily)
        print(f'[{index}/{len(groups)}] {day.date()} {market} {len(daily)} 个股票日', flush=True)
    return pd.concat(frames, ignore_index=True)


def form_signals(daily, spine, days, last=LAST_SIGNAL):
    panel = daily.set_index(KEY)[FIELDS].unstack('security_id').reindex(days)
    rolling = panel.rolling(5, min_periods=5).mean().stack(future_stack=True).reset_index()
    rolling = rolling.rename(columns={rolling.columns[0]: KEY[0]})
    rolling = rolling.dropna(subset=FIELDS, how='all')
    formed = spine[KEY + ['r5', 'exchange']].merge(rolling, on=KEY, validate='one_to_one')
    formed = formed[formed.trade_date.between(FIRST_SIGNAL, last)].dropna(subset=['r5']).copy()
    group = ['trade_date', 'exchange']
    for field in FIELDS:
        valid = formed.dropna(subset=[field]).copy()
        centered = valid[[field, 'r5']] - valid.groupby(group)[[field, 'r5']].transform('mean')
        valid['cov'] = centered[field] * centered.r5
        valid['var'] = centered.r5.pow(2)
        terms = valid.groupby(group)[['cov', 'var']].transform('sum')
        formed[field] = centered[field] - centered.r5 * terms['cov'] / terms['var'].replace(0, np.nan)
    return formed


def comparison(db, original, batch_size):
    sys.path.insert(0, str(TEAM))
    from backtest_five_day_factors import is_a_share, load_factor, read_prices, summarize_factor

    daily = collect(db, original, batch_size)
    spine, days = prior_labels(control_lag=0)
    spine['trade_date'] = pd.to_datetime(spine.trade_date).dt.normalize()
    formed = form_signals(daily, spine, days)
    formed = formed[is_a_share(formed.security_id)].set_index(KEY).sort_index()
    formed.index.names = ['date', 'asset']
    labels, _ = read_prices(db, SOURCE, ADJUSTED, '2025-03-01', '2025-03-31', 'a_share')
    baseline_path = ROOT / 'outputs' / 'team_5day_close_20261130' / 'factor_metrics.csv'
    reference = pd.read_csv(baseline_path).set_index('factor_id')
    results = []
    plot_dir = OUTPUT / 'plots'
    plot_dir.mkdir(parents=True, exist_ok=True)
    for factor, market in SCOPES.items():
        dates = formed if market == 'ALL' else formed[formed.exchange == market]
        key = f'bzy:{factor}:{PARAMETER}'
        published = load_factor(db, dict(database=PUBLISHED, factor_id=factor, parameter_id=PARAMETER, key=key),
                                str(FIRST_SIGNAL.date()), str(LAST_SIGNAL.date()), 'a_share')
        rechecked = dates[f'{factor}_count'].dropna()
        pd.testing.assert_index_equal(rechecked.index, published.index)
        np.testing.assert_allclose(rechecked, published, rtol=0, atol=1e-10)
        variants = dates[[f'{factor}_count', f'{factor}_volume']].dropna()
        pd.testing.assert_index_equal(variants.index, published.index)
        # 用已逐值核实的旧版分数重现原评估，保留服务器产生的浮点并列。
        variants[f'{factor}_count'] = published
        rho = variants.groupby(level='date').apply(lambda x: x.iloc[:, 0].corr(x.iloc[:, 1], method='spearman'))
        for field in variants:
            weighting = field.rsplit('_', 1)[1]
            params = dict(formation_days=5, formation_cutoff='signal_day_close', market=market,
                          threshold_std_multiple=1, weighting=weighting)
            record = dict(key=field, owner='bzy', factor_id=factor, parameter_id=f'n1_{weighting}',
                          params_json=json.dumps(params, sort_keys=True))
            metrics, _ = summarize_factor(record, variants[field], labels, 20, plot_dir)
            metrics.update(market=market, weighting=weighting, rank_correlation=float(rho.mean()))
            if metrics['ic_days'] != 15 or metrics['status'] != 'ok':
                raise ValueError(f'{field} 缺少完整的 15 个评价日')
            if field.endswith('_count'):
                for metric in ('ic_mean', 'icir', 'q5_q1_mean', 'paired_samples'):
                    if not np.isclose(metrics[metric], reference.loc[factor, metric], rtol=0, atol=1e-10):
                        raise ValueError(f'{field} 原回测指标 {metric} 无法重现')
            results.append(metrics)
    table = pd.DataFrame(results)
    table.to_json(OUTPUT / 'comparison.json', orient='records', force_ascii=False, indent=2, double_precision=15)
    print(table[['factor_id', 'market', 'weighting', 'ic_mean', 'icir', 'q5_q1_mean',
                 'paired_samples', 'rank_correlation']].to_string(index=False), flush=True)


def load_order_functions(db):
    partitions = db.run('schema(loadTable("dfs://demo_level2_stock_db","trade")).partitionColumnName')
    if list(partitions) != ['trade_date', 'security_id']:
        raise ValueError('逐笔源表未按交易日和股票分区')
    script = (HERE / 'guangfa.dos').read_text(encoding='utf-8')
    # 只加载独立的订单归组函数，其他函数依赖沪市订单还原引擎。
    orders, marker, _ = script.partition('\ndef gfBookCost(')
    if not marker or 'def gfOrders(' not in orders:
        raise ValueError('无法定位原实现的 gfOrders')
    db.run(orders)
    db.run(RAW_QUERY)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pilot', action='store_true')
    parser.add_argument('--batch-size', type=int, default=3000)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error('批次大小须为正整数')
    with open_session() as db:
        load_order_functions(db)
        original = published_daily(db)
        if args.pilot:
            pilot = original[(original.trade_date == pd.Timestamp('2025-03-03')) &
                             original.security_id.isin(['000001.SZ', '600000.SH'])]
            if len(pilot) != 2:
                raise ValueError('缺少试算股票日')
            sample = pd.concat([get_batch(db, day, market, batch.security_id)
                                for (day, market), batch in pilot.groupby(['trade_date', 'exchange'])])
            check_counts(sample, pilot)
            print(sample[KEY + FIELDS].to_string(index=False), flush=True)
        else:
            comparison(db, original, args.batch_size)


if __name__ == '__main__':
    main()
