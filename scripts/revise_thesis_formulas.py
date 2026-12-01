"""Replace equations and their explanations in the existing thesis, preserving results and charts."""

from paths import BUILD, SELECTED

from pathlib import Path
import re

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph
import pandas as pd
from PIL import Image

from render_thesis_latex import DEST, DPI
from thesis_latex_formulas import FORMULAS


SOURCE=BUILD/'沪深A股Level2交易行为因子研究_50因子分簇详解.docx'
OUTPUT=BUILD/'沪深A股Level2交易行为因子研究_公式修订版.docx'
SELECTED=SELECTED/'50项因子指标.csv'

CLUSTER_KEYS={1:'raw_sign',3:'long_flag',6:'match_size',7:'smart_q',9:'qty_imb',10:'book_prices',15:'slope_definition'}
CLUSTER_EXTRAS={2:'flow_share',4:'auction',5:'cancel',8:'cash3s',11:'depth'}

CLUSTER_TEXT={
    1:'以主动方原委托价格乘以原委托量确定金额分档。4 万、20 万及 100 万元为分界，L 表示 20 万至不足 100 万元，XL 表示至少 100 万元。j 为成交，Aⱼ 为成交额，gⱼ 为分档，εⱼ 为主动侧，买、卖分别取 +1、−1。𝒥ₘ 为第 m 分钟的成交集合。𝓜 为 H 日窗口内方向有效的分钟。首小时子集为每日 [09:30，10:30) 内的有效分钟。𝒫 只保留同日间隔严格为 1 分钟的有效方向对。𝓜ₓₗ,ₗ 为两档方向均有效的分钟。无法分类的成交额可能改变净额符号时，该档的分钟方向留空。',
    2:'A 为分钟全部成交额，下标 m 表示分钟。净流占比 u 在全部成交额为正时有效。两个因子均跨窗合并分钟数据。偏度以净流占比有效的分钟为样本，单边压力以用于汇总大单资金流的分钟为样本，采用大单双向金额总和作分母。',
    3:'按股票日、频道和买卖侧归集同一订单的有效成交。𝒥ₒ 为订单 o 的成交集合，qⱼ 为单笔成交股数，τⱼ 为成交时间。b、a 分别代表买侧和卖侧。每侧在当日订单集合中计算成交跨度的均值及样本标准差，长单阈值为两者之和。占比分母采用实际成交股数。',
    4:'集合 𝒜 为深市 14:57 至 15:00 新申报的卖单。分母中的 q 为各订单的原申报股数。按证券、频道及卖单编号在同一时段匹配成交股数。没有匹配成交时，该单成交股数计为零。',
    5:'𝒞 为当日去重后的有效撤单集合，τc 和 qc 分别为撤单时间及撤回股数。连续竞价窗口由 [09:30，11:30) 和 [13:00，14:57) 组成。早盘、尾盘和下午窗口依次为 [09:30，10:00)、[14:27，14:57)、[13:00，14:57)。M_C 为有撤单的分钟数。有效事件覆盖率至少为 99%，其余股票日留空。',
    6:'按每只股票、交易日和买卖两侧分别对订单累计成交股数取线性插值的第 90 百分位，严格超过阈值记为大单。b(j)、a(j) 是成交 j 的买卖订单，u、v 表示相应订单是否为大单。h 取 +、− 或 *，分别选取主动买、主动卖或全部方向。主动侧根据成交价变动和订单首次出现情况判断。方向未知的成交仍计入总股数。X、Y 分别对应大单配对净占比、主动方向差。两种残差均在同日两项分量都有效的股票集合上拟合带截距的回归。',
    7:'𝒲 为当期的合资格观测全集，𝒮 为入选集合，Aⱼ 和 Vⱼ 分别为金额与股数。低量敏感度版本剔除成交量最低的 20% 分钟，余下集合记为 𝒲′。按评分从高到低排列，评分并列时按交易日、分钟顺序排序。取累计量首次达到候选成交量 20% 的前缀，保留触及门槛的整分钟。分钟增强、耐心成交和委托冲击版本采用项目归档的筛选集合[11]。耐心成交分量取当日。合成式中 n_T 是当日共同形成池的股票数，截面排名由小到大，并列取平均名次。',
    8:'ℓ 为三秒槽，ℓ⁻ 为前一槽。每槽取最新快照。只有同一连续竞价段中相邻有效槽才对累计成交额作差。缺档、累计额倒退及无效观测不参与统计。以下逐日使用相应因子的有效快照集合 𝓛，再按式（3.0）形成 H 日信号。快照统计要求至少 100 个有效观测，相关系数使用共同有效的快照对。',
    9:'Q 为快照所记录的全簿挂量，b 表示委买，a 表示委卖。两侧挂量都为正时才计算逐快照失衡，再取日内峰度或偏度。',
    10:'s 为买侧 b 或卖侧 a，k 为档位。P 和 q 是该档报价及挂量，C 是十档名义金额，P 的上划线表示十档挂量加权报价。M 为一档中间价，A 为十档加权报价与同侧一档报价之比。由此定义挂单金额、相对价差及锚定比等指标。',
    11:'把买卖各十档挂量合成同一快照的 20 维向量。先对 20 个档位计算峰度或偏度，再在当日有效快照上计算稳定度或峰度。两个统计层级的观测单位分别为档位和快照。',
}


