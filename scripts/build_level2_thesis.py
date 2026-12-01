"""组稿及 Word 排版。输入为已核对的计算明细和制图输出。"""

from paths import BUILD, CANDIDATES, ROOT, SELECTED, WORK

from pathlib import Path
import json

import numpy as np
import pandas as pd
from PIL import Image
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.enum.section import WD_SECTION_START
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from thesis_factors import CLUSTERS, FACTORS


SOURCE = SELECTED
OUT = BUILD/'沪深A股Level2交易行为因子研究.docx'
TITLE = '沪深 A 股 Level 2 交易行为因子研究'
tab = pd.read_csv(SOURCE/'50项因子指标.csv')
tab['num'] = [f'{i:02d}' for i in range(1,51)]
name = {fid:f'{label}' for fid,(label,_,_) in FACTORS.items()}
num = dict(zip(tab.factor_id,tab.num))
daily = pd.read_csv(WORK/'daily.csv',parse_dates=['date'])
main = daily.groupby('factor_id').agg(sign=('sign','first'),count=('n','sum'),avg_n=('n','mean'),
                                      days=('rank_ic','count'),ic=('rank_ic','mean'),ic_std=('rank_ic','std'),
                                      spread=('spread','mean'),q1=('q1','mean'),q5=('q5','mean'))
main['ir'] = main.ic/main.ic_std
main['t'] = main.ir*np.sqrt(main.days)
tab = tab.join(main,on='factor_id')
windows = pd.read_csv(WORK/'windows.csv').set_index('factor_id')
market = pd.read_csv(WORK/'market.csv').set_index('factor_id')
assert set(tab.factor_id)==set(FACTORS) and len(tab)==50 and len(windows)==49 and len(market)==48
assert (tab[['ic','ir','t']]>0).all().all()
metric = tab.set_index('factor_id')
groups = list(tab.groupby('cluster_name',sort=False))
doc = Document()


def elem(tag, **attrs):
    node=OxmlElement(tag)
    for key, value in attrs.items():
        node.set(qn('w:'+key),str(value))
    return node


def font(style, cn='宋体', size=12, bold=False, en='Times New Roman'):
    style.font.name = en
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor(0,0,0)
    pr = style._element.get_or_add_rPr()
    pr.rFonts.set(qn('w:eastAsia'), cn)


def configure():
    doc.core_properties.title=TITLE;doc.core_properties.subject='本科毕业论文'
    doc.core_properties.author='';doc.core_properties.keywords='市场微观结构 Level 2 横截面选股'
    for key, cn, size, bold in [('Normal','宋体',11.5,False),('Title','黑体',24,True),
                               ('Heading 1','黑体',18,True),('Heading 2','黑体',14,True),
                               ('Heading 3','黑体',11.5,True),('Caption','宋体',10.5,False),
                               ('Footer','宋体',9.5,False)]:
        s=doc.styles[key];font(s,cn,size,bold)
        f=s.paragraph_format;f.space_before=Pt(0);f.space_after=Pt(3);f.line_spacing=1.35
        s._element.get_or_add_pPr().append(elem('w:widowControl'))
    normal=doc.styles['Normal'].paragraph_format
    normal.first_line_indent=Cm(.81);normal.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    for sty in ('Heading 1','Heading 2','Heading 3'):
        f=doc.styles[sty].paragraph_format
        f.first_line_indent=Cm(0);f.keep_with_next=True
        f.space_before=Pt(8 if sty!='Heading 1' else 0);f.space_after=Pt(5)
    title_props=doc.styles['Title']._element.get_or_add_pPr()
    for border in title_props.findall(qn('w:pBdr')):
        title_props.remove(border)
    cap=doc.styles['Caption'].paragraph_format
    cap.alignment=WD_ALIGN_PARAGRAPH.CENTER;cap.first_line_indent=Cm(0)
    for section in doc.sections:
        section.page_width=Cm(21);section.page_height=Cm(29.7)
        section.top_margin=Cm(2.35);section.bottom_margin=Cm(2.25)
        section.left_margin=Cm(2.65);section.right_margin=Cm(2.35)
        section.footer_distance=Cm(1.2)
    doc.settings.element.append(elem('w:updateFields',val='true'))


def p(text='',style=None,flat=False):
    item=doc.add_paragraph(text,style)
    if flat: item.paragraph_format.first_line_indent=Cm(0)
    return item


def c(text,size=11.5,bold=False,before=0,after=6,style=None):
    item=p('',style,True);item.alignment=WD_ALIGN_PARAGRAPH.CENTER
    item.paragraph_format.space_before=Pt(before);item.paragraph_format.space_after=Pt(after)
    run=item.add_run(text);run.font.size=Pt(size);run.bold=bold
    if style=='Title':
        border=elem('w:pBdr');border.append(elem('w:bottom',val='none'))
        item._p.get_or_add_pPr().append(border)
    return item


def field(item,instruction,fallback=''):
    item.add_run()._r.append(elem('w:fldChar',fldCharType='begin'))
    text=elem('w:instrText');text.set(qn('xml:space'),'preserve');text.text=instruction
    item.add_run()._r.append(text)
    item.add_run()._r.append(elem('w:fldChar',fldCharType='separate'))
    if fallback: item.add_run(fallback)
    item.add_run()._r.append(elem('w:fldChar',fldCharType='end'))


def numbered_section(roman=False):
    sec=doc.add_section(WD_SECTION_START.NEW_PAGE)
    sec.footer.is_linked_to_previous=False
    existing=sec._sectPr.find(qn('w:pgNumType'))
    if existing is not None: sec._sectPr.remove(existing)
    sec._sectPr.append(elem('w:pgNumType',fmt='upperRoman' if roman else 'decimal',start=1))
    pf=sec.footer.paragraphs[0];pf.alignment=WD_ALIGN_PARAGRAPH.CENTER
    pf.paragraph_format.first_line_indent=Cm(0);field(pf,' PAGE ','I' if roman else '1')


