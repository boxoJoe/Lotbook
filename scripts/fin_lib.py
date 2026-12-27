"""Chart-ready financial statements, earnings and dividends ("fin" object) for one ticker, via yfinance.

Shape (every field optional, money in the company's reporting currency `cur`):
  at        unix time of the fetch
  cur       reporting currency of the statements
  a / q     annual / quarterly periods, oldest first:
            {e: period end, rev, cogs, gp, oi, pre, ni, debt, cash, fcf}
            src = link to the 10-Q when the figures came from there because Yahoo had not caught up
  eps       {cur, basis, q: [{e, d, act, est}], next: {d, est}, y: [{e, est}]}
            act/est are per quarter on the basis analysts forecast; y = this and next fiscal year
  re        {cur, q: [{e, est}], y: [{e, est}]}   revenue forecasts for periods not reported yet
  reLog     {"q:" or "y:" + period end: last revenue forecast seen before that period was reported}
  div       {cur, y: [{y, dps, px}]}   dividends by calendar year of the ex-date, and the year's last close
  seg       revenue by business and country from the latest annual report on SEC EDGAR (see sec_lib)
  nextEarn  next expected report date
  pend      1 while a quarter has been reported but its statements have not arrived yet
"""
import calendar, datetime, math, sys, time
import yfinance as yf
from sec_lib import latest_quarter, segments_for

INC = {"rev": ["Total Revenue", "Operating Revenue"], "cogs": ["Cost Of Revenue"], "gp": ["Gross Profit"],
       "oi": ["Operating Income"], "pre": ["Pretax Income"], "ni": ["Net Income", "Net Income Common Stockholders"]}
BAL = {"debt": ["Total Debt"], "cash": ["Cash And Cash Equivalents"]}
CF = {"fcf": ["Free Cash Flow"]}
MAX_A, MAX_Q, MAX_EPS_Q = 5, 8, 24


def num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def month_end(y, m):
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return datetime.date(y, m, calendar.monthrange(y, m)[1])


def shift(d, months):
    return month_end(d.year, d.month + months)


def quarter_before(d, fy_month):
    """Last fiscal quarter end at least 5 days before date d."""
    lim = d - datetime.timedelta(days=5)
    e = month_end(lim.year, lim.month)
    while e > lim or (e.month - fy_month) % 3:
        e = shift(e, -1)
    return e


def period_end(d):
    """Calendar month end nearest to a fiscal period end such as October 3, the way Yahoo dates periods."""
    return month_end(d.year, d.month) if d.day > 15 else month_end(d.year, d.month - 1)


def _read(out, df, rows):
    if df is None or df.empty:
        return
    for c in df.columns:
        e = period_end(c)
        for k, names in rows.items():
            for n in names:
                v = num(df.loc[n, c]) if n in df.index else None
                if v is not None:
                    out.setdefault(e.isoformat(), {}).setdefault(k, int(round(v)))
                    break


def _clean(p):
    """Drop a cost split that does not add up to revenue, instead of charting it."""
    if all(k in p for k in ("rev", "cogs", "gp")) and abs(p["rev"] - p["cogs"] - p["gp"]) > 0.01 * abs(p["rev"]):
        p.pop("cogs"), p.pop("gp")
    return p


def _periods(frames, limit):
    m = {}
    for df, rows in frames:
        _read(m, df, rows)
    rows = [{"e": e, **_clean(v)} for e, v in sorted(m.items()) if len(v) > 1]
    return rows[-limit:]


def _estimates(df, ends):
    out = []
    for key, e in ends:
        if df is not None and key in df.index and "avg" in df.columns:
            v = num(df.loc[key, "avg"])
            if v is not None:
                out.append({"e": e.isoformat(), "est": round(v, 4) if abs(v) < 1000 else int(v)})
    return out


def _currency(df):
    try:
        return next((str(c) for c in df["currency"] if isinstance(c, str) and c), None)
    except (KeyError, TypeError):
        return None


def _part(name, fn):
    try:
        return fn()
    except Exception as e:  # noqa
        if "ratelimit" in type(e).__name__.lower():
            raise
        print(f"  {name} failed:", type(e).__name__, file=sys.stderr)
        return None


