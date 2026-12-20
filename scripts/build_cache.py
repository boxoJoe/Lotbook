"""Build per-ticker lookup cache JSONs for every ticker in data/discover.json.

usage: build_cache.py <outdir>   (writes <outdir>/lookup/<SYM>.json and <outdir>/index.json)
"""
import json, os, re, subprocess, sys, tempfile, time
from fetch_prices import frame, col

PAT = re.compile(r"^[A-Z0-9.\-]{1,12}$")
CHUNK = 120
CO_MAX_AGE = 7 * 86400
AN_MAX_AGE = 3 * 86400


def r4(x):
    return round(float(x), 4)


def collect(d):
    """Ordered unique (sym, name) list: movers, screens, sector tops, industry tops."""
    seen, out = set(), []

    def add(rows):
        for r in rows or []:
            s = str(r.get("s", "")).upper()
            if s and s not in seen and PAT.match(s):
                seen.add(s)
                out.append((s, r.get("n")))

    for rows in (d.get("movers") or {}).values():
        add(rows)
    for sc in d.get("screens") or []:
        add(sc.get("rows"))
    for sec in d.get("sectors") or []:
        add(sec.get("top"))
    for sec in d.get("sectors") or []:
        for ind in sec.get("industries") or []:
            add(ind.get("top"))
    return out


def build_one(sym, name, daily, weekly):
    c = col(daily, sym, "Close") if daily is not None else None
    if c is None or len(c) < 2:
        return None
    h, l, o = col(daily, sym, "High"), col(daily, sym, "Low"), col(daily, sym, "Open")
    t = [x.strftime("%Y-%m-%d") for x in c.index]
    out = {"at": int(time.time()), "sym": sym}
    out["q"] = {
        "name": name,
        "price": r4(c.iloc[-1]),
        "prev": r4(c.iloc[-2]),
        "open": r4(o.iloc[-1]) if o is not None and len(o) else None,
        "hi": r4(h.iloc[-1]) if h is not None and len(h) else None,
        "lo": r4(l.iloc[-1]) if l is not None and len(l) else None,
        "hi52": r4(h.max()) if h is not None and len(h) else None,
        "lo52": r4(l.min()) if l is not None and len(l) else None,
        "day": t[-1],
    }
    out["d"] = {"t": t, "c": [r4(x) for x in c.values]}
    wc = col(weekly, sym, "Close") if weekly is not None else None
    if wc is not None and len(wc):
        out["w"] = {"t": [x.strftime("%Y-%m-%d") for x in wc.index], "c": [r4(x) for x in wc.values]}
    return out


