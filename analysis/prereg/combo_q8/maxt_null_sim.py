# max-T 同時下側信頼限界（レース単位ブートストラップ）の模擬検査。結果データは使わない（合成データのみ）。
import numpy as np, sys
rng=np.random.default_rng(20261213)
G=8
def simulate(nr, true_roi, rho_share=0.6, odds_mean=6.0):
    # 各レースで共通の「市場」候補から各セルが一部を共有して賭ける状況を模擬
    # 1レース最大2点、レース単位で stake/payout を集計
    stake=np.zeros((nr,G)); pay=np.zeros((nr,G))
    for r in range(nr):
        k=rng.integers(1,4)                       # 候補3点以内
        o=rng.gamma(2.0, odds_mean/2.0, size=k)+1.5
        win=None
        p=np.minimum(true_roi/o, .95)
        u=rng.random()
        cum=np.cumsum(p)
        hit=np.searchsorted(cum,u) if u<cum[-1] else -1
        for g in range(G):
            sel=[i for i in range(k) if rng.random()<(rho_share if i==0 else 0.4)][:2]
            for i in sel:
                stake[r,g]+=1
                if i==hit: pay[r,g]+=o[i]
    return stake,pay
def maxT_lower(stake,pay,B=1000,alpha=.05):
    S=stake.sum(0); P=pay.sum(0); roi=P/S
    nr=stake.shape[0]
    idx=rng.integers(0,nr,size=(B,nr))
    Sb=stake[idx].sum(1); Pb=pay[idx].sum(1); rb=Pb/Sb          # (B,G)
    se=rb.std(0,ddof=1)
    T=((rb-roi)/se).max(1)                                        # 片側（上側）の最大
    c=np.quantile(T,1-alpha)
    lo_naive=np.quantile(rb,alpha,axis=0)                         # 個別の片側5%
    return roi, roi-c*se, lo_naive, c
mode=sys.argv[1]
nr=int(sys.argv[2]); nsim=int(sys.argv[3]); troi=float(sys.argv[4])
fw=0; fw_naive=0; cs=[]
for s in range(nsim):
    st,pa=simulate(nr,troi)
    roi,lo,lon,c=maxT_lower(st,pa,B=600)
    fw+= (lo>1.0).any(); fw_naive+=(lon>1.0).any(); cs.append(c)
print(f"races={nr} sims={nsim} trueROI={troi}: 家族単位の誤採用率 max-T={fw/nsim:.3f} 補正なし={fw_naive/nsim:.3f} 臨界値c平均={np.mean(cs):.2f}（Bonferroni片側={__import__('statistics').NormalDist().inv_cdf(1-0.05/8):.2f}）",flush=True)
