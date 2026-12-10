"""Step2m: 追加仮説の長期検証（2017-03〜2025-11、確定オッズ）。
各条件（艇単位）について、3連単から逆算した1着確率(市場) vs 実際の1着率、
その艇を1着にした3連単(オッズ30倍未満)を均等買いした回収率を、学習(〜2023)/検証(2024〜)で出す。
レース単位の条件は、そのレースの3連単(30倍未満)均等買いの回収率。"""
import sqlite3, re, json, numpy as np, pandas as pd
from itertools import permutations
A="file:archive/features_base.db?mode=ro"
c=sqlite3.connect(A,uri=True)
R=pd.read_sql_query("select race_key,d,jcd,race_no,race_mei,kyori,shinnyu_kotei,nichime,pre_wind,pre_wind_dir,pre_wave,pre_temp,grade_code from races where valid=1 and d between 20170308 and 20251130",c)
B=pd.read_sql_query("select race_key,lane,reg,grade,f_cnt,l_cnt,avg_st,nat_win,weight,tilt,tenji_time,propeller,parts_cnt,tenji_course,tenji_st,rank,status from boats where race_key>=201703080000 and race_key<202512010000",c)
O=pd.read_sql_query("select race_key,o3t from odds where race_key>=201703080000 and race_key<202512010000",c)
P=pd.read_sql_query("select race_key,combo,amount from payout where bet_type='3t'",c)
T=pd.read_sql_query("select race_key,tide_slope from tide",c)
K=pd.read_sql_query("select reg,apply_year,half,sex,k_avg_st from racer_period",c)
print("loaded",len(R),len(B),len(O),flush=True)
# 返還(F/L/K)のあるレースを除外
bad=set(B.loc[B.status.isin(['F','L','K']),'race_key'])
R=R[~R.race_key.isin(bad)&R.race_key.isin(O.race_key)]
P=P.drop_duplicates('race_key')  # 同着は先頭のみ(稀)
R=R[R.race_key.isin(P.race_key)].sort_values('race_key').reset_index(drop=True)
idx=pd.Index(R.race_key)
Ob=O.set_index('race_key').loc[R.race_key,'o3t'].to_numpy(); del O
CB=[f"{a+1}{b+1}{c_+1}" for a,b,c_ in permutations(range(6),3)]; cpos={int(x):i for i,x in enumerate(CB)}
first=np.array([int(x[0])-1 for x in CB])
Pw=P.set_index('race_key').loc[R.race_key]
win=np.array([cpos.get(int(x),-1) for x in Pw.combo]); amt=Pw.amount.to_numpy(float); del P
N=len(R); ok=np.zeros(N,bool); m=np.zeros((N,6),np.float32); nb=np.zeros((N,6),np.int16); pb=np.zeros((N,6),np.float32)
race_n=np.zeros(N,np.int16); race_p=np.zeros(N,np.float32)
for s0 in range(0,N,40000):
    sl=slice(s0,min(N,s0+40000)); n=sl.stop-sl.start
    OD=np.stack([np.frombuffer(x,dtype=np.float32) for x in Ob[sl]])
    w=win[sl]; a_=amt[sl]
    ok[sl]=(w>=0)&(np.isnan(OD).sum(1)<20)
    inv=np.where(np.isnan(OD),0,1/np.where(np.isnan(OD),1,OD)); inv/=inv.sum(1,keepdims=True)
    hit=np.zeros_like(OD,bool); hit[np.arange(n)[w>=0],w[w>=0]]=True
    cheap=(OD<30)&~np.isnan(OD)
    for l in range(6):
        f=first==l
        m[sl,l]=inv[:,f].sum(1); nb[sl,l]=(cheap[:,f]).sum(1); pb[sl,l]=np.where((cheap&hit)[:,f].any(1),a_,0)
    race_n[sl]=cheap.sum(1); race_p[sl]=np.where((cheap&hit).any(1),a_,0)
    del OD,inv,hit,cheap
print("odds done",flush=True)
B=B[B.race_key.isin(idx)].copy(); B['ri']=idx.get_indexer(B.race_key); B=B.sort_values(['ri','lane'])
full=B.groupby('ri').lane.count()==6; B=B[B.ri.isin(full[full].index)]
def P6(col): 
    X=np.full((N,6),np.nan); X[B.ri.values,B.lane.values-1]=B[col].values.astype(float); return X
