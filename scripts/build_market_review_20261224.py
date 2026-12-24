#!/usr/bin/env python3
"""Apply the frozen market-review filter to Dec 24 and verify Dec 23's observations."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from build_market_review_20261221 import get, parse_quotes, sector_rows

ROOT = Path(__file__).resolve().parents[1]
CN = ZoneInfo("Asia/Shanghai")
STARTED = datetime.now(CN).isoformat(timespec="seconds")
T, D, EXIT = "2026-12-24", "2026-12-25", "2026-12-28"
RID = "market-review-20261224-close-v1"
VID = "market-review-20261223-scenario-validation-20261224-v1"
AUD = "docs/research/market-review-20261224-announcement-audit.json"
EVID = "docs/research/market-review-20261224-evidence.json"
BUNDLE = "research_backfills/linked-market-review-20261224-v1.json"


def close_sector_rows(order):
    url, rows = sector_rows(order)
    good = [r for r in rows if isinstance(r.get("f3"), (float, int))
            and isinstance(r.get("f124"), (float, int))
            and datetime.fromtimestamp(r["f124"], CN).date().isoformat() == T
            and datetime.fromtimestamp(r["f124"], CN).hour >= 15]
    if len(good) < 6:
        raise ValueError(f"eastmoney_close_sectors_verified={len(good)}/{len(rows)}")
    return url, good


def announce(name, code):
    url = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
    form = {"pageNum":1,"pageSize":50,"column":"sse" if code.startswith("6") else "szse",
            "tabName":"fulltext","stock":"","searchkey":name,"seDate":"2026-11-24~2026-12-24"}
    req = Request(url, data=urlencode(form).encode(), headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
    try:
        with urlopen(req,timeout=12) as r:
            obj=json.load(r)
        if not isinstance(obj,dict) or not ({"announcements","totalAnnouncement"} & obj.keys()):
            raise ValueError("unexpected CNInfo payload")
        rows=[x for x in (obj.get("announcements") or []) if str(x.get("secCode"))==code]
        flags=[{"title":re.sub("<[^>]+>","",x["announcementTitle"]),
                "url":"https://static.cninfo.com.cn/"+x["adjunctUrl"]}
               for x in rows if x.get("adjunctUrl") and re.search("风险|异常波动|减持|解禁|质押|诉讼|仲裁|处罚|立案|停牌|破产|担保|关联交易|亏损|终止",x.get("announcementTitle",""))]
        return {"name":name,"code":code,"count":len(rows),"flags":flags[:8],"ok":True}
    except (OSError, ValueError) as exc:
        return {"name":name,"code":code,"ok":False,"error":f"{type(exc).__name__}: {exc}"}


def event_pool(path, date):
    url="https://push2ex.eastmoney.com/"+path+"?"+urlencode(
        {"ut":"7eea3edcaed734bea9cbfc24409ed989","dpt":"wz.ztzt","Pageindex":0,
         "pagesize":200,"sort":"fbt:asc","date":date})
    try:
        obj=json.loads(get(url))
        node=obj.get("data") or {}
        if obj.get("rc")!=0 or str(node.get("qdate"))!=date or node.get("tc")!=len(node.get("pool") or []):
            raise ValueError(f"rc={obj.get('rc')}, qdate={node.get('qdate')}, tc={node.get('tc')}")
        rows=[x for x in node["pool"] if re.fullmatch("(?:6\\d{5}|00\\d{4}|30\\d{4})",x.get("c",""))]
        return {"url":url,"ok":True,"raw_count":node["tc"],"rows":rows}
    except (OSError,ValueError) as exc:
        return {"url":url,"ok":False,"error":f"{type(exc).__name__}: {exc}"}


def finalize():
    evidence=json.loads((ROOT/EVID).read_text())
    bundle=json.loads((ROOT/BUNDLE).read_text())
    prior_url="https://qt.gtimg.cn/q=sh603650,sz002490"
    try:
        prior_q=parse_quotes(get(prior_url,"gb18030"))
    except (ValueError, OSError) as exc:
        prior_q={}
        evidence["prior_crosscheck_error"]=str(exc)
    for row in evidence["historical_validation"]["stocks"]:
        q=prior_q.get(("sh" if row["code"].startswith("6") else "sz")+row["code"])
        row["tencent_ohlc_matched"]=bool(q and q["quote_time"].startswith("20261224")
            and not row.get("missing") and all(abs(row[k]-q[k])<.001 for k in ("open","high","low","close")))
    observations=evidence["observations"]
    audit=[announce(x["name"],x["code6"]) for x in observations]
    (ROOT/AUD).write_text(json.dumps({"queried_at":datetime.now(timezone.utc).isoformat(),"items":audit},ensure_ascii=False,indent=2)+"\n")
    risk=[]
    for r in audit:
        ident=f"{r['name']}（{r['code']}）"
        if not r["ok"]:
            risk.append(f"- {ident}：巨潮查询失败（{r['error']}），公告风险未核。")
        elif r["flags"]:
            risk.append(f"- {ident}：巨潮标题风险标记："+"；".join(x["title"] for x in r["flags"])+"。未据标题推断公告正文。")
        else:
            risk.append(f"- {ident}：巨潮精确代码返回{r['count']}条，本轮未检出预设标题关键词，不构成无风险判断。")
    risk += ["- 高位对照：粤宏远A在12月23日的风险提示原文称，标的公司机器人相关应用产品今年1–10月销售额占其收入不足1%；题材扩散不能直接等同于收入兑现。[巨潮公告原文](https://static.cninfo.com.cn/finalpage/2026-12-23/1225739673.PDF)。"]
    evidence["announcement_audit"]={"path":AUD,"candidate_titles_only":True,
        "high_position_counterexample":"https://static.cninfo.com.cn/finalpage/2026-12-23/1225739673.PDF"}
    lim=evidence["limit_proxy"]
    retained=evidence["continuity"]["retained_codes"]
    scan=evidence["market_scan"]
    previous_n=lim["2026-12-23"]["sealed_nonst"]
    evidence["continuity"]["prior_sealed_denominator"]=previous_n
    external="https://api3.cls.cn/share/subject/1103?os=android&sv=813"
    evidence["external_close_crosscheck"]={"source":external,"trade_date":T,
        "shsz_amount_yuan":1198270000000,"limit_event_research_scope":"供应商全市场，不能替换沪深样本",
        "sealed":62,"unsealed":23,"prior_multi_board_count":5,"promoted":1,
        "highest_three_consecutive":"广东鸿图","blocked_after_five":"粤宏远A"}
    pools={label:event_pool(path,date) for label,path,date in (
        ("sealed","getTopicZTPool","20261224"),("unsealed","getTopicZBPool","20261224"),
        ("down","getTopicDTPool","20261224"),("prior_sealed","getTopicZTPool","20261223"))}
    evidence["eastmoney_event_pools"]=pools
    pool_line="；".join(label+(" "+str(len(p["rows"]))+"只" if p["ok"] else "："+p["error"])
                         for label,p in pools.items())
    if pools["sealed"]["ok"] and pools["prior_sealed"]["ok"]:
        prev_multi={x["c"] for x in pools["prior_sealed"]["rows"] if (x.get("lbc") or 0)>=2}
        current_codes={x["c"] for x in pools["sealed"]["rows"]}
        if prev_multi:
            evidence["eastmoney_event_pools"]["promotion"]={"prior_multi":sorted(prev_multi),
                "retained":sorted(prev_multi & current_codes)}
            pool_line+=f"；东财连续封板组晋级{len(prev_multi & current_codes)}/{len(prev_multi)}"
    stamp=datetime.now(CN).isoformat(timespec="seconds")
    display=stamp[:16].replace("T"," ")
    report, validation=bundle["research"]
    prior_lines=[]
    for x in evidence["historical_validation"]["stocks"]:
        if x.get("missing"):
            prior_lines.append(f"- {x['name']}（{x['code']}）：未取得12月24日可验证日线。")
            continue
        high,low={"603650":(50.75,46.00),"002490":(6.05,5.60)}[x["code"]]
        outcomes=[f"日高{'达到' if x['high']>=high else '未达到'}{high:.2f}",
                  f"日低{'跌破' if x['low']<low else '未跌破'}{low:.2f}"]
        if x["open"]/x["anchor"]-1>.03:
            outcomes.append("高开超过3%，按原规则不追")
        prior_lines.append(f"- {x['name']}（{x['code']}）：12月24日开/高/低/收 {x['open']:.2f}/{x['high']:.2f}/{x['low']:.2f}/{x['close']:.2f} 元，较冻结收盘{x['close_change_pct']:+.2f}%；"+"、".join(outcomes)+"。")
    body=report["body"].replace(
        "- 本轮未逐份读取观察股公告PDF，因此不扩写公司重大事实；标题或题材标签不能消除减持、诉讼、业绩和监管风险。",
        "\n".join(risk)).replace(
        "因此“晋级率、最高连板”不伪造；局部榜单不替代全市场。",
        f"昨封今封代理{len(retained)}/{previous_n}（{len(retained)/previous_n:.1%}），不等同逐笔晋级；局部榜单不替代全市场。").replace(
        "- 情绪按上涨/下跌、成交变化及涨跌停代理共同判断；若宽度与指数背离，优先降级为结构行情，而不是只按上涨家数调权。",
        "- 与12月23日对照：机器人从分歧转向集中修复，东方财富同日收盘同时记录汽车零部件、通用设备走强；前一日较强的餐饮转弱，属于缩量下的主线轮换，尚未确认持续。")
    body=body.replace("### 主线、持续性与强弱对照",
        f"东财免费事件池（筛沪深，非交易所官方）：{pool_line}。\n\n财联社收盘独立交叉：沪深成交11982.7亿元；其全市场事件口径为62涨停、23封板未遂，昨连板5只仅广东鸿图晋级至3连板，粤宏远A尾盘开板、止步5连板。此口径不替换上文沪深日线分母。\n\n### 主线、持续性与强弱对照")
    body=body.replace("上证站稳当日高点、成交不低于本日且至少两个容量行业扩散",
        f"上证站稳3586.27，沪深同口径成交不低于{scan['amount_yuan']/1e8:.0f}亿元，机器人之外至少一个容量方向扩散")
    body=body.replace("指数守住当日低点、成交不显著萎缩","指数守住3568.09，量能未继续明显缩减")
    body=body.replace("跌破当日低点且下跌家数超过上涨家数","跌破3568.09且下跌家数超过上涨家数")
    if not all(x["ohlc_exact_match"] for x in evidence["quote_crosschecks"].values()):
        raise ValueError("selected_observation_independent_ohlc_mismatch")
    body += "\n### 前日观察复核\n\n" + "\n".join(prior_lines) + "\n\n只验证日线价格，不能确认先后顺序、板块同步、成交或净收益。\n"
    validation["body"] = (f"研究交易日：2026-12-23｜发布时间：北京时间 {display}（UTC+8）\n\n"
        f"12月24日补做；沿用前日冻结。市场情景：{evidence['historical_validation']['scenario']}。"
        f"成交{scan['amount_yuan']/1e8:.2f}亿元、{scan['amount_change_pct']:+.2f}%；上涨/下跌{scan['advances']}/{scan['declines']}。\n\n"
        +"\n".join(prior_lines)+"\n\n没有成交或分钟路径证据，不倒推触发、胜率或净收益。\n")
    report["body"] = re.sub(r"^研究交易日：.*",f"研究交易日：{T}｜发布时间：北京时间 {display}（UTC+8）",body,count=1)
    sources=[AUD,prior_url,external,"https://fund.eastmoney.com/a/202612243963314698.html",
             "https://static.cninfo.com.cn/finalpage/2026-12-23/1225739673.PDF"]
    sources.extend(p["url"] for p in pools.values() if p.get("ok"))
    for item in bundle["research"]:
        item["recorded_at"]=item["published_at"]=stamp
        item["sources"].extend(sources)
        item["source_urls"].extend(x for x in sources if x.startswith("https:"))
        (ROOT/f"docs/research/{item['id']}.md").write_text(item["body"])
    for receipt in bundle["task_runs"]:
        receipt["started_at"]=STARTED
        receipt["recorded_at"]=receipt["completed_at"]=stamp
        receipt["sources"].extend(sources)
    evidence["generated_at"]=stamp
    (ROOT/EVID).write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n")
    (ROOT/BUNDLE).write_text(json.dumps(bundle,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    template=ROOT/"scripts/build_market_review_20261222.py"
    s=template.read_text()
    s=s.replace("market-review-20261221-close-v1","market-review-20261223-close-v1")
    s=s.replace("market-review-20261221-scenario-validation-20261222-v1",VID)
    s=s.replace("20261222","20261224")
    s=s.replace('T, PREV, PREV2, D, EXIT = "2026-12-22", "2026-12-21", "2026-12-18", "2026-12-23", "2026-12-24"',
                f'T, PREV, PREV2, D, EXIT = "{T}", "2026-12-23", "2026-12-22", "{D}", "{EXIT}"')
    s=s.replace("2026-12-22沪深","2026-12-24沪深").replace("2026-12-22.v1","2026-12-24.v1")
    s=s.replace("scan['verified']/5227","scan['verified']/scan['checked']")
    s=s.replace("5227-scan['verified']","scan['checked']-scan['verified']").replace("/5227","/{scan['checked']}").replace("全集5227","全集{scan['checked']}")
    s=s.replace("2026-12-21情景与观察截至12月22日验证","2026-12-23情景与观察截至12月24日验证")
    s=s.replace('(("002045", "国光电器", 14.81, 14.81, 13.96), ("000586", "汇源通信", 12.61, 13.26, 12.39))',
                '(("603650","彤程新材",49.51,50.75,46.00),("002490","山东墨龙",5.94,6.05,5.60))')
    s=re.sub(r'    if sh\["close"\] > 3641\.24.*?    prior_codes =', '''    previous_q = parse_previous_index()
    above_high = sh["close"] > previous_q["high"]
    below_low = sh["close"] < previous_q["low"]
    if above_high and scan["amount_change_pct"] >= 0:
        scenario = "指数和成交满足上行条件，仍须核验容量行业扩散"
    elif below_low and scan["advance_decline_ratio"] < 1:
        scenario = "下行情景触发"
    elif not below_low and scan["amount_change_pct"] >= 0:
        scenario = "守低点且未缩量，震荡分支可观察"
    else:
        scenario = "缩量修复：原上行量能条件未满足；是否达到‘显著缩量’原文无定量阈值，不追认震荡触发"

    prior_codes =''',s,flags=re.S)
    s=s.replace("base.sector_rows(","sector_close(")
    s=s.replace('"market_scan": scan, "limit_proxy": limits',
                '"market_scan": scan, "indices": indices_payload(quotes), "limit_proxy": limits')
    s=s.replace("4指数+2观察股，日期核验","4指数+2观察股，日期及独立OHLC核验")
    s=s.replace("东财行业上下各50条","东财行业双向仅采用日期与收盘时点合格条目")
    def indices_payload(quotes):
        return {key:quotes[key] for key in ("sh000001","sz399001","sz399006","sh000688")}
    def parse_previous_index():
        url="https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_mr=/CN_MarketDataService.getKLineData?symbol=sh000001&scale=240&ma=no&datalen=5"
        raw=get(url)
        bars=json.loads(raw[raw.index("["):raw.rindex("]")+1])
        row=next(x for x in bars if x["day"]=="2026-12-23")
        return {k:float(row[k]) for k in ("high","low")}
    assert VID in s and '("603650","彤程新材"' in s and f'"{EXIT}"' in s
    exec(compile(s,str(template),"exec"),{"__name__":"__main__","__file__":str(template),
        "parse_previous_index":parse_previous_index,"sector_close":close_sector_rows,
        "indices_payload":indices_payload})
    finalize()
