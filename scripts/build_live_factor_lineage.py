"""从统一复跑的指标和秩相关选取并绘制 50 个因子。"""

from paths import BUILD, CANDIDATES, DATA, SELECTED

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

import build_level2_lineage as lineage


SOURCE = CANDIDATES
DEST = BUILD / 'selection'
LIMIT = .90


def definitions():
    groups = lineage.events + lineage.books
    mapping = {}
    for index, (root, title, meaning, children) in enumerate(groups):
        mapping[root] = (index, '原簇代表', meaning)
        for factor, short, detail in children:
            mapping[factor] = (index, short, detail)
    overlap_specs = {
        'gj_ask_beta_mid_corr': ('卖盘斜率与中间价', '取卖盘斜率与买卖一档中间价的日内相关性。'),
        'gj_bid_beta_last_corr': ('买盘斜率与最新成交价', '取买盘斜率与最新成交价的日内相关性。'),
        'F12': ('首小时大单方向波动', '取开盘后首小时分钟大单主导方向的标准差。'),
        'gj_cash3s_kurt': ('三秒成交额峰度', '取三秒成交额序列的峰度，衡量极端成交额的集中程度。'),
        'gj_above_ask': ('最新成交价高于卖一占比', '取最新成交价高于卖一价的快照占比。'),
        'F04': ('大单方向分布峰度', '取同一大单方向序列的峰度。'),
        'gj_cash3s_std': ('三秒成交额标准差', '取三秒成交额序列的标准差。'),
        'gj_depth_k_kurt': ('挂量横档峰度的日内峰度', '先求二十档挂量的横档峰度，再取时间维度上的峰度。'),
    }
    for factor, peer, _ in lineage.overlaps:
        mapping[factor] = (mapping[peer][0], *overlap_specs[factor])
    mapping['F04'] = (0, '大单方向分布峰度', '取同一大单方向序列的峰度。')
    for factor in lineage.weak:
        if factor.startswith('njy_'):
            mapping[factor] = (5, '大单配对分项', '基于同侧分位数阈值与买卖单配对类别构造。')
        else:
            mapping[factor] = (6, '聪明钱三分项合成', '将分钟增强、耐心成交与委托冲击合成。')
    mapping.update({
        'F02': (0, '大单主导方向标准差', '取分钟大单主动买卖成交额之差的符号，计算其标准差，衡量买方、卖方主导与中性分钟的分布。'),
        'long_buy': (2, '长买单成交股数占比', '对首末成交间隔超过均值加一倍标准差的买单，统计其成交股数占比。'),
        'long_sell': (2, '长卖单成交股数占比', '按相同阈值切到卖侧，统计长卖单成交股数占比。'),
        'close_sell_fill': (3, '收盘新申报卖单成交率', '14:57 至 15:00 新申报卖单的成交股数除以申报股数。'),
        'alt_ask_ratio': (14, '反向卖斜率与总委买卖量比', '用挂量解释报价，取卖盘斜率与总委买量／总委卖量的日内相关性。'),
        'alt_ask_last': (14, '反向卖斜率与最新成交价', '用挂量解释报价，取卖盘斜率与最新成交价的日内相关性。'),
        'alt_bid_mid': (14, '反向买斜率与中间价', '用挂量解释报价，取买盘斜率与买卖一档中间价的日内相关性。'),
    })
    return groups, mapping


