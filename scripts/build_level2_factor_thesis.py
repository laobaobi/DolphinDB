"""按交易行为簇组稿，为每个因子排版独立的公式、图与实证解读。"""

from paths import BUILD, CANDIDATES

import json
from pathlib import Path

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import parse_xml
from docx.shared import Cm, Pt
import numpy as np
import pandas as pd

import build_level2_thesis as base
from thesis_factor_interpretations import INTERPRETATION


WORK, SOURCE = base.WORK, base.SOURCE
OUT = BUILD/'沪深A股Level2交易行为因子研究_50因子分簇详解.docx'
doc = base.doc
p, c, h, fig, note, table = base.p, base.c, base.h, base.fig, base.note, base.table
tab, groups, daily = base.tab.copy(), base.groups, base.daily
names, nums = base.name, base.num
charts = WORK/'factor_charts'
math = WORK/'math'
exchange = pd.read_csv(WORK/'exchange_comparison.csv').set_index('factor_id')
window = base.windows
rho = pd.read_csv(WORK/'root_correlations.csv',index_col=0)
stats = tab.set_index('factor_id')


def native_equation(key, num, keep=False):
    item=p(flat=True)
    fmt=item.paragraph_format
    fmt.space_before=Pt(1);fmt.space_after=Pt(2);fmt.keep_with_next=keep
    fmt.tab_stops.add_tab_stop(Cm(8),WD_TAB_ALIGNMENT.CENTER)
    fmt.tab_stops.add_tab_stop(Cm(16),WD_TAB_ALIGNMENT.RIGHT)
    item.add_run('\t')
    item._p.append(parse_xml((math/f'{key}.xml').read_bytes()))
    item.add_run(f'\t（{num}）')
    return item


def method_equation(key,num,alt):
    native_equation({'return':'ret_eval','ic':'rank_ic','t':'icir_t'}[key],num)


def labeled(label, text, keep=True):
    item=p(flat=True)
    fmt=item.paragraph_format
    fmt.keep_with_next=keep;fmt.keep_together=True;fmt.line_spacing=1.26;fmt.space_after=Pt(3)
    lead=item.add_run(label+'  ');lead.bold=True
    item.add_run(text)
    return item


def describe_direction():
    files=CANDIDATES/'factor_metrics.csv'
    inputs=pd.read_csv(files)[['factor_id','parameter_id','owner','params_json']]
    result=tab.merge(inputs,on=['factor_id','parameter_id'],validate='one_to_one').set_index('factor_id')
    directions={}
    for fid,r in result.iterrows():
        meta=json.loads(r.params_json)
        stored=meta.get('direction_multiplier', -1 if fid in {'lc_011','lc_013','lc_020'} else 1)
        directions[fid]=int(stored*r.sign)
    return result,directions


metadata,directions=describe_direction()


def cover():
    c('本科毕业论文',17,True,before=64,after=38)
    c(base.TITLE,25,True,after=15,style='Title')
    c('交易行为因子的分簇构造与实证评价',14,after=64)
    for label in ('学      院','专      业','学生姓名','学      号','指导教师','完成日期'):
        c(label+'    ____________________',13,after=12)
    base.numbered_section(roman=True)
    c('摘  要',18,True,after=15)
    p('本文研究沪深 A 股逐笔成交、委托及盘口快照中的交易行为，考察其对下一可交易持有区间股票收益排序的样本内解释力。使用 2025 年 3 月的 21 个交易日，按截至信号日收盘的五日窗口形成信号，以次一交易日收盘至随后一日收盘的后复权收益评价。本文在 15 个评价日上，从 73 个配置中选取 50 项，并按构造划为 16 个原生代表与 34 个改造因子。')
    p('按五日主样本固定信号方向后，50 项 Rank IC、ICIR 与平均 Q5−Q1 均为正。对每项报告金融学含义、公式、五分组收益与逐日组差。按相同日期与股票对比 49 项的两种窗口，十日 Rank IC 的中位数高于五日，ICIR 中位数较低。对 48 项进行分市场对照，深市的 ICIR 和分层收益差中位数均高于沪市或沪深合并。此结论依赖同一短期样本。')
    p('关键词  Level 2；市场微观结构；交易行为；因子分层；Rank IC',flat=True)
    doc.add_page_break()
    c('Abstract',19,True,after=16)
    p('This thesis examines whether trading behavior observed in transactions, order messages, and limit-order-book snapshots is informative about subsequent cross-sectional returns in Shanghai and Shenzhen A shares. The sample covers 21 trading days in March 2025. Five-day signals are evaluated over 15 signal dates, using adjusted returns from the close of day T+1 to the close of day T+2.')
    p('Fifty signals from 73 candidate configurations are organized into 16 representative constructions and 34 variants. For each signal, the thesis reports its formula, economic interpretation, rank information coefficient, information ratio, t statistic, and quintile returns. In a matched comparison of 49 signals, the ten-day formation window produces a higher median rank information coefficient but a lower median information ratio. In a comparison of 48 signals on common dates, Shenzhen has the higher median information ratio and top-minus-bottom return. These results describe the short in-sample period.')
    p('Keywords  Level 2, market microstructure, trading behavior, rank information coefficient, portfolio sorts',flat=True)
    doc.add_page_break()
    c('目  录',18,True,after=13)
    base.field(p(flat=True),' TOC \\o "1-2" \\h \\z \\u ')
    base.numbered_section()


