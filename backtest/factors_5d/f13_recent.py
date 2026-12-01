"""近期加权方向。缩短信号的有效记忆，在保留五日样本的同时提高较新订单流的权重。"""
import numpy as np

ID = "F13"
NAME = "近期加权方向"
KIND = "自研改造"
FORMULA = "Σ w·s / Σ w，w = 2^(−d/5)"
LOGIC = "缩短信号的有效记忆，在保留五日样本的同时提高较新订单流的权重。"


def compute(w):
    # 在截至当日的五日窗口计算原始值，随后统一做横截面收益中性化。
    return w.decay('s1') / w.decay('sn').replace(0, np.nan)
