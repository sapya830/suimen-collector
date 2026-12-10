"""archive -> features_base.db (型をそろえた結合済み). アーカイブは読み取り専用。
races / boats / odds(3t,2t,win をfloat32配列blob) / payout"""
import sqlite3,sys,os,numpy as np,pandas as pd
SRC='file:%s?mode=ro&immutable=1'%sys.argv[1]; OUT=sys.argv[2]
import time
START=int(sys.argv[3]) if len(sys.argv)>3 else 2011
A=sqlite3.connect(SRC,uri=True)
_rs=pd.read_sql
def RS(q,A_,params=()):
    global A
    for k in range(8):
        try: return _rs(q,A,params=params)
        except sqlite3.DatabaseError as e:
            print('retry',k,e,flush=True); time.sleep(2+k*2); A.close(); A=sqlite3.connect(SRC,uri=True)
    raise RuntimeError('read failed')
pd.read_sql=RS
if START==2011 and os.path.exists(OUT): os.remove(OUT)
O=sqlite3.connect(OUT)
f=lambda s:pd.to_numeric(s,errors='coerce')
Z=' 　'
def st(s): return s.astype(str).str.strip(Z)
def key(df):
    df['race_key']=(f(df.kaisai_nen+df.kaisai_tsukihi)*10000+f(df.kyoteijo_code)*100+f(df.race_no)).astype('int64');return df
RANK={'01':1,'02':2,'03':3,'04':4,'05':5,'06':6}
STAT={'Ｆ':'F','Ｌ':'L','欠':'K','転':'S','落':'S','エ':'S','沈':'S','不':'S','失':'S','妨':'S','＿':'X','':'N'}
COMBO3=[a*100+b*10+c for a in range(1,7) for b in range(1,7) for c in range(1,7) if len({a,b,c})==3]
COMBO2=[a*10+b for a in range(1,7) for b in range(1,7) if a!=b]
def parse(s,w,combos):
    out=np.full(len(combos),np.nan,dtype='float32'); s=s or ''
    idx={c:i for i,c in enumerate(combos)}
    for i in range(0,len(s)-(w+5),w+6):
        c=s[i:i+w]; v=s[i+w:i+w+6]
        if c.isdigit() and v.isdigit():
            j=idx.get(int(c)); x=int(v)
            if j is not None and 0<x<9999: out[j]=x/10
    return out.tobytes()
