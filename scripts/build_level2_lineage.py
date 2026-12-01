"""冻结的因子簇和构造关系，以及候选筛选谱系图。"""

from paths import FONT_DIR

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch

events = [
    ('F02', '大单主导方向与拆单节奏', '以分钟 `s=sign(B−S)` 的标准差刻画买卖主导方向是否频繁反转。`B`、`S` 为大单主动买卖成交额。', [
        ('F03','方向分布偏度','同一 `s` 序列由标准差换为偏度，刻画买卖主导方向的不对称。'),
        ('F16','相邻分钟同向持续','将孤立分钟统计换成同日相邻的 `sₘsₘ₋₁` 均值，刻画同向持续。'),
        ('F18','超大单与大单方向差','把同一方向定义扩展到两个金额档，计算 `E[s超大−s大]`。')]),
    ('F09', '大单净流与单边成交压力', '以 `u=N/A` 的分钟偏度为代表。`N=B−S` 是大单净额，`A` 是分钟总成交额，用于衡量同等总活跃度下的大单净流冲击。', [
        ('F10','净流占比分布峰度','保持 `u=N/A`，用峰度衡量极端净流入／流出分钟。'),
        ('F20','绝对净额／大单总额','保留大单净额 `N`，用 `Σabs(N)/Σ(B+S)` 比较单边压力强弱。')]),
    ('long_buy', '同一委托的成交轨迹', '按股票、频道、订单号重组逐笔成交。首笔至末笔成交间隔超过当股当侧均值加一个标准差的订单计为长单，取买侧长单比例。', [
        ('long_sell','长买单口径切到卖侧','沿用成交时长与长单阈值定义，切换到卖侧。这个版本在深市达标。')]),
    ('close_sell_fill','收盘竞价的卖单实现率','关联 14:57–15:00 卖委托和对应成交，以已成交股数除以卖委托总股数，刻画尾盘卖出意愿兑现程度。现有版本仅支持深市。', []),
    ('cx_count_per_active_minute', '报价撤回频率与时段结构', '连续竞价下用有效撤单事件数除以有撤单分钟数，观察报价撤回强度。', [
        ('cx_open_count_share','早盘撤单笔数占比','把撤单计数重组为早盘半小时撤单笔数占全天撤单笔数的比例。'),
        ('cx_close_minus_open_count_share','尾盘减早盘撤单占比','用等长的尾盘与早盘撤单笔数之差除以全天撤单笔数，突出撤单时点。'),
        ('cx_afternoon_vol_share','下午撤单由股数加权','把笔数口径换为股数，取下午撤单股数占全天撤单股数的比例。')]),
    ('njy_015', '大单配对、主动方向与去共性', '买卖两侧各自以订单累计成交量严格超过本侧 90% 分位数定义大单。`njy_015` 以双方大单成交量减去两类单边大单成交量，除以当日总成交量，取最近五日均值。', [
        ('njy_008','双方大单 · 主动卖出','双方均为大单且主动卖出的成交量占比，在 `njy_003` 中的权重为 +1。'),
        ('njy_009','仅买侧大单 · 主动买入','只有买侧为大单且主动买入的成交量占比，在 `njy_003` 中的权重为 −1。'),
        ('njy_010','仅买侧大单 · 主动卖出','沿用 `njy_009` 的订单配对条件，将主动成交方向切换为卖出。'),
        ('njy_003','008 − 009 − 012','将 `njy_008`、`njy_009` 和仅卖侧大单且主动卖出的 `njy_012` 加权合成。`njy_012` 是未入选的计算分量。'),
        ('njy_004','015 对 003 回归取残差','逐日含截距横截面回归，以 `njy_015` 为因变量、`njy_003` 为解释变量，取残差。'),
        ('njy_016','003 对 015 回归取残差','逐日含截距横截面回归，以 `njy_003` 为因变量、`njy_015` 为解释变量，取残差。')]),
    ('lc_020', '聪明钱成交的相对成本', '以原始聪明钱 Q 家族为根，用本轮参评的 2.0 版本 `lc_020` 代表。按 `|收盘/开盘−1|/成交量^0.1` 排分钟，入选 VWAP 除以全窗口 VWAP。', [
        ('lc_010','3.0 分钟基准','保留相对 VWAP 结构，换成 3.0 分钟基准筛选。与 `lc_020` 同属祖先 Q 家族。'),
        ('lc_011','3.0 分钟增强','同一 3.0 分钟数据源改用增强评分 `q_enhanced`。'),
        ('lc_014','分钟增强＋耐心成交','从 `lc_011` 延伸，和 `lc_012` 先按日转百分位再等权合成。`lc_012` 是外部 D1 分项。'),
        ('lc_013','分钟切换为逐笔委托冲击','把挑选单位从分钟切到委托，以委托冲击筛选后评估成交相对成本。')]),
]

