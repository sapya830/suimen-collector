import numpy as np,pandas as pd
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
rows=[]
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz'); ok=z['ok']; OW=z['OW'][ok]; PW=z['PW'][ok]
    for l in range(6):
        for lo,hi in [(1,1.5),(1.5,2),(2,3),(3,5),(5,10),(10,30),(30,1000)]:
            s=(OW[:,l]>=lo)&(OW[:,l]<hi)
            rows.append((yy,l+1,f'{lo}-{hi}',s.sum(),PW[s,l].sum()/100))
T=pd.DataFrame(rows,columns=['y','lane','band','n','ret'])
a=T.groupby(['lane','band'])[['n','ret']].sum(); a['roi']=a.ret/a.n
print(a.round(3).to_string())
print(T.groupby('y')[['n','ret']].sum().assign(roi=lambda x:x.ret/x.n).round(3).to_string())