def _earnings(fin, t, today):
    fy = datetime.date.fromisoformat(fin["a"][-1]["e"]).month
    df = _part("earnings dates", lambda: t.get_earnings_dates(limit=MAX_EPS_Q + 4))
    seen, nxt = {}, None
    if df is not None and len(df):
        for ts, r in df.sort_index(ascending=False).iterrows():
            d, act, est = ts.date(), num(r.get("Reported EPS")), num(r.get("EPS Estimate"))
            if act is None:
                if d >= today and (nxt is None or d < nxt[0]):
                    nxt = (d, est)
                continue
            row = {"e": quarter_before(d, fy).isoformat(), "d": d.isoformat(), "act": round(act, 2)}
            if est is not None:
                row["est"] = round(est, 2)
            seen.setdefault(row["e"], row)
    eps = {"q": [seen[k] for k in sorted(seen)][-MAX_EPS_Q:]}
    last_stmt = datetime.date.fromisoformat(fin["q"][-1]["e"]) if fin.get("q") else None
    last_eps = datetime.date.fromisoformat(eps["q"][-1]["e"]) if eps["q"] else None
    if nxt:
        fin["nextEarn"] = nxt[0].isoformat()
        eps["next"] = {"d": nxt[0].isoformat(), **({"est": round(nxt[1], 2)} if nxt[1] is not None else {})}
    if last_stmt and last_eps and last_eps > last_stmt:
        fin["pend"] = 1

    ee = _part("EPS estimates", lambda: t.earnings_estimate)
    re_ = _part("revenue estimates", lambda: t.revenue_estimate)
    last = max((x for x in (last_stmt, last_eps) if x), default=None)
    fy_last = datetime.date.fromisoformat(fin["a"][-1]["e"])
    # The first forecast quarter and year follow the last ones reported. Yahoo gives last year's revenue for the
    # same period next to each forecast, so use it to confirm which period the forecast is for.
    ye = [("0y", shift(fy_last, 12)), ("+1y", shift(fy_last, 24))]
    qe = [("0q", shift(last, 3)), ("+1q", shift(last, 6))] if last else []

    def confirm(ends, rows, back):
        if re_ is None or not ends or ends[0][0] not in re_.index:
            return ends
        ago = num(re_.loc[ends[0][0]].get("yearAgoRevenue"))
        known = {r["e"]: r.get("rev") for r in rows}
        if not ago:
            return ends
        for k in (0, back, -back):
            v = known.get(shift(ends[0][1], k - 12).isoformat())
            if v and abs(v - ago) <= 0.02 * abs(v):
                return [(n, shift(e, k)) for n, e in ends]
        have = known.get(shift(ends[0][1], -12).isoformat())
        return [] if have else ends

    ye, qe = confirm(ye, fin["a"], 12), confirm(qe, fin.get("q", []), 3)
    if ee is not None and len(ee):
        eps["y"] = _estimates(ee, ye)
        eps["cur"] = _currency(ee)
        if "methodology" in ee.columns:
            eps["basis"] = next((str(x) for x in ee["methodology"] if isinstance(x, str) and x), None)
    fin["eps"] = {k: v for k, v in eps.items() if v}
    if re_ is not None and len(re_):
        fin["re"] = {k: v for k, v in {"cur": _currency(re_), "q": _estimates(re_, qe), "y": _estimates(re_, ye)}.items() if v}


def fill_from_filing(fin, sym):
    """Take the income figures of a quarter Yahoo does not have yet from the company's own 10-Q."""
    if not fin.get("pend"):
        return
    want = fin["eps"]["q"][-1]["e"]
    quarters, url = latest_quarter(sym, fin["cur"])
    rows = {period_end(datetime.date.fromisoformat(e)).isoformat(): r for e, r in quarters.items()}
    new = rows.get(want, {})
    if "rev" not in new or "ni" not in new:
        return
    # The filing repeats the same quarter of last year. If that disagrees with Yahoo, the two count revenue differently.
    ago = shift(datetime.date.fromisoformat(want), -12).isoformat()
    old = next((r.get("rev") for r in fin["q"] if r["e"] == ago), None)
    if old and abs(rows.get(ago, {}).get("rev", 0) - old) > 0.01 * abs(old):
        return
    fin["q"] = (fin["q"] + [{"e": want, **_clean(new), "src": url}])[-MAX_Q:]


