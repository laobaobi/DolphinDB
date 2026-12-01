"""早尾盘方向差。比较开盘信息交易与尾盘调仓的相对强弱；正值说明买方优势更偏向开盘。"""
ID = "F14"
NAME = "早尾盘方向差"
KIND = "自研改造"
FORMULA = "E[s | 首半小时] − E[s | 末半小时]"
LOGIC = "比较开盘信息交易与尾盘调仓的相对强弱；正值说明买方优势更偏向开盘。"


def compute(w):
    # 在截至当日的五日窗口计算原始值，随后统一做横截面收益中性化。
    return w.mean('early_sum', 'early_n') - w.mean('late_sum', 'late_n')