CLUSTER_MATH={0:'raw_sign',2:'long_flag',5:'match_size',6:'smart_q',8:'qty_imb',9:'book_prices',14:'slope_definition'}


def factor_block(fid, group_no, offset, block):
    row=stats.loc[fid]
    seq=nums[fid]
    role='原生' if offset==1 else '改造'
    hd=doc.add_heading(f'3.{group_no}.{offset}  {role}因子  {names[fid]}',3)
    hd.paragraph_format.space_before=Pt(7);hd.paragraph_format.space_after=Pt(4)
    _, _, desc=base.FACTORS[fid]
    labeled('金融学含义',desc)
    native_equation(fid,f'3.{group_no}.{offset}',True)
    positive=int(block.spread.gt(0).sum())
    sign=directions[fid]
    def signed(bps):
        return f'{bps:+.1f}' if abs(bps)>=.05 else '0.0'
    labeled('五日实证',f'Rank IC {row.ic:.4f}，ICIR {row.ir:.3f}，t 值 {row.t:.3f}，平均 Q5−Q1 {row.spread*10000:+.1f} bp。')
    pic=p(flat=True);pic.alignment=WD_ALIGN_PARAGRAPH.CENTER
    pic.paragraph_format.keep_with_next=True;pic.paragraph_format.space_after=Pt(0)
    base.image_file(pic,charts/(fid+'.png'),width=15.3,
                    alt=f'{seq} {names[fid]}的五分组累计收益和每日 Q5−Q1，正差日数 {positive} 日')
    cap=base.caption(f'图 3.{int(seq)}  {names[fid]}的分层收益与高低组差',True)
    cap.paragraph_format.space_before=Pt(1);cap.paragraph_format.space_after=Pt(3)
    scope='深市' if row.market=='SZ' else '沪深'
    labeled('样本与方向',f'{scope}样本，15 日中 {positive} 日组差为正。相对构造式的总方向系数为 {sign:+d}。')
    impact=INTERPRETATION[fid]
    if row.q5<0 and row.q1<0:
        level=f' Q5 和 Q1 的日均收益分别为 {signed(row.q5*10000)} 和 {signed(row.q1*10000)} bp，正组差体现相对表现。'
    else:
        level=f' Q5 和 Q1 的日均收益分别为 {signed(row.q5*10000)} 和 {signed(row.q1*10000)} bp。'
    labeled('表现解读',impact+level,False)


def factor_chapter():
    base.chapter('第 3 章  因子分簇构造与逐项实证')
    p('各簇按构造关系组织，每簇先给出一个原生代表，再列出从同类交易信息出发的变体。原生代表是本文用于比较的一项基础口径。图中蓝色和红色柱分别表示每日组差为正和为负，虚线是 15 个评价日的平均 Q5−Q1。全部采用五日主研究对应的固定因子方向。')
    p('用 i、d、T 和 k 分别表示股票、交易日、信号日和因子。日级信号以 x 表示。对从日值形成的因子按 H 个完整日等权平均。分钟资金流直接在完整形成窗口上汇总有效分钟，相对成交价在窗口内选择样本再计算 VWAP。Z 表示按对应口径处理后的因子，η 表示相对于构造式的总方向系数。已使用近五日收益控制的因子沿用带截距的分市场回归残差。')
    native_equation('form','3.0')
    cluster_rows=[]
    for index,(_,group) in enumerate(groups,1):
        fid=group.iloc[0].factor_id
        cluster_rows.append((f'3.{index}',base.CLUSTERS[index-1],nums[fid],names[fid],len(group)-1))
    table('表 3.1  因子簇及原生因子索引',('节号','交易行为簇','图序号','原生因子','改造数'),cluster_rows,
          (1.55,4.9,1.75,6.0,1.8),9.4,align_left=(1,3))
    by_factor={fid:block for fid,block in daily.groupby('factor_id',sort=False)}
    for index,(_, group) in enumerate(groups):
        h(f'3.{index+1}  {base.CLUSTERS[index]}')
        intro=p(base.DEFINITIONS[index]);intro.paragraph_format.keep_with_next=True
        intro.paragraph_format.keep_together=True
        if key:=CLUSTER_MATH.get(index):
            native_equation(key,f'3.{index+1}.0',True)
        for off,r in enumerate(group.itertuples(),1):
            factor_block(r.factor_id,index+1,off,by_factor[r.factor_id])


