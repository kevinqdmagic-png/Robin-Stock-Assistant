"""Reconcile ordinary unified seat rows and keep separate institutional classifications."""
from collections import Counter,defaultdict
from pathlib import Path
from statistics import mean,median
from urllib.parse import parse_qs
import re,sys,hashlib
from ld24_low import *
from ld24_collect import OUT,EM
sys.path.insert(0,str(ROOT/"backend"))
from lhb_official import broker_seat_union,parse_star
import publish_volume_price_20261104 as vp_source
from vp24_study import industry

def number(x): return float(str(x or 0).replace(",","").replace("元","").strip())
def main_seats(payload):
    native_date=date.fromisoformat(T)
    display=f"交易日期:{native_date.year}年{native_date.month}月{native_date.day}日"
    if payload.get("dateTx")!=T or display not in "".join(payload.get("fileContents",[])):
        raise ValueError("SSE main T not verified")
    out=[]; code0=None; side=None; current=None; heading=None
    for ln in payload["fileContents"]:
        z=ln.strip()
        if re.match(r"^[一二三四五六七八九十]+、",z):
            heading=z; current=None; side=None
        a=re.search(r"证券代码:\s*(\d{6})",z)
        if a:
            code0=a[1]; current={"code":code0,"heading":heading,"buy":[],"sell":[]}
            if code0.startswith("60"): out.append(current)
            side=None
        if z.startswith("买入营业部名称"): side="buy"
        if z.startswith("卖出营业部名称"): side="sell"
        if current and side:
            m=re.match(r"^\(\d+\)\s+(.+?)\s+([\d,.]+)$",z)
            # A following REIT summary can look like a numbered seat line,
            # but it contains a security code and a percent move, not a seat.
            if m and not re.match(r"\d{6}\s+.+%",m[1]):
                current[side].append({"name":m[1],"amount_yuan":number(m[2])})
    return [x for x in out if x["buy"] and x["sell"]]

def sz_seats(doc):
    result=[]; bad=[]
    for key,v in doc["details"].items():
        c=parse_qs(key.split("?",1)[-1]).get("ZQDM",[None])[0]
        payload=v["payload"]
        info=next((r for s in payload for r in s.get("data",[]) if "dqrq" in r),{})
        if info.get("dqrq")!=T or not c or c not in info.get("zqjc",""):
            bad.append(key); continue
        ordinary={"code":c,"heading":info.get("plyy"),"period":info.get("ycqj"),"buy":[],"sell":[],
                  "detail_url":v["url"]}
        cats=[]
        for block in payload:
            for r in block.get("data",[]):
                if "tzzlb" in r and "ljmrje" in r and "ljmcje" in r:
                    cats.append({"name":r["tzzlb"],"buy_yuan":number(r["ljmrje"]),"sell_yuan":number(r["ljmcje"]),
                        "buy_pct":number(r.get("mrzb")),"sell_pct":number(r.get("mczb"))})
                    continue
                if "mrje" not in r or "mcje" not in r: continue
                label=str(r.get("mmlb",""))
                seat={"name":r.get("zsmc"),"buy_yuan":number(r["mrje"]),"sell_yuan":number(r["mcje"]),"label":label}
                if label.startswith("买"): ordinary["buy"].append({**seat,"amount_yuan":seat["buy_yuan"]})
                elif label.startswith("卖"): ordinary["sell"].append({**seat,"amount_yuan":seat["sell_yuan"]})
                else: cats.append(seat)
        if ordinary["buy"] and ordinary["sell"]: ordinary["kind"]="broker_seats"
        elif cats: ordinary.update(kind="investor_categories",categories=cats)
        elif "严重异常" in str(info.get("plyy","")):
            ordinary.update(kind="classification_header_only",categories=[])
        else: bad.append(key); continue
        result.append(ordinary)
    return result,bad
def side_amounts(rows,field):
    return sorted([number(r[field]) for r in rows],reverse=True)
def fits(a,b,tol):
    return len(a)==len(b) and len(a)>0 and all(abs(x-y)<=tol for x,y in zip(a,b))
def period(reason):
    if "严重异常" in reason or re.search(r"(?:10|30)个交易日",reason): return "严重异常分类"
    if any(t in reason for t in ("连续","三个交易日","异常期间")): return "多日"
    return "单日"

def reason_kind(v):
    v=str(v or "")
    for key,patterns in (("换手",("换手",)),("振幅",("振幅",)),("无涨跌幅",("无价格涨跌幅","无涨跌幅")),
        ("涨",("涨幅",)),("跌",("跌幅",))):
        if any(s in v for s in patterns): return key
    return None

