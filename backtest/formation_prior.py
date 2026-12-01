"""以信号日前五日和十日形成同一批因子，使用信号次日的开收盘收益。"""

import argparse
from datetime import datetime

import numpy as np
import pandas as pd

from formation_10d import (CANCEL_DB, FACTORS, FLOW_OUT, GF, OUT, ROOT,
                           SHENZHEN, SNAP_DB, FiveDays, TenDays, inputs,
                           open_session, prices, roster, text_dates)

DB = 'dfs://cuhk_group2_BZY/信号日前形成'
WINDOWS = {5: '五日', 10: '十日'}


def prior_labels(*, control_lag=1, control_window=5):
    panel, days = prices()
    if not 1 <= control_window <= len(days):
        raise ValueError('收益控制窗口超出项目交易日历')
    wide = panel.set_index(['trade_date', 'security_id']).drop(columns='exchange').unstack().reindex(days)
    quoted = (wide['open_price'].gt(0) & wide['close_price'].gt(0)
              & wide['total_qty'].gt(0) & wide['total_amount'].gt(0))
    close = wide['close_price'].where(quoted)
    pre = wide['pre_close']
    clean = pre.sub(close.shift()).abs().le(.005) & close.gt(0)
    # 首个交易日的前收相当于样本前一日收盘，供第一组完整的控制收益使用。
    clean.iloc[0] = close.iloc[0].gt(0) & pre.iloc[0].gt(0)
    denom = close.shift(control_window)
    denom.iloc[control_window - 1] = pre.iloc[0].where(pre.iloc[0].gt(0))
    control = close.div(denom).sub(1).where(clean.rolling(control_window).sum().eq(control_window)).shift(control_lag)
    forward = close.div(wide['open_price']).sub(1).shift(-1)
    packed = pd.concat({f'r{control_window}':control.stack(), 'forward_return':forward.stack(),
                        'quoted':quoted.stack()},axis=1)
    packed.index.names = ['trade_date','security_id']
    labels = panel[['trade_date','security_id','exchange']].merge(packed.reset_index(),
        on=['trade_date','security_id'], how='left',validate='one_to_one')
    following = pd.Series(days[1:], index=days[:-1])
    returns = labels['trade_date'].map(following).where(labels['forward_return'].notna())
    labels['return_date'] = returns.dt.strftime('%Y-%m-%d').astype(object).where(returns.notna(), None)
    return text_dates(labels), days


def prior_flows(selected, *, signal_lag=1, windows=(5, 10)):
    ids = set(selected.factor_id)
    factors = [f for f in FACTORS if f.ID in ids]
    models = {5: FiveDays, 10: TenDays}
    values = {n: [] for n in windows}
    for market in ('SH','SZ'):
        panel = inputs(pd.read_parquet(FLOW_OUT / market / 'daily.parquet'))
        for lookback in windows:
            window = models[lookback](panel)
            formed = pd.DataFrame({f.ID: f.compute(window).shift(signal_lag).stack() for f in factors})
            formed = formed.replace([np.inf, -np.inf], np.nan).dropna(how='all').reset_index()
            values[lookback].append(formed.rename(columns={'date':'trade_date'}))
    return {n:text_dates(pd.concat(parts,ignore_index=True)) for n, parts in values.items()}


def submit(db):
    selected = roster()
    selected['group_name'] = selected['source'].map({'开源证券与项目改造':'flow','广发证券':'order',
        '广发（八）撤单':'cancel','国泰君安快照':'snap'})
    if selected['group_name'].value_counts().to_dict() != {'snap':34,'flow':9,'cancel':4,'order':3}:
        raise ValueError('来源清单与既有登记不同')
    labels, days = prior_labels()
    flows = prior_flows(selected)
    db.upload({'ptPath':DB,'dtRef':SHENZHEN,'dtSnap':SNAP_DB,'dtCancel':CANCEL_DB,'dtOrder':GF,
               'ptDayText':list(days.strftime('%Y-%m-%d')), 'ptRoster':selected.astype(object)})
    for name in ('gtja_snapshot_evaluation.dos','formation_10d.dos','formation_prior.dos'):
        db.run((ROOT/'backtest'/name).read_text(encoding='utf8'))
    db.run('''
        if(!existsDatabase(ptPath)){
            ref=schema(database(dtRef))
            if(ref.partitionType!=VALUE or ref.partitionSchema.type()!=DATE){throw "Unexpected reference schema"}
            database(ptPath,VALUE,ref.partitionSchema,engine="TSDB")
        }
    ''')
    print(DB,'READY',flush=True)
    db.upload({'ptPricesUpload':labels})
    db.upload({'ptFlow5Upload':flows[5],'ptFlow10Upload':flows[10]})
    db.run('''
        ptLabels=select date(trade_date) as trade_date,symbol(security_id) as security_id,
                        symbol(exchange) as exchange,r5,quoted,date(return_date) as return_date,
                        forward_return from ptPricesUpload
        ptFlow5=select date(trade_date) as trade_date,symbol(security_id) as security_id,
                       F02,F03,F04,F09,F10,F12,F16,F18,F20 from ptFlow5Upload
        ptFlow10=select date(trade_date) as trade_date,symbol(security_id) as security_id,
                       F02,F03,F04,F09,F10,F12,F16,F18,F20 from ptFlow10Upload
        ptMeta=select symbol(factor_id) as factor_id,name,symbol(market) as market,source,group_name from ptRoster
        ptDays=date(ptDayText)
    ''')
    tag=datetime.now().strftime('%m%d%H%M%S')
    return db.run(f'submitJob("bzy_prior_{tag}","BZY preceding trading days",ptRun,ptPath,dtSnap,dtCancel,dtOrder,ptDays,ptLabels,ptMeta,ptFlow5,ptFlow10)')


