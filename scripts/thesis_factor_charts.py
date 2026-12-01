"""逐因子分层图和原生代表相关性矩阵。"""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

from thesis_figures import WORK, SOURCE, roster, num, save


DEST = WORK / 'factor_charts'
COLORS = ['#a34f45', '#c18765', '#787b80', '#538a9d', '#294c78']


def compact_save(fig, path):
    fig.savefig(path, dpi=220, bbox_inches='tight', pad_inches=.055, facecolor='white')
    plt.close(fig)


def per_factor(fid, block):
    block=block.sort_values('date')
    qs=[f'q{i}' for i in range(1,6)]
    returns=block[qs].to_numpy()
    cum=100*(np.cumprod(1+returns,axis=0)-1)
    bps=block.spread.to_numpy()*10000
    assert len(block)==15 and np.isfinite(returns).all()
    assert np.allclose(bps, (returns[:,4]-returns[:,0])*10000, atol=1e-9, rtol=0)
    assert bps.mean()>0 and cum[-1,4]-cum[-1,0]>0, fid
    fig,(left,right)=plt.subplots(1,2,figsize=(7.5,2.02),layout='constrained')
    x=np.arange(15)
    for j,key in enumerate(qs):
        left.plot(x,cum[:,j],color=COLORS[j],lw=1.25 if j in (0,4) else .91,label=key.upper(),zorder=3)
    left.axhline(0,lw=.55,color='#68747c')
    left.set(title='五分组累计收益（%）',xlim=(-.3,14.3))
    right.bar(x,bps,color=np.where(bps>=0,'#3a6182','#a75c51'),width=.66,zorder=3)
    mean=bps.mean()
    right.axhline(mean,lw=1.0,color='#233c52',ls='--',label=f'日均 +{mean:.1f} bp',zorder=4)
    right.axhline(0,lw=.55,color='#68747c',zorder=2)
    right.set(title='每日 Q5−Q1（bp）',xlim=(-.6,14.6))
    for ax in (left,right):
        ax.set_xticks([0,4,9,14],block.date.iloc[[0,4,9,14]].dt.strftime('%m-%d'))
        ax.tick_params(axis='both',labelsize=8,length=2)
        ax.yaxis.grid(alpha=.19,zorder=0)
        ax.title.set_fontsize(9)
    left.legend(ncol=5,loc='best',frameon=False,fontsize=7.2,columnspacing=.75,handlelength=1.15,
                handletextpad=.32,borderaxespad=.22)
    right.legend(loc='best',frameon=False,fontsize=7.4,handlelength=1.52,borderaxespad=.28)
    compact_save(fig, DEST/(fid+'.png'))


def representatives(daily):
    roots=roster.loc[roster.role.eq('基础代表'),'factor_id'].tolist()
    assert len(roots)==16
    raw=pd.read_csv(SOURCE/'50项秩相关.csv',index_col=0).loc[roots,roots]
    signs=daily.groupby('factor_id').sign.first().reindex(roots).to_numpy()
    corr=raw.to_numpy()*signs[:,None]*signs[None,:]
    labels=[num[fid] for fid in roots]
    pd.DataFrame(corr,index=roots,columns=roots).to_csv(WORK/'root_correlations.csv',encoding='utf-8-sig')
    cmap=LinearSegmentedColormap.from_list('root_diverging',['#2d5884','#ffffff','#a05145'])
    fig,ax=plt.subplots(figsize=(6.7,6.0),layout='constrained')
    im=ax.imshow(corr,cmap=cmap,vmin=-1,vmax=1)
    ax.set_xticks(range(16),labels);ax.set_yticks(range(16),labels)
    ax.set(xlabel='因子序号',ylabel='因子序号')
    ax.tick_params(length=0)
    ax.set_xticks(np.arange(-.5,16),minor=True);ax.set_yticks(np.arange(-.5,16),minor=True)
    ax.grid(which='minor',color='#edf0f2',lw=.5)
    ax.tick_params(which='minor',bottom=False,left=False)
    for i in range(16):
        for j in range(16):
            coefficient=corr[i,j]
            ax.text(j,i,f'{coefficient:.2f}',ha='center',va='center',fontsize=6.6,
                    color='white' if abs(coefficient)>.57 else '#2f343a')
    fig.colorbar(im,ax=ax,fraction=.037,pad=.033,label='日均秩相关')
    save(fig,'root_heatmap')


if __name__=='__main__':
    DEST.mkdir(exist_ok=True)
    daily=pd.read_csv(WORK/'daily.csv',parse_dates=['date'])
    assert set(daily.factor_id)==set(roster.factor_id)
    for fid,block in daily.groupby('factor_id',sort=False):
        per_factor(fid,block)
    representatives(daily)
    print('50 张因子分层图与原生因子热力图已生成')
