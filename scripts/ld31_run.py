"""Dec 31 adapter for the immutable low-position and LHB study methods."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen
import argparse,json,re
import ld24_collect as collector
import ld24_low as low
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from lhb_official import main_category_url, parse_main_categories

T,D,EXIT="2026-12-31","2027-01-04","2027-01-05"
S=T.replace("-","")
START=datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
B=low.BASE
collector.T=low.T=low.DEC=T
collector.DATE=S
collector.START=low.START=START
collector.OUT=B+f"low-dragon-{S}-lhb-raw.json.gz"
low.SNAP=B+f"market-review-{S}-sina-full-compact.json.gz"
low.VOL=B+f"volume-price-{S}-evidence.json.gz"
low.LP=f"low-position-{S}-close-v1"
low.DT=f"dragon-tiger-{S}-close-v1"
low.LPE=B+f"low-position-{S}-evidence.json.gz"
low.DTE=B+f"dragon-tiger-{S}-evidence.json.gz"
low.CAL="https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
low.BAO=f"backend/data/market_source_status/sina-{T}.json"

def announce(x):
    c=x["code"]
    form={"pageNum":1,"pageSize":50,"column":"sse" if c.startswith("6") else "szse",
          "tabName":"fulltext","stock":"","searchkey":x["name"],"seDate":"2026-12-01~2026-12-31"}
    req=Request(low.AUD,data=urlencode(form).encode(),headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
    with urlopen(req,timeout=10) as r:
        doc=json.load(r)
    if "announcements" not in doc:
        raise ValueError("unexpected CNInfo response")
    rows=[a for a in doc["announcements"] or [] if str(a.get("secCode"))==c]
    return {"matched":len(rows),"flags":[{"title":re.sub("<[^>]+>","",a["announcementTitle"]),
            "url":"https://static.cninfo.com.cn/"+a["adjunctUrl"]} for a in rows if a.get("adjunctUrl") and low.RISK.search(a.get("announcementTitle",""))]}

low.ann=announce
read_cohorts=low.prior_cohorts
def cohorts():
    rows,sources=read_cohorts()
    key={(x["date"],x["code"]) for x in rows}
    for day in ("2026-12-24","2026-12-25","2026-12-28","2026-12-29","2026-12-30"):
        p=B+"low-position-"+day.replace("-","")+"-evidence.json.gz"
        if not (low.ROOT/p).exists():
            continue
        sources.append(p)
        for a in low.get(p)["new_samples"]:
            if (day,a["code"]) not in key:
                rows.append(dict(id=f"low-position-{day.replace('-','')}-{a['code']}-v1",date=day,code=a["code"],name=a["name"],
                                 anchor=a["close"],invalid=a["low"],model=a["model"],original_verified=True,eligible=True))
                key.add((day,a["code"]))
    return rows,sources
low.prior_cohorts=cohorts

def run_low():
    result=low.low_compute()
    result["source_status"]["sina_archive"]=result["source_status"].pop("baostock")
    result["source_status"]["baostock"]={"same_date_archive":(low.ROOT/f"backend/data/baostock/{T}.json").exists(),"login_attempts":0}
    result["confirmed_sector_event"]={
        "date_local":"2026-12-30","source":"https://www.whitehouse.gov/fact-sheets/2026/12/fact-sheet-president-donald-j-trump-addresses-national-security-risks-by-protecting-the-american-copper-refining-industry/",
        "topic":"refined copper tariff","effective_date":"2027-01-01","tariff_pct":15,
        "company_causation_established":False}
    low.write(low.LPE,result)

def run_dragon(result):
    raw=low.get(result) if not Path(result).is_absolute() else json.loads(__import__("gzip").decompress(Path(result).read_bytes()))
    if not raw.get("sse_main",{}).get("ok"):
        raw["sse_main_attempts"]=[raw.get("sse_main",{})]
        for url in (
            "https://query.sse.com.cn/infodisplay/showTradePublicFile.do?dateTx="+T,
            "https://query.sse.com.cn/infodisplay/showTradePublicFile.do?isPagination=false&dateTx="+T,
        ):
            try:
                doc=collector.call(url,"https://www.sse.com.cn/")
                if doc.get("dateTx")!=T or not doc.get("fileContents"):
                    raise ValueError("missing or stale SSE main payload")
                raw["sse_main"]={"ok":True,"url":url,"payload":doc}
                break
            except (OSError, ValueError, AttributeError) as exc:
                raw["sse_main_attempts"].append({"ok":False,"url":url,"error":f"{type(exc).__name__}: {exc}"})
    em=raw.get("eastmoney",{})
    if em.get("errors"):
        pairs=[k.split(":") for k in em["errors"]]
        fixed,errors=collector.parallel([tuple(x) for x in pairs],lambda a:collector.east("RPT_BILLBOARD_DAILYDETAILS"+a[1],a[0]),4)
        em["first_attempt_errors"]=em["errors"]
        em["errors"]={":".join(k):v for k,v in errors.items()}
        em["sides"].update({":".join(k):v for k,v in fixed.items()})
    low.write(collector.OUT,raw)
    import ld24_dragon as dragon
    p=B+f"dragon-tiger-{S}-sse-category.json.gz"
    codes=sorted({a["SECURITY_CODE"] for a in em.get("main",{}).get("rows",[])
                 if re.fullmatch(r"60\d{4}", a["SECURITY_CODE"]) and dragon.period(a["EXPLANATION"])=="严重异常分类"})
    def case(pair):
        c,k=pair
        url=main_category_url(T,c,k)
        payload=collector.call(url,"https://www.sse.com.cn/")
        return {"url":url,"data":parse_main_categories(payload,T,c),"raw":payload}
    if (low.ROOT/p).exists():
        category=low.get(p)
    else:
        ok, errors=collector.parallel([(c,k) for c in codes for k in ("Z3","Z4","Z5","Z6","Z7","Z8")],case,6)
        category={"ok":{":".join(k):v for k,v in ok.items()},"errors":{":".join(k):v for k,v in errors.items()}}
        low.write(p,category)
    desired={}
    for a in em.get("main",{}).get("rows",[]):
        c=a["SECURITY_CODE"]; why=a["EXPLANATION"]
        if c in codes:
            ref="Z6" if "10个交易日" in why and "跌幅" in why else "Z8" if "30个交易日" in why and "跌幅" in why else None
            if ref and f"{c}:{ref}" not in category["ok"]:
                desired[f"{c}:{ref}"]=(c,ref)
    for k,(c,ref) in desired.items():
        original=main_category_url(T,c,ref)
        attempt=[]
        for url in (original,original+"&isPagination=false",original+"&pageHelp.pageSize=10&pageHelp.pageNo=1"):
            try:
                obj=collector.call(url,"https://www.sse.com.cn/")
                data=parse_main_categories(obj,T,c)
                if not data or any(v["ref_type"]!=ref or v["end_date"]!=S for v in data):
                    raise ValueError("wrong severe type or end date")
                category["ok"][k]={"url":url,"raw":obj,"data":data}
                attempt.append({"url":url,"ok":True})
                category["errors"].pop(k,None)
                break
            except (OSError,KeyError,ValueError,TypeError) as exc:
                attempt.append({"url":url,"error":f"{type(exc).__name__}: {exc}"})
        category.setdefault("targeted_retries",{})[k]=attempt
    if desired:
        low.write(p,category)
    extra=[r for a in category["ok"].values() for r in a["data"]]
    if extra and any(r.get("end_date")!=S for r in extra):
        raise ValueError("special disclosure date/code mismatch")
    dragon.derive(extra)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("mode",choices=["collect","low","dragon"])
    ap.add_argument("--raw",default=collector.OUT)
    a=ap.parse_args()
    if a.mode=="collect": collector.main()
    elif a.mode=="low": run_low()
    else: run_dragon(a.raw)