def chapter(text,new_page=True):
    item=doc.add_heading(text,1)
    item.alignment=WD_ALIGN_PARAGRAPH.CENTER
    item.paragraph_format.page_break_before=new_page
    item.paragraph_format.space_after=Pt(12)
    return item


def h(text):
    return doc.add_heading(text,2)


def caption(text,keep=False):
    item=p(text,'Caption',True);item.paragraph_format.keep_with_next=keep
    item.paragraph_format.space_before=Pt(5);item.paragraph_format.space_after=Pt(5)
    return item


def note(text):
    item=p(text,flat=True);item.paragraph_format.space_after=Pt(6)
    for run in item.runs: run.font.size=Pt(9.1)


def image_file(item,path,width=None,height=None,alt=''):
    inline=item.add_run().add_picture(str(path),width=Cm(width) if width else None,height=Cm(height) if height else None)
    inline._inline.docPr.set('descr',alt)
    return inline


def fig(key, label, width=15.6):
    item=p(flat=True);item.alignment=WD_ALIGN_PARAGRAPH.CENTER
    item.paragraph_format.keep_with_next=True
    image_file(item,WORK/(key+'.png'),width=width,alt=label)
    caption(label)


def equation(key,num,alt):
    item=p(flat=True)
    item.paragraph_format.tab_stops.add_tab_stop(Cm(8),WD_TAB_ALIGNMENT.CENTER)
    item.paragraph_format.tab_stops.add_tab_stop(Cm(16),WD_TAB_ALIGNMENT.RIGHT)
    item.add_run('\t')
    path=WORK/'equations'/f'{key}.png'
    with Image.open(path) as img: width=img.width/118.1*1.14
    image_file(item,path,width=width,alt=alt)
    item.add_run('\t（'+num+'）')


def table(label,headers,rows,widths,small=10,align_left=(0,)):
    if label: caption(label,True)
    t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    tbl_pr=t._tbl.tblPr
    detail=elem('w:tblBorders')
    for edge in ('top','left','bottom','right','insideH','insideV'):
        detail.append(elem('w:'+edge,val='single',sz=4,color='D9D9D9'))
    tbl_pr.append(detail)
    margins=elem('w:tblCellMar')
    for kind in ('top','left','bottom','right'):
        margins.append(elem('w:'+kind,w=58 if kind in ('top','bottom') else 88,type='dxa'))
    tbl_pr.append(margins)
    for col,width in zip(t.columns,widths):col.width=Cm(width)
    t.rows[0]._tr.get_or_add_trPr().append(elem('w:tblHeader',val='true'))
    all_rows=[headers,*rows]
    for idx, values in enumerate(all_rows):
        row=t.rows[0] if idx==0 else t.add_row()
        row._tr.get_or_add_trPr().append(elem('w:cantSplit'))
        for j,(cell,value,width) in enumerate(zip(row.cells,values,widths)):
            cell.width=Cm(width);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cp=cell.paragraphs[0];f=cp.paragraph_format
            f.first_line_indent=Cm(0);f.line_spacing=1.16;f.space_before=Pt(0);f.space_after=Pt(0)
            f.keep_with_next=idx==0;f.widow_control=False
            cp.alignment=WD_ALIGN_PARAGRAPH.LEFT if idx and j in align_left else WD_ALIGN_PARAGRAPH.CENTER
            if isinstance(value,tuple):
                fid,expression=value;path=WORK/'equations'/f'{fid}.png'
                with Image.open(path) as im: w0,h0=im.size
                w=min(width-.35,w0/118.1)
                if w*h0/w0>.52: w=.52*w0/h0
                image_file(cp,path,width=w,alt=expression)
            else:
                rex=cp.add_run(str(value));rex.font.size=Pt(small);rex.bold=idx==0
            if idx==0:cell._tc.get_or_add_tcPr().append(elem('w:shd',fill='EDF1F4'))
    gap=p(flat=True).paragraph_format
    gap.space_after=Pt(1);gap.line_spacing=Pt(3)
    return t


def delta_panel(frame,x,y):
    return (frame[[x,y]].median(),frame[x].rank().corr(frame[y].rank()),
            int(frame[y].gt(frame[x]).sum()),int(frame[y].lt(0).sum()))


wm,wr,wi,wn=delta_panel(windows,'d5_ic','d10_ic')
mm,mr,mi,mn=delta_panel(market,'all_ic','sz_ic')


