"""深市 5 日主动大单因子评价与符合 T+1 持有期的开盘价模拟。"""

import argparse
from contextlib import closing
from datetime import date
from getpass import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import dolphindb as ddb
import numpy as np
import pandas as pd

MIN_COVERAGE = 0.95
WINDOW = 5
HALF_LIFE = 5
FACTORS = ["equal", "recent", "open_minus_close"]
DAILY_COLUMNS = [
    "open_price", "close_price", "pre_close", "sign_sum", "sign_n",
    "early_sum", "early_n", "late_sum", "late_n", "matched_amount", "total_amount",
    "amount_unit_mismatch", "order_consistency_mismatch",
]
PILOT = """
000001 000002 000063 000100 000157 000333 000338 000400 000423 000425
000538 000568 000596 000625 000651 000661 000725 000768 000776 000858
000876 000938 000963 000977 002027 002050 002142 002179 002230 002304
""".split()


def fetch_daily(start, end, symbols, output, full_universe=False, batch_size=48):
    """通过只读查询接收股票日级数据。逐笔数据不离开 DolphinDB。"""
    endpoint = urlsplit(os.environ["DOLPHINDB_URL"])
    user = os.getenv("DOLPHINDB_USER") or input("DolphinDB 账号：").strip()
    password = os.getenv("DOLPHINDB_PASSWORD") or getpass("DolphinDB 密码：")
    path = Path(__file__).with_name("shenzhen_daily.dos")
    with closing(ddb.Session(compress=True, enableSSL=endpoint.scheme == "https")) as session:
        port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
        if not session.connect(endpoint.hostname, port, user, password, readTimeout=120):
            raise RuntimeError("DolphinDB 登录失败")
        del password
        source = path.read_text(encoding="utf-8")
        session.run(source)
        days = session.run(
            'exec distinct trade_date from loadTable("dfs://demo_level2_stock_db","snapshot") '
            f'where security_id="000001.SZ", trade_date between {start:%Y.%m.%d}:{end:%Y.%m.%d}'
        )
        calendar = pd.DatetimeIndex(days).sort_values()
        if len(calendar) <= WINDOW + 1:
            raise ValueError("交易日不足，至少需要 7 个交易日才能形成首个完整的评价截面。")

        cache = output / "daily_cache"
        cache.mkdir(parents=True, exist_ok=True)
        # 缓存只存日级汇总。服务器、脚本内容或股票批次变化时，自动使用不同缓存键。
        fingerprint = sha256((endpoint.geturl() + "\n" + source).encode()).hexdigest()
        parts, universe = [], set()
        for day in calendar:
            day_text = day.strftime("%Y.%m.%d")
            if full_universe:
                market_codes = session.run(
                    'exec distinct security_id from loadTable("dfs://demo_level2_stock_db","snapshot") '
                    f'where trade_date={day_text}, exchange="SZ", (security_id like "00%" or security_id like "30%")',
                    parallelism=2,
                )
                day_symbols = sorted({str(x) for x in market_codes if re.fullmatch(r"(?:00[0-3]|30[01])[0-9]{3}\.SZ", str(x))})
                if not day_symbols:
                    raise RuntimeError(f"{day_text} 未发现深市 A 股，停止以免漏数。")
            else:
                day_symbols = symbols
            universe.update(day_symbols)
            print(f"{day_text}: {len(day_symbols)} 只股票待检查", flush=True)
            for offset in range(0, len(day_symbols), batch_size):
                batch = day_symbols[offset:offset + batch_size]
                payload = json.dumps(batch)
                key = sha256((fingerprint + day_text + payload).encode()).hexdigest()[:20]
                checkpoint = cache / f"{day_text}-{key}.json"
                if checkpoint.exists():
                    rows = pd.DataFrame(json.loads(checkpoint.read_text(encoding="utf-8")), columns=["security_id", *DAILY_COLUMNS])
                else:
                    rows = session.run(f"qbtDaily({day_text}, {payload})", parallelism=2)
                    if not set(rows.security_id).issubset(batch) or rows.security_id.duplicated().any():
                        raise RuntimeError(f"{day_text} 的日级输出含有未知或重复股票。")
                    write_json(checkpoint, rows.to_json(orient="records", double_precision=15))
                rows["date"] = day
                parts.append(rows)
                print(f"{day_text}: {min(offset+len(batch), len(day_symbols))}/{len(day_symbols)} 已检查；本批 {len(rows)} 条日级记录", flush=True)
    idx = pd.MultiIndex.from_product([sorted(universe), calendar], names=["security_id", "date"])
    return pd.concat(parts, ignore_index=True).set_index(["security_id", "date"]).reindex(idx)