books = [
    ('gj_cash3s_mean', '三秒成交强度与冲击分布', '用相邻有效三秒槽的累计成交额增量构造短周期成交脉冲，以均值代表成交强度。', [
        ('gj_cash3s_ir','均值／标准差','在同一成交额序列上用均值除以标准差，强调持续度。'),
        ('gj_cash3s_skew','脉冲分布偏度','改看成交额增量的偏度，保留不对称爆发信息。')]),
    ('gj_qty_imb_kurt', '订单簿总挂量不平衡', '对逐快照 `(总委买量−总委卖量)/(总委买量＋总委卖量)` 取日内峰度，描述盘口数量失衡的尾部集中程度。', [
        ('gj_qty_imb_skew','买卖挂量失衡偏度','同一失衡比例改取日内偏度，关注失衡偏向哪一侧。')]),
    ('gj_cash_imb_mean', '十档挂单金额供给压力', '对买卖各十档价格乘挂量，计算卖侧金额减买侧金额，并取日内均值。', [
        ('gj_ask_cash_ir','卖侧金额均值／波动','从同一十档挂单金额原料取卖侧金额，用均值除以标准差刻画卖盘供给的稳定性。')]),
    ('gj_depth_k_ir', '二十档深度集中与形状', '先在每个快照上求买卖二十档挂量的横档峰度，再以其日内均值除以标准差为代表，观察深度是否集中于少数档位。', [
        ('gj_depth_s_kurt','横档偏度的日内峰度','横档由峰度换偏度，再求日内峰度，观察深度不对称何时异常。')]),
    ('gj_spread_norm_kurt', '报价距离与相对流动性成本', '用十档卖买加权均价差除以一档中间价，取日内峰度，观察相对报价成本何时出现极端值。', [
        ('gj_mid_bid_ratio_kurt','中间价相对买均价','改用一档中间价除以十档买均价，保留日内峰度。'),
        ('gj_ratio_sum_kurt','两侧相对一档比值之和','将买卖各侧十档均价除以本侧一档价，相加后取峰度。'),
        ('gj_anchor_corr','两侧报价锚点相关性','用相同两侧相对一档比值，统计两序列的日内相关性。')]),
    ('gj_all_book_price_corr', '双边盘口报价同步变化', '计算快照所报全簿委买／委卖加权均价的日内相关性，衡量挂单报价双边同步程度。', [
        ('gj_book_avg_price_corr','全簿范围换成买卖各十档','同一相关系数结构改用买卖各十档的挂量加权均价。')]),
    ('gj_below_bid', '成交价穿过最优报价', '统计最新成交价低于买一报价的快照比例，将成交与盘口报价的错位用作流动性研究信号。', []),
    ('gj_ask_beta_last_corr', '订单簿斜率与价量联动', '用十档价格解释挂单量，取卖侧拟合斜率与最新成交价的日内相关性，衡量盘口形状随价格变化的程度。', [
        ('gj_ask_beta_imb_corr','卖斜率联动十档金额差比例','保留卖斜率，联动对象改为十档卖买金额差除以两侧金额总和。'),
        ('gj_ask_beta_ratio_corr','卖斜率联动总委买卖量比','保留卖斜率，联动对象改为总委买量／总委卖量。'),
        ('gj_bid_beta_mid_corr','切买侧并联动中间价','用买盘十档挂单斜率与买一卖一中间价的日内相关性。'),
        ('gj_bid_beta_imb_corr','买斜率联动十档金额差比例','由卖侧换成买侧斜率，配对同一十档挂单金额失衡比例。')]),
    ('gj_ask_r2_mean', '卖盘深度的线性形状', '在同一十档卖盘价格—挂量回归下，以日内平均 R² 衡量挂量分布的线性拟合程度。', [
        ('gj_ask_r2_ir','R² 均值／日内波动','将同一 R² 序列归一化为均值／标准差。'),
        ('gj_ask_r2_skew','R² 的分布偏度','关注拟合程度在某些时段特别高或特别低，用日内偏度描述。')]),
]

overlaps = [
    ('gj_ask_beta_mid_corr','gj_ask_beta_last_corr','同一卖斜率，仅将联动价格改为中间价。保留本样本 ICIR 略高的成交价版。'),
    ('gj_bid_beta_last_corr','gj_bid_beta_mid_corr','同一买斜率的两种价格代理。中间价版的本样本 IC、ICIR 略高。'),
    ('F12','F02','两者都是分钟大单方向标准差，F12 只取首小时。两者表现接近，正文用全日版作基本对照。'),
    ('gj_cash3s_kurt','gj_cash3s_skew','同一个三秒成交额序列的高阶矩。本样本偏度的 IC 与 Q5−Q1 更高。'),
    ('gj_above_ask','gj_below_bid','分别测上穿卖一和下穿买一。两侧含义不同，当前样本的股票排序高度重合，主清单保留下穿版。'),
    ('F04','F10','离散方向峰度与连续净流占比峰度公式不同，但本样本高度重合。保留含成交金额强度的 F10。'),
    ('gj_cash3s_std','gj_cash3s_mean','同一短周期成交额的波动和水平高度同动。保留均值作主锚点，并保留其他变换中的 IR 和偏度。'),
    ('gj_depth_k_kurt','gj_depth_s_kurt','同属二十档挂量结构，两者日内峰度高度同动。保留 ICIR 略高的偏度版本，并用 `gj_depth_k_ir` 保留横档峰度视角。'),
]