def select_candidates(metrics, corr, mapping):
    passed = (metrics.status.eq('ok') & metrics.ic_days.eq(15) & metrics.ic_mean.abs().gt(.03) &
              metrics.icir.abs().gt(.5) & metrics.ic_p.lt(.05))
    eligible = metrics[passed].copy()
    revised = pd.read_json(DATA / 'guangfa_long_n1/published_volume.json').set_index('factor_id').parameter_id
    desired = eligible.factor_id.map(revised)
    eligible = eligible[desired.isna() | desired.eq(eligible.parameter_id)].sort_values('factor_id').reset_index(drop=True)
    if len(eligible) < 50 or eligible.factor_id.duplicated().any():
        raise ValueError('合格因子不足 50 项或存在未解释的重复版本')
    eligible['cluster'] = [mapping[factor][0] for factor in eligible.factor_id]
    eligible['quality'] = (eligible.ic_mean.abs().rank(pct=True) + eligible.icir.abs().rank(pct=True)) / 2
    n = len(eligible)
    block = corr.loc[eligible.key, eligible.key].to_numpy(dtype=float)
    if not np.isfinite(block).all():
        raise ValueError('有合格因子缺少共同日期的相关性')
    pairs = [(i, j) for i in range(n) for j in range(i) if abs(block[i, j]) > LIMIT]
    matrix = lil_matrix((18 + len(pairs), n + len(pairs)))
    matrix[0, :n] = 1
    lower = [50]
    upper = [50]
    for group in range(16):
        matrix[group + 1, np.flatnonzero(eligible.cluster.eq(group))] = 1
        lower.append(1)
        upper.append(np.inf)
    matrix[17, np.flatnonzero(eligible.factor_id.eq('alt_ask_ratio'))] = 1
    lower.append(1)
    upper.append(1)
    for row, (i, j) in enumerate(pairs, 18):
        matrix[row, i] = matrix[row, j] = 1
        matrix[row, n + row - 18] = -1
        lower.append(-np.inf)
        upper.append(1)
    base = LinearConstraint(matrix.tocsr(), lower, upper)
    penalty = np.r_[np.zeros(n), np.ones(len(pairs))]
    bounds = Bounds(0, 1)
    integrality = np.ones(len(penalty))
    first = milp(penalty, integrality=integrality, bounds=bounds, constraints=base)
    if not first.success:
        raise RuntimeError(first.message)
    budget = LinearConstraint(penalty, -np.inf, round(first.fun))
    quality = np.r_[-eligible.quality.to_numpy(), np.zeros(len(pairs))]
    second = milp(quality, integrality=integrality, bounds=bounds, constraints=[base, budget])
    if not second.success:
        raise RuntimeError(second.message)
    picked = eligible[second.x[:n] > .5].copy()
    assert len(picked) == 50 and picked.cluster.nunique() == 16
    return picked, eligible, int(passed.sum()), round(first.fun)


def tree_groups(picked, groups, mapping):
    blocks = []
    roots = {}
    titles = {'大单主导方向与拆单节奏': '大单主导方向与持续性',
              '收盘竞价的卖单实现率': '收盘新申报卖单成交率'}
    for index, (old_root, title, _, children) in enumerate(groups):
        scope = picked[picked.cluster.eq(index)].set_index('factor_id')
        anchors = [old_root, 'gj_cash3s_std'] if old_root == 'gj_cash3s_mean' else [old_root]
        root = next((anchor for anchor in anchors if anchor in scope.index), scope.quality.idxmax())
        roots[index] = root
        former_order = [old_root, *[item[0] for item in children]]
        ordered = [f for f in former_order if f in scope.index and f != root]
        variant_parents = {'alt_ask_ratio': 'gj_ask_beta_ratio_corr', 'alt_bid_mid': 'gj_bid_beta_mid_corr'}
        for factor in sorted(set(scope.index) - {root, *ordered}):
            parent = variant_parents.get(factor)
            if parent in ordered:
                ordered.insert(ordered.index(parent) + 1, factor)
            else:
                ordered.append(factor)
        variants = [(factor, mapping[factor][1], mapping[factor][2]) for factor in ordered]
        blocks.append((root, titles.get(title, title), mapping[root][2], variants))
    return blocks, roots


