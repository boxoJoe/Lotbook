"""Shared analyst-data logic (used by fetch_analyst.py and fetch_lookup.py)."""
import datetime, math, sys
import yfinance as yf

MAX_FIRMS = 30  # the app charts the first 5 and lists the rest
MAX_AGE_DAYS = 180


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _first(row, names):
    for n in names:
        if n in row:
            v = _num(row[n])
            if v is not None:
                return v
    return None


def _text(x):
    if x is None:
        return ""
    s = str(x).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def _date(idx):
    try:
        return idx.strftime("%Y-%m-%d")
    except Exception:
        return None


def _firms(t, now=None):
    now = now or datetime.datetime.utcnow()
    cutoff = (now - datetime.timedelta(days=MAX_AGE_DAYS)).strftime("%Y-%m-%d")
    rows = {}
    # 1) upgrades/downgrades history, with per-firm price target columns when Yahoo provides them
    try:
        df = t.upgrades_downgrades
        if df is not None and len(df):
            df = df.sort_index(ascending=False)
            for idx, r in df.iterrows():
                row = r.to_dict()
                firm = _text(row.get("Firm"))
                d = _date(idx)
                pt = _first(row, ["currentPriceTarget", "CurrentPriceTarget", "Price Target", "PriceTarget"])
                if not firm or not d or d < cutoff or not pt or pt <= 0 or firm in rows:
                    continue
                f = {"f": firm, "g": _text(row.get("ToGrade")), "a": _text(row.get("Action")), "pt": round(pt, 2), "d": d}
                prior = _first(row, ["priorPriceTarget", "PriorPriceTarget"])
                if prior and prior > 0:
                    f["prior"] = round(prior, 2)
                rows[firm] = {k: v for k, v in f.items() if v != ""}
    except Exception as e:  # noqa
        print("  upgrades_downgrades failed:", type(e).__name__, file=sys.stderr)
    # 2) top_analysts (current rating + price target per firm) fills gaps
    if len(rows) < MAX_FIRMS:
        try:
            df = t.top_analysts
            if df is not None and len(df):
                for firm, r in df.iterrows():
                    firm = _text(firm)
                    pt = _num(r.get("Price Target"))
                    d = _date(r.get("Date"))
                    if not firm or firm in rows or not pt or pt <= 0 or not d or d < cutoff:
                        continue
                    f = {"f": firm, "g": _text(r.get("Rating")), "pt": round(pt, 2), "d": d}
                    rows[firm] = {k: v for k, v in f.items() if v != ""}
        except Exception as e:  # noqa
            print("  top_analysts failed:", type(e).__name__, file=sys.stderr)
    return sorted(rows.values(), key=lambda f: f["d"], reverse=True)[:MAX_FIRMS]


def analyst_for(sym, ticker=None, info=None):
    """Return the AN dict for one ticker (possibly empty). Pass ticker=/info= to share one Yahoo info call."""
    t = ticker or yf.Ticker(sym)
    an = {}
    try:
        if info is None:
            info = t.get_info() or {}
        if info.get("recommendationKey") and info["recommendationKey"] != "none":
            an["key"] = str(info["recommendationKey"])
        m = _num(info.get("recommendationMean"))
        if m is not None:
            an["mean"] = round(m, 2)
        n = _num(info.get("numberOfAnalystOpinions"))
        if n is not None:
            an["n"] = int(n)
    except Exception as e:  # noqa
        print("  info failed:", type(e).__name__, file=sys.stderr)
    try:
        rec = t.recommendations
        if rec is not None and len(rec):
            r = rec.iloc[0].to_dict()
            m = {"sb": "strongBuy", "b": "buy", "h": "hold", "s": "sell", "ss": "strongSell"}
            c = {k: int(_num(r.get(v)) or 0) for k, v in m.items()}
            if sum(c.values()):
                an["rec"] = c
    except Exception as e:  # noqa
        print("  recommendations failed:", type(e).__name__, file=sys.stderr)
    try:
        pt = t.analyst_price_targets or {}
        out = {}
        for k in ("low", "mean", "median", "high"):
            v = _num(pt.get(k))
            if v is not None and v > 0:
                out[k] = round(v, 2)
        if out:
            an["pt"] = out
    except Exception as e:  # noqa
        print("  price targets failed:", type(e).__name__, file=sys.stderr)
    firms = _firms(t)
    if firms or an:
        an["firms"] = firms
    return an
