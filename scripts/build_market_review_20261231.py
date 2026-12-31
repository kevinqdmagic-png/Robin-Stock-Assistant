"""Dec 31 SH/SZ close and append-only validation of frozen observations."""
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
T, P, P2, D, EXIT = "2026-12-31", "2026-12-30", "2026-12-29", "2027-01-04", "2027-01-05"
RID = "market-review-20261231-close-v1"
VID = "market-review-20261230-scenario-validation-20261231-v1"
DIR = "docs/research/"
PREFIX = DIR + "market-review-20261231-"
SINA = "https://hq.sinajs.cn/"
NEWS = "https://fund.eastmoney.com/a/202612313969147062.html"
NEWS_CHECK = "https://finance.eastmoney.com/a/202612313969152582.html"
LADDER = "https://www.kanpanba.com/"
RISK = {
    "000888": ("https://stock.cfi.cn/p20261229004549.html",
               "巨潮原PDF下载返回555；公司公告全文镜像显示12月25、28、29日收盘涨幅偏离值累计超过20%，公司称无应披露未披露重大事项。样本昨跌7.91%、今涨8.13%，反弹不消除异常波动风险"),
    "601899": ("https://static.cninfo.com.cn/finalpage/2026-12-24/1225741351.PDF",
               "巨潮列有巨龙矿区新增资源储量通过评审备案公告，但PDF下载返回555，未核正文，不把储量当产量或利润；当日上涨8.90%，存在节后金属价格跳空风险"),
}
THEME_RISK = "https://static.cninfo.com.cn/finalpage/2026-12-26/1225746953.PDF#page=1"
WEAK_CHECK = "https://m.10jqka.com.cn/20261231/c683471617.shtml"
CNINFO = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
CALENDAR = "https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
CLS = "https://api3.cls.cn/share/subject/1103?os=CailianpressWeb&sv=838"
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
    return {k:v for k,v in rows.items() if v["quote_time"][:8]=="20261231" and v["quote_time"][8:12]>="1500"}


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
    focus={"网络安全/软件":["002212","002912","003029","601360","688561","300768"],
           "有色":["603993","603979","601168","000737"],"银行":["601288","601328","601825","600919"],
           "汽车链":["301225","301398","301529","002048"]}
    comparisons={label:[dict(code=c,name=keyed[c]["name"],today=keyed[c]["pctChg"],
                             prior=old_keyed[c]["pctChg"] if c in old_keyed else None)
                        for c in codes if c in keyed] for label,codes in focus.items()}
    comparison_text="；".join(f"{label}："+
        "、".join(f"{a['name']} {a['today']:+.2f}%（昨 {a['prior']:+.2f}%）" if a["prior"] is not None
                 else f"{a['name']} {a['today']:+.2f}%（昨缺）" for a in rowset)
        for label,rowset in comparisons.items())
    matched_codes = sorted(old_keyed.keys() & keyed.keys())
    matched_amount_change = 100 * (sum(keyed[c]["amount"] for c in matched_codes)
                                   / sum(old_keyed[c]["amount"] for c in matched_codes) - 1)
    med = statistics.median(x["pctChg"] for x in rows)
    past_bao={}
    for d in (P2,P):
        snap=base.load(ROOT/"backend/data/baostock"/f"{d}.json")
        good={x["code"]:x for x in snap["rows"] if x.get("date")==d and x.get("volume_unit")=="shares"
              and x.get("adjustment")=="none" and re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})",x["code"])
              and all(isinstance(x[k],(float,int)) for k in ("open","high","low","close","amount","volume"))
              and 0<x["low"]<=min(x["open"],x["close"])<=max(x["open"],x["close"])<=x["high"]
              and x["amount"]>0 and x["volume"]>0}
        independent={x["code"]:x for x in snaps[d]["rows"]}
        matched=good.keys() & independent.keys()
        past_bao[d]=dict(path=f"backend/data/baostock/{d}.json",valid=len(good),checked=snap["coverage"]["checked"],
                         overlap=len(matched),ohlcv_matched=sum(all(abs(good[c][k]-independent[c][k])<.001
                         for k in ("open","high","low","close","volume")) for c in matched))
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
    historical=(("002709","天赐材料",25.62,25.72,23.70),("002594","比亚迪",77.93,78.48,75.80))
    older=(("002268","电科网安",31.55,32.01,29.00),("688498","源杰科技",716.80,727.99,683.52))
    indexes=["sh000001","sz399001","sz399006","sh000688"]
    url="https://qt.gtimg.cn/q="+",".join(indexes+[symbol(x[0]) for x in historical+older]+[symbol(x["code6"]) for x in ranked[:8]])
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs={k:pool.submit(pull,f) for k,f in {"quotes":partial(quote,url),"top":partial(sector,1),"bottom":partial(sector,0)}.items()}
        events={k:pool.submit(prior.event_pool,p,d) for k,p,d in (
            ("sealed","getTopicZTPool","20261231"),("broken","getTopicZBPool","20261231"),
            ("down","getTopicDTPool","20261231"),("prior_sealed","getTopicZTPool","20261230"))}
    checks={k:v.result() for k,v in jobs.items()}
    events={k:v.result() for k,v in events.items()}
    prior_evidence=base.load(ROOT / "docs/research/market-review-20261230-evidence.json")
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
                "tabName":"fulltext","stock":"","searchkey":x["name"],"seDate":"2026-12-01~2026-12-31"}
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
    scenario=(f"原修复情景：上证日高{sh['high']:.2f}、收{sh['close']:.2f}对照前高3591.59；"
              f"盘中{'越过' if sh['high']>3591.59 else '未越过'}、收盘{'站上' if sh['close']>3591.59 else '未站上'}前高。"
              f"成交{'达到' if amt>=oldamt else '未达到'}前日水平，宽度{'由昨日跌多转为涨多' if up>down else '仍为跌多'}。"
              "指数、成交和宽度需同时验证。昨日要求跟踪的航运与稀土不等于今天的完整主线；不能仅据前三项判定原先行业条件也成立。")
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
            lines.append(f"- {name}（{c}）：缺31日同日行情，保留欠项。")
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
            risk+=f"。[公告核查记录]({source})：{fact}"
        return f"""## **{x['name']}（{x['code6']}）**

待综合观察；非最终双标、非正式买点。12月31日15:00不复权收盘{x['close']:.2f}元（开/高/低{x['open']:.2f}/{x['high']:.2f}/{x['low']:.2f}），{x['pctChg']:+.2f}%，成交{x['amount']/1e8:.2f}亿元，收盘位置CLV {x['clv']:.3f}；新浪与腾讯OHLC一致。

1月4日仅观察回踩守住{x['low']:.2f}元、随后放量站稳{x['high']:.2f}元且板块同步转强；高开超过3%不追，平开等回踩确认，弱开不能收回关键位则放弃；放量滞涨、板块转弱同样放弃。{risk}。若1月4日实际买入，T+1最早2027年1月5日退出；若跌停或停牌，只记录不可成交，不假设止损已实现。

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
            "beg":"20261231","end":"20261231","lmt":48,"fields1":"f1,f2,f3,f4,f5,f6",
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
    older_rows=[]
    for c,name,anchor,ceiling,floor in older:
        now,prev=keyed.get(c),old_keyed.get(c)
        older_rows.append(dict(code=c,name=name,anchor=anchor,ceiling=ceiling,floor=floor,current=now,prior=prev,
                               tencent_match=bool(now and match(now,c)),
                               price_change_pct=(now["close"]/anchor-1)*100 if now else None))
    older_lines="\n".join(
        f"- {a['name']}（{a['code']}）：12月31日开/高/低/收 " +
        "/".join(f"{a['current'][f]:.2f}" for f in ("open","high","low","close"))+
        f" 元，较12月29日冻结原价 {a['anchor']:.2f} 元变动 {a['price_change_pct']:+.2f}%；" +
        f"日高{'达到' if a['current']['high']>=a['ceiling'] else '未达到'}原上沿 {a['ceiling']:.2f} 元，" +
        f"日低{'跌破' if a['current']['low']<a['floor'] else '未跌破'}原下沿 {a['floor']:.2f} 元。"
        if a["current"] else f"- {a['name']}（{a['code']}）：缺收盘数据，保留。"
        for a in older_rows)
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

{''.join(block(x) for x in observations)}观察标的来自同一套日线筛选；个股排名不等同板块普涨，也不等同最终综合。

### 沪指收复3600，成长与宽度共振

- {index_text}。从前一交易日BaoStock名册冻结沪深分母，新浪核验 {n}/{denom}（{n/denom:.2%}），缺{denom-n}，新上市证券若不在旧名册则不计；上涨{up}、下跌{down}、平{flat}，中位{med:+.2f}%。已核成交{amt:.2f}亿元，较12月30日{oldamt:.2f}亿元变动{amtchange:+.2f}%；两日交集{len(matched_codes)}只，同代码成交变动{matched_amount_change:+.2f}%。交叉收评的沪深成交约13094亿元，不把覆盖差额填回样本，也不使用含北交所的宽度。
- 东财行业强势：{show_sector('top')}；弱势：{show_sector('bottom')}。软件开发、计算机设备和通信服务领涨。网络安全昨天已有连板，今天从少数连续封板扩散至多只首板、大市值标的与科创板；机器人相较昨日修复，但不能把午间异动当作收盘主线。银行午盘偏弱；以收盘行业表衡量强弱，不将单一行业表现外推。
- 非ST代理：触板{l['touched_nonst']}、收盘封板{l['sealed_nonst']}、触板未封{l['broken_nonst']}、收盘跌停{l['down_nonst']}；含ST按同一代理封住{l['sealed_all']}、收盘跌停{l['down_all']}。涨跌幅档位按冻结口径计算，是日线代理，不能复原首封、开板次数、排队或逐笔。
- 昨封今封为{len(retained)}/{len(sets[P])}，昨日非两连组续封{len(sets[T]&first)}/{len(first)}，昨日两日连续封板组当日续封{overlap}/{len(yesterday_multi)}。原分母不剔除缺报价代码（本轮缺{len(missing_prior)}只）。三日交集：{"、".join(keyed[c]["name"]+"（"+c+"）" for c in three) or "无"}。东财事件池：{event_text}。独立[市场魔方梯队交叉核对]({LADDER})列最高3板；不等同交易所排队证据。
- [财联社收盘事件统计]({CLS})按其全市场、不含ST及退市股口径报77封、19只封板未遂、7只连板，封板率约80%；中新赛克、吉大正元与天普股份3连板，天融信12天7板不是7连板。该口径独立，不替换沪深代理。
- 强弱对照：[收盘交叉来源]({WEAK_CHECK})显示数据安全等领涨，银行、酒店餐饮和地产开发相对落后。三六零和科创方向的扩散比单看连板股更有信息量，但节前单日放量不证明节后持续。[天融信12月26日异常波动公告原文]({THEME_RISK})明确相关新业务尚未形成足以支持题材预期的收入规模，并提示估值风险；题材扩散不等于收入兑现。
- 日线定点核对（代表样本，不是板块全体）：{comparison_text}。

### 次日情景与昨天的失败反例

- 延续：上证站稳12月31日高点{sh['high']:.2f}、沪深成交至少维持{amt:.0f}亿元级、上涨家数仍超过下跌，且网络安全及软件、计算机方向不只高标上涨；只满足指数不算。若{sh['low']:.2f}守住但上涨收窄、封板分歧增加，按震荡轮动；跌破{sh['low']:.2f}且下跌家数重新占优，放弃追价。
- {scenario}
{chr(10).join(lines)}

来源：新浪逐股未复权日线（成交量股、金额元）；腾讯同日15:00以后指数与观察股OHLC；[东财收评]({NEWS})、[交叉收评]({NEWS_CHECK})、东财行业/事件接口和巨潮公告标题。本轮开始时无可复用的同日BaoStock归档，未登录；独立备用新浪实际用于逐股，腾讯用于交叉核验，不是第二份全市场逐股全集。

复用两天BaoStock档案做历史底表同代码核对：{P2}有效{past_bao[P2]['valid']}/{past_bao[P2]['checked']}，与新浪重合{past_bao[P2]['overlap']}、OHLCV一致{past_bao[P2]['ohlcv_matched']}；{P}有效{past_bao[P]['valid']}/{past_bao[P]['checked']}，重合{past_bao[P]['overlap']}、OHLCV一致{past_bao[P]['ohlcv_matched']}。日间宽度和成交变动统一用新浪口径，未跨源拼接。

昨日观察股历史五分钟取证：{dtcheck}。盘中触价不能替代回踩、量能与板块承接；公告标题或索引不代表已核全文。逐笔、实际成交、未核公告全文与官方事件缺项继续保留。价格变化不是成交收益；实际成交胜率和净收益均留空。本报告不增加任何正式交易许可，不改冻结或风控。
"""
    val=f"""{header(P)}

12月31日补做，原12月30日冻结报告不变。{scenario} 12月31日上证收{sh['close']:.2f}，沪深成交{amt:.2f}亿元（{amtchange:+.2f}%），上涨/下跌{up}/{down}。

{chr(10).join(lines)}

五分钟补核：{dtcheck}。五分钟不是逐笔；不能由日高、日低或五分钟推断同一柱内先后、板块承接或实际成交。无实盘胜率、净收益、退出质量实证；未验部分保留。
"""
    old_report=f"""{header(P2)}

补做12月29日冻结观察的T+2收盘证据。12月30日已有独立T+1验证；两只原上沿当日均未触及，源杰科技还先跌破原下沿。本次只跟踪同一两只，不补记买点，也不将可能的节前修复回填为上日成交。

{older_lines}

来源：同日报价与原冻结报告。12月31日是原观察日买入后的首个合法退出日，但未证实买入，因此不计算实际退出、胜率或净收益。这里只验证收盘价格路径，未验证反弹期间可成交性。
"""
    fields=["code","name","preclose","open","high","low","close","volume","amount","pctChg","quote_as_of"]
    compact={k:snaps[T][k] for k in ("provider","trade_date","exchange_scope","coverage","errors")}
    compact.update(fields=fields,rows=[[x.get(k) for k in fields] for x in rows],
                   adjustment="none",volume_unit="shares",amount_unit="CNY",
                   universe_source=past_bao[P]["path"],collected_at=snaps[T].get("collected_at"))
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
                  announcement_text_crosscheck=RISK,theme_risk_url=THEME_RISK,past_baostock_audit=past_bao,
                  snapshot_archive={"path":compact_path,"sha256_uncompressed":hashlib.sha256(raw).hexdigest()},
                  historical_validation={"source_report_id":"market-review-20261230-close-v1","scenario":scenario,"stocks":stock_records},
                  older_t2=older_rows,sector_comparisons=comparisons,source_checks=checks,event_pools=events,em_promotions=em_promotions,minutes=minutes,news=[NEWS,NEWS_CHECK,CLS,CALENDAR,LADDER,THEME_RISK,WEAK_CHECK])
    save(evid,evidence)
    sources=[evid,compact_path,SINA,url,NEWS,NEWS_CHECK,CALENDAR,CLS,LADDER]+([CNINFO] if audits else [])+[v["url"] for v in events.values() if v["ok"]]+[
        x["value"]["url"] for k,x in checks.items() if k in {"top","bottom"} and x["ok"]]
    sources += [x["value"]["url"] for x in minutes.values() if x["ok"]]
    sources += [THEME_RISK,WEAK_CHECK]+[x["path"] for x in past_bao.values()]
    sources += [RISK[x["code6"]][0] for x in observations if x["code6"] in RISK]
    sources += [DIR+"market-review-20261229-close-v1.md",DIR+"market-review-20261229-scenario-validation-20261230-v1.md",DIR+"market-review-20261230-close-v1.md"]
    reports=[]
    runs=[]
    for rid,date,title,copy,kind,summary in (
        (RID,T,"2026-12-31 沪深收盘｜广度修复，网络安全扩散",body,"full_daily_research",f"核验{n}/{denom}；上涨{up}下跌{down}，沪深成交{amt:.2f}亿元；观察{len(observations)}只。"),
        (VID,P,"2026-12-30 冻结情景与双观察：12月31日验证",val,"historical_validation",scenario),
        ("market-review-20261229-t2-20261231-v1",P2,"12月29日冻结观察：12月31日T+2验证",old_report,"historical_validation","保留两只原样本，核验T+2价格路径，不补填成交。")):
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
    save("research_backfills/linked-market-review-20261231-v1.json",dict(research=reports,task_runs=runs))
    print(body)


if __name__=="__main__":
    main()
