"""二十个五日资金流因子的统一计算、逐日截面评价与可追踪的多头持仓模拟。"""
import argparse
from functools import lru_cache
from importlib import import_module
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output" / "flow5"
FACTORS = [import_module("factors_5d." + p.stem) for p in sorted((ROOT / "factors_5d").glob("f*.py"))]
FEE = .001


class FiveDays:
    """股票×日期矩阵采用完整交易日历，缺失交易日不能被五日窗口跨越。"""
    def __init__(self, panel):
        self.p = panel
        self.valid = ((panel.matched_amount / panel.total_amount >= .95)
                      & (panel.unit_err / panel.total_amount <= .01)
                      & (panel.order_err / panel.matched_amount <= .01)
                      & (panel.sn > 0) & (panel.early_n > 0) & (panel.late_n > 0))

    @lru_cache(maxsize=None)
    def col(self, key):
        return self.p[key].where(self.valid).unstack('security_id')

    @lru_cache(maxsize=None)
    def total(self, key):
        return self.col(key).rolling(5, min_periods=5).sum()

    def mean(self, num, denom):
        return self.total(num) / self.total(denom).replace(0, np.nan)

    def decay(self, key):
        x = self.col(key)
        return sum(2 ** (-d / 5) * x.shift(d) for d in range(5))

    @lru_cache(maxsize=None)
    def moments(self, kind):
        if kind == 'sign':
            a, b = self.mean('s1','sn'), self.mean('s2','sn')
            c, d = a, b  # 三值方向 s 的三次等于 s，四次等于平方。
        else:
            a, b, c, d = [self.mean(k, 'mn') for k in ('v1','v2','v3','v4')]
        var = (b - a*a).clip(lower=0)
        positive = var.where(var > 1e-14)
        return (np.sqrt(var), (c - 3*a*b + 2*a**3) / positive**1.5,
                (d - 4*a*c + 6*a*a*b - 3*a**4) / positive**2)

    def hour_std(self):
        return np.sqrt((self.mean('hour2','hour_n') - self.mean('hour1','hour_n')**2).clip(lower=0))

    def today_vs_previous(self):
        n, d = self.col('s1'), self.col('sn')
        return n/d - n.shift().rolling(4).sum()/d.shift().rolling(4).sum()


def inputs(frame):
    dates = pd.DatetimeIndex(sorted(frame.date.unique()), name="date")
    codes = sorted(frame.security_id.unique())
    idx = pd.MultiIndex.from_product([dates,codes], names=['date','security_id'])
    return frame.set_index(['date','security_id']).reindex(idx).sort_index()


def signals(panel):
    w = FiveDays(panel)
    closing = panel.close_price.unstack()
    prior = panel.pre_close.unstack()
    valid = closing.gt(0) & closing.shift().gt(0) & prior.sub(closing.shift()).abs().le(.005)
    r5 = (closing / closing.shift(5) - 1).where(valid.rolling(5).sum().eq(5))
    rows, raws = {}, {}
    for f in FACTORS:
        a = f.compute(w).replace([np.inf,-np.inf],np.nan).where(r5.notna())
        x = r5.where(a.notna())
        xc = x.sub(x.mean(axis=1),axis=0)
        yc = a.sub(a.mean(axis=1),axis=0)
        denom = (xc**2).sum(axis=1)
        beta = (xc*yc).sum(axis=1) / denom.where(denom>1e-16)
        residual = yc - xc.mul(beta,axis=0)
        rows[f.ID] = residual.stack()
        raws[f.ID] = a.stack()
    return pd.DataFrame(rows), pd.DataFrame(raws), r5


def portfolio(prices, targets, first, last):
    """开盘先卖上期可卖持仓，再用现金等权买入。无法买入的份额留现金，无法卖出的继续持有。"""
    dates, n = prices["open_price"].shape
    holdings = np.zeros(n)
    marks = np.zeros(n)
    prev_close = np.full(n,np.nan)
    cash = 1.
    records = []
    for j in range(first,last+1):
        op, cl, pre, up, down, qty = [prices[k][j] for k in
            ('open_price','close_price','pre_close','price_up','price_down','total_qty')]
        # 前收突变时按参考前收调整份额，以维持除权前后的理论市值连续；并记录涉及的持仓数。
        adj = (holdings>0) & (pre>0) & (prev_close>0) & (abs(pre-prev_close)>.005)
        holdings[adj] *= prev_close[adj] / pre[adj]
        marks[adj] = pre[adj]
        traded = (op>0) & (qty>0)
        marks = np.where(traded,op,marks)
        capital = cash + np.dot(holdings,marks)
        sell = traded & ((~np.isfinite(down)) | (down<=0) | (op>down+.0001))
        locked = (holdings>0) & ~sell
        sell_value = np.dot(holdings[sell],op[sell])
        cash += sell_value * (1-FEE)
        holdings[sell] = 0.
        blocked_weight = 0.
        bought = 0.
        if j < last:
            target = targets[j-1]
            buy = target & traded & ((~np.isfinite(up)) | (up<=0) | (op<up-.0001))
            budget = cash / max(1, target.sum())
            blocked_weight = budget * (target & ~buy).sum() / capital
            bought = budget*buy.sum()/(1+FEE)
            holdings[buy] += budget / ((1+FEE)*op[buy])
            cash -= bought*(1+FEE)
        nav = cash + np.dot(holdings,marks)
        records.append(dict(nav=nav,blocked_buy=blocked_weight,locked_value=np.dot(holdings[locked],marks[locked])/capital,
                            adjusted_positions=int(adj.sum()), turnover=(bought+sell_value)/capital))
        marks = np.where((cl>0) & (qty>0),cl,marks)
        prev_close = np.where((cl>0) & (qty>0),cl,prev_close)
    return pd.DataFrame(records)


