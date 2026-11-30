#!/usr/bin/env python3
import gzip, json, requests
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; T="2026-11-30"
URL="https://datacenter-web.eastmoney.com/api/data/v1/get"
H={"User-Agent":"Mozilla/5.0","Referer":"https://data.eastmoney.com/"}
def get(params):
 r=requests.get(URL,params=params,headers=H,timeout=20); r.raise_for_status(); x=r.json()
 if not x.get("success"): raise ValueError(str(x)[:300])
 return {"url":r.url,"rows":x.get("result",{}).get("data",[]) or []}
main=get({"reportName":"RPT_DAILYBILLBOARD_DETAILS","columns":"ALL","filter":f"(TRADE_DATE='{T}')","pageSize":500,"pageNumber":1,"source":"WEB","client":"WEB"})
seats={}
for code in sorted({str(x.get("SECURITY_CODE")) for x in main["rows"] if str(x.get("SECURITY_CODE","")).startswith(("0","3","6"))}):
 seats[code]={}
 for side in ("BUY","SELL"):
  seats[code][side]=get({"reportName":"RPT_BILLBOARD_DAILYDETAILS"+side,"columns":"ALL","filter":f"(TRADE_DATE='{T}')(SECURITY_CODE=\"{code}\")","pageSize":100,"pageNumber":1,"source":"WEB","client":"WEB"})
out={"date":T,"retrieved_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"provider":"Eastmoney public copy","main_list":main,"seat_queries":seats}
p=ROOT/f"docs/research/{T.replace('-','')}-lhb-public-copy.json.gz"
with gzip.open(p,"wt",encoding="utf-8") as f: json.dump(out,f,ensure_ascii=False)
print(json.dumps({"events":len(main["rows"]),"codes":len(seats),"path":str(p.relative_to(ROOT))},ensure_ascii=False))
