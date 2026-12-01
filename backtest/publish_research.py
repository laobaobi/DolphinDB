"""把已核对的深市因子、分层评价和沪市小样本质量结果写到两个独立结果库。"""

import argparse
from contextlib import closing, contextmanager
from getpass import getpass
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import dolphindb as ddb
import pandas as pd

DIR = Path(__file__).resolve().parent
SHENZHEN = "dfs://cuhk_group2_BZY/深市主研究"
SHANGHAI = "dfs://cuhk_group2_BZY/沪市订单还原"


def write_table(session, path, table, payload, sort_keys):
    """以日期分区和固定排序键保存，重跑同一批次时保留最新一条。"""
    session.run(f"""
        if(!existsDatabase("{path}")){{throw "Target research database is missing."}}
        if(!existsTable("{path}", "{table}")){{
            handle=database("{path}")
            createPartitionedTable(handle,{payload},"{table}","trade_date",
                                   sortColumns={json.dumps(sort_keys)},keepDuplicates=LAST)
        }}
        tableInsert(loadTable("{path}","{table}"),{payload})
    """)


def publish_shenzhen(session, results, run_id):
    """只写日频结果与评价，不把原始行情或日级取数缓存上传到结果库。"""
    factors = pd.DataFrame(json.loads((results / "factor_values.json").read_text(encoding="utf-8")))
    values = factors.melt(
        id_vars=["security_id", "date", "coverage", "ret5", "future_return", "strategy_return"],
        value_vars=["equal", "recent", "open_minus_close"],
        var_name="factor_id", value_name="factor_value",
    ).dropna(subset=["factor_value"])
    values["run_id"] = run_id
    values["date"] = pd.to_datetime(values["date"]).dt.strftime("%Y-%m-%d")
    session.upload({"qbUploadedFactors": values})
    session.run("""
        qbFactors=select date(temporalParse(date,"yyyy-MM-dd")) as trade_date,
                         symbol(security_id) as security_id, symbol(run_id) as run_id,
                         symbol(factor_id) as factor_id, double(factor_value) as factor_value,
                         double(coverage) as coverage, double(ret5) as ret5,
                         double(future_return) as future_return, double(strategy_return) as strategy_return
                  from qbUploadedFactors
    """)
    write_table(session, SHENZHEN, "factor_values_5d", "qbFactors", ["run_id","factor_id","security_id","trade_date"])
    metrics = pd.DataFrame(json.loads((results / "daily_metrics.json").read_text(encoding="utf-8")))
    metrics["run_id"] = run_id
    metrics["date"] = pd.to_datetime(metrics["date"]).dt.strftime("%Y-%m-%d")
    session.upload({"qbUploadedMetrics": metrics})
    session.run("""
        qbMetrics=select date(temporalParse(date,"yyyy-MM-dd")) as trade_date,
                         symbol(run_id) as run_id, symbol(factor) as factor_id,
                         int(n) as n, int(n_with_label) as n_with_label,
                         double(ic) as ic, double(rank_ic) as rank_ic,
                         double(q1) as q1, double(q2) as q2, double(q3) as q3,
                         double(q4) as q4, double(q5) as q5,
                         double(q5_minus_q1) as q5_minus_q1,
                         double(q5_net) as q5_net, double(q5_nav) as q5_nav
                  from qbUploadedMetrics
    """)
    write_table(session, SHENZHEN, "daily_evaluation_5d", "qbMetrics", ["run_id","factor_id","trade_date"])
    for name, want in (("factor_values_5d", len(values)), ("daily_evaluation_5d", len(metrics))):
        size = session.run(f'exec count(*) from loadTable("{SHENZHEN}","{name}") where run_id={json.dumps(run_id)}')
        if size != want:
            raise RuntimeError(f"深市结果表 {name} 行数异常，期望 {want}，收到 {size}")
        print(name, size, flush=True)


def publish_shanghai(session):
    """保存有原委托金额证据的还原样本和逐股票日质量汇总。"""
    session.run((DIR / "shanghai_order_audit.dos").read_text(encoding="utf-8"))
    for day in ["2025.03.03", "2025.03.17", "2025.03.31"]:
        session.run(f"""
            qbOrders=qbtShanghaiAudit({day},["600000.SH","600519.SH","601398.SH","603259.SH"])
            qbAudit=select count(*) as active_orders,
                            sum(filled_amount) as observed_amount,
                            sum(iif(add_n==1 and resting_price>0 and remaining_qty>0,filled_amount,0.0)) as direct_amount,
                            sum(iif(priceable,filled_amount,0.0)) as priceable_amount,
                            sum(iif(priceable and pre_add_qty>0,1,0)) as partial_restored_orders,
                            sum(iif(isNull(add_n),filled_amount,0.0)) as no_resting_order_amount
                     from qbOrders group by trade_date, security_id
            qbRestored=select trade_date, security_id, channel_no, order_side, order_id,
                             remaining_qty, pre_add_qty, reconstructed_qty,
                             resting_price, reconstructed_amount, filled_amount
                       from qbOrders where priceable and pre_add_qty>0
        """, parallelism=2)
        write_table(session, SHANGHAI, "restore_audit", "qbAudit", ["security_id","trade_date"])
        write_table(session, SHANGHAI, "partial_orders_sample", "qbRestored",
                    ["security_id","order_side","channel_no","order_id"])
        print("Shanghai", day, flush=True)
    print(session.run(
        f'select count(*) as stock_days, sum(partial_restored_orders) as restored_orders, '
        f'sum(priceable_amount)/sum(observed_amount) as amount_coverage, '
        f'sum(direct_amount)/sum(observed_amount) as direct_coverage, '
        f'sum(no_resting_order_amount)/sum(observed_amount) as no_rest_order_share '
        f'from loadTable("{SHANGHAI}","restore_audit")'
    ).to_string(index=False), flush=True)


@contextmanager
def open_session():
    endpoint = urlsplit(os.environ["DOLPHINDB_URL"])
    user = os.getenv("DOLPHINDB_USER") or input("DolphinDB 账号：").strip()
    password = os.getenv("DOLPHINDB_PASSWORD") or getpass("DolphinDB 密码：")
    with closing(ddb.Session(compress=True, enableSSL=endpoint.scheme == "https")) as session:
        port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
        if not session.connect(endpoint.hostname, port, user, password, readTimeout=120):
            raise RuntimeError("DolphinDB 登录失败")
        del password
        yield session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shenzhen-results", type=Path)
    parser.add_argument("--run-id", choices=["pilot30", "full_shenzhen"], default="pilot30")
    parser.add_argument("--shanghai", action="store_true")
    args = parser.parse_args()
    if not args.shenzhen_results and not args.shanghai:
        parser.error("至少选择一项要发布的研究结果。")
    with open_session() as session:
        if args.shenzhen_results:
            publish_shenzhen(session, args.shenzhen_results, args.run_id)
        if args.shanghai:
            publish_shanghai(session)


if __name__ == "__main__":
    main()
