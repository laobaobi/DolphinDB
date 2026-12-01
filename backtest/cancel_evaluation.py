"""按项目的次日收益口径验收撤单因子，并按条件发布到汇总库。"""

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from run_cancel import CANCEL_DB, prices


SUMMARY_DB = "dfs://cuhk_group2_BZY/汇总"
SUMMARY_TABLE = "撤单活跃度与日内结构"
OUT = Path(__file__).resolve().parents[1] / "output" / "撤单"
FACTORS = {
    "cx_count_per_active_minute": ("每活跃分钟撤单笔数", -1),
    "cx_close_minus_open_count_share": ("尾盘减早盘撤单笔数占比", 1),
    "cx_open_count_share": ("早盘撤单笔数占比", -1),
    "cx_afternoon_vol_share": ("下午撤单股数占比", 1),
}
OLD_TABLES = ["大小单的净流入与分布", "大小单的时段差异与持续性", "长短单与订单执行轨迹",
              "盘口流动性与主动成交行为", "竞价与委托选择"]
SUMMARY_COLUMNS = ["factor_date", "factor_time", "security_id", "exchange", "factor_id",
                   "raw_value", "factor_value", "return_date", "forward_return", "source_db", "source_run"]
SUMMARY_TYPES = "DATE,TIME,SYMBOL,SYMBOL,SYMBOL,DOUBLE,DOUBLE,DATE,DOUBLE,SYMBOL,SYMBOL"
GROUPS = [f"q{i}" for i in range(1, 6)]


def make_values(panel, days, daily):
    sample = panel.merge(daily, on=["trade_date", "security_id", "exchange"], how="left", validate="one_to_one")
    if len(daily.merge(panel, on=["trade_date", "security_id", "exchange"])) != len(daily):
        raise ValueError("撤单股票日不在项目原有股票池中")
    good = (sample["good_rows"].div(sample["raw_events"]).ge(.99)
            & sample["cancel_count"].gt(0) & sample["cancel_qty"].gt(0)
            & sample["active_minute_count"].between(1, 237)
            & sample["open_count"].add(sample["close_count"]).le(sample["cancel_count"])
            & sample["afternoon_qty"].between(0, sample["cancel_qty"]))
    sample["good_day"] = good
    sample["quoted"] = sample[["open_price", "close_price", "total_qty", "total_amount"]].gt(0).all(axis=1)
    audit = sample.groupby(["trade_date", "exchange"], observed=True).agg(
        stocks=("quoted", "sum"), stock_days_with_records=("raw_events", "count"),
        valid_stock_days=("good_day", "sum"), raw_events=("raw_events", "sum"),
        valid_event_rows=("good_rows", "sum"), unique_valid_events=("cancel_count", "sum"),
        raw_cancel_shares=("raw_qty", "sum"), valid_cancel_shares=("cancel_qty", "sum"),
    ).reset_index()
    good = good & sample["quoted"]
    count = sample.loc[good, "cancel_count"]
    sample["cx_count_per_active_minute"] = count.div(sample.loc[good, "active_minute_count"])
    sample["cx_close_minus_open_count_share"] = (
        sample.loc[good, "close_count"].sub(sample.loc[good, "open_count"]).div(count))
    sample["cx_open_count_share"] = sample.loc[good, "open_count"].div(count)
    sample["cx_afternoon_vol_share"] = sample.loc[good, "afternoon_qty"].div(sample.loc[good, "cancel_qty"])

    pieces, cover = [], []
    pos = pd.Series(days[1:], index=days[:-1])
    for market, part in sample.groupby("exchange", observed=True):
        wide = part.set_index(["trade_date", "security_id"]).unstack("security_id").reindex(days)
        close = wide["close_price"].where(wide["quoted"].eq(True))
        continuity = wide["pre_close"].sub(close.shift()).abs().le(.005) & close.gt(0)
        r5 = close.div(close.shift(5)).sub(1).where(continuity.rolling(5).sum().eq(5))
        label = close.div(wide["open_price"]).sub(1).shift(-1)
        for factor in FACTORS:
            raw = wide[factor].rolling(5, min_periods=5).mean().where(r5.notna())
            x = r5.where(raw.notna())
            xc = x.sub(x.mean(axis=1), axis=0)
            yc = raw.sub(raw.mean(axis=1), axis=0)
            denom = (xc**2).sum(axis=1)
            residual = yc.sub(xc.mul((xc * yc).sum(axis=1).div(denom.where(denom > 1e-16)), axis=0))
            cover.append(pd.DataFrame({"trade_date": days, "exchange": market, "factor_id": factor,
                                       "n_eligible": r5.count(axis=1).to_numpy(),
                                       "n_signal": residual.count(axis=1).to_numpy()}))
            packed = pd.concat({"raw_value": raw.stack(), "factor_value": residual.stack(),
                                "forward_return": label.stack()}, axis=1).dropna(subset=["factor_value"])
            packed.index.names = ["factor_date", "security_id"]
            packed = packed.reset_index().assign(exchange=market, factor_id=factor)
            packed["return_date"] = packed["factor_date"].map(pos).where(packed["forward_return"].notna())
            pieces.append(packed)
    return pd.concat(pieces, ignore_index=True), pd.concat(cover, ignore_index=True), audit


