import json,numpy as np
z=np.load('winwf/base.npz');K=z['K'];o=np.argsort(K);OW=z['OW'][o].astype(float);PW=z['PW'][o].astype(float);P1=np.nan_to_num(z['P1'][o].astype(float));Y=K[o]//10**8
WIN=PW>0;TE=Y>=2024;TR=Y<=2023
R=json.load(open('winwf/windrift.json'))
pool={l:np.log([r['pre'][str(l+1)]/r['fin'][str(l+1)] for r in R if str(l+1) in r['pre'] and str(l+1) in r['fin']]) for l in range(6)}
def ev(M,rows):
    Mr=M&rows[:,None];n=Mr.sum(); return n, PW[Mr].sum()/100/max(n,1)
rules={'L1W3(paper)':lambda D,p:np.c_[D[:,:1]>=3,np.zeros((len(D),5),bool)],
 'L1>=5':lambda D,p:np.c_[D[:,:1]>=5,np.zeros((len(D),5),bool)],
 'XPOOL1.0(paper)':lambda D,p:((p*D>=1.0)&~((np.arange(6)>=4)&(D>=10))),
 'XP1.3<20':lambda D,p:((p*D>=1.3)&(D<20)&~((np.arange(6)>=4)&(D>=10))),
 'L1R4/0.5':lambda D,p:np.c_[(D[:,:1]>=4)&(p[:,:1]<=0.5)&(p[:,:1]>0),np.zeros((len(D),5),bool)]}
out=[]
for shift in [-0.1,-0.2,-0.3,-0.5]:
  for seed in [1]:
    rng=np.random.default_rng(seed);E=np.zeros_like(OW)
    for l in range(6): E[:,l]=rng.choice(pool[l],len(OW))
    E=E+shift*WIN   # 勝つ艇ほど判断時オッズが確定より高い（終盤に買われる）と仮定
    D=OW*np.exp(E)
    for nm,f in rules.items():
        M=f(D,P1); ntr,rtr=ev(M,TR); nte,rte=ev(M,TE)
        out.append((shift,seed,nm,int(ntr),round(rtr,3),int(nte),round(rte,3)))
for nm,f in rules.items():
    M=f(OW,P1); out.append(('final',0,nm,int(ev(M,TR)[0]),round(ev(M,TR)[1],3),int(ev(M,TE)[0]),round(ev(M,TE)[1],3)))
for r in out: print(r)
json.dump(out,open('winwf/noise_out_neg.json','w'))
