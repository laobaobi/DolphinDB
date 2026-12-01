from paths import FONT_DIR, SELECTED, WORK

from pathlib import Path
import re
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.font_manager import fontManager
from matplotlib.mathtext import math_to_image
import numpy as np
import pandas as pd

from thesis_factors import CLUSTERS, FACTORS

SOURCE = SELECTED
roster = pd.read_csv(SOURCE/'50项因子指标.csv')
roster['num'] = [f'{i:02d}' for i in range(1,51)]
num = dict(zip(roster.factor_id, roster.num))
FONT = str(FONT_DIR/'msyh.ttc')
fontManager.addfont(FONT)
plt.rcParams.update({'font.family': 'Microsoft YaHei', 'axes.unicode_minus': False,
                     'axes.spines.top': False, 'axes.spines.right': False, 'font.size': 9})


def save(fig, filename):
    fig.savefig(WORK/(filename+'.png'), dpi=260, bbox_inches='tight', pad_inches=.08, facecolor='white')
    plt.close(fig)


def lineage():
    groups = list(roster.groupby('cluster_name', sort=False))
    for start, stop, suffix in [(0,7,'events'),(7,16,'snapshots')]:
        rows = sum(len(g)+.5 for _,g in groups[start:stop])
        fig, ax = plt.subplots(figsize=(6.6, rows*.216+.3))
        ax.set(xlim=(0,1.04), ylim=(rows+.10,-.6)); ax.axis('off')
        y=0
        for idx, (_, group) in enumerate(groups[start:stop],start):
            main = group.iloc[0]
            ax.axhspan(y-.46,y+.40,color='#e8eff5')
            ax.text(.025,y,f'{idx+1:02d}  {CLUSTERS[idx]}',va='center',weight='bold',color='#153955',fontsize=9.3)
            ax.text(.54,y,main.num+'  '+FACTORS[main.factor_id][0],va='center',color='#153955',fontsize=8.6)
            if len(group)>1:
                ax.plot([.058,.058],[y+.40,y+len(group)-1],color='#a0b4c2',lw=.75)
            for increment,r in enumerate(group.itertuples()):
                if increment==0: continue
                child_y=y+increment
                ax.plot([.058,.092],[child_y,child_y],color='#a0b4c2',lw=.75)
                ax.scatter(.092,child_y,s=6,color='#234e72')
                ax.text(.115,child_y,r.num+'  '+FACTORS[r.factor_id][0],va='center',fontsize=8.6)
            y+=len(group)+.5
        save(fig,'lineage_'+suffix)


def empirical(daily, main):
    cmap = LinearSegmentedColormap.from_list('bwr',['#285482','#ffffff','#9b493d'])
    rho = pd.read_csv(SOURCE/'50项秩相关.csv',index_col=0)
    sign = main.sign.reindex(rho.index).to_numpy()
    heat = rho.to_numpy()*sign[:,None]*sign[None,:]
    fig,ax=plt.subplots(figsize=(6.6,6.1))
    img=ax.imshow(heat, cmap=cmap, vmin=-1, vmax=1, rasterized=True)
    boundaries = roster.groupby('cluster_name',sort=False).size().cumsum().iloc[:-1]
    for loc in boundaries:
        ax.axvline(loc-.5,color='#526373',linewidth=.25); ax.axhline(loc-.5,color='#526373',linewidth=.25)
    ticks = [0, 4, 9, 14, 19, 24, 29, 34, 39, 44, 49]
    names = [f'{p+1:02d}' for p in ticks]
    ax.set_xticks(ticks,names); ax.set_yticks(ticks,names); ax.tick_params(length=2)
    ax.set(xlabel='论文因子序号',ylabel='论文因子序号')
    fig.colorbar(img, ax=ax, fraction=.04, pad=.025, label='日均秩相关系数')
    save(fig,'heatmap')

    examples=['njy_016','lc_013','F02','alt_ask_last']
    fig,axes=plt.subplots(2,2,figsize=(7.1,5),sharex=True,layout='constrained')
    colors=['#a25040','#c18565','#767979','#56889a','#2c5276']
    for ax,fid in zip(axes.flat,examples):
        block=daily[daily.factor_id.eq(fid)].set_index('date').sort_index()[[f'q{i}' for i in range(1,6)]]
        cum=(1+block).cumprod().sub(1).mul(100)
        for i,c in enumerate(colors,1):
            ax.plot(cum.index,cum[f'q{i}'],label=f'Q{i}',lw=1.25,color=c)
        ax.axhline(0,color='#88929a',lw=.55)
        ax.set_title(num[fid]+' '+FACTORS[fid][0],loc='left',fontsize=9.6)
        ax.set_ylabel('累计收益（%）');ax.grid(axis='y',alpha=.19)
        ax.set_xticks(block.index[[0,4,9,14]],['03-07','03-13','03-20','03-27'])
    handles, labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside upper center',ncol=5,frameon=False)
    save(fig,'quantiles')