def evaluate(values):
    records = []
    for scope in ("ALL", "SH", "SZ"):
        data = values if scope == "ALL" else values.loc[values["exchange"].eq(scope)]
        for (factor, day), rows in data.groupby(["factor_id", "factor_date"], sort=True):
            x = rows["factor_value"]
            y = rows["forward_return"]
            paired = y.notna()
            if paired.sum() < 20:
                continue
            # 与汇总评价相同，在配对次日收益以前确定五分组。
            q = pd.cut(x.rank(pct=True), np.linspace(0, 1, 6), labels=GROUPS)
            group_means = y.groupby(q, observed=False).mean()
            records.append(dict(factor_id=factor, trade_date=day, market=scope, n_signal=len(x),
                                n_label=int(paired.sum()), ic=x[paired].corr(y[paired]),
                                rank_ic=x[paired].rank().corr(y[paired].rank()),
                                spread=group_means["q5"]-group_means["q1"], **group_means.to_dict()))
    result = pd.DataFrame(records)
    if result.empty:
        raise ValueError("没有可评价的股票日")
    return result


def correlations(db, values, first, last):
    db.upload({"cxSummaryDb": SUMMARY_DB, "cxStart": str(first.date()), "cxEnd": str(last.date())})
    frames = [values[["factor_date", "security_id", "exchange", "factor_id", "factor_value"]]]
    for name in OLD_TABLES:
        db.upload({"cxSummaryTable": name})
        frames.append(db.run('''
            select factor_date,security_id,exchange,factor_id,factor_value
            from loadTable(cxSummaryDb,cxSummaryTable)
            where factor_date between date(cxStart):date(cxEnd),isValid(factor_value)
        '''))
    combined = pd.concat(frames, ignore_index=True)
    combined["factor_date"] = pd.to_datetime(combined["factor_date"]).dt.normalize()
    combined = combined[combined["factor_date"].between(first, last)]
    if combined.duplicated(["factor_date", "security_id", "factor_id"]).any():
        raise ValueError("相关性输入有重复键")
    records = []
    for scope in ("ALL", "SH", "SZ"):
        pool = combined if scope == "ALL" else combined.loc[combined["exchange"].eq(scope)]
        ids = pool.groupby("factor_id")["exchange"].nunique()
        eligible = ids.index[ids.eq(2 if scope == "ALL" else 1)]
        for day, rows in pool.groupby("factor_date"):
            wide = rows.pivot(index="security_id", columns="factor_id", values="factor_value").reindex(columns=eligible)
            matrix = wide.corr(method="spearman", min_periods=20)
            for factor in FACTORS.keys() & set(matrix):
                records.extend((scope, day, factor, other, coefficient)
                               for other, coefficient in matrix[factor].drop(index=factor).dropna().items())
    if not records:
        raise ValueError("缺少可配对的因子截面")
    return (pd.DataFrame(records, columns=["market", "trade_date", "factor_id", "other", "rho"])
            .groupby(["market", "factor_id", "other"], as_index=False)
            .agg(n_days=("rho", "size"), rho=("rho", "mean")))