def change_text(par,old,new):
    runs=par.runs
    rendered=''.join(run.text for run in runs)
    start=rendered.find(old)
    if start<0: return False
    end=start+len(old)
    offset=0
    for run in runs:
        current=run.text
        right=offset+len(current)
        if offset<end and right>start:
            run.text=current[:max(start-offset,0)]+(new if offset<=start<right else '')+current[min(len(current),end-offset):]
        offset=right
    return True


def overwrite(par,text):
    if not par.runs: par.add_run(text)
    else:
        par.runs[0].text=text
        for run in par.runs[1:]: run.text=''


def remove_paragraph(par):
    par._p.getparent().remove(par._p)


def after(par,text=''):
    node=OxmlElement('w:p')
    par._p.addnext(node)
    added=Paragraph(node,par._parent)
    if text: added.add_run(text)
    return added


def equation(par,key,label):
    old_keep=par.paragraph_format.keep_with_next
    par.clear()
    fmt=par.paragraph_format
    fmt.first_line_indent=Cm(0);fmt.left_indent=Cm(0);fmt.right_indent=Cm(0)
    fmt.tab_stops.clear_all()
    fmt.tab_stops.add_tab_stop(Cm(7.18),WD_TAB_ALIGNMENT.CENTER)
    fmt.tab_stops.add_tab_stop(Cm(16),WD_TAB_ALIGNMENT.RIGHT)
    fmt.keep_together=True
    fmt.keep_with_next=old_keep
    fmt.space_before=Pt(2);fmt.space_after=Pt(4);fmt.line_spacing=1
    image_path=DEST/f'{key}.png'
    with Image.open(image_path) as im:
        width=min(13.65,im.width*2.54/DPI)
    par.add_run('\t')
    shape=par.add_run().add_picture(str(image_path),width=Cm(width))
    shape._inline.docPr.set('descr',f'式（{label}） LaTeX: {FORMULAS[key]}')
    run=par.add_run(f'\t（{label}）');run.font.size=Pt(10.5)
    return par


def clear_direction(doc):
    replacements={
        '按五日主样本固定信号方向后，':'在五日主样本中，',
        '全部采用五日主研究对应的固定因子方向。':'图中各组均按五日主样本口径形成。',
        '统一方向后，高分':'高分',
        '，这是与样本方向一致的解释。':'。',
        '原始残差负向，反转后为正。':'',
        '该项反转后，高分':'高分',
        '正向化高分':'高分',
        '按既有方向，':'',
        '按存储方向，':'',
        '将 16 个原生因子正向化后，在':'对 16 个原生因子，在',
        '固定五日主评价方向和收益标签':'使用统一的收益标签',
        '固定五日因子与方向系数':'使用同一套五日因子',
        '因子筛选与方向设定采用同一短样本':'因子筛选采用同一短样本',
        '数据库版本与方向索引':'数据库版本索引',
        '五日主评价版本与方向':'五日主评价版本',
    }
    for par in list(doc.paragraphs):
        if par.text.startswith(('冻结名单后，将三个','评价系数指本报告')):
            remove_paragraph(par)
            continue
        if par.text.startswith('样本与方向'):
            change_text(par,'样本与方向','样本')
            if match:=re.search(r'相对构造式的总方向系数为 [+-]1。',par.text):
                assert change_text(par,match[0],'')
        for old,new in replacements.items(): change_text(par,old,new)
    index=doc.tables[-1]
    assert index.rows[0].cells[-1].text=='评价系数'
    for row in index.rows:
        cell=row.cells[-1]._tc
        cell.getparent().remove(cell)
    index._tbl.tblGrid.remove(index._tbl.tblGrid.gridCol_lst[-1])
    widths=(1.1,5.15,4.95,2.25,2.55)
    for col,width in zip(index.columns,widths,strict=True): col.width=Cm(width)
    for row in index.rows:
        for cell,width in zip(row.cells,widths,strict=True): cell.width=Cm(width)


