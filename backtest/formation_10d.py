"""用十日形成窗口重算五日登记表中的 50 个因子。"""
import argparse
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from flow_research import FACTORS, OUT as FLOW_OUT, FiveDays, inputs
from gtja_snapshot_evaluation import price_labels
from gtja_snapshot_research import DATABASE as SNAP_DB
from publish_research import SHENZHEN, open_session
from run_cancel import CANCEL_DB, prices
from start_guangfa import GF

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'tmp' / 'level2_pass'
DB = 'dfs://cuhk_group2_BZY/十日形成'
DAYS = 10

class TenDays(FiveDays):
    @lru_cache(maxsize=None)
    def total(self, key):
        return self.col(key).rolling(DAYS, min_periods=DAYS).sum()


def roster():
    source = pd.read_json(OUT / 'scores.json')
    source['priority'] = source['market'].eq('ALL')
    source['abs_icir'] = source['icir'].abs()
    ordered = source.sort_values(['priority', 'abs_icir'], ascending=False, kind='stable')
    selected = ordered.drop_duplicates('factor_id').copy()
    if len(selected) != 50 or selected['priority'].sum() != 33:
        raise ValueError('无法核对原登记的五十项因子')
    return selected[['factor_id', 'name', 'market', 'source']].reset_index(drop=True)


def flow_values(roster):
    factors = [f for f in FACTORS if f.ID in set(roster.factor_id)]
    if len(factors) != 9:
        raise ValueError('资金流因子清单变化')
    result = []
    for market in ('SH', 'SZ'):
        daily = pd.read_parquet(FLOW_OUT / market / 'daily.parquet')
        window = TenDays(inputs(daily))
        values = pd.DataFrame({f.ID:f.compute(window).stack() for f in factors})
        values = values.replace([np.inf, -np.inf], np.nan).dropna(how='all').reset_index()
        values = values.rename(columns={'date':'trade_date'}).assign(exchange=market)
        result.append(values)
    return pd.concat(result, ignore_index=True)


def text_dates(frame):
    frame = frame.copy()
    frame['trade_date'] = pd.to_datetime(frame['trade_date']).dt.strftime('%Y-%m-%d').astype(object)
    for col in ('security_id','exchange'):
        if col in frame:
            frame[col] = frame[col].astype(object)
    return frame


def submit(db):
    selected = roster()
    labels, days = price_labels()
    p, _ = prices()
    quoted = p[['trade_date','security_id']].copy()
    quoted['quoted'] = p[['open_price','close_price','total_qty','total_amount']].gt(0).all(axis=1)
    labels = text_dates(quoted).merge(labels, on=['trade_date','security_id'], how='left', validate='one_to_one')
    labels['return_date'] = labels['return_date'].astype(object).where(labels['return_date'].notna(), None)
    flow = text_dates(flow_values(selected))
    selected['group_name'] = selected['source'].map({'开源证券与项目改造':'flow','广发证券':'order',
        '广发（八）撤单':'cancel','国泰君安快照':'snap'})
    if selected['group_name'].value_counts().to_dict() != {'snap':34,'flow':9,'cancel':4,'order':3}:
        raise ValueError('来源清单与十日输入不匹配')
    db.upload({'dtPath':DB,'dtRef':SHENZHEN,'dtSnap':SNAP_DB,'dtCancel':CANCEL_DB,'dtOrder':GF,
               'dtDayText':list(days.strftime('%Y-%m-%d')), 'dtRoster':selected.astype(object)})
    db.run((ROOT / 'backtest' / 'gtja_snapshot_evaluation.dos').read_text(encoding='utf8'))
    db.run((ROOT / 'backtest' / 'formation_10d.dos').read_text(encoding='utf8'))
    db.run('''
        if(!existsDatabase(dtPath)){
            ref=schema(database(dtRef))
            if(ref.partitionType!=VALUE or ref.partitionSchema.type()!=DATE){throw "Unexpected reference schema"}
            database(dtPath,VALUE,ref.partitionSchema,engine="TSDB")
        }
    ''')
    print(DB, 'READY', flush=True)
    db.upload({'dtPricesUpload':labels,'dtFlowUpload':flow})
    db.run('''
        dtLabels=select date(trade_date) as trade_date,symbol(security_id) as security_id,r5,quoted,
                        date(return_date) as return_date,forward_return from dtPricesUpload
        dtFlow=select date(trade_date) as trade_date,symbol(security_id) as security_id,
                      symbol(exchange) as exchange,F02,F03,F04,F09,F10,F12,F16,F18,F20 from dtFlowUpload
        dtMeta=select symbol(factor_id) as factor_id,name,symbol(market) as market,source,group_name from dtRoster
        dtDays=date(dtDayText)
    ''')
    tag=datetime.now().strftime('%m%d%H%M%S')
    return db.run(f'submitJob("bzy_d10_{tag}","BZY 10 trading day formation",dtRun,dtPath,dtSnap,dtCancel,dtOrder,dtDays,dtLabels,dtMeta,dtFlow)')