d=R.d.to_numpy(); yr=d//10000; mo=(d//100)%100
K['key']=K.reg*100000+K.apply_year*10+K.half
B['key']=B.reg*100000+(d[B.ri]//10000)*10+np.where(mo[B.ri]<=6,1,2)
B=B.merge(K[['key','sex','k_avg_st']],on='key',how='left')
B=B.sort_values(['ri','lane'])
TT=P6('tenji_time'); AST=P6('avg_st'); KST=P6('k_avg_st'); SEX=P6('sex'); FC=P6('f_cnt'); TL=P6('tilt'); PC=P6('parts_cnt'); PR=P6('propeller')
TC=P6('tenji_course'); TS=P6('tenji_st'); WT=P6('weight'); RK=P6('rank'); NW=P6('nat_win')
GR=np.full((N,6),'',dtype=object); GR[B.ri.values,B.lane.values-1]=B.grade.values
won=(RK==1)
train=ok&(d<20240101); test=ok&(d>=20240101)
lanes=np.tile(np.arange(1,7),(N,1))
rows=[]
def boat(name,M):
    M=M&ok[:,None]
    r={"hyp":name}
    for tag,per in [("tr",train),("te",test)]:
        s=M&per[:,None]; n=int(s.sum())
        if n==0: r.update({f"n_{tag}":0}); continue
        r[f"n_{tag}"]=n; r[f"win_{tag}"]=round(float(won[s].mean()),4); r[f"mkt_{tag}"]=round(float(m[s].mean()),4)
        r[f"ae_{tag}"]=round(float(won[s].mean()/m[s].mean()),3)
        r[f"roi30_{tag}"]=round(float(pb[s].sum()/max(1,nb[s].sum()*100)),3)
    rows.append(r)
def race(name,M):
    M=M&ok; r={"hyp":"[R] "+name}
    for tag,per in [("tr",train),("te",test)]:
        s=M&per; r[f"n_{tag}"]=int(s.sum())
        if s.sum(): r[f"roi30_{tag}"]=round(float(race_p[s].sum()/max(1,race_n[s].sum()*100)),3)
    rows.append(r)
boat("全艇(基準)",np.ones((N,6),bool))
for l in range(1,7): boat(f"{l}号艇(基準)",lanes==l)
# 展示系
inner=np.c_[np.full(N,np.nan),TT[:,:-1]]; outer=np.c_[TT[:,1:],np.full(N,np.nan)]
alert_in=(inner-TT>=0.10); alert_out=(outer-TT>=0.10)
for l in range(2,7): boat(f"スリットアラート(内より0.1速い) {l}号艇",alert_in&(lanes==l))
boat("スリットアラート(内外とも0.1速い)",alert_in&alert_out)
shin=np.nansum(TT,1,keepdims=True)-6*TT  # 他5艇との差の合計(正=速い)
shr=np.argsort(np.argsort(-np.nan_to_num(shin,nan=-9),1),1)
boat("シンsum 1位",shr==0); boat("シンsum 1位 かつ 0.3以上",(shr==0)&(shin>=0.3)); boat("シンsum 1位 4-6号艇",(shr==0)&(lanes>=4))
st_in=np.c_[np.full(N,np.nan),AST[:,:-1]]
boat("アラート艇の内にST速い選手(ブロッカー)",alert_in&(st_in<=AST-0.02)); boat("アラート艇の内にブロッカーなし",alert_in&~(st_in<=AST-0.02))
boat("展示ST−平均ST ≤ −0.05(展示で速い)",(TS-AST)<=-0.05); boat("展示進入が枠より内(前付け)",TC<lanes)
deep=np.nansum(TC<lanes,1)>0
boat("前付けがいるレースの1号艇",(lanes==1)&deep[:,None]); boat("前付けがないレースの1号艇",(lanes==1)&~deep[:,None])
# 選手属性
mixed=(np.nansum(SEX==2,1)>0)&(np.nansum(SEX==1,1)>0); allw=np.nansum(SEX==2,1)==6
boat("男女混合戦の女子",(SEX==2)&mixed[:,None]); boat("男女混合戦の女子 1号艇",(SEX==2)&mixed[:,None]&(lanes==1)); boat("男女混合戦の男子",(SEX==1)&mixed[:,None])
boat("女子戦の1号艇",allw[:,None]&(lanes==1)); race("女子戦",allw); race("男女混合戦",mixed)
for g in ["A1","A2","B1","B2"]: boat(f"{g} 1号艇",(GR==g)&(lanes==1))
boat("B2 4-6号艇",(GR=="B2")&(lanes>=4)); boat("A1 4-6号艇",(GR=="A1")&(lanes>=4))
boat("F持ち",FC>=1); boat("F持ち 1号艇",(FC>=1)&(lanes==1)); boat("F2以上",FC>=2)
boat("攻める選手(期の平均ST≤0.14) 4-6号艇",(KST<=0.14)&(lanes>=4)); boat("攻めない選手(期の平均ST≥0.18) 1号艇",(KST>=0.18)&(lanes==1))
boat("部品交換あり",PC>=1); boat("部品交換あり 1号艇",(PC>=1)&(lanes==1)); boat("チルト+0.5以上",TL>=0.5); boat("体重50kg以下",WT<=50)
wind=R.pre_wind.to_numpy()
boat("体重50kg以下×風5m以上",(WT<=50)&(wind>=5)[:,None]); boat("体重55kg以上×風5m以上",(WT>=55)&(wind>=5)[:,None])
# 日程・企画
std=re.compile("予選|一般|準優|優勝|選抜|特選|特賞|ドリーム")
kikaku=~R.race_mei.fillna('').map(lambda s: bool(std.search(s))).to_numpy()
nich=R.nichime.to_numpy()
race("初日",nich==1); race("最終日",nich==9); race("2〜5日目",(nich>=2)&(nich<=5)); race("企画レース",kikaku); race("通常レース",~kikaku); race("進入固定",R.shinnyu_kotei.to_numpy()==1)
boat("初日の1号艇",(nich==1)[:,None]&(lanes==1)); boat("最終日の1号艇",(nich==9)[:,None]&(lanes==1)); boat("企画レースの1号艇",kikaku[:,None]&(lanes==1))
boat("初日の4-6号艇",(nich==1)[:,None]&(lanes>=4)); boat("最終日の4-6号艇",(nich==9)[:,None]&(lanes>=4))
# 潮位
ts=pd.Series(T.drop_duplicates('race_key').set_index('race_key').tide_slope).reindex(R.race_key).to_numpy()
boat("上げ潮(+10cm/h以上)の1号艇",(ts>=10)[:,None]&(lanes==1)); boat("下げ潮(−10cm/h以下)の1号艇",(ts<=-10)[:,None]&(lanes==1))
boat("上げ潮の4-6号艇",(ts>=10)[:,None]&(lanes>=4)); boat("下げ潮の4-6号艇",(ts<=-10)[:,None]&(lanes>=4))
# 季節・ナイター
night={1,7,12,15,19,20,21,24}  # 桐生,蒲郡,住之江,丸亀,下関,若松,芦屋(朝)除外?,大村
nt=R.jcd.isin([1,7,12,15,19,20,24]).to_numpy()&(R.race_no.to_numpy()>=7)
boat("ナイター場7R以降の1号艇",nt[:,None]&(lanes==1)); boat("冬(12-2月)の1号艇",np.isin(mo,[12,1,2])[:,None]&(lanes==1)); boat("夏(7-8月)の1号艇",np.isin(mo,[7,8])[:,None]&(lanes==1))
# 選手ごとの展示反応(学習期間で算出→検証で評価)
Bt=B.copy(); Bt['tr']=d[Bt.ri]<20240101; trk=np.argsort(np.argsort(np.nan_to_num(TT,nan=9),1),1); Bt['ex1']=trk[Bt.ri,Bt.lane-1]==0; Bt['won']=RK[Bt.ri,Bt.lane-1]==1
g=Bt[Bt.tr].groupby(['reg','ex1']).won.agg(['mean','count']).unstack()
g=g[(g[('count',True)]>=30)&(g[('count',False)]>=100)]; up=(g[('mean',True)]-g[('mean',False)])
hi=set(up[up>=up.quantile(0.75)].index); lo=set(up[up<=up.quantile(0.25)].index)
REG=P6('reg')
isHi=np.isin(REG,list(hi)); isLo=np.isin(REG,list(lo))
boat("展示反応が大きい選手×展示1位(検証のみ有効)",isHi&(trk==0)); boat("展示反応が小さい選手×展示1位(検証のみ有効)",isLo&(trk==0))
df=pd.DataFrame(rows); pd.set_option('display.width',250); pd.set_option('display.max_rows',200)
df.to_csv("analysis/archive/hyp_long.csv",index=False,encoding="utf-8-sig")
print(df.to_string(index=False)); print("DONE")
