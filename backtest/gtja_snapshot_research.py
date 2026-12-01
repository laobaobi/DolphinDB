"""国泰君安快照篇表 1 的分类、因子定义和 DolphinDB 运行入口。"""

import argparse
from datetime import datetime
from pathlib import Path

from publish_research import SHENZHEN, open_session
from run_cancel import prices

HERE = Path(__file__).resolve().parent
DATABASE = 'dfs://cuhk_group2_BZY/国泰君安快照'
TRADING_DAYS = '2025.03.03:2025.03.31'
STATS = {'mean': ('均值', 'avg(x)'), 'std': ('标准差', 'std(x)'),
         'ir': ('IR', 'avg(x)/nullIf(std(x),0.0)'), 'skew': ('偏度', 'skew(x)'),
         'kurt': ('峰度', 'kurtosis(x)')}


def moment(key, name, direction):
    return [(f'gj_{key}_{stat}', f'{name} · {label}', sign,
             f'iif(count({key})>=100,{expr.replace("x",key)},double(NULL))')
            for (stat, (label, expr)), sign in zip(STATS.items(), direction, strict=True)]


def scalar(key, name, direction, expr, count):
    return (f'gj_{key}', name, direction, f'iif({count}>=100,{expr},double(NULL))')


def corr(key, name, x, y, direction):
    count = f'count(iif(isValid({x}) and isValid({y}),1,int(NULL)))'
    return scalar(key, name, direction, f'corr({x},{y})', count)


CATALOG = {
    '盘口价量': [
        *moment('cash3s', '3 秒成交金额', '-+--+'),
        *moment('ask_cash', '十档卖金额', '+++--'),
        *moment('depth_k', '二十档委托量的峰度', '---++'),
        *moment('depth_s', '二十档委托量的偏度', '--+++'),
    ],
    '买卖价差相关因子': [
        *moment('ratio_sum', '十档买卖均价各自相对一档的比值之和', '++--+'),
        *moment('spread_norm', '十档买卖均价差除以中间价', '+-+--'),
        scalar('above_ask', '最新价高于卖一的比例', '-', 'avg(above_ask)', 'count(above_ask)'),
        scalar('below_bid', '最新价低于买一的比例', '-', 'avg(below_bid)', 'count(below_bid)'),
        corr('anchor_corr', '买卖十档均价各自相对一档比值的相关性', 'bid_anchor', 'ask_anchor', '+'),
        corr('book_cash_corr', '十档买卖金额相关性', 'bid_cash', 'ask_cash', '+'),
        corr('all_book_price_corr', '全部买卖价格相关性', 'all_bid_px', 'all_ask_px', '-'),
        corr('book_avg_price_corr', '十档买卖均价相关性', 'bid_mean', 'ask_mean', '-'),
        *moment('mid_bid_ratio', '中间价相对十档买均价', '+-+--'),
    ],
    '订单不平衡相关因子': [
        *moment('qty_imb', '总委买委卖量不平衡比例', '+-+--'),
        *moment('cash_imb', '十档卖金额减买金额', '+-+--'),
        *moment('cash_imb_p', '十档卖买金额差除以两侧总额', '+-++-'),
    ],
    '订单簿斜率相关因子': [
        *moment('ask_beta', '十档卖斜率', '+----'),
        *moment('ask_r2', '十档卖回归 R²', '+++--'),
        *moment('ask_rmse', '十档卖回归残差', '--+--'),
        *(corr(f'{side}_beta_{key}_corr', f'十档{label}斜率和{other}相关性', f'{side}_beta', x, '-')
          for side, label in [('ask', '卖'), ('bid', '买')]
          for key, other, x in [('imb', '十档金额不平衡比例', 'cash_imb_p'),
                                ('ratio', '总委买卖量比', 'qty_ratio'), ('mid', '中间价', 'mid'),
                                ('last', '最新成交价', 'last_px'), ('spread', '一档买卖价差', 'spread1')]),
    ],
}
FACTORS = {item[0]: (group, *item[1:]) for group, entries in CATALOG.items() for item in entries}
assert [len(group) for group in CATALOG.values()] == [20, 21, 15, 25] and len(FACTORS) == 81


def load_definitions(db):
    db.upload({'gjPath': DATABASE, 'gjRef': SHENZHEN})
    lines = ',\n        '.join(f'{expr} as {field}' for field, (_, _, _, expr) in FACTORS.items())
    script = (HERE / 'gtja_snapshot.dos').read_text(encoding='utf-8').replace('__GTJA_STATS__', lines)
    db.run(script)


def submit(db):
    load_definitions(db)
    panel, days = prices()
    universe = panel.loc[panel['total_qty'].gt(0), ['trade_date', 'security_id', 'exchange']].copy()
    universe['trade_date'] = universe['trade_date'].dt.strftime('%Y-%m-%d').astype(object)
    db.upload({'gjUniverseUpload': universe, 'gjDayText': list(days.strftime('%Y-%m-%d'))})
    db.run('''
        if(!existsDatabase(gjPath)){
            ref=schema(database(gjRef))
            if(ref.partitionType!=VALUE or ref.partitionSchema.type()!=DATE){throw "Invalid reference schema"}
            database(gjPath,VALUE,ref.partitionSchema,engine="TSDB")
        }
        gjUniverse=select date(trade_date) as trade_date,symbol(security_id) as security_id,
                          symbol(exchange) as exchange from gjUniverseUpload
        gjDays=date(gjDayText)
    ''')
    tag = datetime.now().strftime('%m%d%H%M%S')
    return db.run(f'submitJob("bzy_gtja_{tag}","BZY GTJA snapshot research",gjCollect,gjPath,gjUniverse,gjDays)')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action', choices=['submit', 'evaluate'])
    args = cli.parse_args()
    with open_session() as session:
        if args.action == 'submit':
            print(submit(session), flush=True)
        else:
            from gtja_snapshot_evaluation import start_evaluation

            print(start_evaluation(session), flush=True)
