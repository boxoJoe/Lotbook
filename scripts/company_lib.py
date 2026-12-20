"""Company profile / fundamentals / earnings / debt / peer valuation ("co" object) via yfinance."""
import datetime, json, logging, math, os, re, statistics, sys
import yfinance as yf

SUMMARY_MAX = 900
_RL_WORDS = ("ratelimit", "too many requests", "429")


class _RLHandler(logging.Handler):
    """Counts yfinance log records that look like rate limiting."""
    hits = 0

    def emit(self, record):
        try:
            m = record.getMessage().lower()
        except Exception:
            return
        if any(w in m for w in _RL_WORDS):
            _RLHandler.hits += 1


_h = _RLHandler()
logging.getLogger("yfinance").addHandler(_h)


def rate_limit_hits():
    return _RLHandler.hits


def _note(e):
    if "ratelimit" in type(e).__name__.lower() or "too many requests" in str(e).lower():
        _RLHandler.hits += 1


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _put(d, k, v, nd=None):
    v = _num(v)
    if v is None:
        return
    d[k] = int(round(v)) if nd == 0 else round(v, nd)


def _str(x):
    s = "" if x is None else str(x).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def _summary(s):
    s = re.sub(r"\s+", " ", _str(s))
    if len(s) <= SUMMARY_MAX:
        return s
    cut = s[:SUMMARY_MAX]
    i = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if i > 200:
        return cut[:i + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "..."


def _is_pe(v):
    return v is not None and 0 < v <= 500


def _median(vals):
    vals = [v for v in vals if _is_pe(v)]
    return round(statistics.median(vals), 2) if vals else None


def _row(df, names, col=0):
    """First non-null value among row names in a statement DataFrame at column index col."""
    for n in names:
        if n in df.index:
            try:
                v = _num(df.loc[n].iloc[col])
            except Exception:
                v = None
            if v is not None:
                return v
    return None


def _profile(co, info):
    for k, f in (("sector", "sector"), ("industry", "industry"), ("indKey", "industryKey"), ("website", "website")):
        v = _str(info.get(f))
        if v:
            co[k] = v
    s = _summary(info.get("longBusinessSummary"))
    if s:
        co["summary"] = s
    _put(co, "employees", info.get("fullTimeEmployees"), 0)
    hq = ", ".join(x for x in (_str(info.get("city")), _str(info.get("state")), _str(info.get("country"))) if x)
    if hq:
        co["hq"] = hq


def _fundamentals(co, info):
    _put(co, "mcap", info.get("marketCap"), 0)
    for k, f in (("pe", "trailingPE"), ("fpe", "forwardPE"), ("pb", "priceToBook"),
                 ("ps", "priceToSalesTrailing12Months"), ("eps", "trailingEps"), ("feps", "forwardEps"),
                 ("beta", "beta"), ("curRatio", "currentRatio")):
        _put(co, k, info.get(f), 2)
    peg = info.get("trailingPegRatio")
    if _num(peg) is None:
        peg = info.get("pegRatio")
    _put(co, "peg", peg, 2)
    dy = _num(info.get("dividendYield"))
    if dy is not None:
        # yfinance >= 0.2.5x already reports percent (e.g. 0.41); older versions a fraction
        co["divYield"] = round(dy, 2)
    for k, f in (("revGrowth", "revenueGrowth"), ("grossM", "grossMargins"), ("opM", "operatingMargins"),
                 ("netM", "profitMargins")):
        v = _num(info.get(f))
        if v is not None:
            co[k] = round(v * 100, 1)
    for k, f in (("rev", "totalRevenue"), ("fcf", "freeCashflow"), ("cash", "totalCash"), ("debt", "totalDebt")):
        _put(co, k, info.get(f), 0)
    if "debt" in co and "cash" in co:
        co["netDebt"] = co["debt"] - co["cash"]
    _put(co, "d2e", info.get("debtToEquity"), 2)


def _balance(co, t):
    try:
        bs = t.quarterly_balance_sheet
        if bs is None or bs.empty:
            bs = t.balance_sheet
        if bs is None or bs.empty:
            return
        bs = bs.sort_index(axis=1, ascending=False)
        v = _row(bs, ["Current Debt", "Current Debt And Capital Lease Obligation"])
        if v is not None:
            co["debtDue"] = int(round(v))
        v = _row(bs, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])
        if v is not None:
            co["ltDebt"] = int(round(v))
        if "debtDue" in co or "ltDebt" in co:
            co["bsDate"] = bs.columns[0].strftime("%Y-%m-%d")
    except Exception as e:  # noqa
        _note(e)
        print("  balance sheet failed:", type(e).__name__, file=sys.stderr)


