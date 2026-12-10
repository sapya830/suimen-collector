import pandas as pd, numpy as np
race=pd.read_pickle("race.pkl");pe=pd.read_pickle("pe.pkl");cond=pd.read_pickle("cond.pkl");pay=pd.read_pickle("pay.pkl")
print("pe coverage:",pe.race_id.nunique(), race[race.race_id.isin(pe.race_id)].race_date.agg(['min','max']).tolist())
p2=pay[(pay.bet_type=='2t')&pay.combo.notna()&pay.combo.str.match(r'^[1-6]-')].copy(); p2['head']=p2.combo.str[0].astype(int)
ret=p2.groupby(['race_id','head']).amount.sum().unstack(fill_value=0).reindex(columns=range(1,7),fill_value=0)
races_paid=set(p2.race_id)
df=race[race.race_id.isin(races_paid)].merge(cond,on='race_id',how='left')
def cls(g):
    g=str(g)
    for k,v in [('優勝','優勝戦'),('準優','準優'),('ドリ','ドリーム/選抜'),('ＤＲ','ドリーム/選抜'),('選抜','ドリーム/選抜'),('特選','特選/特賞'),('特賞','特選/特賞'),('予選','予選'),('一般','一般')]:
        if k in g: return v
    return 'その他'
df['class']=df.grade_class.map(cls)
df['wind']=pd.cut(df.wind_speed_m,[-1,1,3,5,7,99],labels=['0-1m','2-3m','4-5m','6-7m','8m+'])
df['wave']=pd.cut(df.wave_cm,[-1,2,5,9,999],labels=['0-2cm','3-5cm','6-9cm','10cm+'])
df['rno']=pd.cut(df.race_no,[0,4,8,10,12],labels=['1-4R','5-8R','9-10R','11-12R'])
g=pe.pivot(index='race_id',columns='lane',values='grade')
g.columns=[f'g{l}' for l in g.columns]
df=df.merge(g,left_on='race_id',right_index=True,how='left')
df['period']=np.where(df.race_date<'2026-01-01','train','test')
R=ret.loc[df.race_id].values/500.0   # 2連単 X流し 5点=500円 の回収率
rows=[]
segs=['venue','class','rno','wind','wave','wind_dir','g1']
for X in range(1,7):
    df['r']=R[:,X-1]
    for s in segs+['ALL']:
        key = [s] if s!='ALL' else None
        it = df.groupby(s,observed=True) if key else [('ALL',df)]
        for val,d in it:
            tr=d[d.period=='train'].r; te=d[d.period=='test'].r
            if len(tr)<300: continue
            rows.append(dict(head=X,seg=s,val=val,n=len(d),roi=d.r.mean(),lo=d.r.mean()-1.96*d.r.std()/np.sqrt(len(d)),
                 n_tr=len(tr),roi_tr=tr.mean(),n_te=len(te),roi_te=te.mean() if len(te) else np.nan))
out=pd.DataFrame(rows)
out.to_csv("seg_roi_2t_head.csv",index=False,encoding="utf-8-sig")
pd.set_option('display.width',200); pd.set_option('display.max_rows',200)
print("== 全体 =="); print(out[out.seg=='ALL'][['head','n','roi','roi_tr','roi_te']].round(3).to_string(index=False))
print("== 学習期間ROI>=0.95 & テスト期間 n>=100 (学習ROI順) ==")
cand=out[(out.roi_tr>=0.95)&(out.n_te>=100)].sort_values('roi_tr',ascending=False)
print(cand[['head','seg','val','n_tr','roi_tr','n_te','roi_te','roi','lo']].round(3).head(40).to_string(index=False))
print("both>1:",len(out[(out.roi_tr>1)&(out.roi_te>1)&(out.n_te>=100)]),"of",len(out))
print("== 学習ROI上位20 ==")
print(out[out.seg!='ALL'].sort_values('roi_tr',ascending=False)[['head','seg','val','n_tr','roi_tr','n_te','roi_te']].round(3).head(20).to_string(index=False))
# 3連単 1-全-全 / 頭別
p3=pay[(pay.bet_type=='3t')&pay.combo.notna()&pay.combo.str.match(r'^[1-6]-')].copy(); p3['head']=p3.combo.str[0].astype(int)
r3=p3.groupby(['race_id','head']).amount.sum().unstack(fill_value=0).reindex(columns=range(1,7),fill_value=0).reindex(df.race_id,fill_value=0).values/2000.0
print("3t 頭流し全体ROI:",[round(r3[:,i].mean(),3) for i in range(6)])
