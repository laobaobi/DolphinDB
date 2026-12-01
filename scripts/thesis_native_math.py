"""用 TeX4ht 把 LaTeX 数学式转换为 MathML，再用 Word 样式表转成 OMML。"""

from paths import WORK

import re
import sys
from pathlib import Path

from lxml import etree

from thesis_factors import FACTORS

MATH = WORK/'math'
XSL = Path('C:/Program Files/Microsoft Office/root/Office16/MML2OMML.XSL')
EQUATIONS = {fid: info[1] for fid, info in FACTORS.items()}
EQUATIONS.update({
    'F09': r'\mathrm{Skew}\left(\frac{N_m}{A_m}\right)',
    'F20': r'\frac{\sum_m |N_m|}{\sum_m L_m}',
    'long_buy': r'\frac{\sum_{o\in\mathcal{O}_b}V_o L_o}{\sum_{o\in\mathcal{O}_b}V_o}',
    'long_sell': r'\frac{\sum_{o\in\mathcal{O}_a}V_o L_o}{\sum_{o\in\mathcal{O}_a}V_o}',
    'close_sell_fill': r'\frac{\sum_{o\in\mathcal{A}}V_o^{\mathrm{fill}}}{\sum_{o\in\mathcal{A}}Q_o^{\mathrm{ord}}}',
    'cx_count_per_active_minute': r'\frac{C}{M_C}',
    'cx_open_count_share': r'\frac{C_{\mathrm{open}}}{C}',
    'cx_close_minus_open_count_share': r'\frac{C_{\mathrm{tail}}-C_{\mathrm{open}}}{C}',
    'cx_afternoon_vol_share': r'\frac{V^C_{\mathrm{pm}}}{V^C}',
    'lc_014': r'\frac{P(-Q_{\mathrm{enh}})+P(-Q_{\mathrm{patient}})}{2}',
    'gj_cash3s_ir': r'\frac{\mathrm{Mean}(a_{3s})}{\mathrm{SD}(a_{3s})}',
    'gj_ask_cash_ir': r'\frac{\mathrm{Mean}(C_a)}{\mathrm{SD}(C_a)}',
    'gj_depth_k_ir': r'\frac{\mathrm{Mean}(D_K)}{\mathrm{SD}(D_K)}',
    'gj_spread_norm_kurt': r'\mathrm{Kurt}\left(\frac{\bar P_a-\bar P_b}{M}\right)',
    'gj_mid_bid_ratio_kurt': r'\mathrm{Kurt}\left(\frac{M}{\bar P_b}\right)',
    'ret_eval': r'r_{i,T} = \frac{P^{\mathrm{adj}}_{i,T+2}}{P^{\mathrm{adj}}_{i,T+1}}-1',
    'rank_ic': r'\mathrm{RankIC}_T = \mathrm{Corr}(\mathrm{rank}(F_T),\mathrm{rank}(r_T))',
    'icir_t': r'\mathrm{ICIR}=\frac{\overline{\mathrm{RankIC}}}{s_{\mathrm{RankIC}}},\qquad t=\mathrm{ICIR}\sqrt{n}',
    'form': r'X_{i,T,k}^{(H)} = \frac{1}{H}\sum_{d\in\mathcal{D}_H(T)} x_{i,d,k},\qquad F_{i,T,k}^{(H)} = \eta_k\,Z_{i,T,k}^{(H)}',
    'raw_sign': r'N_m=B_m-S_m,\qquad s_m=\operatorname{sgn}(N_m)',
    'long_flag': r'T_o=\max_{j\in\mathcal{J}_o}\tau_j-\min_{j\in\mathcal{J}_o}\tau_j,\qquad L_o=\mathbf{1}\{T_o>\overline{T}_s+s_{T,s}\}',
    'match_size': r'V_o=\sum_{j\in\mathcal{J}_o}q_j,\qquad B_o=\mathbf{1}\{V_o>Q_s(0.9)\}',
    'smart_q': r'Q(\mathcal{S})=\frac{\sum_{k\in\mathcal{S}}A_k/\sum_{k\in\mathcal{S}}V_k}{\sum_{k\in\mathcal{W}}A_k/\sum_{k\in\mathcal{W}}V_k},\qquad S_m^{(0.1)}=\frac{\lvert P_m^c/P_m^o-1\rvert}{V_m^{0.1}}',
    'qty_imb': r'I_Q=\frac{Q_b^{\mathrm{all}}-Q_a^{\mathrm{all}}}{Q_b^{\mathrm{all}}+Q_a^{\mathrm{all}}}',
    'book_prices': r'C_s=\sum_{k=1}^{10}P_{s,k}q_{s,k},\qquad \bar P_s=\frac{C_s}{\sum_{k=1}^{10}q_{s,k}},\qquad M=\frac{P_{b,1}+P_{a,1}}{2}',
    'slope_definition': r'\beta_s=\frac{\operatorname{Cov}_k(P_{s,k},q_{s,k})}{\operatorname{Var}_k(P_{s,k})},\qquad \tilde\beta_s=\frac{\operatorname{Cov}_k(P_{s,k},q_{s,k})}{\operatorname{Var}_k(q_{s,k})}',
})


def emit_tex():
    MATH.mkdir(exist_ok=True)
    lines=[r'\documentclass{article}',r'\usepackage{amsmath,amssymb}',r'\begin{document}']
    for expression in EQUATIONS.values():
        normalized=re.sub(r'\\mathcal ([A-Z])',r'\\mathcal{\1}',expression)
        lines.append(r'\[' + normalized + r'\]')
    lines.append(r'\end{document}')
    (MATH/'factor_equations.tex').write_text('\n'.join(lines),encoding='utf-8')


def emit_omml():
    html = (MATH/'factor_equations.html').read_text(encoding='utf-8')
    formulas=re.findall(r'<math(?=\s|>)[\s\S]*?</math>',html)
    assert len(formulas)==len(EQUATIONS), (len(formulas),len(EQUATIONS))
    transform=etree.XSLT(etree.parse(str(XSL)))
    ns={'m':'http://schemas.openxmlformats.org/officeDocument/2006/math'}
    for key,mml in zip(EQUATIONS,formulas,strict=True):
        mml=re.sub(r'<math', '<math xmlns="http://www.w3.org/1998/Math/MathML"',mml,count=1)
        root=transform(etree.fromstring(mml.encode('utf-8'))).getroot()
        equation = root if root.tag.endswith('}oMath') else root.find('.//m:oMath',ns)
        assert equation is not None and equation.xpath('.//m:t/text()',namespaces=ns), key
        (MATH/f'{key}.xml').write_bytes(etree.tostring(equation,encoding='UTF-8'))
    for key in ('ret_eval','long_buy','slope_definition'):
        assert b'<m:f>' in (MATH/f'{key}.xml').read_bytes(), key
    print(f'{len(formulas)} 组 LaTeX 公式已转换并验证为 Word 原生公式')


if __name__=='__main__':
    if sys.argv[1]=='tex': emit_tex()
    else: emit_omml()