def save(picked, eligible, metrics, corr, blocks, roots, mapping, passed, min_overlap):
    DEST.mkdir(parents=True, exist_ok=True)
    selected = picked.set_index('factor_id').copy()
    selected['market'] = selected.params_json.map(lambda raw: json.loads(raw).get('market') or '未在参数中标注')
    ordered_p = metrics.ic_p.sort_values()
    holm = np.minimum(1, np.maximum.accumulate(ordered_p.to_numpy() * np.arange(len(ordered_p), 0, -1)))
    selected['holm_p'] = selected.key.map(pd.Series(holm, index=metrics.loc[ordered_p.index, 'key']))
    corrected = int(selected.holm_p.lt(.05).sum())
    lines = ['# 沪深 Level 2 五日因子清单', '',
        f'从 DolphinDB 统一重评 {len(metrics)} 个版本，其中 {passed} 个版本通过指标门槛。采用已复核的长单成交股数版后，合格候选为 {len(eligible)} 项，入选 50 项。', '',
        '筛选条件为 15 个评价日、绝对 Rank IC 大于 0.03、绝对 ICIR 大于 0.5、普通双侧 p 值小于 0.05。先减少绝对秩相关大于 0.90 的配对，再在相同重合度下按 Rank IC 和 ICIR 的绝对值百分位等权选取。t 与 ICIR 在固定日数下等比例。', '',
        f'16 簇均有代表，最少高相关配对为 {min_overlap} 对。原生代表指清单中各构造家族的基础参照。', '',
        '五日信号截至 T 日收盘，收益为 T+1 收盘至 T+2 收盘。表内保留实际方向。`long_sell` 和 `close_sell_fill` 按深市版本评价。', '',
        f'按本轮 73 个参评版本做 Holm 校正后，入选项中有 {corrected} 项的调整 p 值小于 0.05。校正和入选结果均基于同一短样本，属于样本内证据。', '']
    positions = []
    for index, (root, title, detail, children) in enumerate(blocks):
        lines += [f'## {title}', '', f'基础代表 `{root}`。{detail}', '',
                  '| 因子 | 关系或变换 | Rank IC | ICIR | t 值 | 双侧 p 值 | Holm p 值 |',
                  '|---|---|---:|---:|---:|---:|---:|']
        for factor, name in [(root, '基础代表')] + [(f, why) for f, _, why in children]:
            r = selected.loc[factor]
            lines.append(f'| `{factor}` | {name} | {r.ic_mean:+.4f} | {r.icir:+.4f} | {r.ic_t:+.3f} | {r.ic_p:.5f} | {r.holm_p:.5f} |')
            positions.append(factor)
        lines.append('')
    table = selected.loc[positions].reset_index()
    table['role'] = ['基础代表' if roots[index] == fid else '衍生因子' for index, fid in zip(table.cluster, table.factor_id)]
    table['cluster_name'] = [blocks[index][1] for index in table.cluster]
    table['construction'] = [mapping[fid][2] for fid in table.factor_id]
    overview = ['factor_id', 'cluster_name', 'role', 'construction', 'parameter_id', 'market',
                'ic_days', 'factor_samples', 'paired_samples', 'ic_mean', 'icir', 'ic_t', 'ic_p',
                'holm_p', 'q5_q1_mean']
    table[overview].to_csv(DEST / '50项因子指标.csv', index=False, encoding='utf-8-sig')
    (DEST / '50项因子清单.md').write_text('\n'.join(lines), encoding='utf8')
    retained = corr.loc[table.key, table.key].copy()
    retained.index = retained.columns = table.factor_id
    retained.to_csv(DEST / '50项秩相关.csv', encoding='utf-8-sig')
    lineage.tree(DEST, blocks[:7], blocks[7:], highlighted=set(),
                 footer='横条为基础代表，子节点表示因子构造的延伸。50 项均达到普通双侧 5% 门槛。')
    print(f'入选 {len(table)} 项，16 簇，普通双侧 5% 通过。高相关配对 {min_overlap} 对。')
    print('本次新增', sorted(set(table.factor_id) - lineage.retained))
    print('本次移出', sorted(lineage.retained - set(table.factor_id)))
    print('入选负向', table.loc[table.ic_mean.lt(0), ['factor_id', 'ic_mean']].to_dict('records'))
    print('未选合格', eligible.loc[~eligible.factor_id.isin(table.factor_id), 'factor_id'].tolist())


def main():
    groups, mapping = definitions()
    metrics = pd.read_csv(SOURCE / 'factor_metrics.csv')
    corr = pd.read_csv(SOURCE / 'factor_rank_correlation.csv', index_col=0)
    picked, eligible, passed, minimum = select_candidates(metrics, corr, mapping)
    blocks, roots = tree_groups(picked, groups, mapping)
    save(picked, eligible, metrics, corr, blocks, roots, mapping, passed, minimum)
    for filename in ('50项因子指标.csv', '50项秩相关.csv'):
        pd.testing.assert_frame_equal(pd.read_csv(DEST / filename), pd.read_csv(SELECTED / filename))
    print('入选名单、指标与秩相关矩阵均与论文冻结版一致。')


if __name__ == '__main__':
    main()
