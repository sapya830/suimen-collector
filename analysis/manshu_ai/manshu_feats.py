"""万舟モデルの特徴量（アーカイブ学習と本番推論で共通）。入力は (N,) のレース値と (N,6) の艇値（lane1..6順）。"""
import numpy as np
LANE_PRE = ['g', 'nat_win', 'nat2', 'loc_win', 'loc2', 'motor2', 'boat2', 'age']   # 体重は直前値のため除外
LANE_POST = LANE_PRE + ['weight', 'tenji_time', 'tenji_st', 'course']   # weight=直前体重
def race_features(race, lane, stage):
    cols, F = [], []
    for f in ['jcd', 'race_no', 'kyori', 'mei', 'women'] + (['pre_wind', 'pre_wave'] if stage == 'post' else []):   # 気象は直前情報なのでpostのみ
        cols.append(np.asarray(race[f], 'float64')); F.append(f)
    L = {f: np.asarray(v, 'float64') for f, v in lane.items()}
    for l in range(6):
        for f in L: cols.append(L[f][:, l]); F.append(f'L{l+1}_{f}')
    g = L['g']; cols += [(g == 4).sum(1), (g <= 1).sum(1)]; F += ['a1cnt', 'b2cnt']
    for f in ['nat_win', 'motor2', 'loc_win'] + (['tenji_time'] if stage == 'post' else []):
        v = L[f]
        with np.errstate(all='ignore'):
            sd = np.nanstd(v, 1); mx = np.nanmax(v, 1) if f != 'tenji_time' else np.nanmin(v, 1)
            rk = (v < v[:, :1]).sum(1) if f == 'tenji_time' else (v > v[:, :1]).sum(1)
        cols += [sd, v[:, 0] - mx, rk]; F += [f'{f}_sd', f'{f}_L1_minus_best', f'{f}_L1_rank']
    if stage == 'post':
        c = L['course']; cols += [(c != np.arange(1, 7)).sum(1)]; F += ['n_course_moved']
        st = L['tenji_st']; cols += [st[:, 0] - np.nanmin(np.abs(st), 1)]; F += ['L1_tenji_st_gap']
    return np.stack(cols, 1).astype('float32'), F
