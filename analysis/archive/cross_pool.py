"""3連単市場から逆算した1着確率 × 単勝オッズ（両方確定）で単勝を選ぶ。"""
import numpy as np,pandas as pd
def P(*a): print(*a,flush=True)
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
F=np.zeros((120,6)); 
for j,(a,b,c) in enumerate(COMBO3): F[j,a]=1
rows=[]
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz'); ok=z['ok']; OW=z['OW'][ok]; PW=z['PW'][ok]; O3=z['O3'][ok]
    q3=np.where(np.isfinite(O3),1/O3,0); q3=q3/q3.sum(1,keepdims=True); p1=q3@F
    qw=(1/OW)/(1/OW).sum(1,keepdims=True)
    ev=p1*OW
    per='train' if yy<=2023 else 'valid'
    for l in range(6):
        for lo,hi in [(1,3),(3,10),(10,1000)]:
            for th in [0.9,1.0,1.1,1.2,1.4]:
                s=(OW[:,l]>=lo)&(OW[:,l]<hi)&(ev[:,l]>=th)
                rows.append((per,yy,l+1,f'{lo}-{hi}',th,int(s.sum()),float(PW[s,l].sum()/100)))
    # ratio diag
    if yy in (2019,2024):
        P(yy,'mean p1(3t) vs qw(win) by lane',np.round(p1.mean(0),3),np.round(qw.mean(0),3))
T=pd.DataFrame(rows,columns=['period','y','lane','band','th','n','ret'])
T.to_csv('/mnt/c/Users/saqya/suimen-collector/analysis/archive/cross_pool.csv',index=False)
a=T.groupby(['period','lane','band','th'])[['n','ret']].sum(); a['roi']=a.ret/a.n
w=a.roi.unstack('period'); w['n_valid']=a.n.unstack('period')['valid']; w['n_train']=a.n.unstack('period')['train']
pd.set_option('display.max_rows',300); pd.set_option('display.width',200)
P(w.round(3).to_string())
# all lanes pooled
b=T.groupby(['period','band','th'])[['n','ret']].sum(); b['roi']=b.ret/b.n; P(b.roi.unstack('period').round(3).join(b.n.unstack('period')).to_string())
yb=T[(T.th==1.0)].groupby(['y'])[['n','ret']].sum(); yb['roi']=yb.ret/yb.n; P('EV>=1 all lanes by year'); P(yb.round(3).to_string())
P('DONE')
