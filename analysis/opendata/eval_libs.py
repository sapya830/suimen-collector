"""候補2・3の動作確認（1レース分のみ、各アクセス間3秒）。"""
import time, datetime, json, io, urllib.request, sys
D = datetime.date(2026, 12, 8); JCD = 3; RNO = 1
out = {}
# --- pyjpboatrace
try:
    from pyjpboatrace import PyJPBoatrace
    t = time.time(); b = PyJPBoatrace()
    st = b.get_stadiums(D); out["pyjp_stadiums_sec"] = round(time.time() - t, 2)
    print("stadiums", json.dumps(st, ensure_ascii=False, default=str)[:300])
    for name, fn in [("race_info", b.get_race_info), ("before", b.get_just_before_info), ("result", b.get_race_result), ("odds3t", b.get_odds_trifecta)]:
        time.sleep(3); t = time.time()
        try:
            r = fn(D, JCD, RNO); out[f"pyjp_{name}_sec"] = round(time.time() - t, 2)
            print("== pyjp", name, json.dumps(r, ensure_ascii=False, default=str)[:900])
        except Exception as e:
            out[f"pyjp_{name}_err"] = repr(e)[:300]
    b.close()
except Exception as e:
    out["pyjp_err"] = repr(e)[:400]
print(out); sys.stdout.flush()
# --- metaboatrace.scrapers
try:
    from metaboatrace.scrapers.official.website.v1707.pages.race.before_information_page import location as bl, scraping as bs
    from metaboatrace.scrapers.official.website.v1707.pages.race.result_page import location as rl, scraping as rs
    from metaboatrace.scrapers.official.website.v1707.pages.race.odds.trifecta_page import location as ol, scraping as os_
    print([n for n in dir(bs) if not n.startswith("_")])
    for nm, loc, sc in [("before", bl, bs), ("result", rl, rs), ("odds3t", ol, os_)]:
        time.sleep(3)
        fnloc = [getattr(loc, n) for n in dir(loc) if n.startswith("create")][0]
        from metaboatrace.models.stadium import StadiumTelCode
        url = fnloc(D, StadiumTelCode(JCD), RNO); t = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
        out[f"meta_{nm}_fetch_sec"] = round(time.time() - t, 2)
        for fn in [n for n in dir(sc) if n.startswith("extract")]:
            try:
                r = getattr(sc, fn)(io.StringIO(html)); print("== meta", nm, fn, str(r)[:500])
            except Exception as e:
                print("== meta", nm, fn, "ERR", repr(e)[:200])
except Exception as e:
    out["meta_err"] = repr(e)[:400]
print(json.dumps(out, ensure_ascii=False))