def front():
    c('本科毕业论文',17,True,before=64,after=38)
    c(TITLE,25,True,after=15,style='Title')
    c('基于逐笔成交 委托与盘口快照的实证分析',14,after=67)
    for entry in ('学      院    ____________________','专      业    ____________________','学生姓名    ____________________',
                  '学      号    ____________________','指导教师    ____________________','完成日期    ____________________'):
        c(entry,13,after=12)
    numbered_section(roman=True)
    c('摘  要',18,True,after=15)
    p('本文研究沪深 A 股逐笔成交、委托和盘口快照中的交易行为能否解释下一可交易持有区间的股票收益排序。基于 2025 年 3 月的 21 个交易日，本文从大单、订单成交轨迹、撤单、相对成交成本及盘口结构等方面构造信号。主评价以截至 T 日收盘的五个交易日形成因子，以 T+1 日收盘至 T+2 日收盘的后复权收益为目标，取得 15 个评价日。')
    p(f'对 73 个版本初筛后，本文按方向一致的预测强度、因子间秩相关和交易行为覆盖选出 50 项，归入 16 个原生代表与 34 个改造因子。正向化后的平均秩信息系数介于 {tab.ic.min():.3f} 和 {tab.ic.max():.3f}，中位数为 {tab.ic.median():.3f}。五分组结果表明，不同簇的排序信息在样本内具有差别，少数同簇变体依然高度重合。')
    p(f'稳健性分析在共同日期和共同股票上比较 {len(windows)} 项的五日与十日版本，并对 {len(market)} 项比较沪深合并与深市单独评价。两类对照的横截面因子表现排序相关系数分别为 {wr:.3f} 和 {mr:.3f}。由于筛选、方向统一和评价均基于同一短期样本，本文的结论属于样本内探索。')
    p('关键词  Level 2；市场微观结构；交易行为因子；秩信息系数；分层收益',flat=True)
    doc.add_page_break()
    c('Abstract',19,True,after=16)
    p('This thesis examines whether trading behavior from transaction records, order messages, and order-book snapshots is associated with cross-sectional returns in Shanghai and Shenzhen A shares. The sample contains 21 trading days in March 2025. Signals are formed using five trading days through the close of day T. The target is the adjusted close-to-close return from T+1 to T+2, yielding 15 evaluation days.')
    p(f'From 73 candidate configurations, 50 signals are selected and arranged into 16 representative constructions and 34 variants. Screening considers predictive strength, dependence among factor ranks, and coverage of distinct trading behaviors. After score orientation, the median mean daily rank information coefficient equals {tab.ic.median():.3f}. Portfolio sorts and a rank-correlation heat map illustrate differences and overlap within the selected set.')
    p(f'For {len(windows)} factors, five- and ten-day signals are compared on the same dates and stocks. A separate exercise evaluates {len(market)} factors on the pooled market and on Shenzhen stocks alone. All evidence is exploratory because selection, orientation, and evaluation use the same short sample.')
    p('Keywords  Level 2 data, market microstructure, trading behavior, rank information coefficient, portfolio sorts',flat=True)
    doc.add_page_break()
    c('目  录',18,True,after=13)
    toc=p(flat=True);field(toc,' TOC \\o "1-2" \\h \\z \\u ')
    numbered_section()


def chapter_one():
    chapter('第 1 章  绪论与文献综述',False)
    h('1.1  研究背景与问题')
    p('日线价格和成交量能够描述股票一天内的总体结果，却难以说明成交由哪些订单推动、订单有没有分次执行，以及买卖报价在成交前后如何变化。Level 2 数据把交易过程分解为逐笔成交、委托事件和盘口快照，因此可以从日内交易行为中构造日频选股变量。本文所检验的是这些变量与未来股票收益排序的样本内关系。')
    p('研究对象包括三类机制。第一类是主动订单的方向、规模与持续时间，对应信息释放和交易拆分。第二类是撤单和排队成交，对应流动性供给的调整及委托成交约束。第三类是订单簿深度、价差和斜率，对应即时流动性及订单簿供需结构。不同机制可能对同一股票给出接近的排序，因此必须同时观察经济定义和相关矩阵。')
    h('1.2  文献综述')
    p('Kyle 从市场参与者和价格形成的互动解释订单流中的信息含量[1]。Chordia 等研究订单失衡、流动性及收益之间的关系，指出订单方向与价格压力具有相关性[2]。Cont 等将新增限价单、撤单和成交共同纳入订单簿事件，研究短时间内的价格变化与最优报价附近的订单流失衡[3]。这些研究为使用逐笔信息观察供需和信息交易提供了依据，研究中的价格压力与样本内排序证据仍需分别理解。')
    p('国内研究进一步将交易行为落实为可计算指标。开源证券从分钟资金流构造净流入、方向及分布矩等特征，并研究分钟主动资金流的选股信息[4–6]。广发证券的 Level 2 研究从原始订单与撤单事件出发构造交易行为变量[7]。国信证券将订单规模、成交时长及主动买卖属性纳入成交量占比的统一框架[8]。国泰君安从快照价量入手，构造挂量不平衡、价差、订单簿斜率及相关性特征[9]。相对成交价格的构造借鉴了聪明钱研究的分钟选择与 VWAP 比较[10]。')
    h('1.3  研究内容与技术路线')
    p('本文以同一份课程样本和同一收益标签重评候选信号，按构造关系归并为 16 簇，并在各簇中选取原生代表与改造项。实证部分比较排序能力、分组收益和因子冗余。最后固定信号方向，分别改变形成窗口与评价股票池，以识别结果对窗口和平行市场覆盖的敏感性。')


