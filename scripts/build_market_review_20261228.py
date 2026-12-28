"""Dec 28 SH/SZ close and append-only validation of Dec 25 frozen observations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
import re
import gzip
import hashlib
import json
from pathlib import Path
import statistics
from urllib.error import URLError

import build_market_review_20261221 as base
import build_market_review_20261224 as prior

ROOT = Path(__file__).resolve().parents[1]
T, P, P2, D, EXIT = "2026-12-28", "2026-12-25", "2026-12-24", "2026-12-29", "2026-12-30"
RID = "market-review-20261228-close-v1"
VID = "market-review-20261225-scenario-validation-20261228-v1"
DIR = "docs/research/"
PREFIX = DIR + "market-review-20261228-"
SINA = "https://hq.sinajs.cn/"
NEWS = "https://finance.eastmoney.com/a/202612283965587577.html"
NEWS_CHECK = "https://finance.eastmoney.com/a/202612283965571777.html"
CNINFO = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
CALENDAR = "https://www.sse.com.cn/disclosure/dealinstruc/closed/"
CLS = "https://www.cls.cn/detail/2574356"
STARTED = datetime.now(prior.CN).isoformat(timespec="seconds")


def save(path, value):
    (ROOT / path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def symbol(code):
    return ("sh" if code.startswith("6") else "sz") + code


def pull(fn):
    try:
        return {"ok": True, "value": fn()}
    except (OSError, URLError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def quote(url):
    rows = base.parse_quotes(base.get(url, "gb18030"))
    return {k:v for k,v in rows.items() if v["quote_time"][:8]=="20261228" and v["quote_time"][8:12]>="1500"}


def sector(order):
    url, rows = base.sector_rows(order)
    good = [x for x in rows if isinstance(x.get("f3"),(float,int)) and isinstance(x.get("f124"),(float,int))
            and (s:=datetime.fromtimestamp(x["f124"],prior.CN)).date().isoformat()==T and s.hour>=15]
    if not good:
        raise ValueError(f"verified_close_rows=0/{len(rows)}")
    return {"url":url,"returned":len(rows),"rows":good}


def main():
    source_dir = ROOT / "backend/data/sina_daily_full"
    snaps = {d:base.load(source_dir/f"{d}.json") for d in (P2,P,T)}
    rows = snaps[T]["rows"]
    n = len(rows)
    denom = snaps[T]["coverage"]["checked"]
    if n / denom < .95 or snaps[T]["trade_date"] != T:
        raise ValueError(f"invalid_same_day_snapshot:{n}/{denom}")
    if len({x["code"] for x in rows})!=n or any(
        not re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})",x["code"])
        or not 0<x["low"]<=min(x["open"],x["close"])<=max(x["open"],x["close"])<=x["high"]
        or x["volume"]<=0 or x["amount"]<=0 for x in rows):
        raise ValueError("same_day_scope_or_OHLCV_invalid")
    keyed = {x["code"].split(".")[-1]:x for x in rows}
    up, down = (sum(x["pctChg"] * sign > 0 for x in rows) for sign in (1,-1))
    amt, oldamt = (sum(x["amount"] for x in snaps[d]["rows"])/1e8 for d in (T,P))
    amtchange = (amt/oldamt-1)*100
    med = statistics.median(x["pctChg"] for x in rows)
    lim = {d:base.limit_summary(s) for d,s in snaps.items()}
    l = lim[T]
    sets = {d:{x["code"] for x in a["sealed_nonst_rows"]} for d,a in lim.items()}
    retained = sorted(sets[T] & sets[P])
    three = sorted(sets[T] & sets[P] & sets[P2])
    yesterday_multi = sets[P] & sets[P2]
    active = []
    for c,x in keyed.items():
        name=x["name"]
        if c=="002086" or "ST" in name.upper() or name.startswith(("N","C","U")) or x["amount"]<3e8:
            continue
        if not 1<=x["pctChg"]<=9.5 or x["high"]<=x["low"]:
            continue
        clv=(x["close"]-x["low"])/(x["high"]-x["low"])
        if clv<.72:
            continue
        amp=(x["high"]-x["low"])/x["preclose"]*100
        active.append(dict(x,code6=c,clv=clv,score=x["pctChg"]+min(x["amount"]/1e9,5)+clv-max(amp-10,0)))
    ranked=sorted(active,key=lambda x:(x["score"],x["amount"]),reverse=True)
    historical=(("000795","英洛华",11.47,11.68,10.56),("688499","利元亨",39.55,40.28,37.00))
    indexes=["sh000001","sz399001","sz399006","sh000688"]
    url="https://qt.gtimg.cn/q="+",".join(indexes+[symbol(x[0]) for x in historical]+[symbol(x["code6"]) for x in ranked[:8]])
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs={k:pool.submit(pull,f) for k,f in {"quotes":partial(quote,url),"top":partial(sector,1),"bottom":partial(sector,0)}.items()}
        events={k:pool.submit(prior.event_pool,p,d) for k,p,d in (
            ("sealed","getTopicZTPool","20261228"),("broken","getTopicZBPool","20261228"),
            ("down","getTopicDTPool","20261228"),("prior_sealed","getTopicZTPool","20261225"))}
    checks={k:v.result() for k,v in jobs.items()}
    events={k:v.result() for k,v in events.items()}
    quotes=checks["quotes"].get("value",{})
    def match(x,c):
        return (q:=quotes.get(symbol(c))) and all(abs(x[a]-q[a])<.001 for a in ("open","high","low","close"))
    observations=[x for x in ranked[:8] if match(x,x["code6"])][:2]
    # CNInfo title API uses the calendar window including Dec 28.
    def announce(x):
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        from re import search,sub
        c=x["code6"]
        params={"pageNum":1,"pageSize":50,"column":"sse" if c.startswith("6") else "szse",
                "tabName":"fulltext","stock":"","searchkey":x["name"],"seDate":"2026-11-28~2026-12-28"}
        req=Request(CNINFO,data=urlencode(params).encode(),headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
        with urlopen(req,timeout=10) as response:
            obj=json.load(response)
        if not {"announcements","totalAnnouncement"} & obj.keys():
            raise ValueError("unexpected CNInfo payload")
        items=[{"title":sub("<[^>]+>","",a["announcementTitle"]),"url":"https://static.cninfo.com.cn/"+a["adjunctUrl"]}
               for a in obj.get("announcements") or [] if a.get("secCode")==c and a.get("adjunctUrl")]
        return {"matches":items,"flags":[a for a in items if search("异常波动|风险|诉讼|减持|解禁|质押|处罚|监管|立案|停牌|担保|亏损",a["title"])]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        audits=dict(zip([x["code6"] for x in observations],pool.map(lambda x:pull(partial(announce,x)),observations)))

    sh=quotes.get("sh000001")
    if sh is None:
        raise ValueError(f"Tencent Shanghai index missing: {checks['quotes']}")
    scenario=("原下行情景成立：上证收盘低于3555.59，沪深下跌家数多于上涨家数。"
              if sh["close"]<3555.59 and down>up else "原下行情景未被收盘数据确认。")
    index_text="；".join(f"{quotes[k]['name']} {quotes[k]['close']:.2f}（{quotes[k]['change_pct']:+.2f}%）"
                        if k in quotes else f"{k}缺同日收盘" for k in indexes)
    def show_sector(k):
        result=checks[k]
        if not result["ok"]:
            return "东财接口："+result["error"]
        v=result["value"]
        return "、".join(f"{x['f14']} {x['f3']:+.2f}%" for x in v["rows"][:6])+f"（{len(v['rows'])}/{v['returned']}条通过日期核验）"
    stock_records=[]
    lines=[]
    for c,name,anchor,h,low in historical:
        x=keyed.get(c)
        if not x:
            stock_records.append({"code":c,"missing":True})
            lines.append(f"- {name}（{c}）：缺28日同日行情，保留欠项。")
            continue
        change=(x["close"]/anchor-1)*100
        breach=x["low"]<low
        reached=x["high"]>=h
        gap=x["open"]/anchor-1>.03
        stock_records.append(dict(x,anchor=anchor,trigger_price=h,abandon_price=low,close_change_pct=change,
                                  high_touched=reached,low_breached=breach,no_chase_gap=gap,tencent_match=bool(match(x,c)),
                                  minute_path_verified=False,verified_fill=False))
        lines.append(f"- {name}（{c}）：开/高/低/收 {x['open']:.2f}/{x['high']:.2f}/{x['low']:.2f}/{x['close']:.2f} 元，较原价{change:+.2f}%；日高{'达到' if reached else '未达到'}{h:.2f}，日低{'跌破' if breach else '未跌破'}{low:.2f}；"
                     f"{'高开超过3%，不追' if gap else '未触发高开超过3%不追'}；腾讯OHLC{'一致' if match(x,c) else '未验证一致'}。")
    def block(x):
        audit=audits[x["code6"]]
        if audit["ok"]:
            a=audit["value"]
            risk=f"巨潮精确代码匹配{len(a['matches'])}条；"
            risk+=("风险标题："+"、".join(f"[{v['title']}]({v['url']})" for v in a["flags"][:3]) if a["flags"] else "匹配结果未检出预设风险标题，不代表无风险")
        else:
            risk="巨潮公告标题核查失败："+audit["error"]
        return f"""## **{x['name']}（{x['code6']}）**