def make_signals(daily):
    """信号只依赖信号日及之前；未来收益单独生成，不能参与回归选样。"""
    panel = daily.copy()
    panel["coverage"] = panel.matched_amount / panel.total_amount.where(panel.total_amount.gt(0))
    panel["unit_error_share"] = panel.amount_unit_mismatch / panel.total_amount
    panel["order_error_share"] = panel.order_consistency_mismatch / panel.matched_amount
    valid = (
        panel.coverage.ge(MIN_COVERAGE)
        & panel.unit_error_share.le(0.01)
        & panel.order_error_share.le(0.01)
        & panel.sign_n.gt(0) & panel.early_n.gt(0) & panel.late_n.gt(0)
    )

    def rolling(column, weights=None):
        obs = panel[column].where(valid).groupby(level="security_id").rolling(WINDOW)
        reduced = obs.sum() if weights is None else obs.apply(
            lambda a: np.dot(a, weights), raw=True
        )
        return reduced.droplevel(0)

    w = 2.0 ** (-np.arange(WINDOW - 1, -1, -1) / HALF_LIFE)
    panel["equal_raw"] = rolling("sign_sum") / rolling("sign_n")
    panel["recent_raw"] = rolling("sign_sum", w) / rolling("sign_n", w)
    panel["open_minus_close_raw"] = (
        rolling("early_sum") / rolling("early_n") - rolling("late_sum") / rolling("late_n")
    )

    security = panel.groupby(level="security_id")
    last_close = security.close_price.shift(1)
    close5 = security.close_price.shift(WINDOW)
    # 暂用未复权价。前收与上日收盘不一致、或价格无效时，排除受影响窗口。
    adjacent_ok = (
        panel.close_price.gt(0) & last_close.gt(0)
        & panel.pre_close.sub(last_close).abs().le(0.005)
    )
    continuous = (
        adjacent_ok.groupby(level="security_id").rolling(WINDOW).sum().droplevel(0).eq(WINDOW)
    )
    panel["ret5"] = (panel.close_price / close5 - 1).where(continuous)

    # 先独立计算行情标签。标签不参与下方截面回归，也不用于决定信号方向。
    next_open = security.open_price.shift(-1)
    next_close = security.close_price.shift(-1)
    next_total = security.total_amount.shift(-1)
    panel["future_return"] = (next_close / next_open - 1).where(
        next_open.gt(0) & next_close.gt(0) & next_total.gt(0)
    )
    # A 股买入当日不能卖出。信号 t，t+1 开盘买入，t+2 开盘卖出。
    sell_open = security.open_price.shift(-2)
    sell_total = security.total_amount.shift(-2)
    exit_pre_close = security.pre_close.shift(-2)
    panel["strategy_return"] = (sell_open / next_open - 1).where(
        next_open.gt(0) & next_total.gt(0) & sell_open.gt(0) & sell_total.gt(0)
        & next_close.gt(0) & exit_pre_close.sub(next_close).abs().le(0.005)
    )

    raw_names = [f"{factor}_raw" for factor in FACTORS]
    for factor in FACTORS:
        panel[factor] = np.nan
    common = panel.dropna(subset=raw_names + ["ret5"])
    for _, group in common.groupby(level="date"):
        if len(group) < 3 or group.ret5.std() <= 1e-12:
            continue
        x = np.column_stack([np.ones(len(group)), group.ret5])
        y = group[raw_names].to_numpy()
        coefficients = np.linalg.lstsq(x, y, rcond=None)[0]
        panel.loc[group.index, FACTORS] = y - x @ coefficients
    return panel