def report(db):
    db.upload({'dtPath':DB})
    meta=roster()
    d=db.run('select * from loadTable(dtPath,"十日评价") where factor_date between 2025.03.14:2025.03.28')
    v=db.run('select count(*) as n, min(factor_date) as day_first, max(factor_date) as day_last from loadTable(dtPath,"十日因子值") where factor_date between 2025.03.14:2025.03.31 group by factor_id,exchange')
    d['factor_date']=pd.to_datetime(d['factor_date'])
    if d.duplicated(['factor_date','factor_id','market']).any() or set(d.factor_id)!=set(meta.factor_id):
        raise ValueError('评价结果因子或键不完整')
    expected={('close_sell_fill','SZ')} | {(f,m) for f in meta.factor_id if f!='close_sell_fill' for m in ('SH','SZ')}
    if set(zip(v.factor_id,v.exchange))!=expected or not (pd.to_datetime(v.day_first).eq('2025-03-14') & pd.to_datetime(v.day_last).eq('2025-03-31')).all():
        raise ValueError('股票日结果覆盖与预期不一致')
    metrics=d.groupby(['factor_id','market'],as_index=False).agg(
        rank_ic=('rank_ic','mean'),std=('rank_ic','std'),q5_q1_bp=('spread','mean'),
        n_days=('rank_ic','count'),start=('factor_date','min'),end=('factor_date','max'))
    if len(metrics)!=148 or not metrics.n_days.eq(11).all() or not metrics['std'].gt(0).all():
        raise ValueError('十日评价必须覆盖全部 11 个信号日')
    metrics['icir']=metrics.rank_ic/metrics['std']
    metrics['q5_q1_bp']*=10000
    metrics['pass_d10']=(metrics.rank_ic.abs().gt(.03)&metrics.icir.abs().gt(.5)&metrics.rank_ic.mul(metrics.icir).gt(0))
    main=meta.merge(metrics,on=['factor_id','market'],how='left',validate='one_to_one')
    if main.rank_ic.isna().any():
        raise ValueError('登记市场缺少十日指标')
    published=metrics[['factor_id','market','rank_ic','icir','q5_q1_bp','n_days','pass_d10']]
    db.upload({'dtSummaryUpload':published.assign(factor_id=published.factor_id.astype(object),market=published.market.astype(object))})
    db.run('''
        info=select 2025.03.14 as factor_date,symbol(factor_id) as factor_id,symbol(market) as market,
             rank_ic,icir,q5_q1_bp,n_days,pass_d10 from dtSummaryUpload
        gjAppend(dtPath,"十日汇总",info,`factor_date,`factor_id`market`factor_date)
    ''')
    if db.run('exec count(*) from loadTable(dtPath,"十日汇总") where factor_date=2025.03.14')!=len(metrics):
        raise ValueError('十日汇总回查未通过')
    main.to_json(OUT / 'scores_d10.json', orient='records', force_ascii=False, date_format='iso', double_precision=15)
    print('50 registered', int(main.pass_d10.sum()), 'passed in registered scope', 'factors passing any', metrics.loc[metrics.pass_d10,'factor_id'].nunique(), 'stock-days', int(v.n.sum()), flush=True)
    print(main[['factor_id','market','rank_ic','icir','pass_d10']].head(12).to_string(index=False), flush=True)
    return main

if __name__ == '__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action',choices=['submit','report'])
    args=cli.parse_args()
    with open_session() as db:
        print(submit(db)) if args.action=='submit' else report(db)