待综合观察；非最终双标、非正式买点。12月28日15:00不复权收盘{x['close']:.2f}元（开/高/低{x['open']:.2f}/{x['high']:.2f}/{x['low']:.2f}），{x['pctChg']:+.2f}%，成交{x['amount']/1e8:.2f}亿元，收盘位置CLV {x['clv']:.3f}；新浪与腾讯OHLC一致。

12月29日仅观察回踩守住{x['low']:.2f}元、随后放量站稳{x['high']:.2f}元且板块转强；高开超过3%不追。跌破低点不能收回、放量滞涨或板块转弱则放弃。{risk}。单日相对强不能确认持续性；若12月29日实际买入，T+1最早12月30日退出，仍有停牌、跌停和排队风险。

"""
    minute_url="https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_mr=/CN_MarketDataService.getKLineData"
    def history_5m(c):
        url=minute_url+"?symbol="+symbol(c)+"&scale=5&ma=no&datalen=48"
        raw=base.get(url)
        p=re.search(r"=\((\[.*\])\)\s*;?\s*$",raw,re.S)
        bars=json.loads(p[1]) if p else []
        expected=[f"{T} {m//60:02}:{m%60:02}:00" for m in [*range(575,691,5),*range(785,901,5)]]
        if [x["day"] for x in bars]!=expected:
            raise ValueError(f"historical_minute_timestamp_count={len(bars)}")
        r=keyed[c]
        prices=(float(bars[0]["open"]),max(float(x["high"]) for x in bars),
                min(float(x["low"]) for x in bars),float(bars[-1]["close"]))
        if any(abs(prices[i]-r[k])>.001 for i,k in enumerate(("open","high","low","close"))):
            raise ValueError("historical_minute_OHLC_mismatch")
        return {"url":url,"bars":bars}
    with ThreadPoolExecutor(max_workers=2) as pool:
        minutes=dict(zip((x[0] for x in historical),pool.map(lambda c:pull(partial(history_5m,c)),(x[0] for x in historical))))
    for x in stock_records:
        if x.get("missing"): continue
        minute=minutes[x["code"].split(".")[-1]]
        if not minute["ok"]: continue
        bars=minute["value"]["bars"]
        x["first_5m_high_touch"]=next((b["day"] for b in bars if float(b["high"])>=x["trigger_price"]),None)
        x["first_5m_low_breach"]=next((b["day"] for b in bars if float(b["low"])<x["abandon_price"]),None)
    dtcheck="；".join(x["name"]+"："+(f"48根核对，首次触及上沿 {str(x.get('first_5m_high_touch') or '无')[-8:]}、跌破下沿 {str(x.get('first_5m_low_breach') or '无')[-8:]}" if minutes[x["code"].split(".")[-1]]["ok"] else minutes[x["code"].split(".")[-1]]["error"]) for x in stock_records if not x.get("missing"))
    stamp=datetime.now(prior.CN).isoformat(timespec="seconds")
    def header(d):
        return f"研究交易日：{d}｜发布时间：北京时间 {stamp[:16].replace('T',' ')}（UTC+8）"
    event_text="；".join(k+("沪深"+str(len(v["rows"]))+"只" if v["ok"] else "："+v["error"]) for k,v in events.items())
    if events["sealed"]["ok"]:
        stair={}
        for x in events["sealed"]["rows"]:
            count=x.get("lbc")
            if isinstance(count,int) and count>0:
                stair.setdefault(count,[]).append(x.get("n",x["c"]))
        if stair:
            event_text+="；当日供应商梯队："+"、".join(f"{k}连板{len(v)}只"+("（"+"、".join(v)+"）" if k==max(stair) else "") for k,v in sorted(stair.items(),reverse=True))
    flat=n-up-down
    overlap=len(sets[T]&yesterday_multi)
    body=f"""{header(T)}