def evaluate(panel, fee_bps):
    """同一股票日样本上的 IC、五分组、分布以及 Q5 隔夜等权净值。"""
    fee = fee_bps / 10_000
    last_day = panel.index.get_level_values("date").max()
    signals = panel.loc[panel.index.get_level_values("date") < last_day].dropna(subset=FACTORS)
    paired = signals.dropna(subset=["future_return"])
    daily_rows, summaries = [], {}
    for factor in FACTORS:
        records = []
        for day, group in signals.groupby(level="date"):
            x, y = group[factor], group.future_return
            record = {"date": day, "factor": factor, "n": len(group), "n_with_label": int(y.notna().sum())}
            observed = y.notna()
            xo, yo = x[observed], y[observed]
            if len(xo) >= 5 and xo.nunique() > 1 and yo.nunique() > 1:
                record["ic"] = xo.corr(yo)
                record["rank_ic"] = xo.rank(method="average").corr(yo.rank(method="average"))
            # 分组只用信号，不能根据次日是否有收益标签调整持仓。
            # 标签缺失时，标记对应评价缺失，不重分配组内权重。
            if len(x) >= 5:
                rank = x.rank(method="average")
                # 并列信号放同组；组空则不构造当日完整的五分组。
                bucket = (5 * (rank - 0.5) / len(group)).astype(int) + 1
                if bucket.nunique() == 5:
                    if y.notna().all():
                        tier = y.groupby(bucket).mean()
                        for k, value in tier.items():
                            record[f"q{k}"] = value
                        record["q5_minus_q1"] = tier[5] - tier[1]
                    overnight = group.strategy_return
                    if overnight.notna().all():
                        q5 = overnight[bucket.eq(5)].mean()
                        record["q5_net"] = (1 + q5) * (1 - fee) / (1 + fee) - 1
                        record["universe_equal_weight_net"] = (1 + overnight.mean()) * (1 - fee) / (1 + fee) - 1
                        record["excess_net"] = record["q5_net"] - record["universe_equal_weight_net"]
            records.append(record)
        frame = pd.DataFrame(records)
        if frame.empty or "rank_ic" not in frame:
            raise RuntimeError(f"{factor} 没有可评价截面，请检查数据覆盖和日线收益。")
        valid_ic = frame.rank_ic.dropna()
        sigma = valid_ic.std()
        ic_sigma = frame.ic.std()
        excess = frame.get("excess_net", pd.Series(np.nan, index=frame.index))
        excess_sigma = excess.std()
        trade_return = frame.get("q5_net", pd.Series(np.nan, index=frame.index))
        frame["q5_nav"] = (1 + trade_return.fillna(0)).cumprod()
        values = paired[factor]
        summaries[factor] = {
            "ic_days": len(valid_ic),
            "mean_ic": frame.ic.mean(),
            "mean_rank_ic": valid_ic.mean(),
            "icir_unannualized": frame.ic.mean() / ic_sigma if ic_sigma > 0 else None,
            "rank_icir_unannualized": valid_ic.mean() / sigma if sigma > 0 else None,
            "q5_ir_vs_equal_weight_unannualized": excess.mean() / excess_sigma if excess_sigma > 0 else None,
            "stock_days": len(values),
            "mean_stocks_per_day": frame.n.mean(),
            "q5_trade_days": int(trade_return.notna().sum()),
            "q5_net_total": frame.q5_nav.iloc[-1] - 1 if trade_return.notna().any() else None,
            "quantiles": values.quantile([0.05, 0.5, 0.95]).to_dict(),
            "mean_layer_returns": {k: frame[k].mean() for k in ["q1", "q2", "q3", "q4", "q5"] if k in frame},
        }
        daily_rows.append(frame)
    ranks = paired.groupby(level="date")[FACTORS].rank(method="average", pct=True)
    return pd.concat(daily_rows, ignore_index=True), summaries, ranks.corr()