def roots_chapter():
    base.chapter('第 4 章  原生因子相关性')
    p('将 16 个原生因子正向化后，在每个形成日对各自有效股票取平均秩，再对共同股票的秩求相关，最后跨形成日等权平均。热力图的行列编号对应第 3 章分层图编号。热力图使用可计算因子值的 17 个信号日，包括月末两个无完整未来收益标签的信号日。')
    fig('root_heatmap','图 4.1  十六个原生因子的日均秩相关热力图',13.0)
    pairs=[(x,y,float(rho.loc[x,y])) for a,x in enumerate(rho.index) for y in rho.index[:a]]
    top=sorted(pairs,key=lambda x:abs(x[2]),reverse=True)
    x,y,highest=top[0]; median=np.median([abs(coef) for _,_,coef in pairs])
    p(f'120 对原生因子的绝对秩相关中位数为 {median:.3f}。绝对相关最高的是{name_of(x)}与{name_of(y)}（{highest:+.3f}），绝对值超过 0.90 的有 {sum(abs(k)>.90 for _,_,k in pairs)} 对。相关性由可配对股票估计，深市专属因子的配对集合相应限于深市。')
    table('表 4.1  绝对秩相关较高的原生因子对',('原生因子','原生因子','日均秩相关'),
          [(f'{nums[a]}  {names[a]}',f'{nums[b]}  {names[b]}',f'{value:+.3f}') for a,b,value in top[:3]],
          (6.5,6.5,3),10,align_left=(0,1))
    p('三个相关程度最高的构造分别来自大单方向、撤单和三秒成交额。它们可能共同反映日内交易活跃度及短时流动性变化。')


def name_of(fid):
    return f'{names[fid]}（{nums[fid]}）'


def overview(frame,prefix,label):
    value=frame[[prefix+'_'+k for k in ('ic','icir','t','spread_bp')]].median()
    return (label,len(frame),f'{value.iloc[0]:.4f}',f'{value.iloc[1]:.3f}',f'{value.iloc[2]:.3f}',f'{value.iloc[3]:.1f}')


def robustness_chapter():
    base.chapter('第 5 章  形成窗口与市场对照')
    h('5.1  五日与十日形成')
    p('逐因子固定五日主评价方向和收益标签，在 2025 年 3 月 14 日至 27 日的 10 个共同信号日上取两版均有值的股票，并对共同股票重新分层。对动量中性化版本固定近五日收益控制量。49 项有可比的十日构造，委托冲击相对成交价只报告已核验的五日口径。')
    table('表 5.1  五日与十日共同样本指标中位数',('形成期','因子数','Rank IC','ICIR','t 值','Q5−Q1（bp）'),
          [overview(window,'d5','五日'),overview(window,'d10','十日')],(2.8,2.2,2.6,2.3,2.3,3.8),10,align_left=())
    ic_change=int(window.d10_ic.gt(window.d5_ic).sum());ir_change=int(window.d10_icir.gt(window.d5_icir).sum())
    spread_change=int(window.d10_spread_bp.gt(window.d5_spread_bp).sum())
    consistency=window.d5_ic.rank().corr(window.d10_ic.rank())
    p(f'十日窗口有 {ic_change} 项的 Rank IC 提高、{ir_change} 项的 ICIR 提高及 {spread_change} 项的平均分层收益差提高。因子间的表现名次相关为 {consistency:.3f}。延长形成期可能稀释个别日的短时扰动，也可能降低信号对近期订单簿状态的响应。本样本里，十日排序强度较高，五日日度稳定性较高。')
    d10_delta=window.d10_ic.sub(window.d5_ic)
    px=d10_delta.idxmax();nx=d10_delta.idxmin()
    p(f'变化较大的例子是{name_of(px)}和{name_of(nx)}。从五日改为十日后，两者的 Rank IC 分别变化 {d10_delta[px]:+.4f} 和 {d10_delta[nx]:+.4f}。同一聚合长度对不同交易行为的影响存在差异。')
    h('5.2  沪深合并与单独市场')
    p('在共同信号日对同时覆盖沪深的 48 项进行比较，固定五日因子与方向系数，并在沪深合并、沪市、深市三个股票池内独立排序及分层。各市场的股票不同，结果同时包含股票池构成、量价行为和信息记录口径差异。长卖单占比和尾盘新申报卖单成交率按深市主评价报告。')
    table('表 5.2  三种市场股票池的指标中位数',('股票池','因子数','Rank IC','ICIR','t 值','Q5−Q1（bp）'),
          [overview(exchange,pref,label) for pref,label in [('all','沪深合并'),('sh','沪市单独'),('sz','深市单独')]],
          (2.8,2.2,2.6,2.3,2.3,3.8),10,align_left=())
    paired_ic=int(exchange.sz_ic.gt(exchange.sh_ic).sum());paired_ir=int(exchange.sz_icir.gt(exchange.sh_icir).sum())
    paired_spread=int(exchange.sz_spread_bp.gt(exchange.sh_spread_bp).sum())
    paired_all=int(exchange.sz_ic.gt(exchange.all_ic).sum())
    p(f'深市对沪市的逐项比较中，{paired_ic} 项 Rank IC 更高、{paired_ir} 项 ICIR 更高、{paired_spread} 项高低组收益差更大。沪市 Rank IC 中位数略高，反映因子配对比较与各市场单独取中位数的统计口径不同。若以日间稳定性和分层收益差衡量，深市在本样本中表现更好。')
    p(f'深市对沪深合并有 {paired_all} 项 Rank IC 较高，两个股票池的 Rank IC 中位数接近，深市 ICIR 与 Q5−Q1 中位数较高。沪深合并评价保留跨交易所的相对排序和更宽的股票池，分市场评价便于观察市场口径对因子表现的影响。')
    fig('robustness','图 5.1  共同日期的形成窗口及市场股票池比较',15.5)
    note('注  左图为五日与十日配对，右图为沪深合并与深市单独。虚线为两种设定相等。三个股票池的汇总见表 5.2。')
    h('5.3  结论与适用范围')
    p('逐笔订单、撤单及快照盘口的不同交易行为在本月样本中提供了可区分的收益排序。五日窗口和十日窗口分别在排序稳定性、排序强度上表现不同。评价市场的选择也会改变若干因子的表现。日度 Rank IC 可能存在时序依赖，普通 t 值未做相应修正。因子筛选与方向设定采用同一短样本，分层收益未计成本，本文的结论限于样本内探索。')