本轮为 market_review 独立收盘研究；仅沪深，观察日 {D}。正式买点确认0只：D日竞价/量价承接及最终综合尚未发生，不是完成实盘筛选后判定没有机会。

{''.join(block(x) for x in observations)}### 缩量分化，科创弱于创业板

- {index_text}。新浪核验沪深 {n}/{denom}（{n/denom:.2%}），缺{denom-n}；上涨{up}、下跌{down}、平{flat}，中位{med:+.2f}%。已核成交{amt:.2f}亿元，较12月25日{oldamt:.2f}亿元变动{amtchange:+.2f}%。覆盖差异与供应商成分范围均会影响总额。
- 东财行业强势：{show_sector('top')}；弱势：{show_sector('bottom')}。新华财经收评记录工业母机、PCB、光纤、网络安全、核聚变活跃；与上周五稀土与保险相对强不同。较前一日712只上涨，宽度已有改善，但下跌仍占优，科创50走弱，不能将局部反弹当全面修复。观察光纤和网络安全能否在成交恢复时扩散到同业。
- 非ST代理：触板{l['touched_nonst']}、收盘封板{l['sealed_nonst']}、触板未封{l['broken_nonst']}、收盘跌停{l['down_nonst']}；含ST按同一代理封住{l['sealed_all']}、收盘跌停{l['down_all']}。涨跌幅档位按冻结口径计算，是日线代理，不能复原首封、开板次数、排队或逐笔。
- 昨封今封为{len(retained)}/{len(sets[P])}；昨日两日连续封板组当日续封{overlap}/{len(yesterday_multi)}。三日交集：{"、".join(keyed[c]["name"]+"（"+c+"）" for c in three) or "无"}，不等同官方最高连板。东财事件池：{event_text}。未核官方逐笔及封单。
- [财联社收盘事件统计]({CLS})按其全市场、不含ST及退市股口径报44封、16只封板未遂、6只连板，天融信9天5板不是5连板。该口径独立，不替换沪深代理。

