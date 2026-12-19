"""Fetch prices and history for symbols.txt into data/prices.json (read by the Lotbook page).

Uses yfinance batch downloads, which handle Yahoo's cookies and rate limits far better
than raw requests from a cloud runner.
"""
import json, os, sys, time, datetime
import yfinance as yf

INDICES = ["^GSPC", "^IXIC", "^DJI", "^RUT"]


def frame(tickers, **kw):
    for attempt in range(3):
        try:
            df = yf.download(tickers, group_by="ticker", auto_adjust=False, progress=False, threads=True, **kw)
            if df is not None and not df.empty:
                return df
        except Exception as e:  # noqa
            print("download error", kw, e, file=sys.stderr)
        time.sleep(5 + attempt * 10)
    return None


def col(df, sym, field):
    try:
        s = df[sym][field] if len(df.columns.levels[0]) > 1 or sym in df.columns.levels[0] else df[field]
    except Exception:
        return None
    return s.dropna()


def gist_symbols():
    """Tickers from the app's synced Gist (ID kept in the LOTBOOK_GIST repository secret)."""
    gid = os.environ.get("LOTBOOK_GIST", "").strip()
    if not gid:
        return []
    import urllib.request
    try:
        url = f"https://gist.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY_OWNER','')}/{gid}/raw/lotbook.json"
        with urllib.request.urlopen(url, timeout=20) as r:
            doc = json.load(r)
        found = sorted({str(l.get("sym", "")).upper() for l in doc.get("lots", []) if l.get("sym")})
        print(f"tickers from synced lots: {len(found)}")
        return found
    except Exception as e:
        print("could not read synced lots:", type(e).__name__, file=sys.stderr)
        return []


def main():
    syms = [s.strip().upper() for s in open("symbols.txt") if s.strip() and not s.startswith("#")]
    syms += gist_symbols()
    syms = list(dict.fromkeys(syms + INDICES))
    path = "data/prices.json"
    old = {}
    if os.path.exists(path):
        try:
            old = json.load(open(path))
        except Exception:
            old = {}
    now = datetime.datetime.utcnow()
    full = os.environ.get("FULL") == "1" or not old.get("w") or now.hour >= 22

    daily = frame(syms, period="1y", interval="1d")
    intra = frame(syms, period="1d", interval="5m")
    weekly = frame(syms, period="5y", interval="1wk") if full else None
    if daily is None:
        print("No daily data; keeping old file", file=sys.stderr)
        sys.exit(1)

    out = {"at": int(time.time()), "q": {}, "d": {}, "i": {}, "w": {}}
    ok = 0
    for s in syms:
        c = col(daily, s, "Close")
        if c is None or len(c) < 2:
            print("FAILED", s, file=sys.stderr)
            for k in ("q", "d", "i", "w"):
                if s in old.get(k, {}):
                    out[k][s] = old[k][s]
            continue
        ok += 1
        h, l, o = col(daily, s, "High"), col(daily, s, "Low"), col(daily, s, "Open")
        t = [d.strftime("%Y-%m-%d") for d in c.index]
        out["d"][s] = {"t": t, "c": [round(float(x), 4) for x in c.values]}
        price = float(c.iloc[-1])
        ic = col(intra, s, "Close") if intra is not None else None
        if ic is not None and len(ic):
            out["i"][s] = [round(float(x), 4) for x in ic.values]
            if ic.index[-1].strftime("%Y-%m-%d") == t[-1]:
                price = float(ic.iloc[-1])
        last = t[-1]
        out["q"][s] = {
            "name": (old.get("q", {}).get(s, {}) or {}).get("name"),
            "price": round(price, 4),
            "prev": round(float(c.iloc[-2]), 4),
            "open": round(float(o.iloc[-1]), 4) if o is not None and len(o) else None,
            "hi": round(float(h.iloc[-1]), 4) if h is not None and len(h) else None,
            "lo": round(float(l.iloc[-1]), 4) if l is not None and len(l) else None,
            "hi52": round(float(h.max()), 4) if h is not None and len(h) else None,
            "lo52": round(float(l.min()), 4) if l is not None and len(l) else None,
            "day": last,
        }
        if weekly is not None:
            wc = col(weekly, s, "Close")
            if wc is not None and len(wc):
                out["w"][s] = {"t": [d.strftime("%Y-%m-%d") for d in wc.index], "c": [round(float(x), 4) for x in wc.values]}
        elif s in old.get("w", {}):
            out["w"][s] = old["w"][s]

    # company names, fetched once and then kept
    for s in syms:
        if s.startswith("^") or out["q"].get(s, {}).get("name"):
            continue
        try:
            info = yf.Ticker(s).get_info()
            if s in out["q"]:
                out["q"][s]["name"] = info.get("longName") or info.get("shortName")
        except Exception:
            pass
        time.sleep(0.5)

    os.makedirs("data", exist_ok=True)
    json.dump(out, open(path, "w"), separators=(",", ":"))
    print(f"ok: {ok}/{len(syms)} symbols")
    if ok == 0:
        sys.exit(1)


main()
