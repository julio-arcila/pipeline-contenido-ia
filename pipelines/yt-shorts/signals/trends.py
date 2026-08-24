"""A2/A3: demand vs supply via Google Trends (pytrends, $0 — replaces manual Trends/VidIQ).

Arbitrage score = ES demand rising while EN supply saturates (A3: TikTok→YT, EN→ES).
"""
import sys, time, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "platform" / "core"))
from yt_scrape import save_raw  # reuse immutable-source writer

def interest(keywords, geo="", timeframe="now 7-d"):
    """Hard 60s timeout: pytrends hangs on Google 429s — fail fast, pipeline continues."""
    import threading
    result, err = {}, []

    def _work():
        try:
            from pytrends.request import TrendReq
            pt = TrendReq(hl="es-ES", tz=0, timeout=(5, 15), retries=0)
            pt.build_payload(keywords, cat=0, timeframe=timeframe, geo=geo, gprop="youtube")
            df = pt.interest_over_time()
            related = pt.related_queries()
            result.update({"keywords": keywords, "geo": geo, "timeframe": timeframe,
                           "series": {k: df[k].tolist() for k in keywords if k in df},
                           "rising": {k: (related.get(k) or {}).get("rising").to_dict("records")
                                      if related.get(k) is not None and related[k].get("rising") is not None else []
                                      for k in keywords}})
        except Exception as ex:
            err.append(ex)

    t = threading.Thread(target=_work, daemon=True)
    t.start(); t.join(60)
    if t.is_alive() or err or not result:
        raise RuntimeError(f"trends unavailable (geo={geo}): {err[0] if err else 'timeout'}")
    return result

def compare(keyword):
    """Same keyword: EN(US) vs ES demand — arbitrage signal when ES rising faster."""
    en = interest([keyword], geo="US")
    time.sleep(2)  # be polite with Trends rate limits
    es = interest([keyword], geo="ES")
    def slope(o):
        s = o["series"].get(keyword, [])
        return (s[-1] - s[0]) if len(s) > 1 else 0
    sig = {"keyword": keyword, "slope_us": slope(en), "slope_es": slope(es),
           "es_rising_queries": es["rising"].get(keyword, []), "ts": time.time()}
    sig["arbitrage"] = sig["slope_es"] > 0 and sig["slope_es"] >= sig["slope_us"]
    path = save_raw("trends", f"trends:{keyword}", sig)
    print(f"[trends] {keyword}: US {sig['slope_us']:+d} ES {sig['slope_es']:+d} "
          f"arbitrage={sig['arbitrage']} -> {path.name}")
    return sig

if __name__ == "__main__":
    kw = sys.argv[1] if len(sys.argv) > 1 else "documental historia"
    print(json.dumps(compare(kw), ensure_ascii=False, indent=2)[:800])
