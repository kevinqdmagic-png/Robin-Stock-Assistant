"""Independent low-position screen and immutable-cohort mark-to-market."""
from datetime import date, datetime, timedelta
from statistics import mean, median
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import gzip,json,re
from ld24_collect import parallel,T,START

ROOT=Path(__file__).resolve().parent
if ROOT.name=="scripts": ROOT=ROOT.parent
BASE="docs/research/"
SNAP=BASE+"market-review-20261224-sina-full-compact.json.gz"
VOL=BASE+"volume-price-20261224-evidence.json.gz"
LEDGER="backend/data/low_position_samples.json"
DEC="2026-12-24"
CN=ZoneInfo("Asia/Shanghai")
AUD="https://www.cninfo.com.cn/new/hisAnnouncement/query"
CAL="https://big5.sse.com.cn/site/cht/www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml"
BAO="backend/data/market_source_status/baostock-2026-12-24.json"
LP="low-position-20261224-close-v1"
DT="dragon-tiger-20261224-close-v1"
LPE=BASE+"low-position-20261224-evidence.json.gz"
DTE=BASE+"dragon-tiger-20261224-evidence.json.gz"
RISK=re.compile("风险|增减持|减持|异常波动|解禁|质押|诉讼|仲裁|处罚|立案|停牌|终止|担保|关联交易")
def get(rel):
    p=ROOT/rel
    if p.exists() and p.suffix==".gz": return json.loads(gzip.decompress(p.read_bytes()))
    if p.exists(): return json.loads(p.read_text())
    return json.loads(gzip.decompress(Path(str(p)+".gz").read_bytes()))
def write(rel,obj):
    p=ROOT/rel
    raw=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode()
    if p.suffix==".gz": p.write_bytes(gzip.compress(raw,mtime=0))
    else: p.write_bytes(raw+b"\n")
def fmt(x,n=2): return "缺" if x is None else f"{x:.{n}f}"
def stamp(): return datetime.now(CN).isoformat(timespec="seconds")
def header(d,s): return f"研究交易日：{d}｜发布时间：北京时间 {s[:16].replace('T',' ')}（UTC+8）"
def code(x): return x["code"].split(".")[-1]
def snapshot():
    snap=get(SNAP)
    assert snap["trade_date"]==T
    cur={code(x):x for x in (dict(zip(snap["fields"],v)) for v in snap["rows"])}
    assert len(cur)==snap["coverage"]["verified"]
    return snap,cur