def research(market, frame, dest):
    dest.mkdir(parents=True, exist_ok=True)
    panel = inputs(frame)
    values, raw, r5 = signals(panel)
    prices = {k:panel[k].unstack() for k in ('open_price','close_price','pre_close','price_up','price_down','total_qty')}
    dates = prices['open_price'].index
    codes = prices['open_price'].columns
    ret = (prices['close_price']/prices['open_price']-1).where(
        (prices['open_price']>0) & (prices['close_price']>0) & (prices['total_qty']>0)).shift(-1)
    ret = ret.where(panel.total_amount.unstack().shift(-1)>0)
    px = {k:v.to_numpy(dtype=float) for k,v in prices.items()}
    results, hist, summaries = [], [], []
    for f in FACTORS:
        mat = values[f.ID].unstack().reindex(index=dates,columns=codes)
        targets = mat.notna().to_numpy()
        top = np.zeros_like(targets)
        prev = None
        daily = []
        for j, day in enumerate(dates[:-1]):
            x = mat.iloc[j].dropna()
            if len(x)<5:
                continue
            y = ret.loc[day,x.index]
            b = (5*(x.rank()-.5)/len(x)).astype(int)+1
            if b.nunique()!=5:
                raise ValueError(f"{f.ID} {day} 无法形成五层")
            top[j] = codes.isin(b.index[b==5])
            z = x[y.notna()]
            yz = y[z.index]
            common = x.index.intersection(prev.index) if prev is not None else []
            out = dict(date=day,factor=f.ID,n=len(x),n_label=len(z),
                       ic=z.corr(yz),rank_ic=z.rank().corr(yz.rank()),
                       autocorr=x.loc[common].rank().corr(prev.loc[common].rank()) if len(common)>1 else np.nan,
                       p05=x.quantile(.05),p50=x.quantile(.5),p95=x.quantile(.95))
            for k in range(1,6):
                gy = y[b==k]
                out[f'q{k}'] = gy.mean()
                out[f'cov{k}'] = gy.notna().mean()
            out['spread'] = out['q5']-out['q1']
            daily.append(out)
            prev = x
        daily = pd.DataFrame(daily)
        first = dates.get_loc(daily.date.min())+1
        last = len(dates)-1
        strat = portfolio(px,top,first,last)
        bench = portfolio(px,targets,first,last)
        strat['benchmark'] = bench.nav
        strat['date'] = dates[first:last+1]
        strat['factor'] = f.ID
        # 首个开盘买入的成本计入初值 1。IR 用相邻开盘区间，首笔成本计入第一个区间。
        strategy_r = strat.nav.pct_change().iloc[1:].copy()
        benchmark_r = strat.benchmark.pct_change().iloc[1:].copy()
        strategy_r.iloc[0] = strat.nav.iloc[1]-1
        benchmark_r.iloc[0] = strat.benchmark.iloc[1]-1
        ex = strategy_r - benchmark_r
        peaks = np.maximum.accumulate(np.r_[1.,strat.nav])
        def ir(s):
            return s.mean()/s.std() if s.std()>0 else np.nan
        summary = dict(market=market,factor=f.ID,name=f.NAME,kind=f.KIND,days=len(daily),n=daily.n_label.mean(),
                       ic=daily.ic.mean(),rank_ic=daily.rank_ic.mean(),icir=ir(daily.ic),rank_icir=ir(daily.rank_ic),
                       rank_win=(daily.rank_ic>0).mean(),spread=daily.spread.mean(),
                       net=strat.nav.iloc[-1]-1,benchmark=strat.benchmark.iloc[-1]-1,
                       excess=strat.nav.iloc[-1]/strat.benchmark.iloc[-1]-1,ir=ir(ex),
                       drawdown=(np.r_[1.,strat.nav]/peaks-1).min(),autocorr=daily['autocorr'].mean(),
                       p05=daily.p05.mean(),p50=daily.p50.mean(),p95=daily.p95.mean(),
                       min_layer_coverage=daily[[f'cov{k}' for k in range(1,6)]].min().min(),
                       max_locked=strat.locked_value.max(),max_blocked_buy=strat.blocked_buy.max())
        summary.update({f'q{k}':daily[f'q{k}'].mean() for k in range(1,6)})
        summaries.append(summary)
        results.append(daily)
        hist.append(strat)
    metrics = pd.concat(results,ignore_index=True)
    nav = pd.concat(hist,ignore_index=True)
    for name,data in [('metrics',metrics),('nav',nav),('summary',pd.DataFrame(summaries))]:
        data.to_csv(dest / (name+'.csv'), index=False, encoding='utf-8-sig')
    values.groupby(level='date').rank(pct=True).corr().to_csv(dest/'correlations.csv')
    packed = values.stack().dropna().rename('factor_value').to_frame()
    packed.index.names = ['date','security_id','factor_id']
    packed['raw_value'] = raw.stack().reindex(packed.index)
    packed.reset_index().to_parquet(dest/'factor_values.parquet',index=False)
    panel.reset_index().groupby('date').agg(
        securities=('total_amount','count'),total=('total_amount','sum'),matched=('matched_amount','sum'),
        inferred=('proxy_amount','sum'),limits=('price_up',lambda x:x.gt(0).sum()),
        observed_open=('open_price',lambda x:x.gt(0).sum())).to_csv(dest/'quality.csv',encoding='utf-8-sig')
    print(market,len(packed),len(metrics),len(nav), flush=True)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('market',choices=['SZ','SH'])
    a=parser.parse_args()
    research(a.market,pd.read_parquet(OUT/a.market/'daily.parquet'),OUT/a.market)