def write_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(value, encoding="utf-8")
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2025, 3, 3))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 3, 31))
    parser.add_argument("--symbols", nargs="+", default=[x + ".SZ" for x in PILOT])
    parser.add_argument("--full-universe", action="store_true", help="按每个交易日发现深市 A 股，分批获取全部日级记录")
    parser.add_argument("--batch-size", type=int, default=48, help="每个只读查询最多检查的股票数")
    parser.add_argument("--publish-results", action="store_true", help="全市场计算结束后把因子和评价发布到深市结果库")
    parser.add_argument("--fee-bps", type=float, default=10.0, help="单边模拟费用，基点")
    parser.add_argument("--daily-input", type=Path, help="用已生成的 factor_values.json 本地复算，不连接 DolphinDB")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("output"))
    args = parser.parse_args()
    if args.start > args.end or not 0 <= args.fee_bps < 10000 or not 1 <= args.batch_size <= 128:
        parser.error("日期范围、费用或批量大小无效")
    if args.daily_input and args.full_universe:
        parser.error("本地复算与全深市重新取数不能同时开启")
    if args.publish_results and not args.full_universe:
        parser.error("自动发布只能用于完整深市样本，请指定 --full-universe。")
    codes = list(dict.fromkeys(x.upper() for x in args.symbols))
    if len(codes) < 5 or any(not re.fullmatch(r"\d{6}\.SZ", x) for x in codes):
        parser.error("至少提供 5 个深市代码，格式为 000400.SZ")
    if args.daily_input:
        daily = pd.DataFrame(json.loads(args.daily_input.read_text(encoding="utf-8")))
        daily["date"] = pd.to_datetime(daily["date"])
        daily = daily.set_index(["security_id", "date"]).sort_index()[DAILY_COLUMNS]
        codes = list(daily.index.get_level_values("security_id").unique())
    else:
        daily = fetch_daily(args.start, args.end, codes, args.output, args.full_universe, args.batch_size)
        codes = list(daily.index.get_level_values("security_id").unique())
    panel = make_signals(daily)
    metrics, summary, correlations = evaluate(panel, args.fee_bps)
    metadata = {
        "sample_symbols": codes,
        "stock_count": len(codes),
        "full_universe_requested": args.full_universe,
        "window": WINDOW,
        "half_life": HALF_LIFE,
        "minimum_daily_amount_coverage": MIN_COVERAGE,
        "fee_bps_per_side": args.fee_bps,
        "calendar": [x.strftime("%Y-%m-%d") for x in daily.index.levels[1]],
        "data_stock_days": int(panel.total_amount.gt(0).sum()),
        "data_stock_days_pass_coverage": int(panel.coverage.ge(MIN_COVERAGE).sum()),
        "overall_amount_coverage": panel.matched_amount.sum() / panel.total_amount.sum(),
        "evaluation": summary,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "summary.json", pd.Series(metadata).to_json(force_ascii=False, indent=2))
    write_json(args.output / "daily_metrics.json", metrics.to_json(orient="records", date_format="iso", indent=2))
    write_json(args.output / "factor_values.json", panel.reset_index().to_json(orient="records", date_format="iso", indent=2))
    write_json(args.output / "factor_correlations.json", correlations.to_json(indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    if args.publish_results:
        from publish_research import open_session, publish_shenzhen

        with open_session() as session:
            publish_shenzhen(session, args.output, "full_shenzhen")


if __name__ == "__main__":
    main()