def chapter_two():
    chapter('第 2 章  数据与研究设计')
    h('2.1  数据来源与有效样本')
    p('原始数据取自课程 DolphinDB 的沪深 Level 2 样本[11]，包含 2025 年 3 月 3 日至 31 日的 21 个交易日。证券代码和交易所后缀是股票标识，交易日由原始逐笔成交表确定。研究对象为按证券代码规则筛选的沪深 A 股覆盖样本。股票停复牌、报价异常和数据缺口会形成不同因子的可用样本差异。')
    table('表 2.1  数据来源与使用字段', ('表或数据层','关键字段','研究用途'), [
        ('逐笔成交 trade','trade_time、channel_no、appl_seq、buy_no、sell_no、trade_price、trade_qty、trade_amt、side、trade_type','识别成交、归集订单、计算主动买卖，深市撤单来自成交表的专门事件。'),
        ('逐笔委托 entrust','trade_time、channel_no、appl_seq、order_no、order_price、order_qty、side、order_type','匹配申报价格和数量、记录沪市撤单，识别深市收盘新申报。'),
        ('快照 snapshot','trade_time、update_time、total_amt、last_price、buy_price、sell_price、buy_qty、sell_qty、total_buy_qty、total_sell_qty','同股票同三秒槽取末条有效快照，计算盘口与短周期成交金额。'),
        ('日线复权表','trade_date、security_id、close、adjustment_factor、segment_start','计算后复权收盘价，在复权连续性中断或价格缺失时留空收益。'),
        ('股票日因子表','factor_date、factor_time、security_id、factor_id、parameter_id、factor_value','使用收盘信号，按因子和参数定位对应版本。'),
    ], (3.1,7.0,5.9),10,align_left=(0,1,2))
    p('沪深差异主要体现在报文与委托可观察性。深市可按成交所带的订单号与委托记录核对。沪市有即时成交且缺少独立新增挂单的情形，按项目核对顺序结合成交与剩余挂单还原可支持的原量，部分原委托价格需要按既有规则估计。按时间、证券、频道及买卖侧检查匹配质量，无法可靠分档的交易不进入相应方向计算。DolphinDB 的还原引擎可利用成交补回即时执行量，但推算价格的证据强度取决于能否追溯原挂单[12]。')
    p('撤单按共同经济定义统一为有效撤单事件。沪市使用委托表的 D 类事件，深市使用逐笔成交表的 4 类事件。按证券、频道和事件序号去重，对冲突事件留空。长卖单成交股数占比和尾盘新申报卖单成交率按深市版本评价，其余入选因子在两市均有有效观测。')
    p('冻结名单后，将三个五日平均 Rank IC 为负的已存储信号乘以 −1，再重新排序和匹配收益。此系数由主样本确定，随后固定用于双窗及分市场评价。附录 A.2 列出各项方向系数。')
    h('2.2  信号形成与未来收益')
    p('以 T 为信号日，五日窗口包含 T−4 至 T 的五个连续交易日，十日窗口包含 T−9 至 T。分钟资金流先跨窗合并有效分钟的统计量。快照、撤单与订单类通常先构造股票日指标，再求连续窗口均值。既有动量控制口径在每个信号日按交易所对同期可观察的五日股票收益回归取残差。大单配对残差和聪明钱信号按各自构造处理。')
    p('信号在 T 日收盘后才进入评价。建仓价取第一个后续交易日 T+1 的后复权收盘价，退出价取第二个后续交易日 T+2 的后复权收盘价。该标签与先买入、下一交易日才卖出的时序一致。若两日中任何一个有效价格缺失，或两日跨复权链断点，则该股票日不计算目标收益。')
    equation('return','2.1','未来收益等于 T+2 后复权收盘价除以 T+1 后复权收盘价再减一')
    table('表 2.2  形成窗口与评价边界',('设置','窗口与信号','可评价信号日'),[
        ('五日主评价','T−4 至 T，截至 T 收盘','2025-03-07 至 03-27，15 日'),
        ('双窗配对','五日和十日沿用共同信号日','2025-03-14 至 03-27，10 日'),
        ('市场对照','五日形成，沪深池或深市池各自重排','2025-03-07 至 03-27，15 日'),
    ],(3.25,6.15,6.6),align_left=(0,1,2))
    h('2.3  指标与筛选方法')
    p('每个评价日以能匹配收益的股票为样本，计算因子值与未来收益的 Spearman 等级相关。样本少于 20 只的日期不参与评价。按有效评价日等权求均值，以日度 Rank IC 的样本标准差作为波动。ICIR 为其均值与波动之比，t 值为普通单样本均值检验统计量。')
    equation('ic','2.2','日度 Rank IC 为因子秩和收益秩的相关系数')
    equation('t','2.3','ICIR 为日度 Rank IC 均值除以样本标准差，t 为 ICIR 乘以评价日数的平方根')
    p('分层收益先按当天可见信号在形成股票池独立排序，按百分位分五组，再匹配未来收益。采用平均名次处理并列值。Q1 为低分组，Q5 为高分组。各组等权，报告逐日分组收益及 Q5−Q1 的跨日平均，图中累计组收益为单期组收益的链式累乘。分层收益代表给定收盘价格下的无成本诊断。')
    p('73 个候选中有 60 个版本达到绝对 Rank IC 大于 0.03、绝对 ICIR 大于 0.5、普通双侧 p 小于 0.05 的联合门槛。长单采用成交股数口径后，合格候选为 58 项。选择过程要求覆盖 16 个交易行为簇，在 50 项的约束下先减少绝对日均秩相关高于 0.90 的配对，再比较绝对 Rank IC 与绝对 ICIR 的等权百分位。因 15 日评价中 t 和 ICIR 等比例，t 只用于通过门槛。')