def robustness(window, market):
    fig, axes=plt.subplots(1,2,figsize=(7.0,3.24),layout='constrained')
    for ax, frame, x, y, labelx, labely, heading in (
        (axes[0],window,'d5_ic','d10_ic','五日形成','十日形成','（a）同日期及共同股票'),
        (axes[1],market,'all_ic','sz_ic','沪深合并','深市单独','（b）同日期分市场排序'),
    ):
        xy = frame[[x,y]]
        limits = (min(-.012,xy.min().min()-.008), xy.max().max()+.01)
        ax.plot(limits,limits,'--',color='#8d989f',lw=.85)
        ax.axhline(0,c='#979fa6',lw=.58)
        col=np.where(frame[y].ge(0),'#315c80','#ab5244')
        ax.scatter(frame[x],frame[y],s=17,c=col,alpha=.83,edgecolors='white',linewidths=.25,zorder=3)
        annotation=frame.assign(delta=(frame[x]-frame[y]).abs()).nlargest(3,'delta')
        for row in annotation.to_dict('records'):
            ax.annotate(num[row['factor_id']],(row[x],row[y]),xytext=(3,3),textcoords='offset points',fontsize=7)
        ax.grid(alpha=.16); ax.set(xlim=limits,ylim=limits,xlabel=labelx+' Rank IC',ylabel=labely+' Rank IC')
        ax.set_title(heading,fontsize=10)
    save(fig,'robustness')


def formulas():
    (WORK/'equations').mkdir(exist_ok=True)
    for key,(_,tex,_) in FACTORS.items():
        tex = re.sub(r'\\mathcal ([A-Z])', r'\\mathcal{\1}', tex)
        math_to_image('$'+tex+'$', WORK/'equations'/f'{key}.png',dpi=300, color='black')
    methodology = {
        'return': r'r_{i,T}=P^{\mathrm{adj}}_{i,T+2}/P^{\mathrm{adj}}_{i,T+1}-1',
        'ic': r'\mathrm{RankIC}_T=\mathrm{Corr}(\mathrm{rank}(F_T),\mathrm{rank}(r_T))',
        't': r'\mathrm{ICIR}=\overline{\mathrm{RankIC}}/s_{\mathrm{RankIC}},\quad t=\mathrm{ICIR}\sqrt{n}',
    }
    for key,tex in methodology.items():
        math_to_image('$'+tex+'$', WORK/'equations'/f'{key}.png',dpi=300, color='black')


if __name__ == '__main__':
    robust=(pd.read_csv(WORK/'windows.csv'), pd.read_csv(WORK/'market.csv'))
    robustness(*robust)
    if '--robustness-only' not in sys.argv:
        daily = pd.read_csv(WORK/'daily.csv',parse_dates=['date'])
        main = daily.groupby('factor_id').agg(sign=('sign','first'))
        lineage()
        empirical(daily, main)
        formulas()