def _income(co, t):
    try:
        inc = t.income_stmt
        if inc is None or inc.empty:
            return
        inc = inc.sort_index(axis=1, ascending=False)
        v = _row(inc, ["Interest Expense", "Interest Expense Non Operating"])
        if v is not None and v != 0:
            co["interest"] = int(round(abs(v)))
    except Exception as e:  # noqa
        _note(e)
        print("  income stmt failed:", type(e).__name__, file=sys.stderr)


def _earnings(co, t):
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    earn, nxt = [], None
    try:
        df = t.get_earnings_dates(limit=12)
        if df is not None and len(df):
            df = df.sort_index(ascending=False)
            for idx, r in df.iterrows():
                d = idx.strftime("%Y-%m-%d")
                act = _num(r.get("Reported EPS"))
                est = _num(r.get("EPS Estimate"))
                if act is None:
                    if d >= today and (nxt is None or d < nxt):
                        nxt = d
                    continue
                e = {"d": d}
                if est is not None:
                    e["est"] = round(est, 2)
                e["act"] = round(act, 2)
                sur = _num(r.get("Surprise(%)"))
                if sur is None and est:
                    sur = (act - est) / abs(est) * 100
                if sur is not None:
                    e["sur"] = round(sur, 1)
                earn.append(e)
    except Exception as e:  # noqa
        _note(e)
        print("  earnings dates failed:", type(e).__name__, file=sys.stderr)
    if not earn:
        try:
            df = t.get_earnings_history()
            if df is not None and len(df):
                df = df.sort_index(ascending=False)
                for idx, r in df.iterrows():
                    act, est = _num(r.get("epsActual")), _num(r.get("epsEstimate"))
                    if act is None:
                        continue
                    e = {"d": idx.strftime("%Y-%m-%d")}
                    if est is not None:
                        e["est"] = round(est, 2)
                    e["act"] = round(act, 2)
                    sur = _num(r.get("surprisePercent"))
                    if sur is not None:
                        e["sur"] = round(sur * 100 if abs(sur) < 1.5 else sur, 1)
                    earn.append(e)
        except Exception as e:  # noqa
            _note(e)
            print("  earnings history failed:", type(e).__name__, file=sys.stderr)
    if earn:
        co["earn"] = earn[:6]
    if not nxt:
        try:
            cal = t.calendar or {}
            ds = [x for x in (cal.get("Earnings Date") or []) if hasattr(x, "strftime")]
            fut = sorted(x.strftime("%Y-%m-%d") for x in ds if x.strftime("%Y-%m-%d") >= today)
            if fut:
                nxt = fut[0]
        except Exception as e:  # noqa
            _note(e)
            print("  calendar failed:", type(e).__name__, file=sys.stderr)
    if nxt:
        co["nextEarn"] = nxt


def _peers(co, sym, peers_map):
    ent = (peers_map or {}).get(co.get("indKey", ""))
    if not ent:
        return
    lst = [p for p in ent.get("list", []) if p.get("s") != sym][:8]
    out = {k: ent[k] for k in ("name", "n", "medPe", "medFpe") if k in ent}
    if lst:
        out["list"] = lst
    if out:
        co["peers"] = out


def load_peers(path="data/peers.json"):
    try:
        return json.load(open(path)).get("ind") or {}
    except Exception:
        return {}


def company_for(sym, peers_map=None, ticker=None, info=None):
    """Return the CO dict for one ticker (possibly empty). Pass ticker=/info= to share Yahoo calls."""
    t = ticker or yf.Ticker(sym)
    co = {}
    try:
        if info is None:
            info = t.get_info() or {}
        _profile(co, info)
        _fundamentals(co, info)
    except Exception as e:  # noqa
        _note(e)
        print("  info failed:", type(e).__name__, file=sys.stderr)
    _balance(co, t)
    _income(co, t)
    _earnings(co, t)
    _peers(co, sym, peers_map)
    return co
