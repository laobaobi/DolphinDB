"""沪深逐笔汇总。按服务器、脚本版本、日期、频道和股票批次缓存，支持断点续跑。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

import pandas as pd

from publish_research import open_session

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output" / "flow5"


def collect(market, smoke):
    scripts = [ROOT / name for name in ("shanghai_engine_check.dos", "flow_daily.dos")]
    source = "\n".join(p.read_text(encoding="utf8") for p in scripts)
    base = OUT / market
    base.mkdir(parents=True, exist_ok=True)
    with open_session() as db:
        for p in scripts:
            db.run(p.read_text(encoding="utf8"))
        dates = sorted(pd.to_datetime(db.run(
            'exec distinct trade_date from loadTable("dfs://demo_level2_stock_db","snapshot") '
            'where security_id="000001.SZ",trade_date between 2025.03.03:2025.03.31')))
        if len(dates) != 21:
            raise ValueError("交易日历不完整")
        pieces = []
        for day in dates[:1] if smoke else dates:
            d = day.strftime("%Y.%m.%d")
            codes = db.run(f'exec distinct security_id from loadTable("dfs://demo_level2_stock_db","snapshot") '
                           f'where trade_date={d},exchange="{market}"')
            regex = r"(?:00[0-3]|30[01])\d{3}\.SZ"
            # 沪市主板实际代码段 600、601、603、605，加科创板 688、689。
            if market == "SH":
                regex = r"(?:60[0135]|68[89])\d{3}\.SH"
            codes = sorted(c for c in codes if re.fullmatch(regex, c))
            if not codes:
                raise ValueError(f"{d} 股票池为空")
            groups = {0: codes}
            if market == "SH":
                pairs = db.run(f'select distinct security_id,channel_no from loadTable("dfs://demo_level2_stock_db","trade") '
                               f'where trade_date={d},exchange="SH",trade_price>0,trade_qty>0,trade_amt>0,'
                               '((trade_time>=09:30:00.000 and trade_time<11:30:00.000) or '
                               '(trade_time>=13:00:00.000 and trade_time<15:00:00.000))')
                pairs = pairs[pairs.security_id.isin(codes)]
                if pairs.security_id.duplicated().any():
                    raise ValueError("同一股票日出现多个频道，需合并频道再计算")
                groups = {int(ch): sorted(x.security_id) for ch, x in pairs.groupby("channel_no")}
                groups[-1] = sorted(set(codes) - set(pairs.security_id))
            for ch, symbols in groups.items():
                if not symbols:
                    continue
                for start in range(0, len(symbols), 24 if market == "SH" else 48):
                    batch = symbols[start:start + (24 if market == "SH" else 48)]
                    if smoke:
                        batch = batch[:2]
                    arg = json.dumps(batch)
                    key = sha256((source + market + str(ch) + arg).encode()).hexdigest()[:18]
                    file = base / f"{d}_{key}.parquet"
                    if not file.exists():
                        name = "flow5_" + uuid4().hex
                        try:
                            expr = (f"flowSZ({d},{arg})" if market == "SZ" else
                                    f'flowSH({d},{arg},{ch},"{name}")' if ch >= 0 else f"flowPrices({d},{arg})")
                            data = db.run(expr, parallelism=2)
                        finally:
                            if market == "SH" and ch >= 0:
                                db.run(f'try{{dropStreamEngine("{name}")}}catch(ex){{}}')
                        if data.security_id.duplicated().any() or not set(data.security_id).issubset(batch):
                            raise ValueError("股票日汇总键异常")
                        data = data.set_index("security_id").reindex(batch).rename_axis("security_id").reset_index()
                        data["date"] = day
                        tmp = file.with_suffix(".tmp")
                        data.to_parquet(tmp, index=False)
                        tmp.replace(file)
                    pieces.append(file)
                    if smoke:
                        print(pd.read_parquet(file).to_string(index=False), flush=True)
                        return
            print(f"{market} {d} {len(codes)} stocks / {len(pieces)} batches", flush=True)
        frame = pd.concat([pd.read_parquet(f) for f in pieces], ignore_index=True)
        if frame.duplicated(["security_id","date"]).any():
            raise ValueError("合并结果重复")
        tmp = base / "daily.tmp"
        frame.to_parquet(tmp, index=False)
        tmp.replace(base / "daily.parquet")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("market", choices=["SH","SZ"])
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    collect(args.market, args.smoke)