### 次日情景与昨天的失败反例

- 修复：上证收复12月28日高点{sh['high']:.2f}、沪深成交至少维持{amt:.0f}亿元级，且上涨家数反超下跌、强势从光纤/网络安全向其他方向扩散；只满足指数不算。若{sh['low']:.2f}守住但宽度仍弱，按震荡；跌破{sh['low']:.2f}且下跌继续占优，放弃弱势追价。
- {scenario}
{chr(10).join(lines)}

来源：新浪逐股未复权日线（成交量股、金额元）；腾讯同日15:00以后指数与观察股OHLC；[东财收评]({NEWS})、[21财经雷达收评]({NEWS_CHECK})、东财行业/事件接口和巨潮公告标题。BaoStock无同日归档、SDK缺失，不登录；独立备用新浪实际用于逐股，腾讯用于交叉核验，不是第二份全市场逐股全集。

历史分钟、交易可执行性、公告全文与官方事件缺项继续保留。价格变化不是成交收益；实际成交胜率和净收益均留空。本报告不增加任何正式交易许可，不改冻结或风控。
"""
    val=f"""{header(P)}

12月28日补做，原12月25日冻结报告不变。{scenario} 12月28日上证收{sh['close']:.2f}，沪深成交{amt:.2f}亿元（{amtchange:+.2f}%），上涨/下跌{up}/{down}。

{chr(10).join(lines)}