END=int(sys.argv[4]) if len(sys.argv)>4 else 2025
for y in range(START,END+1):
    Y=str(y); print(Y,flush=True)
    # races
    l2=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,race_mei,kyori,shinnyukotei,anteiban_shiyo,shimekiri_yotei_jikoku from brd_l2 where kaisai_nen=?",A,params=(Y,)))
    l1=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,kaisai_nichime,grade_code,title from brd_l1 where kaisai_nen=?",A,params=(Y,))
    l1['jcd']=f(l1.kyoteijo_code); l1['d']=f(l1.d)
    c2=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,tenki_code,hogaku_code,fusoku,fuko_code,hako,kion,suion from brd_c2 where kaisai_nen=?",A,params=(Y,)))
    r2=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,tenki_code,fusoku,fuko_code,hako from brd_r2 where kaisai_nen=?",A,params=(Y,)))
    R=pd.DataFrame({'race_key':l2.race_key,'d':f(l2.kaisai_nen+l2.kaisai_tsukihi).astype(int),'jcd':f(l2.kyoteijo_code).astype(int),'race_no':f(l2.race_no).astype(int),
        'race_mei':st(l2.race_mei).str.replace('　','').str.replace(' ',''),'kyori':f(l2.kyori),'shinnyu_kotei':f(l2.shinnyukotei),'anteiban':f(l2.anteiban_shiyo),
        'shimekiri':st(l2.shimekiri_yotei_jikoku)})
    R=R.merge(l1[['d','jcd','kaisai_nichime','grade_code','title']].drop_duplicates(['d','jcd']),on=['d','jcd'],how='left')
    R['nichime']=f(R.pop('kaisai_nichime')); R['grade_code']=f(R.grade_code); R['title']=st(R.title.fillna(''))
    c2n=pd.DataFrame({'race_key':c2.race_key,'pre_tenki':f(c2.tenki_code),'pre_wind_dir':f(c2.hogaku_code),'pre_wind':f(c2.fusoku),'pre_wave':f(c2.hako),'pre_temp':f(c2.kion)/10,'pre_wtemp':f(c2.suion)/10})
    r2n=pd.DataFrame({'race_key':r2.race_key,'res_tenki':f(r2.tenki_code),'res_wind_dir':f(r2.fuko_code),'res_wind':f(r2.fusoku),'res_wave':f(r2.hako)})
    R=R.merge(c2n.drop_duplicates('race_key'),on='race_key',how='left').merge(r2n.drop_duplicates('race_key'),on='race_key',how='left')
    # boats
    l3=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,teiban,toroku_bango,kyubetsu,nenrei,taiju,f_kaisu,l_kaisu,avg_st,zenkoku_ritsu_1,zenkoku_ritsu_2,zenkoku_ritsu_3,touchi_ritsu_1,touchi_ritsu_2,touchi_ritsu_3,motor_no,motor_ritsu_2,motor_ritsu_3,boat_no,boat_ritsu_2,boat_ritsu_3,boat_henko,shibu from brd_l3 where kaisai_nen=?",A,params=(Y,)))
    B=pd.DataFrame({'race_key':l3.race_key,'lane':f(l3.teiban).astype(int),'reg':f(l3.toroku_bango),'grade':st(l3.kyubetsu),'age':f(l3.nenrei),'weight_l3':f(l3.taiju)/10,
        'f_cnt':f(l3.f_kaisu),'l_cnt':f(l3.l_kaisu),'avg_st':f(l3.avg_st)/100,'nat_win':f(l3.zenkoku_ritsu_1)/100,'nat2':f(l3.zenkoku_ritsu_2)/100,'nat3':f(l3.zenkoku_ritsu_3)/100,
        'loc_win':f(l3.touchi_ritsu_1)/100,'loc2':f(l3.touchi_ritsu_2)/100,'loc3':f(l3.touchi_ritsu_3)/100,'motor_no':f(l3.motor_no),'motor2':f(l3.motor_ritsu_2)/100,'motor3':f(l3.motor_ritsu_3)/100,
        'boat_no':f(l3.boat_no),'boat2':f(l3.boat_ritsu_2)/100,'boat3':f(l3.boat_ritsu_3)/100,'boat_henko':f(l3.boat_henko),'branch':st(l3.shibu)})
    c3=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,teiban,taiju,chosei_juryo,tilt,tenji_time,propeller,piston,piston_ring,denki_isshiki,carburetor,cylinder,crankshaft,gearcase,careerbody,tenji_shinnyu_course,tenji_st,tenji_kigo from brd_c3 where kaisai_nen=?",A,params=(Y,)))
    parts=sum((f(c3[c]).fillna(0)>0).astype(int) for c in ['piston','piston_ring','denki_isshiki','carburetor','cylinder','crankshaft','gearcase','careerbody'])
    tst=f(c3.tenji_st)/100; tst=tst.where(st(c3.tenji_kigo)!='F',-tst)
    C=pd.DataFrame({'race_key':c3.race_key,'lane':f(c3.teiban).astype(int),'weight':f(c3.taiju)/10,'chosei':f(c3.chosei_juryo)/10,'tilt':f(c3.tilt)/10,
        'tenji_time':f(c3.tenji_time).where(lambda x:x>0)/100,'propeller':f(c3.propeller),'parts_cnt':parts,'tenji_course':f(c3.tenji_shinnyu_course),'tenji_st':tst})
    r3=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,teiban,chakujun,shinnyu_course,st,kigo,kimarite,race_time from brd_r3 where kaisai_nen=?",A,params=(Y,)))
    ch=st(r3.chakujun); stv=f(r3.st)/100; stv=stv.where(st(r3.kigo)!='F',-stv)
    rt=st(r3.race_time); rts=f(rt.str[0])*60+f(rt.str[1:3])+f(rt.str[3:4])/10
    Rz=pd.DataFrame({'race_key':r3.race_key,'lane':f(r3.teiban).astype(int),'rank':ch.map(RANK),'status':ch.map(lambda x:'R' if x in RANK else STAT.get(x,'X')),
        'course':f(r3.shinnyu_course),'st':stv,'race_time':rts,'kimarite':st(r3.kimarite).replace('',None)})
    B=B.merge(C,on=['race_key','lane'],how='left').merge(Rz,on=['race_key','lane'],how='left')
    # race validity: all 6 boats have status, no 'N'
    g=B.groupby('race_key').status.agg(lambda s:int((s.notna()&(s!='N')).all() and (s=='R').any()))
    R['valid']=R.race_key.map(g).fillna(0).astype(int)
    km=B.dropna(subset=['kimarite']).drop_duplicates('race_key').set_index('race_key').kimarite
    R['kimarite']=R.race_key.map(km); B=B.drop(columns='kimarite')
    gc=B.groupby('race_key').grade.agg(lambda s:''.join(sorted(s.dropna())))
    R['grade_mix']=R.race_key.map(gc)
    R.to_sql('races',O,if_exists='append',index=False); B.to_sql('boats',O,if_exists='append',index=False)
    # payout from r2 (3t,2t,win)
    cols=[f'haraimodoshi_sanrentan_{i}{s}' for i in range(1,7) for s in 'ab']+[f'haraimodoshi_nirentan_{i}{s}' for i in range(1,7) for s in 'ab']+[f'haraimodoshi_tansho_{i}{s}' for i in range(1,4) for s in 'ab']
    p=key(pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,"+','.join(cols)+" from brd_r2 where kaisai_nen=?",A,params=(Y,)))
    rows=[]
    for bt,nm,k in [('3t','sanrentan',6),('2t','nirentan',6),('win','tansho',3)]:
        for i in range(1,k+1):
            c=f(p[f'haraimodoshi_{nm}_{i}a'].astype(str).str.strip()); a=f(p[f'haraimodoshi_{nm}_{i}b'].astype(str).str.strip())
            rows.append(pd.DataFrame({'race_key':p.race_key,'bet_type':bt,'combo':c,'amount':a}).dropna())
    pd.concat(rows).astype({'combo':int,'amount':int}).to_sql('payout',O,if_exists='append',index=False)
    # odds
    if y>=2017:
        o={}
        for t,c in [('brd_o6','odds_sanrentan'),('brd_o4','odds_nirentan'),('brd_o1','odds_tansho')]:
            o[t]=key(pd.read_sql(f"select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,{c} s from {t} where kaisai_nen=?",A,params=(Y,))).drop_duplicates('race_key').set_index('race_key').s
        ks=o['brd_o6'].index
        od=pd.DataFrame({'race_key':ks,'o3t':[parse(s,3,COMBO3) for s in o['brd_o6']],
            'o2t':[parse(o['brd_o4'].get(k),2,COMBO2) for k in ks],'owin':[parse(o['brd_o1'].get(k),1,[1,2,3,4,5,6]) for k in ks]})
        od.to_sql('odds',O,if_exists='append',index=False)
    O.commit()
if END<2025: sys.exit(0)
for s in ["create unique index ix_r on races(race_key)","create index ix_b on boats(race_key,lane)","create index ix_br on boats(reg)","create index ix_p on payout(race_key,bet_type)","create unique index ix_o on odds(race_key)",
          "create table meta(k text,v text)"]: O.execute(s)
O.executemany("insert into meta values(?,?)",[('source','archive/pckyotei_2011_2025.db (read-only)'),('built','2026-12-09'),('odds','float32 array blob; o3t order=COMBO3 lexicographic 123..654 (120), o2t 12..65 (30), owin 1..6; NaN=missing or >=999.9; mostly final odds'),
  ('rank','1-6, NULL otherwise; status R=finished F=flying L=late K=absent S=disqualified X=unknown N=no data'),('st','negative = F'),('units','rates in % (nat_win in points), weight kg, temp C, race_time sec')])
O.commit(); print('DONE')