DEFINITIONS = [
    '以主动方原委托价格乘以原委托量确定金额分档。按 4 万、20 万和 100 万元分界，本文的大单指 [20 万，100 万) 元档，超大单指 100 万元以上。令 Nₘ 为分钟大单主动买额减卖额，sₘ 为 Nₘ 的符号，取值为 −1、0、1。对两档的共同有效分钟计算超大单与大单方向差。同日相邻分钟以 m⁻ 表示，遇到休市间隔不配对。',
    '令 Aₘ 为分钟全部成交额，Lₘ 为该分钟的大单主动买卖成交额之和。净流占比偏度以总活跃度为参照，单边成交压力保留净流强度而省略净买、净卖的符号。两者按窗口内的有效分钟统计。',
    '对股票日、频道和买卖侧归集同一订单的有效成交。令 Vₒ 为订单累计成交股数，Tₒ 为末笔与首笔成交时间之差。以同股同日同侧的平均跨度加一倍样本标准差为阈值，严格超过阈值的订单记 Lₒ=1。买侧和卖侧分别统计订单集合 𝒪ᵦ 和 𝒪ₐ。',
    '集合 𝒜 为 14:57 至 15:00 收盘集合竞价期间新申报的卖单。逐单将成交股数 Vᶠⁱˡˡ 与原申报股数 Qᵒʳᵈ 匹配。该比例描述新申报订单的实现率，分母不含连续竞价剩余未成交量。',
    'C 为连续竞价期间有效撤单总笔数，M_C 为至少出现一条有效撤单的分钟数，Vᶜ 为总撤单股数。早盘窗口为 [09:30，10:00)，尾盘窗口为 [14:27，14:57)，下午窗口为 [13:00，14:57)。按有效事件数和股数分别统计，逐日有效事件覆盖至少为 99%。',
    '对每个股票日、每一侧按订单累计成交股数取第 90 百分位，大于阈值为大单。Rₐᵦ,ε 用当日总成交股数归一化，两个脚标分别表示买单和卖单是否为大单，ε 为主动买卖方向，* 表示不限制方向。方向变量依逐笔价格变动及同订单的多笔成交修正。令 X、Y 分别为配对净占比与主动方向差，尖括号为完整 H 日的日均，两个残差版本在信号日按股票截面作带截距回归。',
    '令 Q(𝒮) 为入选样本的成交额与股数比除以全窗成交额与股数比。2.0 版先剔除成交量最低的 20% 分钟，然后按 |分钟收盘价／开盘价−1|／分钟成交量的 0.1 次幂降序排列，取覆盖剩余成交量 20% 的分钟并保留触及门槛的整分钟。增强版使用已验收的分钟增强评分选择集合，委托冲击版使用较大绝对委托冲击的成交集合。合成版令 P 为同日平均名次映射到 [0，1] 的百分位，分钟增强项为 H 日，耐心成交项为当日。后两类筛选直接依照归档实现及字段口径[11]。',
    '同股同三秒槽取最新快照，仅对相邻有效槽的累计成交额作差，定义 a₃ₛ。午休、缺档和累计额倒退均不作差。对有效增量求日内标准差、均值与标准差之比和偏度。',
    '令 Qᵃˡˡᵦ 与 Qᵃˡˡₐ 为数据记录的总委买量与总委卖量。逐快照定义 I_Q 为两侧量之差除以两侧量之和。正值表示全簿挂量偏向买侧，再在日内用峰度和偏度总结该变量。',
    '记 Pₛ,ₖ 与 qₛ,ₖ 为 s 侧第 k 档的报价和挂量。Cₛ 为十档价格与挂量乘积之和，要求该侧十档均有效。相同盘口可同时用于测量总量、名义金额和供给的时间稳定度。',
    '将买卖两侧各十档的挂量合为 20 个观测。D_K 和 D_S 分别为单快照的横档峰度与偏度。稳定度和日内峰度对 D_K 与 D_S 再沿时间维度统计，以区分档位层的集中程度和日内层的变化。',
    '以十档挂量为权重计算各侧加权报价。M 为买一卖一报价的平均，Aₛ 为该侧十档加权报价除以该侧最优报价。价差、买侧报价距离和双边相对报价均来自同一盘口，却分别强调交易成本、单侧深度和双边联动。',
    '全簿均价直接采用快照的全簿加权报价字段。十档版本以各侧有效十档挂牌量加权求均价。两种版本都在有效快照序列上计算买卖两侧的 Pearson 相关。',
    '将快照所报最新成交价与买一价比较。考虑到快照中的成交记录和报价更新可能不同步，所得比例用作成交与报价的相对位置指标。',
    '对每个快照、每一侧的十个有效档，以档位报价解释挂单量取得含截距的 OLS 斜率 β。反向版本交换因变量与解释变量，得到另一斜率。两者通常不互为倒数。I_C 为十档卖买金额之差除以两侧金额之和。联动指标再沿时间维度计算斜率和指定价格、挂量比或金额差的相关性。',
    'Rₐ² 为卖侧十档价格与挂量一元回归的拟合优度，即二者的平方相关。因子对日内 Rₐ² 序列求偏度，量化盘口形状规则程度的分布不对称。',
]


def chapter_three():
    chapter('第 3 章  交易行为因子构造')
    p('图 3.1 和图 3.2 给出 50 项的谱系。每簇首项为入选清单中的原生代表，子节点说明同一构造由哪些输入、时段或统计量延伸。该分类用来表达公式关系。一个原生代表可以是同一家族中通过筛选的代表性统计量。公式表展示方向调整前的构造，再按第 2 章聚合与方向规则用于回测。')
    fig('lineage_events','图 3.1  逐笔成交 委托与撤单因子谱系',14.7)
    fig('lineage_snapshots','图 3.2  快照价量与订单簿因子谱系',14.7)
    h('3.1  逐笔成交 委托与撤单')
    p('逐笔类信号分别使用原始委托金额、已成交订单股数、成交跨度、撤单与集合竞价匹配记录。金额分档和累计实际成交股数分档反映不同约束，因此在文中各自定义。')
    for i, (_, group) in enumerate(groups):
        if i==7:
            h('3.2  快照价量与订单簿')
            p('快照类因子以股票日为处理单元。对相应特征要求至少 100 条有效单变量或成对观测。深度集中度的横档矩按总体中心矩，日内分布矩采用研究程序的 DolphinDB 实现。零分母、无效报价及缺档按对应规则留空。')
        doc.add_heading(f'3.{1 if i<7 else 2}.{i+1 if i<7 else i-6}  {CLUSTERS[i]}',3)
        p(DEFINITIONS[i]).paragraph_format.keep_with_next=True
        rows = [(r.num, name[r.factor_id], (r.factor_id, FACTORS[r.factor_id][1]), FACTORS[r.factor_id][2])
                for r in group.itertuples()]
        table(f'表 3.{i+1}  {CLUSTERS[i]}的公式与金融学含义',('序号','因子名称','基础式或变换','对应的交易行为'),
              rows,(1.08,3.82,4.2,6.90),9.6,align_left=(1,3))