def ann(x):
    c,n=x["code"],x["name"]
    data=urlencode({"pageNum":1,"pageSize":50,"column":"sse" if c[0]=="6" else "szse",
        "tabName":"fulltext","stock":"","searchkey":n,"seDate":"2026-11-24~2026-12-24"}).encode()
    req=Request(AUD,data=data,headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
    with urlopen(req,timeout=10) as r: x=json.load(r)
    if not isinstance(x,dict) or "announcements" not in x: raise ValueError("unexpected CNInfo response")
    rows=[i for i in x["announcements"] or [] if str(i.get("secCode"))==c]
    return {"matched":len(rows),"flags":[{"title":re.sub("<[^>]+>","",a["announcementTitle"]),
        "url":"https://static.cninfo.com.cn/"+a["adjunctUrl"]} for a in rows if a.get("adjunctUrl") and RISK.search(a.get("announcementTitle",""))]}
def risk(c,good,err):
    if c in err: return "巨潮公告查询失败，详情未核。"
    flags=good.get(c,{}).get("flags",[])
    return ("公告标题提示："+ "；".join(v["title"] for v in flags[:2])+"；未据标题判断正文。" if flags
            else "限定窗口公告标题未命中风险关键词，不代表无风险。")
def trading(a,b):
    closures={"2026-09-25",*(f"2026-10-{i:02d}" for i in range(1,8))}
    start=date.fromisoformat(a); days=(date.fromisoformat(b)-start).days
    return [d.isoformat() for d in (start+timedelta(days=i) for i in range(1,days+1)) if d.weekday()<5 and d.isoformat() not in closures]
def price_archives(cur):
    paths={}; data={T:cur}
    for folder in ("sina_daily_full","baostock"):
        for p in sorted((ROOT/"backend/data"/folder).glob("2026-*.json*")):
            d=p.name[:10]
            if d in data and (d==T or folder=="sina_daily_full"): continue
            if not "2026-09-23"<=d<T: continue
            rel=str(p.relative_to(ROOT)); doc=get(rel)
            if doc.get("trade_date")!=d or not doc.get("rows"): continue
            data[d]={code(x):x for x in doc["rows"]}; paths[d]=rel
    return data,paths
def prior_cohorts():
    rows={}; sources=[LEDGER]
    for a in get(LEDGER)["items"]:
        rows[(a["date"],a["code"])]=dict(id=a["id"],code=a["code"],name=a["name"],date=a["date"],
          anchor=a["day0_close"],invalid=a.get("invalid_close_below"),model=a.get("primary_model"),
          original_verified=a.get("original_snapshot_verified"),eligible=a.get("eligible_for_model_statistics"))
    paths=sorted((ROOT/BASE).glob("low-position-*-samples.json.gz"))+sorted((ROOT/BASE).glob("low-dragon-*-samples.json.gz"))
    for p in paths:
        z=get(str(p.relative_to(ROOT))); day=z.get("market_date")
        if not day or day>=T: continue
        added=False
        for a in z.get("low_position_samples",[]):
            c=a.get("code"); anchor=a.get("close")
            if not c or not anchor or (day,c) in rows: continue
            added=True; rows[(day,c)]=dict(id=f"low-position-{day.replace('-','')}-{c}-v1",code=c,name=a["name"],date=day,
                anchor=anchor,invalid=a.get("low"),model=a.get("model"),original_verified=True,eligible=True)
        if added: sources.append(str(p.relative_to(ROOT)))
    return list(rows.values()),sources
def prior_track(cur):
    archives,paths=price_archives(cur); cohorts,source=prior_cohorts()
    tracking=[]
    for a in cohorts:
        d,c,anchor=a["date"],a["code"],a["anchor"]; days=trading(d,T); invalid=a["invalid"]
        available={k:archives[k][c] for k in days if k in archives and c in archives[k]}
        point=available.get(T)
        natural=[]
        for n in (1,3,5,10,15,20,30):
            target=(date.fromisoformat(d)+timedelta(days=n)).isoformat()
            back=max([d]+[z for z in days if z<=target])
            q=(available.get(back) or {}) if back!=d else {"close":anchor}
            observed=target<=T and q.get("close") is not None
            natural.append({"day":n,"target":target,"quote_date":back if target<=T else None,
                "close_change_pct":(q["close"]/anchor-1)*100 if observed else None,
                "status":"observed" if observed else "not_matured" if target>T else "missing"})
        session=[]
        for n in (5,10,20,30):
            target=days[n-1] if len(days)>=n else None
            q=available.get(target)
            session.append({"session":n,"date":target,"close_change_pct":(q["close"]/anchor-1)*100 if q else None,
              "status":"observed" if q else "missing" if target else "not_matured"})
        fail=next((k for k in days if k in available and invalid is not None and available[k]["close"]<invalid),None)
        first_missing=next((day for day in days if day not in available),None)
        complete=bool(days) and not first_missing
        close_values=[anchor]+[available[k]["close"] for k in days if k in available]
        peak=anchor; dd=0
        for value in close_values:
            peak=max(peak,value); dd=min(dd,(value/peak-1)*100)
        n30=natural[-1]; mature_cut=n30["quote_date"]
        mature_path=[k for k in days if mature_cut and k<=mature_cut]
        mature_fail=next((k for k in mature_path if k in available and invalid is not None and available[k]["close"]<invalid),None)
        mature_dd=0; mature_peak=anchor
        for k in mature_path:
            if k in available:
                v=available[k]["close"]; mature_peak=max(mature_peak,v); mature_dd=min(mature_dd,(v/mature_peak-1)*100)
        tracking.append({**a,"as_of":T,"calendar_age":(date.fromisoformat(T)-date.fromisoformat(d)).days,
            "trading_age":len(days),"current_ohlcv":{k:point.get(k) for k in ("open","high","low","close","volume")} if point else None,
            "current_close_change_pct":(point["close"]/anchor-1)*100 if point else None,
            "natural":natural,"sessions":session,"path_full":complete,"missing_dates":[k for k in days if k not in available],
            "first_observed_invalidation":fail,"invalidation_first_date_confirmed":bool(fail and (not first_missing or fail<first_missing)),
            "path_mfe_pct":(max(available[k]["high"] for k in days)/anchor-1)*100 if complete else None,
            "path_mae_pct":(min(available[k]["low"] for k in days)/anchor-1)*100 if complete else None,
            "path_drawdown_pct":dd if complete else None,
            "mature30_path_complete":bool(mature_cut and all(k in available for k in mature_path)),
            "mature30_first_observed_invalidation":mature_fail,
            "mature30_drawdown_pct":mature_dd if mature_cut and all(k in available for k in mature_path) else None,
            "mature30_failure_attribution":"close_broke_original_threshold" if mature_fail else
                "negative_price_change_without_observed_break" if n30["close_change_pct"] is not None and n30["close_change_pct"]<0 else
                "no_negative_or_invalidation_evidence" if n30["close_change_pct"] is not None else "not_determined",
            "actual_fill":None,"net_return":None})
    return tracking,source,paths

def low_compute():
    snap,cur=snapshot(); v=get(VOL); metrics=v["metrics"]
    screened=[]; candidates=[]
    for m in metrics:
        pos,rv,clv=m.get("position120"),m.get("rvol20"),m.get("clv")
        reasons=[]
        if pos is None or pos>.5: reasons.append("120日位置不合格或缺")
        if rv is None or rv<1.2: reasons.append("RV20不足或缺")
        if clv is None or clv<.55: reasons.append("CLV不足或缺")
        if not .5<=m["pct"]<=10.5: reasons.append("日涨幅不在冻结区间")
        if "ST" in m["name"].upper() or m["name"].startswith(("N","C","U","退","XD","XR","DR")): reasons.append("风险标记或除权日")
        checks={"low_volume_start_proxy":bool(pos is not None and pos<=.5 and rv is not None and rv>=1.2),
          "platform_break":bool(m.get("breakout20")),"daily_disagreement_proxy":"日线分歧转强代理" in m["tags"],
          "pullback_proxy":m.get("daily_retest_proxy"),"catalyst_confirmed":None,"first_major_uptrend_disagreement_confirmed":None}
        model="低位放量突破" if m["breakout20"] else "低位分歧承接" if m["low"]<m["open"] and (clv or 0)>=.72 else "低位首次放量观察"
        row={**m,"screen_fail":reasons,"model_checks":checks,"model":model}
        if not reasons:
            row["score"]=(.5-pos)*2+min(rv,6)/6+clv+min(max(m["pct"],0),10)/20
            candidates.append(row)
        screened.append(row)
    candidates.sort(key=lambda x:(x["score"],x["amount_yuan"]),reverse=True)
    selected=candidates[:5]
    chosen={x["code"]:x for x in selected}
    ag,ae=parallel(chosen,lambda c:ann(chosen[c]),5)
    track,origins,paths=prior_track(cur)
    complete=len(metrics)==120 and all(x.get("current_ohlcv") for x in track)
    result={"date":T,"coverage":snap["coverage"],"broad_seed":v.get("keys",v.get("broad_codes",[])),"source_status":{"sina":snap["coverage"],"baostock":get(BAO)},
      "screened":screened,"new_samples":selected,"all_pass_codes":[x["code"] for x in candidates],
      "old_tracking":track,"origin_paths":origins,"archive_paths":paths,
      "announcement_audit":{"ok":ag,"errors":ae,"scope":"title flags only"},"status":"completed" if complete else "partial",
      "amount_unit":"yuan","volume_unit":"shares","rule":"latest archived low-position thresholds; corporate action controls separate"}
    write(LPE,result)
    print("LOW",len(metrics),len(track),len(selected),result["status"],[(x["code"],x["name"]) for x in selected],flush=True)
    return result

if __name__=="__main__": low_compute()
