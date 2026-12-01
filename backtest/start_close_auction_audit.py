"""试算或提交深市收盘集合竞价余额复核。逐笔数据在 DolphinDB 端聚合。"""

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

from formation_prior import GF, open_session, prior_labels
from publish_team_close import A_SHARE, team_labels


HERE = Path(__file__).resolve().parent
TARGET = 'dfs://cuhk_group2_BZY/集合竞价复核'
PILOT = ['000001.SZ', '000002.SZ', '300750.SZ']


def upload_research_inputs(db):
    spine, days = prior_labels(control_lag=0)
    spine = spine[(spine.exchange == 'SZ') & spine.security_id.str.fullmatch(A_SHARE)].copy()
    spine = spine[['trade_date', 'security_id', 'r5']].merge(
        team_labels(db), on=['trade_date', 'security_id'], how='left', validate='one_to_one')
    exits = pd.Series(days[2:], index=days[:-2])
    spine['return_date'] = pd.to_datetime(spine.trade_date).map(exits).dt.strftime('%Y-%m-%d')
    spine['return_date'] = spine.return_date.where(spine.forward_return.notna(), None)
    db.upload({'caSpine': spine, 'caDaysText': list(days.strftime('%Y-%m-%d'))})
    db.run('''
        caLabels=select date(trade_date) as trade_date,symbol(security_id) as security_id,r5,
            date(return_date) as return_date,forward_return from caSpine
        caDays=date(caDaysText)
        caCal=table(caDays as trade_date,(0..(size(caDays)-1)) as di)
    ''')


def pilot(db):
    db.upload({'caPilotSymbols': PILOT, 'caSource': GF})
    sample = db.run('''
        caPilot=caDaily(2025.03.03,symbol(caPilotSymbols))
        caOldPilot=select trade_date,security_id,close_sell_fill from loadTable(caSource,"order_daily")
            where trade_date=2025.03.03,exchange="SZ",security_id in symbol(caPilotSymbols),isValid(close_sell_fill)
        caCheckLegacy(caPilot,caOldPilot)
        caPilot
    ''')
    if set(sample.security_id) != set(PILOT) or not sample.book_ratio.notna().any():
        raise ValueError('试算股票或有效余额不足')
    print(sample.to_string(index=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--submit', action='store_true', help='通过试算后建实验库并提交全月任务')
    parser.add_argument('--batch-size', type=int, default=256)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error('批次大小须为正整数')
    with open_session() as db:
        for script in ('gtja_snapshot_evaluation.dos', 'close_auction_audit.dos'):
            db.run((HERE / script).read_text(encoding='utf-8'))
        pilot(db)
        if not args.submit:
            return
        upload_research_inputs(db)
        db.upload({'caPath': TARGET, 'caBatchSize': args.batch_size,
                   'caJob': datetime.now().strftime('bzy_close_auction_audit_%m%d_%H%M%S')})
        job = db.run('''
            caOld=select trade_date,security_id,close_sell_fill from loadTable(caSource,"order_daily")
                where trade_date in caDays,exchange="SZ",isValid(close_sell_fill),
                    (security_id like "00%.SZ" or security_id like "30%.SZ")
            caOldKeys=select distinct trade_date,security_id from caOld
            if(size(caOld)==0 or size(caOldKeys)!=size(caOld) or count(distinct(caOld.trade_date))!=size(caDays)){
                throw "Legacy auction panel is incomplete or has duplicate rows"
            }
            if(!existsDatabase(caPath)){database(caPath,VALUE,caDays,engine="TSDB")}
            submitJob(caJob,"BZY closing auction sell-order carry audit",caRun,caPath,caOld,caCal,caLabels,caBatchSize)
        ''')
        print(f'{TARGET} 作业 {job}', flush=True)


if __name__ == '__main__':
    main()
