"""form.npz → 特徴量の分位ごとの 実際の1着率/市場確率・単勝回収率（確定オッズ、参考）。分位の境界は学習期間で決める。"""
import sys,numpy as np,pandas as pd
D=sys.argv[1]; z=np.load(f'{D}/form.npz')
d=z['d']; per=np.where(d<20240101,'train','valid'); win=z['win'].astype(bool); p1=z['p1']; wret=np.where(win,z['owin']*100,0)
rows=[]
for f,nf,mn in [('r10_rank','r10_n',5),('r10_st','r10_n',5),('r20_res','r20_n',10),('s_rank','s_n',2),('s_res','s_n',2),('s_top2','s_n',2),('m30_res','m30_n',15),('m30_rank','m30_n',15)]:
    x=z[f]; c=(z[nf]>=mn)&np.isfinite(x)
    edges=np.nanquantile(x[c&(per=='train')],[0,.1,.3,.5,.7,.9,1]); q=np.clip(np.searchsorted(edges[1:-1],x,side='right'),0,5)
    for pp in ['train','valid']:
        for b in range(6):
            m=c&(per==pp)&(q==b)
            if m.sum()==0: continue
            rows.append((f,pp,b,f'{edges[b]:.3f}~{edges[b+1]:.3f}',int(m.sum()),win[m].mean(),p1[m].mean(),win[m].mean()/p1[m].mean(),wret[m].sum()/100/m.sum()))
T=pd.DataFrame(rows,columns=['feat','period','bin','range','n','win_rate','mkt_p1','actual_over_mkt','win_roi_final'])
T.to_csv(f'{D}/form_hyp.csv',index=False)
W=T.pivot_table(index=['feat','bin','range'],columns='period',values=['actual_over_mkt','win_roi_final','n'])
pd.set_option('display.width',220); pd.set_option('display.max_rows',500)
print(W.round(3).to_string()); print('DONE')