def report(db):
    db.run((ROOT/'backtest'/'gtja_snapshot_evaluation.dos').read_text(encoding='utf8'))
    db.upload({'ptPath':DB})
    meta = roster()
    scopes = {(f,m) for f in meta.factor_id for m in ('ALL','SH','SZ') if f!='close_sell_fill' or m=='SZ'}
    results={}
    for window, tag in WINDOWS.items():
        start = '2025.03.10' if window==5 else '2025.03.17'
        db.upload({'ptDailyName':tag+'评价','ptValuesName':tag+'因子值','ptSummaryName':tag+'汇总'})
        daily = db.run(f'select * from loadTable(ptPath,ptDailyName) where factor_date between {start}:2025.03.28')
        stored = db.run(f'select count(*) as n,min(factor_date) as first_day,max(factor_date) as last_day from loadTable(ptPath,ptValuesName) where factor_date between {start}:2025.03.31 group by factor_id,exchange')
        if (daily.duplicated(['factor_date','factor_id','market']).any()
                or set(zip(daily.factor_id,daily.market))!=scopes
                or set(zip(stored.factor_id,stored.exchange))!={(f,m) for f,m in scopes if m!='ALL'}
                or not pd.to_datetime(stored.first_day).eq(start.replace('.','-')).all()
                or not pd.to_datetime(stored.last_day).eq('2025-03-31').all()):
            raise ValueError(f'{tag}结果日期或因子市场覆盖不一致')
        daily['factor_date'] = pd.to_datetime(daily['factor_date'])
        stats=daily.groupby(['factor_id','market'],as_index=False).agg(rank_ic=('rank_ic','mean'),
            std=('rank_ic','std'),q5_q1_bp=('spread','mean'),n_days=('rank_ic','count'),
            start=('factor_date','min'),end=('factor_date','max'))
        if not (stats['n_days'].eq(20-window) & stats['std'].gt(0)).all():
            raise ValueError(f'{tag}有效评价日数不一致')
        stats['icir']=stats.rank_ic/stats['std']
        stats['q5_q1_bp']*=10000
        stats['pass_d10']=stats.rank_ic.abs().gt(.03)&stats.icir.abs().gt(.5)&stats.rank_ic.mul(stats.icir).gt(0)
        main=meta.merge(stats,on=['factor_id','market'],how='left',validate='one_to_one')
        assert len(main)==50 and main['rank_ic'].notna().all()
        published=stats[['factor_id','market','rank_ic','icir','q5_q1_bp','n_days','pass_d10']].rename(columns={'pass_d10':'qualified'})
        db.upload({'ptStats':published.assign(factor_id=published.factor_id.astype(object),market=published.market.astype(object))})
        db.run(f'''s=select {start} as factor_date,symbol(factor_id) as factor_id,symbol(market) as market,
               rank_ic,icir,q5_q1_bp,n_days,qualified from ptStats
               gjAppend(ptPath,ptSummaryName,s,`factor_date,`factor_id`market`factor_date)''')
        assert db.run(f'exec count(*) from loadTable(ptPath,ptSummaryName) where factor_date={start}')==len(scopes)
        main.to_json(OUT/f'scores_prior{window}.json',orient='records',force_ascii=False,date_format='iso',double_precision=15)
        results[window]=main
        print(tag, len(main), int(main.pass_d10.sum()), 'passing', int(stored.n.sum()),'stock-days',flush=True)
    return results


if __name__ == '__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action',choices=['submit','report'])
    args=cli.parse_args()
    with open_session() as db:
        print(submit(db)) if args.action=='submit' else report(db)
