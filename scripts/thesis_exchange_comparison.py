"""在同一十五日、同一正向因子下评价沪深、沪市、深市。"""

import pandas as pd
import numpy as np

from thesis_evaluate import (OUT, SELECTED, SOURCE, ADJUSTED, START, END, metrics,
                             summarize, open_session, read_prices)


def main(db):
    labels, _ = read_prices(db, SOURCE, ADJUSTED, START, END, 'a_share')
    selected = pd.read_csv(SELECTED).set_index('factor_id')
    earlier = pd.read_csv(OUT/'market.csv').set_index('factor_id')
    results = []
    for fid in earlier.index:
        score = pd.read_parquet(OUT/f'score_{fid}.parquet').factor * np.sign(selected.loc[fid,'ic_mean'])
        exchange = score.index.get_level_values('asset').str[-2:]
        pools = {'all': metrics(score, labels), 'sh': metrics(score[exchange=='SH'], labels),
                 'sz': metrics(score[exchange=='SZ'], labels)}
        days = pools['all'].index.intersection(pools['sh'].index).intersection(pools['sz'].index)
        assert len(days) == 15, fid
        row = {'factor_id': fid}
        for side, frame in pools.items():
            result = summarize(frame.loc[days])
            if side in ('all','sz'):
                np.testing.assert_allclose(result['ic'], earlier.loc[fid, side+'_ic'], atol=1e-10, rtol=0)
            row.update({side+'_'+key: value for key, value in result.items()})
        results.append(row)
    table = pd.DataFrame(results)
    table.to_csv(OUT/'exchange_comparison.csv', index=False)
    print(f'{len(table)} 项共有 15 日的沪市、深市、沪深比较', flush=True)
    for side in ('all','sh','sz'):
        print(side, table[[side+'_ic',side+'_icir',side+'_t',side+'_spread_bp']].median().to_dict())


if __name__ == '__main__':
    with open_session() as db:
        main(db)