def metric_row(fid):
    r=metric.loc[fid]
    return (num[fid],name[fid],f'{r.ic:.4f}',f'{r.ir:.3f}',f'{r.t:.3f}',f'{r.spread*10000:.1f}')


def chapter_four():
    chapter('第 4 章  五日因子的实证结果')
    h('4.1  主样本排序能力')
    p(f'50 项均有 15 个有效评价日。五日信号统一方向后，Rank IC 中位数为 {tab.ic.median():.4f}，ICIR 中位数为 {tab.ir.median():.3f}，普通 t 值介于 {tab.t.min():.3f} 和 {tab.t.max():.3f}。各因子日均收益匹配股票数介于 {tab.avg_n.min():,.0f} 和 {tab.avg_n.max():,.0f}。即使评价日相同，不同因子的配对股票也可能不同。附录 A 给出全量结果和可复核的参数标识。')
    top=tab.nlargest(6,'t').factor_id
    table('表 4.1  t 值居前的六项因子',('序号','因子名称','Rank IC','ICIR','t 值','Q5−Q1（bp）'),
          [metric_row(fid) for fid in top],(.9,6.0,2.1,1.65,1.6,3.75),10,align_left=(1,))
    p('主动方向去大单配对残差的 t 值最高，说明在该月样本内，剔除配对净占比解释的部分后，主动方向差的日度排序关系较稳定。委托冲击相对成交价的方向经重新计算后为正。选择后呈现的 t 统计量同时受到样本规模、历史样本选择及信号方向统一的影响。')
    h('4.2  收益分层')
    fig('quantiles','图 4.1  四个代表性因子的五分组累计收益',15.5)
    note('注  横轴为信号日期，五条曲线分别为低分至高分组。累计收益按实际评价日链式计算。')
    examples=['njy_016','lc_013','F02','alt_ask_last']
    p('图 4.1 分别展示大单配对残差、委托冲击、大单方向波动和反向卖盘斜率。其高分减低分的平均单期收益差依次为 '+ '、'.join(f'{metric.loc[fid,"spread"]*10000:.1f}' for fid in examples) +' bp。读取曲线时需要比较五组的次序与相邻组差距，同时考察两端结果是来自高分股相对占优，还是低分股相对落后。')
    h('4.3  改造效果与信息重叠')
    pairs=[('F02','F12'),('gj_ask_beta_last_corr','alt_ask_last'),('gj_ask_beta_ratio_corr','alt_ask_ratio'),
           ('njy_003','njy_016'),('cx_open_count_share','cx_close_minus_open_count_share')]
    rho=pd.read_csv(SOURCE/'50项秩相关.csv',index_col=0)
    rows=[]
    for base, variant in pairs:
        a,b=metric.loc[base],metric.loc[variant]
        rows.append((f'{num[base]} → {num[variant]}',f'{a.ic:.4f} → {b.ic:.4f}',f'{a.ir:.3f} → {b.ir:.3f}',
                     f'{a.t:.3f} → {b.t:.3f}',f'{rho.loc[base,variant]*a.sign*b.sign:+.3f}'))
    table('表 4.2  同簇指标及排序相关性',('因子序号','Rank IC','ICIR','t 值','秩相关'),rows,
          (2.5,3.5,3.5,3.5,3),10,align_left=())
    p('首小时大单方向波动相对于全日版本缩短了时段，两个信号的相关系数仍接近 1，因而适合解释时段差异，组合时应关注重复暴露。卖盘斜率反向后改变了单位及相对稳定性，同一联动变量的两种斜率具有更低的排序重合。残差版本能剥离共同变化，但回归取残差后仍需用样本中的等级相关衡量剩余信息。表 4.2 的差异为描述性比较。')
    fig('heatmap','图 4.2  五十项因子的日均秩相关热力图',13.6)
    note('注  按正文谱系顺序编号。灰线为交易行为簇边界。每日先在各自形成截面计算平均秩，再在共同股票上求相关，对 17 个可形成信号日等权平均。颜色反映正向化后的有符号相关。')
    p('在覆盖 16 簇的 50 项组合中，绝对秩相关超过 0.90 的配对仍有两对，分别为全日与首小时的大单方向波动，以及早盘撤单占比与尾盘减早盘的撤单占比。后一配对的正向化有符号相关为 '+f'{rows[-1][-1]}。这些结果适合用于识别同簇重复信息。')


