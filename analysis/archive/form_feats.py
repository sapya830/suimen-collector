"""直近成績・節間成績・モーター実績（すべて当該レースより前の結果だけで作る）の特徴量と、市場との比較。
features_base.db（読み取りのみ）→ <outdir>/form.npz（艇単位）と仮説表 form_hyp.csv。
- 市場の1着確率 p1 は3連単確定オッズから逆算（2017-03〜）。残差 = 1着(0/1) − p1。
- r10_rank / r10_st: 選手の直前10走の平均着順（F・L・欠・失格は7扱い）・平均ST
- r20_res: 選手の直前20走の残差平均（市場より勝っているか）
- s_n / s_rank / s_res / s_top2: 今節（同じ場で日付が2日以内に続く出走）のこれまでの出走数・平均着順・残差平均・2連対率
- m30_res / m30_rank: モーター（場×モーター番号、60日以上空いたら別扱い）の直前30走の残差平均・平均着順
使い方: python3 -u form_feats.py <features_base.db> <outdir>"""
import sqlite3,sys,os,numpy as np,pandas as pd
FB,OUT=sys.argv[1:3]; os.makedirs(OUT,exist_ok=True)
C=sqlite3.connect(f'file:{FB}?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
B=pd.read_sql("select b.race_key,b.lane,b.reg,b.motor_no,b.rank,b.st,b.status from boats b",C)
B=B.astype({'lane':'int8','reg':'float32','motor_no':'float32'})
R=pd.read_sql("select race_key,d,jcd,valid from races",C).astype({'d':'int32','jcd':'int8','valid':'int8'})
B=B.merge(R,on='race_key',how='inner'); del R
B['rk']=B['rank'].where(B.status=='R',7.0).astype('float32')
B.loc[B.status.isin(['K','N','X']),'rk']=np.nan          # 欠場・不明は数えない
B['stv']=B.st.where(B.status=='R').astype('float32')
B['win']=((B['rank']==1)&(B.status=='R')).values
B['badst']=B.status.isin(['F','L','K','X','N']).values
B=B.drop(columns=['rank','st','status'])
B['dn']=pd.to_datetime(B.d.astype(str),format='%Y%m%d').values.astype('datetime64[D]').astype('int32')
P('boats',len(B))
# 市場1着確率（2017-03〜）
C3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
M1=np.zeros((120,6),'float32')
for j,(a,b,c) in enumerate(C3): M1[j,a]=1
pk=[];pv=[];ow=[]
for k,a,w in C.execute("select race_key,o3t,owin from odds"):
    o=np.frombuffer(a,'float32')
    if np.isfinite(o).sum()<100: continue
    q=np.where(np.isfinite(o),1/o,0); q=q/q.sum(); pk.append(k); pv.append(q@M1); ow.append(np.frombuffer(w,'float32'))
pk=np.array(pk,'int64'); o_=np.argsort(pk); pk=pk[o_]; PV=np.stack(pv)[o_].astype('float32'); OWN=np.stack(ow)[o_].astype('float32'); del pv,ow
ix=np.searchsorted(pk,B.race_key.values); ix=np.clip(ix,0,len(pk)-1); hit=pk[ix]==B.race_key.values; li=B.lane.values.astype(int)-1
B['p1']=np.where(hit,PV[ix,li],np.nan).astype('float32'); B['owin']=np.where(hit,OWN[ix,li],np.nan).astype('float32'); del PV,OWN,ix,hit
B['res']=(B.win.astype('float32')-B.p1).astype('float32')
P('p1 rows',int(B.p1.notna().sum()))
def prev_mean(v,grp_start,k=None):
    """並び順に、同じグループ内の直前 k 個（Noneならグループ先頭から）の平均（自分は含まない）。NaNは除外。"""
    v=np.asarray(v,'float64'); ok=np.isfinite(v); cs=np.r_[0,np.cumsum(np.where(ok,v,0))]; cn=np.r_[0,np.cumsum(ok)]
    i=np.arange(len(v)); lo=grp_start if k is None else np.maximum(grp_start,i-k)
    s=cs[i]-cs[lo]; n=cn[i]-cn[lo]
    with np.errstate(invalid='ignore',divide='ignore'): m=s/n
    return m.astype('float32'),n.astype('int16')
def starts(keys):
    ch=np.r_[True,np.any(keys[1:]!=keys[:-1],axis=1)]; idx=np.where(ch,np.arange(len(ch)),0); return np.maximum.accumulate(idx)
# 選手
B=B.sort_values(['reg','race_key']).reset_index(drop=True)
gs=starts(B[['reg']].values)
B['r10_rank'],B['r10_n']=prev_mean(B.rk,gs,10)
B['r10_st'],_=prev_mean(B.stv,gs,10)
B['r20_res'],B['r20_n']=prev_mean(B.res,gs,20)
# 今節: 同じ選手・同じ場で、前の出走から2日以内なら同じ節
gap=np.r_[999,np.diff(B.dn.values)]; newblk=(gs==np.arange(len(B)))|(B.jcd.values!=np.r_[-1,B.jcd.values[:-1]])|(gap>2)
bs=np.maximum.accumulate(np.where(newblk,np.arange(len(B)),0))
B['s_rank'],B['s_n']=prev_mean(B.rk,bs)
B['s_res'],_=prev_mean(B.res,bs)
B['s_top2'],_=prev_mean(np.where(B.rk.notna(),(B.rk<=2).astype('float32'),np.nan),bs)
# モーター: 場×モーター番号、60日以上空いたら別扱い
B=B.sort_values(['jcd','motor_no','race_key']).reset_index(drop=True)
g2=starts(B[['jcd','motor_no']].values); gap=np.r_[999,np.diff(B.dn.values)]
ms=np.maximum.accumulate(np.where((g2==np.arange(len(B)))|(gap>60),np.arange(len(B)),0))
B['m30_res'],B['m30_n']=prev_mean(B.res,ms,30)
B['m30_rank'],_=prev_mean(B.rk,ms,30)
B=B[(B.d>=20170301)&(B.d<20251201)&(B.valid==1)&B.p1.notna()]
bad=set(B.race_key[B.badst]); B=B[~B.race_key.isin(bad)].sort_values(['race_key','lane']).reset_index(drop=True)
cols=['race_key','lane','d','p1','owin','win','r10_rank','r10_n','r10_st','r20_res','r20_n','s_rank','s_n','s_res','s_top2','m30_res','m30_n','m30_rank']
np.savez_compressed(f'{OUT}/form.npz',**{c:B[c].values for c in cols})
P('saved',len(B))
# 仮説表: 特徴量の5分位ごとの 実際の1着率/市場確率、単勝回収率（確定オッズ、参考）
B['per']=np.where(B.d<20240101,'train','valid')
B['wret']=np.where(B.win,B.owin*100,0)
rows=[]
for f,cond in [('r10_rank',B.r10_n>=5),('r10_st',B.r10_n>=5),('r20_res',B.r20_n>=10),('s_rank',B.s_n>=2),('s_res',B.s_n>=2),('s_top2',B.s_n>=2),('m30_res',B.m30_n>=15),('m30_rank',B.m30_n>=15)]:
    X=B[cond&B[f].notna()].copy()
    edges=np.nanquantile(X.loc[X.per=='train',f],[0,.1,.3,.5,.7,.9,1]); X['q']=np.clip(np.searchsorted(edges[1:-1],X[f].values,side='right'),0,5)
    for (per,q),g in X.groupby(['per','q']):
        rows.append((f,per,int(q),f'{edges[q]:.3f}〜{edges[q+1]:.3f}',len(g),g.win.mean(),g.p1.mean(),g.win.mean()/g.p1.mean(),g.wret.sum()/100/len(g)))
T=pd.DataFrame(rows,columns=['feat','period','bin','range','n','win_rate','mkt_p1','actual_over_mkt','win_roi_final'])
T.to_csv(f'{OUT}/form_hyp.csv',index=False)
pd.set_option('display.width',200); pd.set_option('display.max_rows',500)
P(T.round(4).to_string())
P('DONE')
