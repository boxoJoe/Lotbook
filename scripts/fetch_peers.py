"""Industry peer valuation -> data/peers.json (one screener request per industry in data/discover.json)."""
import json, math, os, re, sys, time
import yfinance as yf
from yfinance import EquityQuery as EQ
from company_lib import _median

OUT = "data/peers.json"
BUDGET = 240
SIZE = 40
KEEP = 12


def num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def screener_names():
    """normalized name -> the exact industry string Yahoo's screener accepts."""
    try:
        from yfinance.const import EQUITY_SCREENER_EQ_MAP as M
        return {norm(n): n for v in M.get("industry", M).values() for n in v} if "industry" in M else \
            {norm(n): n for v in M.values() if isinstance(v, (set, list, tuple)) for n in v}
    except Exception:
        return {}


def main():
    t0 = time.time()
    d = json.load(open("data/discover.json"))
    names = screener_names()
    out = {"at": int(time.time()), "ind": {}}
    inds = [(i["key"], i["name"]) for s in d.get("sectors") or [] for i in s.get("industries") or []]
    print(f"peers: {len(inds)} industries, {len(names)} known screener names")
    errs = 0
    for key, name in inds:
        if time.time() - t0 > BUDGET:
            print("peers: time budget reached", file=sys.stderr)
            break
        yname = names.get(norm(name), name)
        try:
            q = EQ("and", [EQ("eq", ["region", "us"]), EQ("eq", ["industry", yname])])
            res = yf.screen(q, size=SIZE, sortField="intradaymarketcap", sortAsc=False)
            rows = []
            for r in (res or {}).get("quotes", []):
                s = r.get("symbol")
                if not s:
                    continue
                e = {"s": s, "n": str(r.get("longName") or r.get("shortName") or s)}
                for k, f in (("pe", "trailingPE"), ("fpe", "forwardPE")):
                    v = num(r.get(f))
                    if v is not None:
                        e[k] = round(v, 2)
                cap = num(r.get("marketCap"))
                if cap:
                    e["mcap"] = int(cap)
                rows.append(e)
            if rows:
                rows.sort(key=lambda e: -e.get("mcap", 0))
                ent = {"name": name, "n": sum(1 for e in rows if 0 < e.get("pe", 0) <= 500)}
                for k, f in (("medPe", "pe"), ("medFpe", "fpe")):
                    m = _median([e.get(f) for e in rows])
                    if m is not None:
                        ent[k] = m
                ent["list"] = rows[:KEEP]
                out["ind"][key] = ent
            else:
                print("peers: no rows", key, yname, file=sys.stderr)
        except Exception as e:  # noqa
            errs += 1
            print("peers failed", key, yname, type(e).__name__, str(e)[:100], file=sys.stderr)
        time.sleep(0.3)
    print(f"peers: {len(out['ind'])}/{len(inds)} industries with data, {errs} errors, {time.time()-t0:.0f}s")
    if len(out["ind"]) < max(5, len(inds) // 5):
        print("result tiny; keeping existing file", file=sys.stderr)
        return
    os.makedirs("data", exist_ok=True)
    json.dump(out, open(OUT, "w"), separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    main()
