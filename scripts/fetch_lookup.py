"""On-demand single-ticker lookup -> data/lookup/<SYM>.json (symbol comes from the LOOKUP_SYMBOL env var)."""
import json, math, os, re, sys, time
import yfinance as yf
from fetch_prices import frame, col
from fetch_news import src_yahoo
from analyst_lib import analyst_for
from company_lib import company_for, load_peers
from fin_lib import financials_for

PAT = re.compile(r"^[A-Z0-9.\-^=]{1,12}$")


def r4(x):
    return round(float(x), 4)


def build(sym):
    out = {"at": int(time.time()), "sym": sym}
    daily = frame([sym], period="1y", interval="1d")
    c = col(daily, sym, "Close") if daily is not None else None
    if c is None or len(c) < 2:
        out["error"] = "not found"
        return out
    intra = frame([sym], period="1d", interval="5m")
    weekly = frame([sym], period="5y", interval="1wk")
    h, l, o = col(daily, sym, "High"), col(daily, sym, "Low"), col(daily, sym, "Open")
    t = [d.strftime("%Y-%m-%d") for d in c.index]
    price = float(c.iloc[-1])
    ic = col(intra, sym, "Close") if intra is not None else None
    idata = []
    if ic is not None and len(ic):
        idata = [r4(x) for x in ic.values]
        if ic.index[-1].strftime("%Y-%m-%d") == t[-1]:
            price = float(ic.iloc[-1])
    name = None
    tk = yf.Ticker(sym)
    info = None
    try:
        info = tk.get_info() or {}
        name = info.get("longName") or info.get("shortName")
    except Exception:
        pass
    out["q"] = {
        "name": name,
        "price": r4(price),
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
        out["w"] = {"t": [d.strftime("%Y-%m-%d") for d in wc.index], "c": [r4(x) for x in wc.values]}
    out["i"] = idata
    try:
        an = analyst_for(sym, ticker=tk, info=info)
        if an:
            out["an"] = an
    except Exception as e:  # noqa
        print("analyst failed", type(e).__name__, file=sys.stderr)
    try:
        co = company_for(sym, load_peers(), ticker=tk, info=info)
        if co:
            out["co"] = co
    except Exception as e:  # noqa
        print("company failed", type(e).__name__, file=sys.stderr)
    try:
        fin = financials_for(sym, ticker=tk, info=info)
        if fin:
            out["fin"] = fin
    except Exception as e:  # noqa
        print("financials failed", type(e).__name__, file=sys.stderr)
    try:
        news = sorted(src_yahoo(sym), key=lambda i: -i["ts"])[:10]
        if news:
            out["news"] = news
    except Exception as e:  # noqa
        print("news failed", type(e).__name__, file=sys.stderr)
    return out


def main():
    sym = os.environ.get("LOOKUP_SYMBOL", "").strip().upper()
    if not PAT.match(sym):
        print("invalid symbol", file=sys.stderr)
        sys.exit(1)
    t0 = time.time()
    out = build(sym)
    print(f"lookup took {time.time() - t0:.1f}s")
    os.makedirs("data/lookup", exist_ok=True)
    json.dump(out, open(f"data/lookup/{sym}.json", "w"), separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    print("lookup", sym, "error" if "error" in out else "ok", sorted(out))


if __name__ == "__main__":
    main()
