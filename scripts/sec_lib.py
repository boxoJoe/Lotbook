"""Revenue by business and by country, read from the figures companies tag in their annual reports on SEC EDGAR.

The SEC asks automated clients to say who they are, so nothing here runs unless the SEC_CONTACT repository secret
holds a contact email. Splits are only kept when they add up to the total revenue in the same filing.

segments_for() returns {acc, form, end, cur, url, rev, biz?, geo?}; biz and geo are {rows: [[label, value]], adj?}
where adj is the amount removed afterwards as sales between the company's own units.
"""
import gzip, json, os, re, sys, time, urllib.error, urllib.request
import xml.etree.ElementTree as ET

FORMS = ("10-K", "20-F", "40-F")
XBRLI, XBRLDI = "{http://www.xbrl.org/2003/instance}", "{http://xbrl.org/2006/xbrldi}"
LINK, XLINK = "{http://www.xbrl.org/2003/linkbase}", "{http://www.w3.org/1999/xlink}"
REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenuesNetOfInterestExpense",
           "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "Revenue",
           "RevenueFromContractsWithCustomers", "RevenueFromSaleOfGoods"]
PRODUCT = {"ProductOrServiceAxis", "ProductsAndServicesAxis"}
SEGMENT = {"StatementBusinessSegmentsAxis", "SegmentsAxis"}
GEO = {"StatementGeographicalAxis", "GeographicalAreasAxis"}
LAYER = {"ConsolidationItemsAxis", "SegmentConsolidationItemsAxis"}
OPERATING = {"OperatingSegmentsMember"}
CORPORATE = {"CorporateNonSegmentMember", "UnallocatedAmountsMember"}
GENERIC = {"ProductMember", "ServiceMember", "ServiceOtherMember", "ProductAndServiceOtherMember"}
TIMING = re.compile(r"PointInTime|OverTime|TimingOfTransfer")
PLACE = re.compile(r"America|Europe|Asia|Pacific|China|Japan|International|Africa|EMEA|Domestic|Foreign|Canada|"
                   r"UnitedStates|Mexico|India|Overseas|^US$|^[A-Z]{2}$")
PLACES = {"US": "United States", "TW": "Taiwan", "CN": "China", "JP": "Japan", "KR": "South Korea", "GB": "United Kingdom",
          "DE": "Germany", "CA": "Canada", "NonUsMember": "Outside the US", "CountryOfDomicileMember": "Home country"}
_state = {"cik": None, "off": False, "last": 0.0}


def _get(url):
    time.sleep(max(0, 0.15 - (time.time() - _state["last"])))  # the SEC allows 10 requests a second
    _state["last"] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "Lotbook stock tracker " + os.environ["SEC_CONTACT"].strip(),
                                               "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            b = r.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            _state["off"] = True  # refused: stop asking for the rest of this run
        raise
    return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b


def enabled():
    return bool(os.environ.get("SEC_CONTACT", "").strip()) and not _state["off"]


def _latest_filing(sym, forms=FORMS):
    if _state["cik"] is None:
        _state["cik"] = {v["ticker"]: v["cik_str"] for v in json.loads(_get("https://www.sec.gov/files/company_tickers.json")).values()}
    cik = _state["cik"].get(sym)
    if not cik:
        return None
    r = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
    for i, form in enumerate(r["form"]):
        if form in forms:
            folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{r['accessionNumber'][i].replace('-', '')}/"
            return {"acc": r["accessionNumber"][i], "form": form, "end": r["reportDate"][i], "folder": folder,
                    "doc": r["primaryDocument"][i]}
    return None


def _days(a, b):
    import datetime
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def parse_facts(root, end, cur):
    """[(concept, {axis: member}, value, rounding unit)] for full-year revenue in the reporting currency."""
    units = {u.get("id"): (u.findtext(f"{XBRLI}measure") or "").split(":")[-1] for u in root.iter(f"{XBRLI}unit")}
    ctx = {}
    for c in root.iter(f"{XBRLI}context"):
        a, b = c.findtext(f"{XBRLI}period/{XBRLI}startDate"), c.findtext(f"{XBRLI}period/{XBRLI}endDate")
        if a and b and b.strip()[:10] == end and 340 <= _days(a.strip()[:10], end) <= 380 and c.find(f".//{XBRLDI}typedMember") is None:
            ctx[c.get("id")] = {m.get("dimension").split(":")[-1]: m.text.strip() for m in c.iter(f"{XBRLDI}explicitMember")}
    out, seen = [], set()
    for f in root:
        name = f.tag.split("}")[-1]
        if name not in REVENUE or f.get("contextRef") not in ctx or units.get(f.get("unitRef")) != cur or not f.text:
            continue
        dims = ctx[f.get("contextRef")]
        key = (name, tuple(sorted(dims.items())))
        if key in seen:
            continue
        seen.add(key)
        dec = f.get("decimals") or "0"
        out.append((name, dims, float(f.text), 10.0 ** -int(dec) if re.fullmatch(r"-?\d+", dec) else 1.0))
    return out


