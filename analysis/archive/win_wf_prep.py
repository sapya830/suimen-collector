"""単勝WF検証の前処理（読み取りのみ）。resid_data/y*.npz と wf/boards.npz から小さな配列を作る。"""
import numpy as np, os, sys
A=os.path.expanduser('~/mnt/suimen-collector/analysis/')
OUT=sys.argv[1] if len(sys.argv)>1 else os.path.expanduser('~/winwf/base.npz')
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
F=np.zeros((120,6),'float32')
for j,(a,b,c) in enumerate(COMBO3): F[j,a]=1
def p1of(O):
    q=np.where(np.isfinite(O)&(O>0),1/O,0); s=q.sum(1,keepdims=True); s[s==0]=np.nan
    return (q/s)@F
K=[];OW=[];PW=[];P1=[]
for yy in range(2017,2026):
    z=np.load(A+f'archive/resid_data/y{yy}.npz'); ok=z['ok']
    K.append(z['race_key'][ok]); OW.append(z['OW'][ok]); PW.append(z['PW'][ok]); P1.append(p1of(z['O3'][ok]).astype('float32'))
    print(yy,ok.sum(),flush=True)
b=np.load(A+'wf/boards.npz')
okb=(b['win']>=0)&np.isfinite(b['O60']).any(1)&np.isfinite(b['OF']).any(1)
p60=p1of(b['O60'][okb]); pF=p1of(b['OF'][okb]); wl=np.array([COMBO3[w][0] for w in b['win'][okb]])
np.savez_compressed(OUT,K=np.concatenate(K),OW=np.concatenate(OW),PW=np.concatenate(PW),P1=np.concatenate(P1),
    b_p60=p60.astype('float32'),b_pF=pF.astype('float32'),b_wl=wl,b_d=b['dates'][okb])
print('DONE',OUT)
