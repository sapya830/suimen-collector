import numpy as np
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
for yy in [2019,2024]:
    z=np.load(OD+f'y{yy}.npz'); OW=z['OW']; PW=z['PW']; ok=z['ok']; O3=z['O3']; P3=z['P3']
    OW=OW[ok]; PW=PW[ok]; O3=O3[ok]; P3=P3[ok]
    w=np.argmax(PW>0,1); i=np.arange(len(w))
    pay=PW[i,w]; od=OW[i,w]
    print(yy,'win exact',np.mean(np.abs(pay-od*100)<1),'ratio med',np.median(pay/(od*100)),'q10,q90',np.quantile(pay/(od*100),[0.1,0.9]))
    j=np.argmax(P3>0,1); print(' 3t exact',np.mean(np.abs(P3[i,j]-O3[i,j]*100)<1))
    s=1/OW; print(' win overround',np.median(s.sum(1)),' 3t overround',np.median(np.nansum(1/O3,1)))
    print(' sample',list(zip(OW[:3].round(1).tolist(),PW[:3].tolist())))
