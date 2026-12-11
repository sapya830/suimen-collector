"""アーカイブの単勝オッズOWが確定オッズかを、勝ち艇の払戻PWと突合して確認（読み取りのみ）。"""
import numpy as np, sys
A='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
for yy in [2017,2020,2024,2025]:
    z=np.load(A+f'y{yy}.npz')
    if yy==2017: print(list(z.keys()))
    ok=z['ok']; OW=z['OW'][ok].astype(float); PW=z['PW'][ok].astype(float)
    w=PW>0; r=PW[w]/(100*OW[w])
    nw=w.sum(1)
    print(yy,'races',ok.sum(),'winners/race',np.bincount(nw)[:4],'PW/(100*OW) pctl',np.round(np.nanpercentile(r,[1,10,50,90,99]),3),
          'exact(|diff|<=10yen)',round(float(np.mean(np.abs(PW[w]-100*OW[w])<=10)),3))
    l1=OW[:,0]>=5; print('  L1>=5 n',l1.sum(),'hit',round(float((PW[l1,0]>0).mean()),3),'roi',round(float(PW[l1,0].sum()/(100*l1.sum())),3),
          'roi_if_paid_OW',round(float(np.where(PW[l1,0]>0,OW[l1,0]*100,0).sum()/(100*l1.sum())),3))
    print('  sum(1/OW) pctl',np.round(np.nanpercentile(np.nansum(1/OW,1),[5,50,95]),3))
