#!/usr/bin/env python3
from datetime import datetime, timezone
import json, re, urllib.parse, urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
AUDIT=ROOT/"docs/research/market-review-20261223-announcement-audit.json"
REPORT=ROOT/"docs/research/market-review-20261223-close-v1.md"
VALID=ROOT/"docs/research/market-review-20261222-scenario-validation-20261223-v1.md"
BUNDLE=ROOT/"research_backfills/linked-market-review-20261223-v1.json"
EVIDENCE=ROOT/"docs/research/market-review-20261223-evidence.json"
RISK=re.compile("风险|异常波动|减持|解禁|质押|诉讼|仲裁|处罚|立案|停牌|破产|担保|关联交易|亏损|终止")
stocks={"603650":"彤程新材","002490":"山东墨龙"}
items={}
for code,name in stocks.items():
    form={"pageNum":1,"pageSize":50,"column":"sse" if code.startswith("6") else "szse","tabName":"fulltext","stock":"","searchkey":name,"seDate":"2026-11-23~2026-12-23","isHLtitle":"true"}
    req=urllib.request.Request("https://www.cninfo.com.cn/new/hisAnnouncement/query",data=urllib.parse.urlencode(form).encode(),headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
    try:
        with urllib.request.urlopen(req,timeout=20) as r: payload=json.loads(r.read().decode())
        rows=[x for x in (payload.get("announcements") or []) if str(x.get("secCode"))==code]
        flags=[]
        for x in rows:
            title=re.sub("<[^>]+>","",x.get("announcementTitle") or "")
            if RISK.search(title): flags.append({"title":title,"url":"https://static.cninfo.com.cn/"+(x.get("adjunctUrl") or "")})
        items[code]={"name":name,"ok":True,"count":len(rows),"flags":flags[:8]}
    except Exception as e:
        items[code]={"name":name,"ok":False,"error":f"{type(e).__name__}:{e}","flags":[]}
audit={"retrieved_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"source":"https://www.cninfo.com.cn/new/hisAnnouncement/query","query_window":"2026-11-23~2026-12-23","items":items,"limitations":["精确代码限定窗口；标题仅作风险筛查，不将未读PDF正文写成事实。"]}
AUDIT.write_text(json.dumps(audit,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
lines=[]
for code,x in items.items():
    if not x["ok"]: lines.append(f"- {x['name']}（{code}）：巨潮精确代码查询失败 `{x['error']}`，公告风险保持未核。")
    elif x["flags"]: lines.append(f"- {x['name']}（{code}）：限定窗口检出标题风险标记："+"；".join(z["title"] for z in x["flags"])+"。标题只作警示，PDF正文未逐份展开。")
    else: lines.append(f"- {x['name']}（{code}）：巨潮精确代码限定窗口返回{x['count']}条，本轮标题风险词未命中；不等于不存在其他风险或后续公告。")
body=REPORT.read_text(encoding="utf-8")
body=body.replace("- 本轮未逐份读取观察股公告PDF，因此不扩写公司重大事实；标题或题材标签不能消除减持、诉讼、业绩和监管风险。","\n".join(lines))
REPORT.write_text(body,encoding="utf-8")
v=VALID.read_text(encoding="utf-8").replace("国光电器、汇源通信","太极股份、模塑科技")
VALID.write_text(v,encoding="utf-8")
e=json.load(open(EVIDENCE,encoding="utf-8")); e["announcement_audit"]={"path":str(AUDIT.relative_to(ROOT)),**audit}; json.dump(e,open(EVIDENCE,"w",encoding="utf-8"),ensure_ascii=False,indent=2)
b=json.load(open(BUNDLE,encoding="utf-8"))
for x in b["research"]:
    if x["id"]=="market-review-20261223-close-v1": x["body"]=body; x["sources"].append(str(AUDIT.relative_to(ROOT))); x["title"]="2026-12-23沪深收盘市场复盘｜全市场宽度、情绪与板块强弱"
    elif x["id"]=="market-review-20261222-scenario-validation-20261223-v1": x["body"]=v; x["title"]="2026-12-22情景与观察截至12月23日验证"
for x in b["task_runs"]:
    x.setdefault("sources",[]).append(str(AUDIT.relative_to(ROOT)))
json.dump(b,open(BUNDLE,"w",encoding="utf-8"),ensure_ascii=False,indent=2)
print(json.dumps({"items":items},ensure_ascii=False))
