import json,urllib.request,gzip,re
import yfinance as yf
UA="Lotbook stock tracker (personal, non-commercial)"
def get(u,ua=UA):
    r=urllib.request.Request(u,headers={"User-Agent":ua,"Accept-Encoding":"gzip"})
    try:
        with urllib.request.urlopen(r,timeout=40) as f:
            b=f.read(); return gzip.decompress(b) if b[:2]==b"\x1f\x8b" else b
    except Exception as e: print("ERR",u,e, getattr(e,'read',lambda:b'')()[:300]); return b""
b=get("https://www.sec.gov/files/company_tickers.json"); print("tickers",len(b))
cik={v["ticker"]:v["cik_str"] for v in json.loads(b or "{}").values()}
for s in ["AAPL","ASX","TSM","JPM","AMD","MNSO","KO"]:
    c=cik.get(s); print("=====",s,c)
    if c:
        j=json.loads(get(f"https://data.sec.gov/submissions/CIK{c:010d}.json") or "{}")
        r=j.get("filings",{}).get("recent",{})
        for i,f in enumerate(r.get("form",[])):
            if f in("10-K","20-F","40-F"):
                a=r["accessionNumber"][i].replace("-",""); p=r["primaryDocument"][i]; print(f,a,p,r["reportDate"][i],r["filingDate"][i])
                base=f"https://www.sec.gov/Archives/edgar/data/{c}/{a}/"
                x=get(base+p.replace(".htm","_htm.xml")); print("inst",len(x))
                n=[(q["name"],q["size"]) for q in json.loads(get(base+"index.json") or '{"directory":{"item":[]}}')["directory"]["item"] if q["name"].endswith(("xml","xsd"))]; print(n[-8:])
                ax=set(re.findall(rb'dimension="([^"]+)"',x)); print([z.decode() for z in ax if re.search(rb"Segment|Geograph|Product|Consolidation",z)])
                break
    t=yf.Ticker(s)
    for k in ["income_stmt","quarterly_income_stmt"]:
        d=getattr(t,k); print(k,[str(z)[:10] for z in d.columns]); 
        for n in ["Total Revenue","Cost Of Revenue","Gross Profit","Operating Income","Pretax Income","Net Income","Diluted EPS"]:
            if n in d.index: print("  ",n,list(d.loc[n]))
    for k in ["balance_sheet","quarterly_balance_sheet","cashflow","quarterly_cashflow"]:
        d=getattr(t,k); print(k,[str(z)[:10] for z in d.columns])
        for n in ["Total Debt","Cash And Cash Equivalents","Cash Cash Equivalents And Short Term Investments","Free Cash Flow"]:
            if n in d.index: print("  ",n,list(d.loc[n]))
    i=t.get_info(); print({k:i.get(k) for k in ["currency","financialCurrency","trailingEps","dividendRate","quoteType"]})
    print(t.get_earnings_dates(limit=24).to_string())
    try: print(json.dumps(t._analysis._earnings_trend)[:2500])
    except Exception as e: print("trend",e)
    print(t.revenue_estimate.to_string()); print(t.earnings_estimate.to_string())
    h=t.history(period="6y",interval="1mo",auto_adjust=False); print(h[["Close","Dividends"]].tail(20).to_string())