def main():
    doc=Document(SOURCE)
    clear_direction(doc)
    roster=pd.read_csv(SELECTED)
    numbered={'2.1':'return','2.2':'ic','2.3':'t','3.0':'form'}
    for g,(_,rows) in enumerate(roster.groupby('cluster_name',sort=False),1):
        for n,factor in enumerate(rows.factor_id,1): numbered[f'3.{g}.{n}']=factor
    numbered.update({f'3.{g}.0':key for g,key in CLUSTER_KEYS.items()})
    previous=None
    clusters={}
    for par in list(doc.paragraphs):
        if match:=re.match(r'3\.(\d+)\s',par.text): clusters[int(match[1])]=par
        if par._p.xpath('./m:oMath'):
            number=par.text.strip().strip('（）')
            equation(par,numbered.pop(number),number)
            if number=='3.0': previous=par
    assert previous is not None and not numbered, numbered
    intro=Paragraph(previous._p.getprevious(),previous._parent)
    overwrite(intro,'本文以 i、d、T 分别表示股票、交易日和信号日。构造式以 x 表示股票日统计量，以 X 表示形成期指标。采用日值的因子对截至 T 的 H 个交易日取均值，窗口要求日值完整。分钟资金流合并 H 日内的有效分钟，聪明钱相对成交价在完整形成窗口内先选样再计算。')
    paragraph=after(previous,'对使用近五日收益作为控制变量的因子，在各交易所 e 的当日有效股票截面上作含截距回归，得到残差 Z。R 表示截至信号日的过去五个交易日收益。')
    paragraph.paragraph_format.keep_with_next=True
    form=equation(after(paragraph),'center','3.0a')
    paragraph=after(form,'下列公式以 𝒰 表示有效观测集合。s 是样本标准差，γ₁、γ₂ 是标准化中心矩，快照峰度采用原始峰度。资金流方向波动使用总体二阶中心矩。分母为零的比率留空。快照统计采用 DolphinDB 相应约定[13]。')
    paragraph.paragraph_format.keep_with_next=True
    equation(after(paragraph),'moments','3.0b')
    for group, heading in clusters.items():
        par=Paragraph(heading._p.getnext(),heading._parent)
        if group in CLUSTER_TEXT:
            overwrite(par,CLUSTER_TEXT[group])
        if group in CLUSTER_EXTRAS:
            shared=equation(after(par),CLUSTER_EXTRAS[group],f'3.{group}.0')
            shared.paragraph_format.keep_with_next=True
        if group==13:
            desc=after(par,'相关系数使用同一股票日内两序列均有效的快照集合。下式中的均值也以这组共同有效的快照为分母。')
            desc.paragraph_format.keep_with_next=True
            shared=equation(after(desc),'pearson','3.13.0');shared.paragraph_format.keep_with_next=True
    cited=next(par for par in doc.paragraphs if par.text.startswith('[12]'))
    cite=after(cited,'[13]  DolphinDB. Probability and Statistical Analysis[EB/OL]. https://docs.dolphindb.com/en/3.00.5/Tutorials/probability_and_statistical_analysis.html.')
    cite.paragraph_format.left_indent=Cm(.78);cite.paragraph_format.first_line_indent=Cm(-.78)
    assert len(doc.inline_shapes)==52+len(FORMULAS)
    assert sum(par.text.startswith('五日实证') for par in doc.paragraphs)==50
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__=='__main__':
    main()