INCOME = {
    "rev": REVENUE,
    "cogs": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "gp": ["GrossProfit"],
    "oi": ["OperatingIncomeLoss"],
    "pre": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "ni": ["NetIncomeLoss"],
}


def quarter_income(root, cur):
    """{period end: income figures} for each three-month period in a 10-Q, company totals only."""
    units = {u.get("id"): (u.findtext(f"{XBRLI}measure") or "").split(":")[-1] for u in root.iter(f"{XBRLI}unit")}
    ends = {}
    for c in root.iter(f"{XBRLI}context"):
        a, b = c.findtext(f"{XBRLI}period/{XBRLI}startDate"), c.findtext(f"{XBRLI}period/{XBRLI}endDate")
        if a and b and 80 <= _days(a.strip()[:10], b.strip()[:10]) <= 100 and c.find(f"{XBRLI}entity/{XBRLI}segment") is None:
            ends[c.get("id")] = b.strip()[:10]
    raw = {}
    for f in root:
        if f.get("contextRef") in ends and units.get(f.get("unitRef")) == cur and f.text:
            raw.setdefault(ends[f.get("contextRef")], {})[f.tag.split("}")[-1]] = float(f.text)
    out = {}
    for end, facts in raw.items():
        row = {k: int(next(facts[n] for n in names if n in facts)) for k, names in INCOME.items() if any(n in facts for n in names)}
        if "gp" not in row and "rev" in row and "cogs" in row and "oi" in row:
            row["gp"] = row["rev"] - row["cogs"]
        out[end] = row
    return out


def latest_quarter(sym, cur):
    """(quarters from the newest 10-Q, its link), for when a company has filed but Yahoo has not caught up."""
    if not enabled():
        return {}, None
    try:
        f = _latest_filing(sym, ("10-Q",))
        if not f or not f["doc"].endswith(".htm"):
            return {}, None
        return quarter_income(ET.fromstring(_get(f["folder"] + f["doc"][:-4] + "_htm.xml")), cur), f["folder"] + f["doc"]
    except Exception as e:  # noqa
        print("  SEC quarter failed for", sym, type(e).__name__, getattr(e, "code", ""), file=sys.stderr)
        return {}, None


def _bare(member):
    return member.split(":")[-1]


def split(rows, total, unit):
    """The most detailed set of rows that adds up to total, once subtotals and overlapping rows are removed."""
    rows = [r for r in rows if r[1] and not TIMING.search(r[0]) and abs(r[1] - total) > unit]
    if len(rows) < 2 or len(rows) > 40:
        return None
    tol = 3 * unit
    adds_up = lambda rs: abs(sum(v for _, v in rs) - total) <= tol

    def without_subtotals(rs):
        drop = set()
        for i, (_, v) in enumerate(rs):
            for a in range(len(rs)):
                t = 0
                for b in range(a, len(rs)):
                    if b == i:
                        break
                    t += rs[b][1]
                    if b > a and abs(t - v) <= tol:
                        drop.add(i)
        return [r for i, r in enumerate(rs) if i not in drop]

    generic = [r for r in rows if _bare(r[0]) in GENERIC]
    starts = [rows, [r for r in rows if r not in generic]] + [[r for r in rows if r is not g] for g in generic]
    tries = [t for s in starts for t in (s, without_subtotals(s))]
    good = [t for t in tries if len(t) > 1 and adds_up(t) and all(v > 0 for _, v in t)]
    if not good:  # one row that overlaps the others, such as a "total cloud" line
        good = [t for s in starts for i in range(len(s)) if len(t := s[:i] + s[i + 1:]) > 2 and adds_up(t) and all(v > 0 for _, v in t)]
        if len({tuple(sorted(t)) for t in good}) > 1:
            return None
    return max(good, key=len) if good else None


def _only(dims, axes):
    """The member when these facts are split by one of axes alone (reportable-segment totals count as that)."""
    d = {a: m for a, m in dims.items() if not (a in LAYER and _bare(m) in OPERATING)}
    return next(iter(d.values())) if len(d) == 1 and next(iter(d)) in axes else None


def _segments(facts, total, unit):
    """Reportable segments, allowing for a corporate line and a small amount of sales between units."""
    plain, gross = {}, {}
    for dims, v in facts:
        m = _only(dims, SEGMENT)
        if m:
            (gross if len(dims) > 1 else plain).setdefault(m, v)
    corp = [(m, v) for dims, v in facts if len(dims) == 1 and (m := _only(dims, LAYER)) and _bare(m) in CORPORATE and v > 0]
    for rows in (list(plain.items()), list(gross.items()), list(gross.items()) + corp):
        s = split(rows, total, unit)
        if s:
            return s, 0
    rows = [r for r in list(gross.items()) + corp if r[1] > 0]
    over = sum(v for _, v in rows) - total
    removed = -sum(v for dims, v in facts if len(dims) == 1 and next(iter(dims)) in LAYER and v < 0)
    if len(rows) > 1 and 0 < over <= 0.1 * total and abs(over - removed) <= 3 * unit:
        return rows, over
    return None, 0