def chapter_five():
    chapter('第 5 章  复现核对与稳健性')
    h('5.1  构造口径复核')
    p('长单复核固定同股当日同侧平均成交跨度加一倍标准差。将长单笔数比例改为长单实际成交股数比例后，改变的是订单规模权重。按笔数计量更接近长时执行的发生频率，按股数计量更接近长时执行在实际成交中的参与度。两种口径分别生成中性化后的因子值，主评价采用成交股数版本。')
    longs=pd.read_json(ROOT/'outputs/guangfa_long_n1/comparison.json')
    rows=[]
    for fid in ('long_buy','long_sell'):
        ss=longs[longs.factor_id.eq(fid)]
        for key,title in [('count','笔数'),('volume','成交股数')]:
            x=ss[ss.weighting.eq(key)].iloc[0]
            rows.append((name[fid].replace('成交股数占比',''),title,f'{x.ic_mean:.4f}',f'{x.icir:.3f}',f'{x.ic_t:.3f}'))
    table('表 5.1  长单加权口径对照',('订单侧','计量权重','Rank IC','ICIR','t 值'),rows,
          (3.3,3.3,3.2,3.1,3.1),align_left=())
    au=json.loads((ROOT/'outputs/close_auction_audit_20261130/results.json').read_text(encoding='utf-8'))['audit']
    p(f'收盘竞价同时包含尾段新申报与连续竞价剩余挂单。核对样本中，存量挂单约占潜在申报股数的 {au["carry_quantity_share"]:.1%}，其实际成交约占竞价成交股数的 {au["carry_execution_share"]:.1%}。将其纳入分母改变了研究对象。本文因此保留新申报成交率的定义。对于盘口斜率，保留挂量对报价以及报价对挂量的两种版本，并在表 4.2 比较其排序相关和评价指标。')
    h('5.2  五日与十日形成窗口')
    p('双窗评价固定 T+1 收盘至 T+2 收盘收益、五日主评价的方向系数及因子可用市场。逐因子在 2025 年 3 月 14 日至 27 日的 10 个共同评价日，取两版本都具备信号值的股票形成分组，再匹配同一收益。需要去除近五日收益的因子保留相同控制量。大单配对比例用两段不重叠的五日均值重建十日均值，随后复算残差。分钟增强与耐心成交的合成信号在共同形成名单内重新计算百分位。')
    p(f'{len(windows)} 项具备可比的双窗版本，委托冲击相对成交价仅有经核验的五日口径。共同样本上的 Rank IC 中位数由 {wm.d5_ic:.4f} 变为 {wm.d10_ic:.4f}，{wi} 项在十日窗口的平均 Rank IC 更高。以因子为单位，两窗平均 Rank IC 的排序相关为 {wr:.3f}。十日窗口中有 {wn} 项的平均 Rank IC 变负。窗口结论反映同一月份内的时间聚合敏感性。')
    h('5.3  沪深合并与深市单独评价')
    p('市场比较针对同时覆盖沪深的因子，固定五日分数和收益日期。在沪深池及深市池中分别重新计算因子和收益的日度等级相关，分层也在各股票池内独立形成。沪深合并的等级统计不能直接由两个市场的统计量加权得到。这个比较同时反映股票池成分、市场间横截面排序及潜在数据口径差异。')
    p(f'{len(market)} 项具备可比的市场覆盖。Rank IC 中位数从沪深合并的 {mm.all_ic:.4f} 变为深市的 {mm.sz_ic:.4f}，深市平均 Rank IC 更高的有 {mi} 项，平均 Rank IC 变负的有 {mn} 项。两种股票池下因子相对表现的排序相关为 {mr:.3f}。深市专属的长卖单占比和尾盘新申报卖单成交率按自身市场报告。')
    fig('robustness','图 5.1  形成窗口与市场股票池的配对比较',15.5)
    note('注  虚线为两种设定取值相等。散点为平均 Rank IC，编号标出差值绝对值最大的三个因子。附录 B 列示因子级结果。')
    rows=[]
    for label, frame, a,b in [('形成窗口','windows','d5','d10'),('股票池','market','all','sz')]:
        df=windows if frame=='windows' else market
        for fid in (df[b+'_ic']-df[a+'_ic']).abs().nlargest(3).index:
            r=df.loc[fid]
            rows.append((label,num[fid],name[fid],f'{r[a+"_ic"]:.4f}',f'{r[b+"_ic"]:.4f}',f'{(r[b+"_ic"]-r[a+"_ic"]):+.4f}'))
    table('表 5.2  两种对照中 Rank IC 变化较大的因子',('对照','序号','因子名称','原设定','替代设定','差值'),
          rows,(2.15,1.05,5.7,2.35,2.35,2.4),9.7,align_left=(2,))
    conclusion=h('5.4  研究结论与局限')
    conclusion.paragraph_format.page_break_before=True
    summary=[]
    for comparison,frame,prefix,setting in [('形成窗口',windows,'d5','五日配对'),('形成窗口',windows,'d10','十日配对'),
                                             ('股票池',market,'all','沪深合并'),('股票池',market,'sz','深市单独')]:
        med=frame[[prefix+'_ic',prefix+'_icir',prefix+'_t',prefix+'_spread_bp']].median()
        summary.append((comparison,setting,len(frame),f'{med.iloc[0]:.4f}',f'{med.iloc[1]:.3f}',f'{med.iloc[2]:.3f}',f'{med.iloc[3]:.1f}'))
    table('表 5.3  配对评价下的因子指标中位数',('对照','设定','因子数','Rank IC','ICIR','t 值','Q5−Q1（bp）'),
          summary,(2,3.10,1.75,2.05,2.05,1.9,3.15),10,align_left=())
    note('注  每一对照内的两行使用相同因子集合。两类对照的评价日期数分别为 10 日和 15 日。')
    p('沪深逐笔与快照数据在该月样本中提供了多种具有横截面区分度的排序线索。大单成交方式、相对成交成本与盘口流动性结构可作为具有不同解释的信号来源。窗口与股票池切换会改变信号强度，且同一簇内的部分变体提供接近的排名，因而需要同时评估公式关系与秩相关。')
    p('主评价日数为 15，双窗配对日数为 10。相邻信号的形成窗口重叠，日度 Rank IC 存在时序相关的可能。普通 t 统计量未针对这种相关性修正，且候选指标、方向判定及最终名单均在同一样本探索。分组收益也未扣除手续费、滑点和冲击成本。由此，本文报告了特定样本内的比较结果，长期有效性和成本后收益需要更长历史及独立样本验证。')