def fetch_previous():
    """sym -> previous cached lookup JSON (from the published `cache` branch), {} if unavailable."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        return {}
    tmp = tempfile.mkdtemp(prefix="prevcache")
    try:
        run = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True, timeout=300)
        run("init", "-q")
        run("fetch", "-q", "--depth", "1", f"https://github.com/{repo}.git", "cache")
        run("checkout", "-q", "FETCH_HEAD")
    except Exception as e:  # noqa
        print("previous cache unavailable:", type(e).__name__, file=sys.stderr)
        return {}
    out, ld = {}, os.path.join(tmp, "lookup")
    for f in os.listdir(ld) if os.path.isdir(ld) else []:
        try:
            out[f[:-5]] = json.load(open(os.path.join(ld, f)))
        except Exception:
            pass
    print(f"previous cache: {len(out)} tickers, co={sum('co' in o for o in out.values())}, an={sum('an' in o for o in out.values())}")
    return out


def save(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def main():
    t0 = time.time()
    outdir = sys.argv[1]
    os.makedirs(os.path.join(outdir, "lookup"), exist_ok=True)
    d = json.load(open("data/discover.json"))
    items = collect(d)
    names = dict(items)
    try:
        from tickers import all_symbols
        tracked = [x for x in all_symbols() if PAT.match(x)]
    except Exception as e:  # noqa
        print("tracked tickers unavailable:", type(e).__name__, file=sys.stderr)
        tracked = []
    print(f"tracked tickers: {len(tracked)}")
    items = list(dict.fromkeys(tracked + [x for x, _ in items]))
    syms = items
    written = []
    for i in range(0, len(syms), CHUNK):
        chunk = syms[i:i + CHUNK]
        try:
            daily = frame(chunk, period="1y", interval="1d")
            weekly = frame(chunk, period="5y", interval="1wk") if daily is not None else None
        except Exception as e:  # noqa
            print("chunk failed", i, type(e).__name__, file=sys.stderr)
            continue
        for s in chunk:
            try:
                o = build_one(s, names.get(s), daily, weekly)
            except Exception as e:  # noqa
                print("build failed", s, type(e).__name__, file=sys.stderr)
                continue
            if o is None:
                print("no data", s, file=sys.stderr)
                continue
            save(os.path.join(outdir, "lookup", s + ".json"), o)
            written.append(s)
        time.sleep(2)

    # enrichment (analyst "an" + company "co"): tracked tickers first, reusing the previous cache
    from analyst_lib import analyst_for
    from company_lib import company_for, load_peers, rate_limit_hits
    import yfinance as yf
    peers = load_peers()
    prev = fetch_previous()
    now = int(time.time())
    for s_ in written:  # carry over previous enrichment (kept as a fallback even when stale)
        po = prev.get(s_)
        if not po:
            continue
        p = os.path.join(outdir, "lookup", s_ + ".json")
        o = json.load(open(p))
        for k in ("an", "anAt", "co", "coAt"):
            if k in po:
                o[k] = po[k]
        save(p, o)
    budget = float(os.environ.get("CACHE_ENRICH_SECONDS", "600"))
    ta, fails, paused, stopped, tried = time.time(), 0, False, False, 0
    for s_ in written:
        if time.time() - ta > budget:
            print("enrichment: time budget reached", file=sys.stderr)
            break
        p = os.path.join(outdir, "lookup", s_ + ".json")
        o = json.load(open(p))
        need_co = now - o.get("coAt", 0) >= CO_MAX_AGE or "co" not in o
        need_an = now - o.get("anAt", 0) >= AN_MAX_AGE or "an" not in o
        if not (need_co or need_an):
            continue
        tried += 1
        hits0 = rate_limit_hits()
        got = False
        try:
            tk = yf.Ticker(s_)
            info = tk.get_info() or {}
            if need_an:
                an = analyst_for(s_, ticker=tk, info=info)
                if an:
                    o["an"], o["anAt"], got = an, now, True
            if need_co:
                co = company_for(s_, peers, ticker=tk, info=info)
                if co:
                    o["co"], o["coAt"], got = co, now, True
        except Exception as e:  # noqa
            print("enrich failed", s_, type(e).__name__, file=sys.stderr)
        if got:
            fails = 0
            save(p, o)
        else:
            fails += 1
            print(f"no data for {s_} (rate-limit log hits +{rate_limit_hits() - hits0})", file=sys.stderr)
            if fails >= 6:
                if paused:
                    print("enrichment stopped: rate limited again after pause", file=sys.stderr)
                    stopped = True
                    break
                print("6 consecutive failures; pausing 60s", file=sys.stderr)
                time.sleep(60)
                paused, fails = True, 0
        time.sleep(0.2)
    an_n = co_n = 0
    for s_ in written:
        o = json.load(open(os.path.join(outdir, "lookup", s_ + ".json")))
        an_n += "an" in o
        co_n += "co" in o
    print(f"enrichment: tried={tried} stopped={stopped} paused={paused} seconds={time.time() - ta:.0f}")
    save(os.path.join(outdir, "index.json"), {"at": int(time.time()), "n": len(written), "an": an_n, "co": co_n})
    print(f"requested={len(syms)} written={len(written)} analyst={an_n} company={co_n} seconds={time.time() - t0:.0f}")


if __name__ == "__main__":
    main()
