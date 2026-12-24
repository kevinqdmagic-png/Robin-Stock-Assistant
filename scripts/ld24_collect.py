"""Bounded same-session SH/SZ disclosure collection, retaining original rows."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path
import gzip, json, re, sys

ROOT=Path(__file__).resolve().parent
if ROOT.name=="scripts": ROOT=ROOT.parent
T="2026-12-24"
DATE=T.replace("-","")
START=datetime.now(timezone.utc).isoformat(timespec="seconds")
EM="https://datacenter-web.eastmoney.com/api/data/v1/get"
SSE="https://query.sse.com.cn"
SZ="https://www.szse.cn/api/report/ShowReport/data"
OUT="docs/research/low-dragon-20261224-lhb-raw.json.gz"
def call(url, referer):
    with urlopen(Request(url,headers={"User-Agent":"Mozilla/5.0","Referer":referer}),timeout=15) as r:
        return json.load(r)
def parallel(keys, fn, workers=10):
    ok,err={},{}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fs={pool.submit(fn,k):k for k in keys}
        for f in as_completed(fs):
            k=fs[f]
            try: ok[k]=f.result()
            except Exception as e: err[k]=f"{type(e).__name__}: {str(e)[:250]}"
    return ok,err
def east(kind, code=None):
    limit=200
    rows=[]
    urls=[]
    for page in range(1,9):
        filt=f"(TRADE_DATE='{T}')"+(f'(SECURITY_CODE="{code}")' if code else "")
        url=EM+"?"+urlencode({"reportName":kind,"columns":"ALL","filter":filt,
            "pageSize":limit,"pageNumber":page,"source":"WEB","client":"WEB"})
        obj=call(url,"https://data.eastmoney.com/")
        result=obj.get("result")
        if not obj.get("success") or not isinstance(result,dict): raise ValueError("invalid eastmoney payload "+str(obj)[:180])
        batch=result.get("data") or []
        if any(str(r.get("TRADE_DATE",""))[:10]!=T or (code and str(r.get("SECURITY_CODE"))!=code) for r in batch):
            raise ValueError("Eastmoney wrong date/code")
        rows+=batch
        urls.append(url)
        pages=int(result.get("pages") or 1)
        if page>=pages:
            if result.get("count") is not None and int(result["count"])!=len(rows):
                raise ValueError(f"incomplete Eastmoney pages {len(rows)}/{result['count']}")
            return {"urls":urls,"rows":rows,"page_count":page}
    raise ValueError("Eastmoney page cap exceeded")
def is_stock(c): return bool(re.fullmatch(r"(?:6\d{5}|00\d{4}|30\d{4})",c))
def east_all():
    top=east("RPT_DAILYBILLBOARD_DETAILS")
    codes=sorted({str(r.get("SECURITY_CODE","")) for r in top["rows"] if is_stock(str(r.get("SECURITY_CODE","")))})
    top["disclosed_total_all_exchanges"]=len(top["rows"])
    top["rows"]=[r for r in top["rows"] if is_stock(str(r.get("SECURITY_CODE","")))]
    sides,errors=parallel([(c,s) for c in codes for s in ("BUY","SELL")],
        lambda item: east("RPT_BILLBOARD_DAILYDETAILS"+item[1],item[0]),12)
    return {"main":top,"codes":codes,"sides":{f"{c}:{s}":v for (c,s),v in sides.items()},
        "errors":{f"{c}:{s}":v for (c,s),v in errors.items()}}
def szse_page(n):
    url=SZ+"?"+urlencode({"SHOWTYPE":"JSON","CATALOGID":"1842_xxpl","txtStart":T,"txtEnd":T,"tab1PAGENO":n})
    obj=call(url,"https://www.szse.cn/")
    if not isinstance(obj,list) or not obj: raise ValueError("missing SZSE response blocks")
    return {"url":url,"payload":obj}
def szse_all():
    p1=szse_page(1)
    blocks=p1["payload"]
    counts=[int(x["metadata"]["pagecount"]) for x in blocks if "pagecount" in x.get("metadata",{})]
    if not counts or not 1<=max(counts)<=25: raise ValueError("SZSE missing or invalid pagecount")
    pages,errors=parallel(range(2,max(counts)+1),szse_page,5)
    pages[1]=p1
    details={}
    bad_rows=[]
    for n,p in sorted(pages.items()):
        for block in p["payload"]:
            for row in block.get("data",[]):
                match=re.search(r"a-param=['\"]([^'\"]+)",str(row.get("bz","")))
                if match:
                    param=match[1].replace("&amp;","&")
                    if T in param: details[param]=row
                    else: bad_rows.append({"page":n,"param":param,"row":row})
    def detail(p):
        u=("https://www.szse.cn/api/report"+p if p.startswith("/ShowReport/data?")
           else SZ+"?SHOWTYPE=JSON&CATALOGID=1842_detal&"+p)
        x=call(u,"https://www.szse.cn/")
        if not isinstance(x,list) or not x or not any(b.get("data") for b in x): raise ValueError("empty SZSE detail")
        return {"url":u,"payload":x}
    responses,fails=parallel(sorted(details),detail,10)
    return {"expected_pages":max(counts),"pages":pages,"page_errors":errors,"bad_date_links":bad_rows,
        "detail_parameters":details,"details":responses,"detail_errors":fails}
def sse_call(k):
    url=(SSE+"/infodisplay/showTradePublicFile.do?isPagination=false&dateTx="+T if k=="main"
         else SSE+"/marketdata/tradedata/queryKCBTradeInfo.do?tradeDate="+DATE)
    try: return {"ok":True,"url":url,"payload":call(url,"https://www.sse.com.cn/")}
    except (OSError,ValueError) as e: return {"ok":False,"url":url,"error":f"{type(e).__name__}: {e}"}

def main():
    jobs={"eastmoney":east_all,"szse":szse_all,"sse_main":lambda:sse_call("main"),"sse_star":lambda:sse_call("star")}
    ok,err=parallel(jobs,lambda key:jobs[key](),4)
    raw={**ok,"run_started_at":START,"date":T,"top_level_errors":err}
    (ROOT/OUT).write_bytes(gzip.compress(json.dumps(raw,ensure_ascii=False,separators=(",",":")).encode(),mtime=0))
    em=ok.get("eastmoney",{}); sz=ok.get("szse",{})
    print(json.dumps({"events":len(em.get("main",{}).get("rows",[])),"sides":len(em.get("sides",{})),
        "errors":err,"side_errors":em.get("errors"),"szpages":len(sz.get("pages",{})),"szdetail":len(sz.get("details",{})),
        "bad_date":len(sz.get("bad_date_links",[])),"sse":{k:{x:v for x,v in s.items() if x!="payload"} for k,s in ok.items() if k.startswith("sse")}},ensure_ascii=False))
if __name__=="__main__": main()