def shortlist(metrics, coverage, pairs):
    rows, ready = [], []
    for (factor, market), group in metrics.groupby(["factor_id", "market"]):
        direction = FACTORS[factor][1]
        ic = group.sort_values("trade_date")["rank_ic"].dropna()
        half = len(ic) // 2
        rows.append(dict(factor_id=factor, market=market, n_days=len(ic), min_stocks=group["n_label"].min(),
                         rank_ic=ic.mean(), rank_icir=ic.mean()/ic.std() if ic.std() > 0 else np.nan,
                         same_sign_days=ic.mul(direction).gt(0).sum(), q5_q1_bp=group["spread"].mean()*10000,
                         first_ic=ic.iloc[:half].mean(), last_ic=ic.iloc[half:].mean()))
    stats = pd.DataFrame(rows)
    decisions = []
    for factor, (name, direction) in FACTORS.items():
        sample = stats.loc[stats["factor_id"].eq(factor)].set_index("market")
        cov = coverage.loc[coverage["factor_id"].eq(factor) & coverage["n_eligible"].gt(0)].copy()
        cov["rate"] = cov["n_signal"].div(cov["n_eligible"])
        min_cover = cov["rate"].min()
        prior = pairs.loc[pairs["factor_id"].eq(factor) & ~pairs["other"].isin(FACTORS)].copy()
        prior["magnitude"] = prior["rho"].abs()
        strongest = prior.sort_values("magnitude", ascending=False).head(1)
        checks = []
        if set(sample.index) != {"ALL", "SH", "SZ"} or not sample["n_days"].eq(15).all():
            checks.append("不足15个完整评价日")
        elif (sample.at["ALL", "rank_ic"]*direction < .03 or sample.at["ALL", "same_sign_days"] < 9
              or not sample["rank_ic"].mul(direction).gt(0).all()
              or not sample["q5_q1_bp"].mul(direction).gt(0).all()
              or not sample.loc["ALL", ["first_ic", "last_ic"]].mul(direction).gt(0).all()):
            checks.append("Rank IC、分层或跨市场和分段同向性未达标")
        if not min_cover >= .90:
            checks.append("单日单市场覆盖低于90%")
        if (prior.groupby("market")["other"].nunique().to_dict() != {"ALL": 27, "SH": 27, "SZ": 33}
                or prior["n_days"].min() != 15):
            checks.append("旧因子配对不足")
        if prior["magnitude"].max() >= .75:
            peer = strongest.iloc[0]
            checks.append(f"与 {peer['other']} 的 {peer['market']} 秩相关达 {peer['rho']:+.3f}")
        if not checks:
            ready.append(factor)
        decisions.append(dict(factor_id=factor, name=name, min_coverage=min_cover,
                              closest_old=strongest["other"].iloc[0] if len(strongest) else "",
                              closest_market=strongest["market"].iloc[0] if len(strongest) else "",
                              closest_rho=strongest["rho"].iloc[0] if len(strongest) else np.nan,
                              decision="；".join(checks) if checks else "通过"))
    decision = pd.DataFrame(decisions).set_index("factor_id")
    selected = []
    scores = stats.loc[stats["market"].eq("ALL")].set_index("factor_id")["rank_ic"].abs()
    for factor in sorted(ready, key=lambda key: -scores[key]):
        candidate_pairs = pairs.loc[pairs["factor_id"].eq(factor) & pairs["other"].isin(selected)]
        if len(candidate_pairs) != 3*len(selected) or candidate_pairs["n_days"].ne(15).any():
            decision.at[factor, "decision"] = "与已选撤单因子的配对不足"
        elif candidate_pairs["rho"].abs().ge(.75).any():
            peer = candidate_pairs.loc[candidate_pairs["rho"].abs().idxmax()]
            decision.at[factor, "decision"] = f"与{FACTORS[peer['other']][0]}重合（{peer['market']}，{peer['rho']:+.3f}）"
        else:
            selected.append(factor)
    return stats, decision.reset_index(), selected