def version_index():
    base.chapter('附录 A  数据库版本与方向索引')
    p('源库标识 bzy、lc 与 njy 对应 dfs://cuhk_group2_factors 下的同名库，其表名为 factor_values。口径复核对应 dfs://cuhk_group2_BZY/口径复核 下的 snapshot_convention_daily_v2。')
    p('评价系数指本报告相对从数据库或复核流程取得的信号采用的方向。正文总方向系数另计存储时已经执行的方向转换。')
    rows=[]
    for fid,r in metadata.iterrows():
        source=r.owner if r.parameter_id!='reversed_slope' else '口径复核'
        rows.append((nums[fid],fid,r.parameter_id,source,'深市' if r.market=='SZ' else '沪深',f'{int(r.sign):+d}'))
    table('表 A.1  五日主评价版本与方向',('序号','数据库因子标识','参数或重算标签','源库','市场','评价系数'),rows,
          (1.1,5.15,3.95,2.25,1.55,2.0),9.2,align_left=(1,2))


def build():
    assert len(tab)==50 and len(groups)==16 and set(tab.factor_id)==set(INTERPRETATION)
    assert len(exchange)==48 and len(window)==49 and exchange.sh_days.eq(15).all() and window.d5_days.eq(10).all()
    assert (tab[['ic','ir','t','spread']]>0).all().all()
    base.configure()
    for key in ('TOC 1','TOC 2'):
        style=doc.styles[key] if key in doc.styles else doc.styles.add_style(key,WD_STYLE_TYPE.PARAGRAPH)
        base.font(style,size=10.5)
        fmt=style.paragraph_format
        fmt.space_before=Pt(0);fmt.space_after=Pt(3);fmt.line_spacing=1.04
        fmt.left_indent=Cm(.70 if key=='TOC 2' else 0);fmt.first_line_indent=Cm(0)
        fmt.tab_stops.add_tab_stop(Cm(16),WD_TAB_ALIGNMENT.RIGHT,base.WD_TAB_LEADER.DOTS)
    base.equation=method_equation
    cover();base.chapter_one();base.chapter_two();factor_chapter();roots_chapter();robustness_chapter()
    base.references();version_index()
    for paragraph in doc.paragraphs:
        if '附录 A.2 列出各项方向系数' in paragraph.text:
            for run in paragraph.runs:
                run.text=run.text.replace('附录 A.2 列出各项方向系数','附录 A 列出各项方向系数')
    scope=doc.tables[1].rows[-1].cells[1].paragraphs[0]
    for run in scope.runs:
        run.text=run.text.replace('沪深池或深市池各自重排','沪深合并池与各市场独立重排')
    doc.save(OUT)
    print(OUT)


if __name__=='__main__':
    build()
