"""Dec 30 SH/SZ close and append-only validation of Dec 29 frozen observations."""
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
T, P, P2, D, EXIT = "2026-12-30", "2026-12-29", "2026-12-28", "2026-12-31", "2027-01-04"
RID = "market-review-20261230-close-v1"
VID = "market-review-20261229-scenario-validation-20261230-v1"
DIR = "docs/research/"
PREFIX = DIR + "market-review-20261230-"
SINA = "https://hq.sinajs.cn/"
NEWS = "https://fund.eastmoney.com/a/202612303967931454.html"
NEWS_CHECK = "https://finance.eastmoney.com/a/202612303967966046.html"
LADDER = "https://agu-app.com/daily/2026-12-30"
RISK = {
    "002709": ("https://static.cninfo.com.cn/finalpage/2026-12-12/1225720529.PDF#page=1",
               "12月12日公告说明向清远子公司调剂5000万元担保额度，在已批准总额内，不等于已经发生等额损失"),
}
CNINFO = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
CALENDAR = "https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
CLS = "https://www.cls.cn/detail/2577037"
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
    return {k:v for k,v in rows.items() if v["quote_time"][:8]=="20261230" and v["quote_time"][8:12]>="1500"}


def sector(order):
    from urllib.parse import urlencode
    query = urlencode({"pn":1,"pz":50,"fs":"m:90+t:2","fltt":2,
                       "fields":"f12,f14,f2,f3,f6,f104,f105,f124","fid":"f3","po":order})
    errors = []
    for host in ("push2.eastmoney.com","82.push2.eastmoney.com"):
        url = f"https://{host}/api/qt/clist/get?{query}"
        try:
            payload = json.loads(base.get(url))
            diff = payload["data"]["diff"]
            rows = list(diff.values()) if isinstance(diff,dict) else diff
            good = [x for x in rows if isinstance(x.get("f3"),(float,int)) and isinstance(x.get("f124"),(float,int))
                    and (s:=datetime.fromtimestamp(x["f124"],prior.CN)).date().isoformat()==T and s.hour>=15]
            if not good:
                raise ValueError(f"verified_close_rows=0/{len(rows)}")
            return {"url":url,"returned":len(rows),"rows":good,"errors":errors}
        except (OSError,ValueError,TypeError,KeyError) as exc:
            errors.append(f"{host}: {type(exc).__name__}: {exc}")
    raise ValueError("; ".join(errors))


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
    old_keyed = {x["code"].split(".")[-1]:x for x in snaps[P]["rows"]}
    matched_codes = sorted(old_keyed.keys() & keyed.keys())
    matched_amount_change = 100 * (sum(keyed[c]["amount"] for c in matched_codes)
                                   / sum(old_keyed[c]["amount"] for c in matched_codes) - 1)
    med = statistics.median(x["pctChg"] for x in rows)
    lim = {d:base.limit_summary(s) for d,s in snaps.items()}
    l = lim[T]
    sets = {d:{x["code"] for x in a["sealed_nonst_rows"]} for d,a in lim.items()}
    retained = sorted(sets[T] & sets[P])
    first = sets[P] - sets[P2]
    missing_prior = sorted(sets[P] - keyed.keys())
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
    historical=(("002268","电科网安",31.55,32.01,29.00),("688498","源杰科技",716.80,727.99,683.52))
    indexes=["sh000001","sz399001","sz399006","sh000688"]
    url="https://qt.gtimg.cn/q="+",".join(indexes+[symbol(x[0]) for x in historical]+[symbol(x["code6"]) for x in ranked[:8]])
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs={k:pool.submit(pull,f) for k,f in {"quotes":partial(quote,url),"top":partial(sector,1),"bottom":partial(sector,0)}.items()}
        events={k:pool.submit(prior.event_pool,p,d) for k,p,d in (
            ("sealed","getTopicZTPool","20261230"),("broken","getTopicZBPool","20261230"),
            ("down","getTopicDTPool","20261230"),("prior_sealed","getTopicZTPool","20261229"))}
    checks={k:v.result() for k,v in jobs.items()}
    events={k:v.result() for k,v in events.items()}
    prior_evidence=base.load(ROOT / "docs/research/market-review-20261229-evidence.json")
    previous_pool=prior_evidence.get("event_pools",{}).get("sealed",{})
    if not events["prior_sealed"]["ok"] and previous_pool.get("ok"):
        events["prior_sealed_archive"]=previous_pool
    em_today=events["sealed"]
    em_prior=events.get("prior_sealed_archive",events["prior_sealed"])
    em_promotions=None
    if em_today["ok"] and em_prior["ok"]:
        prior_codes={row["c"] for row in em_prior["rows"]}
        now_codes={row["c"] for row in em_today["rows"]}
        em_promotions={"denominator":len(prior_codes),"retained":sorted(prior_codes & now_codes)}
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
                "tabName":"fulltext","stock":"","searchkey":x["name"],"seDate":"2026-11-30~2026-12-30"}
        req=Request(CNINFO,data=urlencode(params).encode(),headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
        with urlopen(req,timeout=10) as response:
            obj=json.load(response)
        if not {"announcements","totalAnnouncement"} & obj.keys():
            raise ValueError("unexpected CNInfo payload")
        items=[{"title":sub("<[^>]+>","",a["announcementTitle"]),"url":"https://static.cninfo.com.cn/"+a["adjunctUrl"]}
               for a in obj.get("announcements") or [] if a.get("secCode")==c and a.get("adjunctUrl")]
        return {"matches":items,"flags":[a for a in items if search("异常波动|风险|诉讼|减持|解禁|质押|处罚|监管|立案|停牌|担保|亏损|不予行政许可|延期",a["title"])]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        audits=dict(zip([x["code6"] for x in observations],pool.map(lambda x:pull(partial(announce,x)),observations)))

    sh=quotes.get("sh000001")
    if sh is None:
        raise ValueError(f"Tencent Shanghai index missing: {checks['quotes']}")
    scenario=(f"原修复情景：上证日高{sh['high']:.2f}、收{sh['close']:.2f}对照前高3568.85；"
              f"盘中{'越过' if sh['high']>3568.85 else '未越过'}、收盘{'站上' if sh['close']>3568.85 else '未站上'}前高。"
              f"成交{'达到' if amt>=oldamt else '未达到'}前日水平，宽度{'维持涨多' if up>down else '转为跌多'}。"
              "指数、成交和宽度需同时验证，不能只因沪指站上就判定全面修复。")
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
            lines.append(f"- {name}（{c}）：缺30日同日行情，保留欠项。")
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
        if x["code6"] in RISK:
            source, fact=RISK[x["code6"]]
            risk+=f"。[公告内容核对]({source})：{fact}"
        return f"""## **{x['name']}（{x['code6']}）**

待综合观察；非最终双标、非正式买点。12月30日15:00不复权收盘{x['close']:.2f}元（开/高/低{x['open']:.2f}/{x['high']:.2f}/{x['low']:.2f}），{x['pctChg']:+.2f}%，成交{x['amount']/1e8:.2f}亿元，收盘位置CLV {x['clv']:.3f}；新浪与腾讯OHLC一致。

12月31日仅观察回踩守住{x['low']:.2f}元、随后放量站稳{x['high']:.2f}元且板块同步转强；高开超过3%不追，平开等回踩确认，弱开不能收回关键位则放弃；放量滞涨、板块转弱同样放弃。{risk}。若12月31日实际买入，T+1最早2027年1月4日退出；若跌停或停牌，只记录不可成交，不假设止损已实现。

"""
    minute_url="https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_mr=/CN_MarketDataService.getKLineData"
    def history_5m(c):
        from urllib.parse import urlencode
        url=minute_url+"?symbol="+symbol(c)+"&scale=5&ma=no&datalen=48"
        expected=[f"{T} {m//60:02}:{m%60:02}:00" for m in [*range(575,691,5),*range(785,901,5)]]
        r=keyed[c]
        def validate(bars):
            if [x["day"] for x in bars]!=expected:
                raise ValueError(f"historical_minute_timestamp_count={len(bars)}")
            prices=(float(bars[0]["open"]),max(float(x["high"]) for x in bars),
                    min(float(x["low"]) for x in bars),float(bars[-1]["close"]))
            if any(abs(prices[i]-r[k])>.001 for i,k in enumerate(("open","high","low","close"))):
                raise ValueError("historical_minute_OHLC_mismatch")
        try:
            raw=base.get(url)
            p=re.search(r"=\((\[.*\])\)\s*;?\s*$",raw,re.S)
            bars=json.loads(p[1]) if p else []
            validate(bars)
            return {"url":url,"bars":bars,"provider":"sina","volume_unit":"shares"}
        except (OSError,ValueError) as e:
            problem=f"{type(e).__name__}: {e}"
        alternative="https://push2his.eastmoney.com/api/qt/stock/kline/get?"+urlencode({
            "secid":("1." if c.startswith("6") else "0.")+c,"klt":5,"fqt":0,
            "beg":"20261230","end":"20261230","lmt":48,"fields1":"f1,f2,f3,f4,f5,f6",
            "fields2":"f51,f52,f53,f54,f55,f56"})
        try:
            doc=json.loads(base.get(alternative))["data"]
            if str(doc["code"])!=c:
                raise ValueError("wrong security code")
            bars=[dict(day=v[0]+":00",open=v[1],close=v[2],high=v[3],low=v[4],volume=float(v[5])*100)
                  for line in doc["klines"] if (v:=line.split(","))]
            validate(bars)
            return {"url":alternative,"bars":bars,"provider":"eastmoney","volume_unit":"shares","sina_error":problem}
        except (OSError,ValueError,TypeError,KeyError) as e:
            raise ValueError(f"新浪 {problem}；东财 {type(e).__name__}: {e}") from e
    with ThreadPoolExecutor(max_workers=2) as pool:
        minutes=dict(zip((x[0] for x in historical),pool.map(lambda c:pull(partial(history_5m,c)),(x[0] for x in historical))))
    for x in stock_records:
        if x.get("missing"): continue
        minute=minutes[x["code"].split(".")[-1]]
        if not minute["ok"]: continue
        bars=minute["value"]["bars"]
        x["minute_path_verified"]=True
        x["first_5m_high_touch"]=next((b["day"] for b in bars if float(b["high"])>=x["trigger_price"]),None)
        x["first_5m_low_breach"]=next((b["day"] for b in bars if float(b["low"])<x["abandon_price"]),None)
    dtcheck="；".join(x["name"]+"："+(f"48根与日线OHLC一致，首次触及上沿/跌破下沿的K线结束时间 {str(x.get('first_5m_high_touch') or '无')[-8:]}/{str(x.get('first_5m_low_breach') or '无')[-8:]}" if minutes[x["code"].split(".")[-1]]["ok"] else minutes[x["code"].split(".")[-1]]["error"]) for x in stock_records if not x.get("missing"))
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
    if em_promotions is not None:
        event_text+=f"；东财同口径昨封今封 {len(em_promotions['retained'])}/{em_promotions['denominator']}"
    body=f"""{header(T)}

本轮为 market_review 独立收盘研究；仅沪深，观察日 {D}。正式买点确认0只：D日竞价/量价承接及最终综合尚未发生，不是完成实盘筛选后判定没有机会。

{''.join(block(x) for x in observations)}两只观察均与电池／新能源链有关，不能视为分散风险；比亚迪单股强势也不代表汽车零部件板块回暖。

### 指数突破，个股宽度转弱

- {index_text}。新浪核验沪深 {n}/{denom}（{n/denom:.2%}），缺{denom-n}；上涨{up}、下跌{down}、平{flat}，中位{med:+.2f}%。已核成交{amt:.2f}亿元，较12月29日{oldamt:.2f}亿元变动{amtchange:+.2f}%；两日交集{len(matched_codes)}只，同代码成交变动{matched_amount_change:+.2f}%。覆盖差异与供应商成分范围均会影响总额。
- 东财行业强势：{show_sector('top')}；弱势：{show_sector('bottom')}。东财收评显示稀土、小金属和航运港口较强，机器人、军工电子和汽车零部件偏弱。相比昨日网络安全、旅游与机器人方向，今天更偏中字头和航运；机器人反转。财联社仍记录部分网络安全连板，不能等同板块全面延续。
- 非ST代理：触板{l['touched_nonst']}、收盘封板{l['sealed_nonst']}、触板未封{l['broken_nonst']}、收盘跌停{l['down_nonst']}；含ST按同一代理封住{l['sealed_all']}、收盘跌停{l['down_all']}。涨跌幅档位按冻结口径计算，是日线代理，不能复原首封、开板次数、排队或逐笔。
- 昨封今封为{len(retained)}/{len(sets[P])}，昨日非两连组续封{len(sets[T]&first)}/{len(first)}，昨日两日连续封板组当日续封{overlap}/{len(yesterday_multi)}。原分母不剔除缺报价代码（本轮缺{len(missing_prior)}只）。三日交集：{"、".join(keyed[c]["name"]+"（"+c+"）" for c in three) or "无"}。东财事件池：{event_text}。独立[Agu初版梯队]({LADDER})列最高3板；不等同交易所排队证据。
- [财联社收盘事件统计]({CLS})按其全市场、不含ST及退市股口径报41封、18只封板未遂、8只连板，封板率69%；天地源3连板，启明星辰8天4板并非4连板。该口径独立，不替换沪深代理。

### 次日情景与昨天的失败反例

- 修复：上证收复12月30日高点{sh['high']:.2f}、沪深成交至少维持{amt:.0f}亿元级，且上涨家数反超下跌、航运、稀土等强势方向向更多行业扩散；只满足指数不算。若{sh['low']:.2f}守住但宽度仍弱，按震荡；跌破{sh['low']:.2f}且下跌继续占优，放弃弱势追价。
- {scenario}
{chr(10).join(lines)}

来源：新浪逐股未复权日线（成交量股、金额元）；腾讯同日15:00以后指数与观察股OHLC；[东财收评]({NEWS})、[银行权重交叉收评]({NEWS_CHECK})、东财行业/事件接口和巨潮公告标题。BaoStock无同日归档，未登录；独立备用新浪实际用于逐股，腾讯用于交叉核验，不是第二份全市场逐股全集。

昨日观察股历史五分钟取证：{dtcheck}。盘中触价不能替代回踩、量能与板块承接；公告标题或索引不代表已核全文。逐笔、实际成交、未核公告全文与官方事件缺项继续保留。价格变化不是成交收益；实际成交胜率和净收益均留空。本报告不增加任何正式交易许可，不改冻结或风控。
"""
    val=f"""{header(P)}

12月30日补做，原12月29日冻结报告不变。{scenario} 12月30日上证收{sh['close']:.2f}，沪深成交{amt:.2f}亿元（{amtchange:+.2f}%），上涨/下跌{up}/{down}。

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
                  market_scan=dict(checked=denom,verified=n,advances=up,declines=down,flat=flat,median_change_pct=med,amount_yuan=round(amt*1e8),
                                   amount_change_pct=amtchange,matched_codes_count=len(matched_codes),matched_amount_change_pct=matched_amount_change),
                  rule_version="market_review_close_v11_shsz_verified_denominator",
                  limit_proxy=lim,continuity={"retained_codes":retained,"three_day_codes":three,"prior_multi_denominator":len(yesterday_multi),
                                             "prior_single_denominator":len(first),"prior_quoted_missing":missing_prior},
                  sources={"quotes_url":url,"sina":SINA,"cninfo":CNINFO,"baostock":"same-day archive unavailable; no login"},
                  announcements=audits,observations=observations,pool_sizes={"same_day_filter":len(ranked),"tencent_checked_up_to":8},
                  announcement_text_crosscheck=RISK,
                  snapshot_archive={"path":compact_path,"sha256_uncompressed":hashlib.sha256(raw).hexdigest()},
                  historical_validation={"source_report_id":"market-review-20261229-close-v1","scenario":scenario,"stocks":stock_records},
                  source_checks=checks,event_pools=events,em_promotions=em_promotions,minutes=minutes,news=[NEWS,NEWS_CHECK,CLS,CALENDAR,LADDER])
    save(evid,evidence)
    sources=[evid,compact_path,SINA,url,NEWS,NEWS_CHECK,CALENDAR,CLS,LADDER]+([CNINFO] if audits else [])+[v["url"] for v in events.values() if v["ok"]]+[
        x["value"]["url"] for k,x in checks.items() if k in {"top","bottom"} and x["ok"]]
    sources += [x["value"]["url"] for x in minutes.values() if x["ok"]]
    sources += [RISK[x["code6"]][0] for x in observations if x["code6"] in RISK]
    reports=[]
    runs=[]
    for rid,date,title,copy,kind,summary in (
        (RID,T,"2026-12-30 沪深收盘｜指数与个股宽度背离",body,"full_daily_research",f"核验{n}/{denom}；上涨{up}下跌{down}，沪深成交{amt:.2f}亿元；观察{len(observations)}只。"),
        (VID,P,"2026-12-29 冻结情景与双观察：12月30日验证",val,"historical_validation",scenario)):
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
    save("research_backfills/linked-market-review-20261230-v1.json",dict(research=reports,task_runs=runs))
    print(body)


if __name__=="__main__":
    main()