def publish(db, values, metrics, selected, tag):
    db.upload({"cxPath": CANCEL_DB, "cxSummaryDb": SUMMARY_DB, "cxSummaryTable": SUMMARY_TABLE,
               "cxTag": tag})
    for _, rows in values.groupby("exchange"):
        # 上传结果表和收益标签，逐笔撤单、分钟明细和原委托均留在服务端。
        payload = rows.copy()
        for key in ("security_id", "exchange", "factor_id"):
            payload[key] = payload[key].astype(object)
        for key in ("factor_date", "return_date"):
            payload[key] = payload[key].dt.strftime("%Y-%m-%d").astype(object).where(payload[key].notna(), None)
        db.upload({"cxValues": payload})
        db.run('''
            cxPublish=select date(factor_date) as factor_date,15:00:00.000 as factor_time,
                symbol(security_id) as security_id,symbol(exchange) as exchange,symbol(factor_id) as factor_id,
                raw_value,factor_value,date(return_date) as return_date,forward_return,
                cxPath as source_db,cxTag as source_run from cxValues
        ''')
        save_table(db, CANCEL_DB, "factor_values_5d", "factor_date", "cxPublish", ["factor_id", "security_id", "factor_date"])

    daily = metrics.copy()
    daily["trade_date"] = daily["trade_date"].dt.strftime("%Y-%m-%d").astype(object)
    daily[["factor_id", "market"]] = daily[["factor_id", "market"]].astype(object)
    db.upload({"cxMetricsInput": daily})
    db.run('''cxMetrics=select date(trade_date) as trade_date,symbol(factor_id) as factor_id,
        symbol(market) as market,n_signal,n_label,ic,rank_ic,spread,q1,q2,q3,q4,q5 from cxMetricsInput''')
    save_table(db, CANCEL_DB, "daily_evaluation_5d", "trade_date", "cxMetrics", ["factor_id", "market", "trade_date"])

    verify_values(db, CANCEL_DB, "factor_values_5d", values)
    count = db.run('exec count(*) from loadTable(cxPath,"daily_evaluation_5d") where trade_date between 2025.03.10:2025.03.28')
    if count != len(metrics):
        raise ValueError("日度评价写入回查行数不符")
    if selected:
        promote(db, values, selected, tag)


def promote(db, values, selected, tag):
    db.upload({"cxPath": CANCEL_DB, "cxSelected": selected, "cxTag": tag})
    db.run('''cxPromoted=select factor_date,factor_time,security_id,exchange,factor_id,
        raw_value,factor_value,return_date,forward_return,symbol(source_db) as source_db,
        symbol(source_run) as source_run from loadTable(cxPath,"factor_values_5d")
        where factor_date between 2025.03.10:2025.03.31,source_run=cxTag,factor_id in cxSelected''')
    save_table(db, SUMMARY_DB, SUMMARY_TABLE, "factor_date", "cxPromoted", ["factor_id", "security_id", "factor_date"])
    verify_values(db, SUMMARY_DB, SUMMARY_TABLE, values[values["factor_id"].isin(selected)])


def verify_values(db, path, table, expected):
    db.upload({"cxReadPath": path, "cxReadTable": table})
    actual = db.run('''select count(*) as n from loadTable(cxReadPath,cxReadTable)
        where factor_date between 2025.03.10:2025.03.31,source_run=cxTag group by factor_id,exchange''')
    wanted = expected.groupby(["factor_id", "exchange"]).size().to_dict()
    if {(r.factor_id, r.exchange): int(r.n) for r in actual.itertuples()} != wanted:
        raise ValueError(f"{table} 写入回查行数不符")


def save_table(db, path, name, date_column, variable, keys):
    db.upload({"cxWritePath": path, "cxWriteTable": name, "cxPartition": date_column, "cxKeys": keys})
    db.run(f'''
        if(!existsTable(cxWritePath,cxWriteTable)){{
            createPartitionedTable(database(cxWritePath),{variable},cxWriteTable,cxPartition,
                                   sortColumns=cxKeys,keepDuplicates=LAST)
        }}
    ''')
    if path == SUMMARY_DB:
        schema = db.run("schema(loadTable(cxWritePath,cxWriteTable)).colDefs")
        if list(schema["name"]) != SUMMARY_COLUMNS or list(schema["typeString"]) != SUMMARY_TYPES.split(","):
            raise ValueError("汇总表字段与评价接口不匹配")
    db.run(f"tableInsert(loadTable(cxWritePath,cxWriteTable),{variable})")