def references():
    chapter('参考文献')
    sources=[
        'KYLE A S. Continuous auctions and insider trading[J]. Econometrica, 1985, 53(6): 1315–1335. DOI: 10.2307/1913210.',
        'CHORDIA T, ROLL R, SUBRAHMANYAM A. Order imbalance, liquidity, and market returns[J]. Journal of Financial Economics, 2002, 65(1): 111–130. DOI: 10.1016/S0304-405X(02)00136-8.',
        'CONT R, KUKANOV A, STOIKOV S. The price impact of order book events[J]. Journal of Financial Econometrics, 2014, 12(1): 47–88. DOI: 10.1093/jjfinec/nbt003.',
        '魏建榕, 高鹏. 分钟资金流因子的构建方法[R]. 开源证券, 2025-12-21.',
        '魏建榕, 高鹏. 分钟主动资金流中的选股信息[R]. 开源证券, 2026-02-25.',
        '魏建榕, 高鹏. 高频资金流分布因子的构建方法[R]. 开源证券, 2026-09-04.',
        '广发证券金融工程团队. 海量 Level 2 数据因子挖掘系列[EB/OL]. https://alpha-quanter.com/.',
        '国信证券金融工程团队. 基于主动买卖特征的高频订单因子改进[R]. 2024-08-16.',
        '张雪杰. 基于 Level 2 行情的高频因子选股效果研究 快照数据篇[R]. 国泰君安证券, 2024-09-23.',
        '开源证券金融工程团队. 聪明钱因子模型的 2.0 版本[R]. 2020-02-09.',
        '课程因子研究项目. DolphinDB 沪深 Level 2 课程样本及因子评价程序[DB/CP]. 2025 年 3 月数据. https://github.com/njychina2004/project.',
        'DolphinDB. createSSEOrderReconstructionEngine[EB/OL]. [2026-12-01]. https://docs.dolphindb.com/zh/funcs/c/createsseorderreconstructionengine.html.',
    ]
    for i,ref in enumerate(sources,1):
        row=p(f'[{i}]  {ref}',flat=True)
        row.paragraph_format.left_indent=Cm(.78);row.paragraph_format.first_line_indent=Cm(-.78)
        row.paragraph_format.space_after=Pt(8)


def appendices():
    chapter('附录 A  五日评价明细与数据库索引')
    p('序号与正文谱系一致。附录 A.1 的三项指标基于正向化因子值。日均配对数以有效评价日的股票数平均。Q5−Q1 为五日主样本中高分组减低分组的单期平均收益差。')
    a=[]
    for r in tab.itertuples():
        a.append((r.num,name[r.factor_id],f'{r.ic:.4f}',f'{r.ir:.3f}',f'{r.t:.3f}',f'{r.avg_n:,.0f}',f'{r.spread*10000:.1f}'))
    table('表 A.1  50 项五日实证指标',('序号','因子名称','Rank IC','ICIR','t 值','日均配对数','Q5−Q1（bp）'),a,
          (1.1,5.05,1.9,1.5,1.5,2.1,2.85),9.2,align_left=(1,))
    lead = p('附录 A.2 的方向系数相对于读取的版本。沪深合并记为沪深，SZ 记为深市。盘口斜率反向的三个版本以口径复核库的日值和项目的五日重算流程定位。',flat=True)
    lead.paragraph_format.keep_with_next=True
    live=pd.read_csv(CANDIDATES/'factor_metrics.csv')[['factor_id','parameter_id','owner']]
    joined=tab.merge(live,on=['factor_id','parameter_id'],validate='one_to_one')
    b=[(r.num,r.factor_id,r.parameter_id,r.owner if r.parameter_id!='reversed_slope' else '口径复核',
        '深市' if r.market=='SZ' else '沪深',f'{int(r.sign):+d}') for r in joined.itertuples()]
    table('表 A.2  因子编号与版本索引',('序号','数据库因子编号','参数或重算标签','源库标识','市场','方向系数'),b,
          (1.10,5.35,3.7,2.35,1.6,1.9),9.1,align_left=(1,2))
    note('源库标识 bzy、lc 与 njy 对应 dfs://cuhk_group2_factors 下的三个库，其表名均为 factor_values。口径复核对应 dfs://cuhk_group2_BZY/口径复核 的 snapshot_convention_daily_v2 表。')
    chapter('附录 B  稳健性对照明细')
    p('左侧为共同日期和共同股票上的窗口对照，因子各有 10 个评价日。右侧为相同日期下的市场股票池对照，因子各有 15 个评价日。主评价方向在两类对照中统一固定。短横线表示缺少可比版本或仅有深市覆盖。')
    b=[]
    for r in tab.itertuples():
        fid=r.factor_id
        cell=lambda f,k: f'{f.loc[fid,k]:.4f}' if fid in f.index else '—'
        b.append((r.num,name[fid],cell(windows,'d5_ic'),cell(windows,'d10_ic'),cell(market,'all_ic'),cell(market,'sz_ic')))
    table('表 B.1  各因子的形成窗口和股票池对照',('序号','因子名称','五日配对','十日配对','沪深合并','深市单独'),b,
          (1.10,5.70,2.3,2.3,2.3,2.3),9.5,align_left=(1,))


def build():
    configure()
    front();chapter_one();chapter_two();chapter_three();chapter_four();chapter_five();references();appendices()
    OUT.parent.mkdir(exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__=='__main__':
    build()