weak = ['lc_015','njy_001','njy_002','njy_005','njy_006','njy_007','njy_011','njy_012','njy_013','njy_014']
added = {'njy_008','njy_009','njy_010','njy_015','njy_016'}


retained = {factor for root, _, _, children in events + books for factor in (root, *(item[0] for item in children))}


def tree(destination, event_groups=None, book_groups=None, highlighted=None, footer=None):
    event_groups = events if event_groups is None else event_groups
    book_groups = books if book_groups is None else book_groups
    highlighted = added if highlighted is None else highlighted
    if footer is None:
        footer = '横条为原生代表，橙色为本轮纳入的 NJY 编号。子节点按交易行为归簇，分量合成和残差的实际方向见节点标注。'
    regular=FontProperties(fname=str(FONT_DIR/'msyh.ttc'))
    bold=FontProperties(fname=str(FONT_DIR/'msyhbd.ttc'))
    fig=plt.figure(figsize=(23,15.4), facecolor='#F1F4F8')
    fig.text(.044,.948,'沪深 Level 2 交易行为因子谱系',fontproperties=bold,fontsize=34,color='#142A40')
    fig.text(.045,.917,'16 个原生代表　·　34 个改造因子　·　按共同原料、变量变换与可核验的公式依赖组织',
        fontproperties=regular,fontsize=15,color='#41576D')
    slots=lambda blocks:sum(2.1+1.03*len(x[3]) for x in blocks)
    limit=max(slots(event_groups),slots(book_groups))+4.25
    for rect,name,blocks,tint in (
        ([.042,.063,.450,.823],'逐笔成交、委托与撤单',event_groups,'#0C6C70'),
        ([.514,.063,.445,.823],'快照价量与订单簿',book_groups,'#284C85'),
    ):
        ax=fig.add_axes(rect,frameon=False,xlim=(0,1),ylim=(limit,0))
        ax.set_axis_off()
        ax.add_patch(FancyBboxPatch((0,0),1,limit,boxstyle='round,pad=0,rounding_size=0.015',
                                   transform=ax.transData,facecolor='white',edgecolor='#DFE7EF',linewidth=1))
        ax.text(.042,.98,name,fontproperties=bold,fontsize=19,color=tint,va='center')
        y=2.25
        roots=[]
        for f,topic,_,children in blocks:
            roots.append(y)
            ax.add_patch(FancyBboxPatch((.065,y-.40),.90,.80,boxstyle='round,pad=0,rounding_size=0.007',
                                      facecolor='#EAF2F6',edgecolor='none'))
            ax.text(.082,y,topic,fontproperties=bold,fontsize=13,color='#19354B',va='center')
            ax.text(.962,y,f,fontproperties=bold,fontsize=9.5,color='#A9591E' if f in highlighted else tint,va='center',ha='right')
            if children:
                ax.plot([.104,.104],[y+.40,y+1.03*len(children)],color='#C1CFDB',linewidth=1)
            for j,(child,brief,_) in enumerate(children,1):
                cy=y+1.03*j
                parent = {'lc_014':'lc_011', 'alt_ask_ratio':'gj_ask_beta_ratio_corr',
                          'alt_bid_mid':'gj_bid_beta_mid_corr'}.get(child)
                if j>1 and children[j-2][0]==parent:
                    ax.plot([.134,.134,.158],[cy-1.03,cy,cy],color='#C1CFDB',linewidth=1)
                    dot, code_x=.16,.174
                else:
                    ax.plot([.104,.132],[cy,cy],color='#C1CFDB',linewidth=1)
                    dot, code_x=.134,.148
                child_color='#A9591E' if child in highlighted else tint
                ax.scatter([dot],[cy],s=11,c=child_color,zorder=3,linewidths=0)
                ax.text(code_x,cy,child,fontproperties=bold,fontsize=9.9,
                        color=child_color if child in highlighted else '#23465C',va='center')
                ax.text(.544,cy,brief,fontproperties=regular,fontsize=10,color='#37536A',va='center')
            y+=2.1+1.03*len(children)
        ax.plot([.043,.043],[1.53,roots[-1]],color=tint,linewidth=1.25,alpha=.6)
        for y in roots:
            ax.plot([.043,.065],[y,y],color=tint,linewidth=1.25,alpha=.6)
    fig.text(.045,.037,footer,
        fontproperties=regular,fontsize=12,color='#41576D')
    fig.savefig(destination/'level2_factor_tree.png',dpi=186,facecolor=fig.get_facecolor())
    plt.close(fig)