def save_report(dest, stats, decision, metrics, audit, selected):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(12, 7), layout="constrained")
    for ax, factor in zip(axes.flat, FACTORS):
        group = metrics.loc[metrics["factor_id"].eq(factor) & metrics["market"].eq("ALL")]
        curves = (1 + group.set_index("trade_date")[GROUPS].dropna()).cumprod() - 1
        curves.mul(100).plot(ax=ax, title=factor, legend=False)
        ax.set(xlabel=None, ylabel="Cumulative return (%)")
        ax.axhline(0, color="0.7", linewidth=.6)
    axes.flat[0].legend(ncol=5)
    fig.savefig(dest / "quantile_returns.png", dpi=150)
    plt.close(fig)

    lines = ["# 沪深逐笔撤单五日实验", "",
             "股票池为项目原有沪深 A 股。计算使用 2025 年 3 月 3–31 日共 21 个交易日，"
             "评价信号日期为 3 月 10–28 日，共 15 天。收益为下一交易日收盘价除以开盘价减一。", "",
             "沪市从逐笔委托表读取 `D`，深市从逐笔成交表读取 `4`。连续竞价采用 09:30–11:30 和 13:00–14:57，"
             "边界左闭右开。早盘用 09:30–10:00，尾盘用 14:27–14:57。时段为项目固定口径。", "",
             "每分钟活跃度以出现至少一笔撤单的分钟为分母。早盘、尾盘笔数占比除以全天撤单笔数，"
             "下午撤单量占比按股数。四项均取连续五个有效交易日的等权均值，再在沪、深市场各自对过去五日收益做截面回归取残差。", "",
             "准入要求每个可计算交易日两市各有至少 90% 的有效信号，沪深合并的平均 Rank IC 沿研报方向至少 0.03，"
             "至少 9 日同向，沪深各自和合并样本的 Rank IC、Q5−Q1 均同向，合并样本前后半段 Rank IC 同向。"
             "新旧因子逐日截面 Spearman 平均相关和拟入选新因子两两的绝对相关都须低于 0.75。", "",
             "| 因子 | 市场 | 评价日数 | 平均 Rank IC | 研报同向日 | Q5−Q1（bp） |",
             "|---|---|---:|---:|---:|---:|"]
    for row in stats.itertuples():
        name = FACTORS[row.factor_id][0]
        lines.append(f"| {name} | {row.market} | {row.n_days} | {row.rank_ic:+.5f} | {row.same_sign_days} | {row.q5_q1_bp:+.2f} |")
    lines.extend(["", "| 因子 | 最低市场日覆盖率 | 最接近的旧因子 | 准入结果 |", "|---|---:|---|---|"])
    for row in decision.itertuples():
        lines.append(f"| {row.name} | {row.min_coverage:.2%} | {row.closest_old}（{row.closest_market}，{row.closest_rho:+.3f}） | {row.decision} |")
    lines.extend(["", "## 数据核对", "", "| 市场 | 撤单记录 | 有效去重撤单 | 有效股票日 |", "|---|---:|---:|---:|"])
    for market, part in audit.groupby("exchange"):
        lines.append(f"| {market} | {int(part.raw_events.sum()):,} | {int(part.unique_valid_events.sum()):,} | {int(part.valid_stock_days.sum()):,} |")
    admission = (f"已写入汇总表 `{SUMMARY_TABLE}` 的因子为 " + "、".join(FACTORS[item][0] for item in selected) + "。"
                 if selected else "本轮没有因子达到汇总准入条件。")
    lines.extend(["", admission, "这段样本用于初筛。跨月份稳定性仍需额外交易日检验。", "",
                  "![沪深合并五分组累计收益](quantile_returns.png)", "",
                  "分层收益用于预测力评价，按可配对次日收益的组内成员等权计算。", ""])
    (dest / "README.md").write_text("\n".join(lines), encoding="utf-8")


def run_evaluation(db):
    panel, days = prices()
    db.upload({"cxPath": CANCEL_DB})
    daily = db.run('select * from loadTable(cxPath,"cancel_daily") where trade_date between 2025.03.03:2025.03.31')
    daily["trade_date"] = pd.to_datetime(daily["trade_date"]).dt.normalize()
    if daily.groupby("exchange")["trade_date"].nunique().to_dict() != {"SH": 21, "SZ": 21}:
        raise ValueError("逐日聚合作业还没有覆盖完整的沪深 21 个交易日")
    values, coverage, audit = make_values(panel, days, daily)
    metrics = evaluate(values)
    pairs = correlations(db, values, days[5], days[-2])
    stats, decision, selected = shortlist(metrics, coverage, pairs)
    tag = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest = OUT / tag
    dest.mkdir(parents=True)
    for name, table in [("data_quality", audit), ("signal_coverage", coverage), ("daily_evaluation", metrics),
                        ("summary", stats), ("correlations", pairs), ("admission", decision)]:
        table.to_csv(dest / f"{name}.csv", index=False, encoding="utf-8-sig")
    print(stats.to_string(index=False), flush=True)
    print(decision.to_string(index=False), flush=True)
    print(f"OUTPUT {dest}", flush=True)
    publish(db, values, metrics, selected, tag)
    save_report(dest, stats, decision, metrics, audit, selected)
    print(f"PUBLISHED {len(values):,} experiment rows; summary factors {selected}", flush=True)
    return dest, stats, decision, selected
