"""Build per-ticker lookup cache JSONs for every ticker in data/discover.json.

usage: build_cache.py <outdir>   (writes <outdir>/lookup/<SYM>.json and <outdir>/index.json)
"""
import json, os, re, sys, time
from fetch_prices import frame, col

PAT = re.compile(r"^[A-Z0-9.\-]{1,12}$")
CHUNK = 120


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
    syms = [s for s, _ in items]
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

    # analyst data under a time budget, priority order
    budget = float(os.environ.get("CACHE_AN_SECONDS", "420"))
    an_n, fails = 0, 0
    if written:
        from analyst_lib import analyst_for
        ta = time.time()
        for s in written:
            if time.time() - ta > budget or fails >= 8:
                break
            try:
                an = analyst_for(s)
            except Exception as e:  # noqa
                an = None
                fails += 1
                print("analyst failed", s, type(e).__name__, file=sys.stderr)
                continue
            if not an:
                continue
            fails = 0
            p = os.path.join(outdir, "lookup", s + ".json")
            o = json.load(open(p))
            o["an"] = an
            save(p, o)
            an_n += 1
        if fails >= 8:
            print("stopped analyst: 8 consecutive failures (rate limit?)", file=sys.stderr)
    save(os.path.join(outdir, "index.json"), {"at": int(time.time()), "n": len(written), "an": an_n})
    print(f"requested={len(syms)} written={len(written)} analyst={an_n} seconds={time.time() - t0:.0f}")


if __name__ == "__main__":
    main()
