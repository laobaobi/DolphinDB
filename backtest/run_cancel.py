"""运行沪深逐笔撤单的五日实验。原始事件在 DolphinDB 端聚合。"""

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

from publish_research import SHENZHEN, open_session


HERE = Path(__file__).resolve().parent
PRICE_ROOT = HERE / "output" / "flow5"
CANCEL_DB = "dfs://cuhk_group2_BZY/撤单"
PRICE_COLUMNS = ["date", "security_id", "open_price", "close_price", "pre_close", "total_qty", "total_amount"]


def prices():
    panel = pd.concat([
        pd.read_parquet(PRICE_ROOT / market / "daily.parquet", columns=PRICE_COLUMNS).assign(exchange=market)
        for market in ("SH", "SZ")
    ], ignore_index=True).rename(columns={"date": "trade_date"})
    panel["trade_date"] = pd.to_datetime(panel["trade_date"]).dt.normalize()
    panel["security_id"] = panel["security_id"].astype(object)
    if panel.duplicated(["trade_date", "security_id"]).any():
        raise ValueError("已有行情出现重复股票日")
    days = pd.DatetimeIndex(panel["trade_date"].unique()).sort_values()
    if len(days) != 21:
        raise ValueError("需要项目原有的 21 个交易日")
    return panel, days


def submit(db):
    panel, days = prices()
    universe = panel[["trade_date", "security_id", "exchange"]].copy()
    universe["trade_date"] = universe["trade_date"].dt.strftime("%Y-%m-%d")
    db.upload({"cxPath": CANCEL_DB, "cxRef": SHENZHEN, "cxInput": universe,
               "cxDateStrings": list(days.strftime("%Y-%m-%d"))})
    db.run((HERE / "cancel_daily.dos").read_text(encoding="utf-8"))
    db.run('''
        if(!existsDatabase(cxPath)){
            ref=schema(database(cxRef))
            if(ref.partitionType!=VALUE or ref.partitionSchema.type()!=DATE){throw "Invalid reference schema"}
            database(cxPath,VALUE,ref.partitionSchema,engine="TSDB")
        }
        cxUniverse=select date(trade_date) as trade_date,symbol(security_id) as security_id,
                          symbol(exchange) as exchange from cxInput
        cxDays=date(cxDateStrings)
    ''')
    tag = datetime.now().strftime("%m%d%H%M%S")
    return db.run(f'submitJob("bzy_cancel_{tag}","BZY L2 cancellation daily",cxCollect,cxPath,cxUniverse,cxDays)')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submit", action="store_true", help="提交逐日聚合批作业")
    parser.add_argument("--evaluate", action="store_true", help="评估完成的实验并写入达到准入门槛的因子")
    args = parser.parse_args()
    if args.submit == args.evaluate:
        parser.error("请选择 --submit 或 --evaluate")
    with open_session() as db:
        if args.submit:
            print(submit(db), flush=True)
        else:
            from cancel_evaluation import run_evaluation

            run_evaluation(db)


if __name__ == "__main__":
    main()
