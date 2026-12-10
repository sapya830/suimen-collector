"""市場の歪みマップ（3連単・単勝）。確定オッズで買い目を選び、払戻(r2)で回収率を計算。
学習 2017-03〜2023-12 / 検証 2024-01〜2025-11。返還(F/L/欠)のあったレースは除外。"""
import sqlite3,sys,numpy as np,pandas as pd
DB=sys.argv[1]; OUT=sys.argv[2]
C=sqlite3.connect(DB)
COMBO3=np.array([a*100+b*10+c for a in range(1,7) for b in range(1,7) for c in range(1,7) if len({a,b,c})==3])
R=pd.read_sql("select r.race_key,r.d,r.jcd,r.race_no,r.race_mei,r.kyori,r.shinnyu_kotei,r.anteiban,r.nichime,r.grade_code,r.grade_mix,r.pre_wind,r.pre_wave,r.pre_tenki,r.pre_wind_dir from races r join odds o using(race_key) where r.valid=1 and r.d<20251201",C)
bad=pd.read_sql("select distinct race_key from boats where status in ('F','L','K','X','N')",C).race_key
R=R[~R.race_key.isin(bad)].reset_index(drop=True)
b1=pd.read_sql("select race_key,grade g1,nat_win w1 from boats where lane=1",C)
R=R.merge(b1,on='race_key',how='left')
print('races',len(R),flush=True)
pos={k:i for i,k in enumerate(R.race_key)}
O3=np.full((len(R),120),np.nan,dtype='float32'); OW=np.full((len(R),6),np.nan,dtype='float32')
for k,a,w in C.execute("select race_key,o3t,owin from odds"):
    i=pos.get(k)
    if i is not None: O3[i]=np.frombuffer(a,dtype='float32'); OW[i]=np.frombuffer(w,dtype='float32')
P3=np.zeros((len(R),120),dtype='float32'); PW=np.zeros((len(R),6),dtype='float32')
cidx={c:j for j,c in enumerate(COMBO3)}
for k,bt,c,a in C.execute("select race_key,bet_type,combo,amount from payout where bet_type in ('3t','win')"):
    i=pos.get(k)
    if i is None: continue
    if bt=='3t' and c in cidx: P3[i,cidx[c]]=a
    elif bt=='win' and 1<=c<=6: PW[i,c-1]=a
ok=(P3.sum(1)>0)&(np.isfinite(O3).sum(1)>=100)
R=R[ok].reset_index(drop=True); O3=O3[ok]; P3=P3[ok]; OW=OW[ok]; PW=PW[ok]
print('races with payout&odds',len(R),flush=True)
R['period']=np.where(R.d<20240101,'train','valid')
# --- features per race
def cat_mei(s):
    for k,v in [('優勝','優勝戦'),('準優','準優'),('選抜','選抜'),('特選','特選'),('ドリーム','ドリーム'),('予選','予選'),('一般','一般')]:
        if k in s: return v
    return 'その他'
R['mei']=R.race_mei.fillna('').map(cat_mei)
R['a1cnt']=R.grade_mix.fillna('').str.count('A1')
R['b2cnt']=R.grade_mix.fillna('').str.count('B2')
R['wind']=pd.cut(R.pre_wind,[-1,1,3,5,7,99],labels=['0-1','2-3','4-5','6-7','8+']).astype(str)
R['wave']=pd.cut(R.pre_wave,[-1,2,5,9,999],labels=['0-2','3-5','6-9','10+']).astype(str)
R['rno']=pd.cut(R.race_no,[0,4,8,10,12],labels=['1-4R','5-8R','9-10R','11-12R']).astype(str)
R['g1w']=pd.cut(R.w1,[0,5,6,7,8,20],labels=['<5','5-6','6-7','7-8','8+']).astype(str)
R['fav_odds']=np.nanmin(O3,1)
R['fav_band']=pd.cut(R.fav_odds,[0,3,5,8,12,999],labels=['<3','3-5','5-8','8-12','12+']).astype(str)
R['grade_code']=R.grade_code.fillna(-1).astype(int).astype(str)
R['nichime']=R.nichime.fillna(-1).astype(int).astype(str)
R['jcd']=R.jcd.astype(str); R['year']=(R.d//10000).astype(str)
BANDS=[0,2,3,5,7,10,15,20,30,50,100,200,500,1000]
LAB=[f'{BANDS[i]}-{BANDS[i+1]}' for i in range(len(BANDS)-1)]
oo=np.where(np.isfinite(O3),O3,1e4)
band=np.minimum(np.digitize(oo,BANDS)-1,13).astype('int8')
LAB=LAB+['1000+/欠']
# implied prob normalized
inv=np.where(np.isfinite(O3),1/O3,0).astype('float32'); q=(inv/inv.sum(1,keepdims=True)).astype('float32'); del inv
rank=np.empty(oo.shape,dtype='int16')
for i0 in range(0,len(oo),50000): rank[i0:i0+50000]=np.argsort(np.argsort(oo[i0:i0+50000],1),1)+1
out=[]
def agg(mask_r, name, level, per_band=True):
    for per in ['train','valid']:
        m=mask_r&(R.period.values==per)
        if m.sum()==0: continue
        b=band[m]; p=P3[m]; qq=q[m]
        if per_band:
            for j in range(14):
                s=(b==j); n=int(s.sum())
                if n==0: continue
                out.append((name,level,per,LAB[j],int(m.sum()),n,float(p[s].sum()/(100*n)),float((p[s]>0).mean()),float(qq[s].mean())))
        n=b.size; out.append((name,level,per,'ALL',int(m.sum()),n,float(p.sum()/(100*n)),float((p>0).mean()),float(qq.mean())))
allm=np.ones(len(R),bool)
agg(allm,'全体','全体')
for col in ['year','jcd','mei','a1cnt','b2cnt','wind','wave','rno','g1','g1w','fav_band','grade_code','nichime','kyori','shinnyu_kotei','anteiban','pre_tenki']:
    for lv in sorted(R[col].astype(str).unique()):
        agg(R[col].astype(str).values==lv,col,lv)
T=pd.DataFrame(out,columns=['factor','level','period','band','races','bets','roi','hit','mean_q'])
T.to_csv(OUT+'_3t.csv',index=False)
# popularity rank ROI
pr=[]
for per in ['train','valid']:
    m=R.period.values==per
    for r_ in [1,2,3,4,5,6,8,10,15,20,30,50,80,120]:
        s=(rank[m]==r_); pr.append((per,r_,int(s.sum()),float(P3[m][s].sum()/(100*s.sum())),float(oo[m][s].mean())))
pd.DataFrame(pr,columns=['period','pop_rank','bets','roi','mean_odds']).to_csv(OUT+'_3t_poprank.csv',index=False)
# win odds bands
wb=[0,1.5,2,3,5,10,20,50,1000]; WL=[f'{wb[i]}-{wb[i+1]}' for i in range(len(wb)-1)]
ow=np.where(np.isfinite(OW),OW,1e4); bw=np.minimum(np.digitize(ow,wb)-1,len(WL)-1)
w=[]
for per in ['train','valid']:
    m=R.period.values==per
    for j in range(len(WL)):
        s=bw[m]==j; n=int(s.sum())
        if n: w.append((per,WL[j],n,float(PW[m][s].sum()/(100*n)),float((PW[m][s]>0).mean())))
pd.DataFrame(w,columns=['period','band','bets','roi','hit']).to_csv(OUT+'_win.csv',index=False)
# yearly by band
print('DONE',flush=True)