def breakdowns(facts):
    """(total revenue, business rows, removed amount, country rows) from parse_facts output."""
    total = biz = geo = None
    adj = 0
    for name in REVENUE:
        mine = [(d, v, u) for n, d, v, u in facts if n == name]
        t = next((v for d, v, _ in mine if not d), None)
        if not t or t <= 0:
            continue
        total = max(total or 0, t)
        unit = max(u for _, _, u in mine)
        rows = [(d, v) for d, v, _ in mine]
        by = lambda axes: list({m: v for d, v in reversed(rows) if len(d) == 1 and (m := _only(d, axes))}.items())[::-1]
        prod = split(by(PRODUCT), t, unit)
        seg, removed = _segments(rows, t, unit)
        seg_places = bool(seg) and 2 * sum(bool(PLACE.search(_bare(m)[:-6])) for m, _ in seg) >= len(seg)
        real = bool(prod) and any(_bare(m) not in GENERIC for m, _ in prod)
        best, cut = (prod, 0) if real else (seg, removed) if seg and not seg_places else (prod, 0)
        if best and (not biz or len(best) > len(biz) and t >= total):
            biz, adj = best, cut
        g = split(by(GEO), t, unit) or (seg if seg_places and not removed else None)
        if g and (not geo or len(g) > len(geo)):
            geo = g
    return total, biz, adj, geo


def _labels(root):
    """member id -> the company's own label for it. Locator names are only unique within one labelLink."""
    out = {}
    for group in root.iter(f"{LINK}labelLink"):
        arcs, text = {}, {}
        for e in group.iter(f"{LINK}labelArc"):
            arcs.setdefault(e.get(XLINK + "from"), []).append(e.get(XLINK + "to"))
        for e in group.iter(f"{LINK}label"):
            text.setdefault(e.get(XLINK + "label"), []).append((e.get(XLINK + "role", "").split("/")[-1], (e.text or "").strip()))
        for e in group.iter(f"{LINK}loc"):
            t = dict(x for to in arcs.get(e.get(XLINK + "label"), []) for x in text.get(to, []))
            s = t.get("terseLabel") or t.get("label")
            if s:
                out[e.get(XLINK + "href", "").split("#")[-1]] = s
    return out


def _fetch_labels(folder, schema):
    """Labels sit in their own file, or inside the schema itself in some filings."""
    try:
        return _labels(ET.fromstring(_get(folder + schema[:-4] + "_lab.xml")))
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return _labels(ET.fromstring(_get(folder + schema)))


def _name(member, labels):
    if _bare(member) in PLACES:
        return PLACES[_bare(member)]
    raw = labels.get(member.replace(":", "_")) or re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", re.sub(r"Member$", "", _bare(member)))
    s = re.sub(r"\s+", " ", re.sub(r"\s*\[(Member|member)\]", "", raw)).strip()
    s = re.sub(r"\s+(reportable |operating )?segments?$", "", s, flags=re.I) or s
    if member.startswith("country:") and s.isupper() and len(s) > 3:
        s = re.sub(r"\b(Of|And|The)\b", lambda m: m[0].lower(), s.title())
    if _bare(member) in CORPORATE:
        s = "Corporate and other"
    return s[:60]


def segments_for(sym, cur, prev=None):
    """Breakdowns from the latest annual report; returns prev unchanged when no newer report has been filed."""
    if not enabled():
        return prev
    try:
        f = _latest_filing(sym)
        if not f or (prev and prev.get("acc") == f["acc"]):
            return prev
        out = {"acc": f["acc"], "form": f["form"], "end": f["end"], "cur": cur, "url": f["folder"] + f["doc"]}
        if not f["doc"].endswith(".htm"):
            return out
        try:
            root = ET.fromstring(_get(f["folder"] + f["doc"][:-4] + "_htm.xml"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return out  # an older style of filing without tagged figures
            raise
        total, biz, adj, geo = breakdowns(parse_facts(root, f["end"], cur))
        if total:
            out["rev"] = int(total)
        if biz or geo:
            ref = root.find(f"{LINK}schemaRef")
            labels = {}
            try:
                labels = _fetch_labels(f["folder"], os.path.basename(ref.get(XLINK + "href")))
            except Exception as e:  # noqa
                print("  labels unavailable for", sym, type(e).__name__, file=sys.stderr)
            tidy = lambda rows: [[_name(m, labels), int(v)] for m, v in sorted(rows, key=lambda r: -r[1])]
            if biz:
                out["biz"] = {"rows": tidy(biz), **({"adj": int(adj)} if adj else {})}
            if geo:
                out["geo"] = {"rows": tidy(geo)}
        return out
    except Exception as e:  # noqa
        print("  SEC filing failed for", sym, type(e).__name__, getattr(e, "code", ""), file=sys.stderr)
        return prev
