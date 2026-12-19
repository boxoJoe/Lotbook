"""Market movers, predefined screens and sector/industry leaders -> data/discover.json."""
import json, math, os, sys, time
import yfinance as yf

OUT = "data/discover.json"
BUDGET = 240  # seconds for the sector section
SCREENS = [
    ("growth_technology_stocks", "Growth tech"),
    ("undervalued_large_caps", "Undervalued large caps"),
    ("undervalued_growth_stocks", "Undervalued growth"),
    ("aggressive_small_caps", "Aggressive small caps"),
    ("most_shorted_stocks", "Most shorted"),
    ("small_cap_gainers", "Small cap gainers"),
]
REC = {"strong_buy": "Strong Buy", "buy": "Buy", "hold": "Hold", "underperform": "Underperform", "sell": "Sell"}


def num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def rating(x):
    s = str(x or "").strip()
    if not s or s.lower() in ("none", "nan"):
        return None
    if "-" in s and s.split("-")[0].strip().replace(".", "").isdigit():
        s = s.split("-", 1)[1].strip()  # "2.0 - Buy"
    return REC.get(s.lower().replace(" ", "_"), s)


def row_from_quote(q):
    s = q.get("symbol")
    if not s:
        return None
    r = {"s": s}
    n = q.get("longName") or q.get("shortName") or q.get("displayName")
    if n:
        r["n"] = str(n)
    p = num(q.get("regularMarketPrice"))
    if p is not None:
        r["p"] = round(p, 4)
    ch = num(q.get("regularMarketChangePercent"))
    if ch is not None:
        r["ch"] = round(ch, 2)
    rt = rating(q.get("averageAnalystRating"))
    if rt:
        r["r"] = rt
    cap = num(q.get("marketCap"))
    if cap:
        r["cap"] = cap
    return r


def screen(key, size=15):
    res = yf.screen(key, count=size)
    rows = [row_from_quote(q) for q in (res or {}).get("quotes", [])]
    return [r for r in rows if r][:size]


def df_rows(df, limit):
    """top_companies DataFrame (index symbol; name, rating, market weight) -> ROWs."""
    rows = []
    if df is None or not len(df):
        return rows
    for sym, r in df.head(limit).iterrows():
        row = {"s": str(sym)}
        n = r.get("name")
        if isinstance(n, str) and n:
            row["n"] = n
        rt = rating(r.get("rating"))
        if rt:
            row["r"] = rt
        rows.append(row)
    return rows


def main():
    t0 = time.time()
    out = {"at": int(time.time()), "movers": {}, "screens": [], "sectors": []}
    for k, name in (("gainers", "day_gainers"), ("losers", "day_losers"), ("active", "most_actives")):
        try:
            out["movers"][k] = screen(name)
        except Exception as e:  # noqa
            print("mover failed", name, type(e).__name__, e, file=sys.stderr)
            out["movers"][k] = []
        time.sleep(0.3)
    for key, name in SCREENS:
        try:
            rows = screen(key)
            if rows:
                out["screens"].append({"key": key, "name": name, "rows": rows})
        except Exception as e:  # noqa
            print("screen failed", key, type(e).__name__, e, file=sys.stderr)
        time.sleep(0.3)

    sector_keys = ["basic-materials", "communication-services", "consumer-cyclical", "consumer-defensive", "energy",
                   "financial-services", "healthcare", "industrials", "real-estate", "technology", "utilities"]
    t1 = time.time()
    for sk in sector_keys:
        try:
            sec = yf.Sector(sk)
            ent = {"key": sk, "name": sec.name or sk, "top": df_rows(sec.top_companies, 10), "industries": []}
            inds = sec.industries
            names = []
            if inds is not None and len(inds):
                if "market weight" in inds:
                    inds = inds.sort_values("market weight", ascending=False, na_position="last")
                for ik, r in inds.iterrows():
                    names.append((str(ik), str(r.get("name") or ik)))
            time.sleep(0.3)
            cap = len(names) if time.time() - t1 < BUDGET * 0.5 else 4
            for ik, iname in names[:cap]:
                if time.time() - t1 > BUDGET:
                    break
                try:
                    top = df_rows(yf.Industry(ik).top_companies, 8)
                    if top:
                        ent["industries"].append({"key": ik, "name": iname, "top": top})
                except Exception as e:  # noqa
                    print("industry failed", ik, type(e).__name__, file=sys.stderr)
                time.sleep(0.3)
            if ent["top"] or ent["industries"]:
                out["sectors"].append(ent)
        except Exception as e:  # noqa
            print("sector failed", sk, type(e).__name__, e, file=sys.stderr)
        time.sleep(0.3)

    n_ind = sum(len(s["industries"]) for s in out["sectors"])
    print(f"discover: movers {[len(v) for v in out['movers'].values()]}, screens {len(out['screens'])}, "
          f"sectors {len(out['sectors'])}, industries {n_ind}, {time.time()-t0:.0f}s")
    if not any(out["movers"].values()) and not out["screens"] and not out["sectors"]:
        print("nothing fetched; keeping existing file", file=sys.stderr)
        return
    os.makedirs("data", exist_ok=True)
    json.dump(out, open(OUT, "w"), separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    main()