def _dividends(fin, t, today, cur):
    h = t.history(period="7y", interval="1mo", auto_adjust=False, actions=True)
    if h is None or h.empty or "Dividends" not in h.columns:
        return
    first = h.index[0].year
    years = []
    for y in range(max(first + 1, today.year - 5), today.year + 1):
        r = h[h.index.year == y]
        c = r["Close"].dropna()
        if len(c):
            years.append({"y": y, "dps": round(float(r["Dividends"].sum()), 4), "px": round(float(c.iloc[-1]), 4)})
    if any(r["dps"] > 0 for r in years):
        while years and not years[0]["dps"]:
            years.pop(0)
        fin["div"] = {"cur": cur, "y": years}


def financials_for(sym, prev=None, ticker=None, info=None, today=None):
    """The fin dict for one ticker, or None when Yahoo has no statements for it (funds, warrants, some listings)."""
    t = ticker or yf.Ticker(sym)
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    fin = {"at": int(time.time())}
    inc = t.income_stmt
    if inc is None or inc.empty:
        return None
    fin["a"] = _periods([(inc, INC), (t.balance_sheet, BAL), (t.cashflow, CF)], MAX_A)
    fin["q"] = _periods([(t.quarterly_income_stmt, INC), (t.quarterly_balance_sheet, BAL),
                         (t.quarterly_cashflow, CF)], MAX_Q)
    if not fin["a"]:
        return None
    info = info if info is not None else (t.get_info() or {})
    fin["cur"] = info.get("financialCurrency") or info.get("currency") or "USD"
    _earnings(fin, t, today)
    _part("dividends", lambda: _dividends(fin, t, today, info.get("currency") or "USD"))
    fill_from_filing(fin, sym)
    seg = segments_for(sym, fin["cur"], (prev or {}).get("seg"))
    if seg:
        fin["seg"] = seg
    if prev:
        merge_history(fin, prev)
    return remember_forecasts(fin)


def merge_history(fin, prev):
    """Yahoo only serves about five quarters: keep older ones already collected, never overriding newer figures."""
    if prev.get("cur") == fin["cur"]:
        for k, lim in (("a", MAX_A), ("q", MAX_Q)):
            have = {r["e"] for r in fin[k]}
            fin[k] = sorted([r for r in prev.get(k, []) if r["e"] not in have] + fin[k], key=lambda r: r["e"])[-lim:]
        if prev.get("reLog"):
            fin["reLog"] = dict(prev["reLog"])


def remember_forecasts(fin):
    """Record each revenue forecast until its period is reported, so later charts can show beats and misses."""
    re_ = fin.get("re") or {}
    if re_.get("cur") and re_["cur"] != fin["cur"]:
        return fin
    log = fin.get("reLog", {})
    for k, stmt in (("q", "q"), ("y", "a")):
        done = {r["e"] for r in fin[stmt] if r.get("rev") is not None}
        for r in re_.get(k, []):
            if r["e"] not in done:
                log[f"{k}:{r['e']}"] = r["est"]
    if log:
        fin["reLog"] = dict(sorted(log.items())[-24:])
    return fin


def due(fin, now, max_age):
    """Whether saved financials need a refresh: after an earnings date, or once older than max_age seconds."""
    if not fin:
        return True
    age = now - fin.get("at", 0)
    if age >= max_age:
        return True
    today = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date().isoformat()
    last = ((fin.get("eps") or {}).get("q") or [{}])[-1].get("d", "")
    recent = last and (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(last)).days <= 21
    reported = (fin.get("pend") and recent) or (fin.get("nextEarn") and fin["nextEarn"] <= today)
    return bool(reported and age >= 20 * 3600)