五分钟补核：{dtcheck}。五分钟不是逐笔；不能由日高、日低或五分钟推断同一柱内先后、板块承接或实际成交。无实盘胜率、净收益、退出质量实证；未验部分保留。
"""
    fields=["code","name","preclose","open","high","low","close","volume","amount","pctChg"]
    compact={k:snaps[T][k] for k in ("provider","trade_date","exchange_scope","coverage","errors")}
    compact.update(fields=fields,rows=[[x.get(k) for k in fields] for x in rows])
    raw=json.dumps(compact,ensure_ascii=False,separators=(",",":")).encode()
    compact_path=PREFIX+"sina-full-compact.json.gz"
    (ROOT/compact_path).write_bytes(gzip.compress(raw,compresslevel=9,mtime=0))
    evid=PREFIX+"evidence.json"
    evidence=dict(market_date=T,observed_next=D,generated_at=stamp,scope="SH/SZ only",
                  market_scan=dict(checked=denom,verified=n,advances=up,declines=down,flat=flat,median_change_pct=med,amount_yuan=round(amt*1e8),amount_change_pct=amtchange),
                  rule_version="market_review_close_v11_shsz_verified_denominator",
                  limit_proxy=lim,continuity={"retained_codes":retained,"three_day_codes":three,"prior_multi_denominator":len(yesterday_multi)},
                  sources={"quotes_url":url,"sina":SINA,"cninfo":CNINFO,"baostock":"unavailable SDK and same-day archive"},
                  announcements=audits,observations=observations,pool_sizes={"same_day_filter":len(ranked),"tencent_checked_up_to":8},
                  snapshot_archive={"path":compact_path,"sha256_uncompressed":hashlib.sha256(raw).hexdigest()},
                  historical_validation={"source_report_id":"market-review-20261225-close-v1","scenario":scenario,"stocks":stock_records},
                  source_checks=checks,event_pools=events)
    save(evid,evidence)
    sources=[evid,compact_path,SINA,url,NEWS,NEWS_CHECK,CALENDAR,CLS]+([CNINFO] if audits else [])+[v["url"] for v in events.values() if v["ok"]]+[
        x["value"]["url"] for k,x in checks.items() if k in {"top","bottom"} and x["ok"]]
    sources += [x["value"]["url"] for x in minutes.values() if x["ok"]]
    reports=[]
    runs=[]
    for rid,date,title,copy,kind,summary in (
        (RID,T,"2026-12-28 沪深收盘｜缩量分化与热点轮换",body,"full_daily_research",f"核验{n}/{denom}；上涨{up}下跌{down}，沪深成交{amt:.2f}亿元；观察{len(observations)}只。"),
        (VID,P,"2026-12-25 冻结情景与双观察：12月28日验证",val,"historical_validation",scenario)):
        same=date==T
        qualified=same and len(observations)==2 and len(set(indexes)&quotes.keys())==4
        status="completed" if not same or qualified else "blocked"
        (ROOT/f"{DIR}{rid}.md").write_text(copy,encoding="utf-8")
        reports.append(dict(id=rid,date=date,market_date=date,task_id="market_review",track="market_review",title=title,summary=summary,body=copy,
                            status=status,report_type=kind,analysis_completed=status=="completed",eligible_for_integrated_research=qualified,
                            published_at=stamp,recorded_at=stamp,sources=sources,source_urls=[s for s in sources if s.startswith("https:")],
                            recommendation_ids=[],formal_candidate_count=0,verified_fill_count=0,actual_trade_win_rate_pct=None,
                            actual_net_return_pct=None,buy_order_allowed=False,model_weights_updated=False,run_id=rid))
        runs.append(dict(id=rid+"-receipt",run_id=rid,date=date,task_id="market_review",trigger="scheduled" if same else "manual_backfill",
                         started_at=STARTED,completed_at=stamp,recorded_at=stamp,status=status,analysis_completed=status=="completed",
                         eligible_for_integrated_research=qualified,summary=summary,report_ids=[rid],recommendation_ids=[],sources=sources))
    save("research_backfills/linked-market-review-20261228-v1.json",dict(research=reports,task_runs=runs))
    print(body)


if __name__=="__main__":
    main()