def derive(extra_official=()):
    raw=get(OUT); snap,cur=snapshot(); vp=get(VOL)
    vmetrics={m["code"]:m for m in vp["metrics"]}; minute={m["code"]:m for m in vp["deep"]}
    em=raw.get("eastmoney",{}); source_err=dict(raw.get("top_level_errors",{}))
    official=defaultdict(list)
    for r in extra_official:
        official[r["code"]].append({**r,"exchange_source":"sse_main_severe"})
    for key,fn in (("sse_main",lambda:main_seats(raw["sse_main"]["payload"])),
        ("sse_star",lambda:parse_star(raw["sse_star"]["payload"],T)),
        ("szse",lambda:sz_seats(raw["szse"]))):
        try:
            if key.startswith("sse") and not raw[key]["ok"]: raise ValueError(raw[key]["error"])
            result=fn()
            if key=="szse":
                result,bad=result
                if bad: source_err["sz_detail_validation"]=bad
            if not result: raise ValueError("empty or no verified official row")
            for r in result: official[r["code"]].append({**r,"exchange_source":key})
        except (KeyError,ValueError) as err: source_err[key]=str(err)
    events=[]; seen=set(); current_profile=defaultdict(lambda:{"buy_events":0,"sell_events":0})
    for a in em.get("main",{}).get("rows",[]):
        code0=a["SECURITY_CODE"]; tid=str(a["TRADE_ID"]); reason=a["EXPLANATION"]; p=period(reason)
        sides={side:[r for r in em["sides"].get(f"{code0}:{side}",{}).get("rows",[]) if str(r.get("TRADE_ID"))==tid]
               for side in ("BUY","SELL")}
        node={"code":code0,"name":a["SECURITY_NAME_ABBR"],"trade_id":tid,"reason":reason,
            "period":p,"sides":{s:len(r) for s,r in sides.items()},"change_pct":a["CHANGE_RATE"],
            "turnover_pct":a["TURNOVERRATE"],"close":a["CLOSE_PRICE"]}
        q=cur.get(code0); m=vmetrics.get(code0,{}); path=minute.get(code0,{})
        node["price_ohlcv"]=q
        if m: node["volume_price"]={k:m.get(k) for k in ("industry","rvol20","position120","clv","tags")}
        if path: node["minute_result"]=path.get("minute_result")
        matches=[]; classifications=[]
        for o in official[code0]:
            if o.get("kind") in ("investor_categories","classification_header_only"):
                classifications.append(o);continue
            if p=="严重异常分类": continue
            if o["exchange_source"]=="szse":
                days=re.findall(r"\d{4}-\d{2}-\d{2}",str(o.get("period") or ""))
                if days:
                    if days[-1]!=T or ((p=="单日")!=(days[0]==days[-1])): continue
                elif p!="单日" or o.get("period") not in ("无","",None): continue
                if reason_kind(o.get("heading"))!=reason_kind(reason): continue
            elif o["exchange_source"]=="sse_star":
                if (p=="单日")!=(o.get("start_date")==o.get("end_date")): continue
            elif o["exchange_source"]=="sse_main":
                if (p=="单日")!=(period(o.get("heading") or "")=="单日"): continue
            tol=50.01 if o["exchange_source"]=="sse_star" else 1.01 if o["exchange_source"]=="szse" else .011
            bb=sorted([r["amount_yuan"] for r in o["buy"]],reverse=True)
            ss=sorted([r["amount_yuan"] for r in o["sell"]],reverse=True)
            if fits(side_amounts(sides["BUY"],"BUY"),bb,tol) and fits(side_amounts(sides["SELL"],"SELL"),ss,tol):
                matches.append({"source":o["exchange_source"],"heading":o.get("heading",o.get("ref_type")),
                    "period":o.get("period",[o.get("start_date"),o.get("end_date")]),"per_seat_tolerance_yuan":tol})
        node["official_amount_matches"]=matches
        node["official_classifications"]=classifications if p=="严重异常分类" else []
        if q: node["close_exact"]=abs(q["close"]-node["close"])<.011
        if p!="严重异常分类":
            try:
                sums=broker_seat_union(sides["BUY"],sides["SELL"],tid)
                lines=list(sides["BUY"]); overlap=Counter((r["OPERATEDEPT_NAME"],number(r["BUY"]),number(r["SELL"])) for r in lines)
                for r in sides["SELL"]:
                    k=r["OPERATEDEPT_NAME"],number(r["BUY"]),number(r["SELL"])
                    if overlap[k]: overlap[k]-=1
                    else: lines.append(r)
                sig=tuple(sorted((r["OPERATEDEPT_NAME"],number(r["BUY"]),number(r["SELL"])) for r in lines))
                known_intervals={str(r["period"]) for r in matches if r.get("period") not in ([None,None],None)}
                group=(code0,p,tuple(sorted(known_intervals)) if p!="单日" else (T,),sig)
                duplicate=(group in seen) if p=="单日" or known_intervals else None
                if duplicate is not None: seen.add(group)
                node.update(seat=sums,duplicate=duplicate,seat_rows=lines,signature=hashlib.sha256(repr(sig).encode()).hexdigest()[:16],
                    buy_concentration=max(number(r["BUY"]) for r in lines)/sums["buy"] if sums["buy"]>0 else None,
                    sell_concentration=max(number(r["SELL"]) for r in lines)/sums["sell"] if sums["sell"]>0 else None)
                if duplicate is False:
                    for key,list0 in sides.items():
                        for name in {r["OPERATEDEPT_NAME"] for r in list0}:
                            current_profile[name][key.lower()+"_events"]+=1
            except ValueError as exc:
                node["seat_error"]=str(exc)
        else:
            node["seat"]=None
        events.append(node)
    # Keep the established relative rank but only display ordinary single-day
    # events with an independent exchange amount match and usable T prices.
    eligible=[]; ranks={}
    for x in events:
        if x["period"]!="单日" or x.get("duplicate") or not x.get("seat") or not x.get("close_exact") or not x["official_amount_matches"]: continue
        if "ST" in x["name"].upper() or x["name"].startswith(("N","C","U","退")) or x["change_pct"]<0 or x["seat"]["net"]<=0: continue
        s=x["seat"]; x["score"]=s["net"]/1e8+max(s["institution_net"],0)/2e8+max(s["connect_net"],0)/2e8-max(x["turnover_pct"]-25,0)/20
        eligible.append(x)
    for x in sorted(eligible,key=lambda z:(z["score"],z["code"]),reverse=True):
        if x["code"] not in ranks: ranks[x["code"]]=x
    chosen=list(ranks.values())[:5]
    vp_source.T=T
    missing_position={x["code"]:x for x in chosen if not x.get("volume_price")}
    def candidate_history(c):
        h=vp_source.fetch_history(c,1)
        q=cur[c]
        if any(abs(q[k]-h["bars"][-1][k])>.011 for k in ("open","high","low","close")):
            raise ValueError("candidate history T OHLC mismatch")
        return h
    chist,cherr=parallel(missing_position,candidate_history,5)
    cin,cierr=parallel(missing_position,industry,5)
    for c,h in chist.items():
        x=missing_position[c]; data=vp_source.metrics(h,cur[c])
        x["volume_price"]={k:data[k] for k in ("rvol20","position120","clv","tags")}
        if len(h["bars"])<120: x["volume_price"]["position120"]=None
        x["volume_price"]["industry"]=cin.get(c)
    ann_by={x["code"]:x for x in chosen}; ag,ae=parallel(ann_by,lambda c:ann(ann_by[c]),5)
    ordinary=[x for x in events if x["period"]!="严重异常分类"]
    sz=raw.get("szse",{})
    summary={"event_count":len(events),"raw_list_total":em.get("main",{}).get("disclosed_total_all_exchanges"),
        "side_requests":2*len(em.get("codes",[])),"sides_obtained":len(em.get("sides",{})),
        "side_first_attempt_errors":em.get("first_attempt_errors",{}),"side_remaining_errors":em.get("errors",{}),
        "ordinary_with_two_sides":sum(bool(x.get("seat")) for x in ordinary),"ordinary":len(ordinary),
        "amount_match":sum(bool(x["official_amount_matches"]) for x in ordinary),
        "sse_main_parsed":sum(o["exchange_source"]=="sse_main" for group in official.values() for o in group),
        "sse_star_parsed":sum(o["exchange_source"]=="sse_star" for group in official.values() for o in group),
        "classification_rows":sum(o.get("kind")=="investor_categories" for group in official.values() for o in group),
        "official_errors":source_err,"szse_pages":[len(sz.get("pages",{})),sz.get("expected_pages")],
        "szse_details":[len(sz.get("details",{})),len(sz.get("detail_parameters",{}))],
        "szse_page_errors":sz.get("page_errors",{}),"szse_detail_errors":sz.get("detail_errors",{})}
    complete=bool(ordinary and summary["ordinary_with_two_sides"]==summary["ordinary"]==summary["amount_match"]
        and not source_err and not sz.get("detail_errors") and not sz.get("page_errors") and all(
            x["period"]!="严重异常分类" or any(o.get("kind")=="investor_categories" for o in x["official_classifications"]) for x in events))
    archive={"date":T,"summary":summary,"events":events,"official_by_code":official,"confirmed_observations":[x["code"] for x in chosen],
        "announcement_audit":{"ok":ag,"errors":ae},"profile_same_day_disclosed_labels_only":dict(current_profile),
        "additional_candidate_price":{"histories":chist,"history_errors":cherr,"industry_errors":cierr},
        "status":"completed" if complete else "partial","source_archive":OUT}
    write(DTE,archive)
    print("DRAGON",json.dumps(summary,ensure_ascii=False),archive["status"],[(x["code"],x["name"]) for x in chosen],flush=True)
    return archive
if __name__=="__main__": derive()
