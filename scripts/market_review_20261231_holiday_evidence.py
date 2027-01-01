"""Append Dec 31 supplementary evidence, without rewriting the close report."""
import gzip
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/research/"
T = "2026-12-31"
D = "2027-01-04"
P = "2026-12-30"
Q = "2026-12-29"
H = "2026-12-28"
RID = "market-review-20261231-holiday-evidence-20270101-v1"
HID = "market-review-20261228-t3-20261231-v1"
ORIG = DOC + "market-review-20261231-close-v1.md"
E0 = DOC + "market-review-20261231-evidence.json"
H0 = DOC + "market-review-20261228-evidence.json"
HP = DOC + "market-review-20261228-scenario-validation-20261229-v1.md"
CAL = "https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
ZIJIN = "https://static.cninfo.com.cn/finalpage/2026-12-24/1225741351.PDF#page=1"
EMEI = "https://static.cninfo.com.cn/finalpage/2026-12-30/1225756052.PDF"
EMEI_DISC = "https://epaper.cs.com.cn/zgzqb/images/2026/12/30/B093/zqB09330.pdf#page=1"
XZ = "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12792110&stockid=000888"
IPO = "https://www.szse.cn/aboutus/trends/news/t20261231_624605.html"
CN = ZoneInfo("Asia/Shanghai")


def get(rel):
    data = (ROOT / rel).read_bytes()
    return json.loads(gzip.decompress(data) if rel.endswith(".gz") else data)


def save(rel, obj):
    (ROOT / rel).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def stock(c):
    return bool(re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})", c))


def read_sina(d):
    f = DOC + f"market-review-{d.replace('-','')}-sina-full-compact.json.gz"
    z = get(f)
    assert z["trade_date"] == d
    rows = {r["code"]:r for a in z["rows"] if (r := dict(zip(z["fields"], a)))}
    assert len(rows) == len(z["rows"]) == z["coverage"]["verified"]
    assert all(stock(c) and 0<x["low"]<=min(x["open"],x["close"])<=max(x["open"],x["close"])<=x["high"]
               and x["volume"]>0 and x["amount"]>0 for c,x in rows.items())
    assert not z.get("volume_unit") or (z["volume_unit"],z["amount_unit"],z["adjustment"])==("shares","CNY","none")
    assert all("quote_as_of" not in x or x["quote_as_of"].startswith(d+"T") and x["quote_as_of"][11:16]>="15:00"
               for x in rows.values())
    return f, rows


def read_bao(d):
    path = f"backend/data/baostock/{d}.json"
    data = get(path)
    good = {x["code"]:x for x in data["rows"] if x.get("date")==d and stock(x["code"]) and
            x.get("volume_unit")=="shares" and x.get("adjustment")=="none" and
            0<x["low"]<=min(x["open"],x["close"])<=max(x["open"],x["close"])<=x["high"] and
            x["volume"]>0 and x["amount"]>0}
    assert data["trade_date"]==d and data["provider"]=="baostock" and len(good)==len(data["rows"])==data["coverage"]["verified"]
    return path, data, good


def events(sort, date=T):
    url = "https://push2ex.eastmoney.com/getTopicDTPool?" + urlencode(dict(
        ut="7eea3edcaed734bea9cbfc24409ed989", dpt="wz.ztzt", Pageindex=0,
        pagesize=200, sort=sort, date=date.replace("-","")))
    try:
        req=Request(url,headers={"User-Agent":"Mozilla/5.0","Referer":"https://quote.eastmoney.com/"})
        with urlopen(req,timeout=12) as response:
            obj=json.load(response)
        data=obj.get("data") or {}
        returned=len(data.get("pool") or [])
        return dict(url=url,rc=obj.get("rc"),qdate=data.get("qdate"),total=data.get("tc"),returned=returned,raw=obj,
                    valid=obj.get("rc")==0 and str(data.get("qdate"))==date.replace("-","") and returned==data.get("tc") and returned>0)
    except (OSError,ValueError,TypeError) as ex:
        return dict(url=url,error=f"{type(ex).__name__}: {ex}",valid=False)


def main():
    start=datetime.now(timezone.utc).astimezone(CN).isoformat(timespec="seconds")
    f0,sina=read_sina(T)
    bp,bao,b=read_bao(T)
    prev,_,bp1=read_bao(P)
    overlap=sorted(b.keys() & sina.keys())
    codes_only_bao=sorted(b.keys()-sina.keys())
    codes_only_sina=sorted(sina.keys()-b.keys())
    same_ohlcv=lambda a,z: all(abs(float(a[k])-float(z[k]))<=.001 for k in ("open","high","low","close","volume"))
    diffs=[c for c in overlap if not same_ohlcv(b[c],sina[c])]
    pct=lambda x:float(x["pctChg"])
    adv=sum(pct(x)>0 for x in b.values()); dec=sum(pct(x)<0 for x in b.values())
    amount=sum(x["amount"] for x in b.values())/1e8
    matched=b.keys() & bp1.keys()
    delta=(sum(b[c]["amount"] for c in matched)/sum(bp1[c]["amount"] for c in matched)-1)*100
    original= get(E0)
    # Defined by the previous report; partial breadth remains an explicit scope.
    l=original["limit_proxy"][T]
    old_down=l.get("down_nonst_rows")
    bad=events("fbt:asc")
    good=events("fund:asc")
    raw=good.get("raw",{}).get("data",{}).get("pool") or [] if good["valid"] else []
    pool=[x for x in raw if stock(("sh." if str(x.get("c","")).startswith("6") else "sz.")+str(x.get("c","")))]
    verify=[]
    for x in pool:
        code=str(x["c"]); sec=("sh." if code.startswith("6") else "sz.")+code
        q=b.get(sec)
        px=float(x["p"])/1000 if x.get("p") is not None else None
        verify.append(dict(code=code,name=x.get("n"),event_price=px,bao_close=q["close"] if q else None,
                           close_match=bool(q and px is not None and abs(q["close"]-px)<=.001)))
    pp=len(pool); confirmed=sum(x["close_match"] for x in verify)
    proxy_codes={x["code"] for x in old_down or []}
    event_codes={x["code"] for x in verify}
    proxy_only=[x for x in old_down or [] if x["code"] not in event_codes] if good["valid"] else []
    source_fields={"c":"证券代码","p":"成交价，除1000为元","qdate":"供应商事件日","tc":"供应商全范围条数"}
    checked_at=datetime.now(timezone.utc).astimezone(CN).isoformat(timespec="seconds")
    evidence=DOC+RID+"-evidence.json"
    save(evidence,dict(trade_date=T,observation_date=D,checked_at=checked_at,original=ORIG,
        BaoStock=dict(path=bp,prior_path=prev,checked=bao["coverage"]["checked"],verified=len(b),missing=bao["errors"],
                      advances=adv,declines=dec,flat=len(b)-adv-dec,amount_cny=round(amount*1e8,2),
                      paired_with_previous=len(matched),matched_amount_change_pct=delta,archive_only=True),
        comparison=dict(sina_path=f0,overlap=len(overlap),mismatched_ohlcv=diffs,ipo_exchange_notice=IPO,
                        only_bao=[b[c] for c in codes_only_bao],only_sina=[sina[c] for c in codes_only_sina]),
        eastmoney=dict(rejected_order=bad,accepted_order=good,shsz_count=pp,ohlc_check=verify,units=source_fields,
                       proxy_only=proxy_only,event_only=sorted(event_codes-proxy_codes) if good["valid"] else []),
        announcements={"601899":{"url":ZIJIN,"document":"临2026-070","additional_resource_copper_10kt":580.32,
                                 "additional_reserve_copper_10kt":548.62,"deep_rights_paperwork_in_progress":True},
                       "000888":{"issuer_pdf":EMEI,"document":"2026-45","company_text_published":EMEI_DISC,
                                 "text_mirror":XZ,"airport_revenue_effect_not_reliably_measurable":True,
                                 "static_pe_as_of_2026_12_28":50.89,"industry_static_pe":28.92}}))
    historic=[]; hist_sources=[]
    staged={}
    for date in (Q,P,T):
        p1,_,bar=read_bao(date)
        p2,snap=read_sina(date)
        hist_sources.extend((p1,p2))
        staged[date]=(bar,snap)
    for a in get(H0)["observations"]:
        c=a["code6"]; sec=("sh." if c.startswith("6") else "sz.")+c
        path=[]
        for j,(d,(ba,si)) in enumerate(staged.items(),1):
            z=ba.get(sec); aa=si.get(sec)
            path.append(dict(date=d,offset=j,bar=z,backup_match=bool(z and aa and same_ohlcv(z,aa)),
                             anchor_change=(z["close"]/a["close"]-1)*100 if z else None,
                             high_touched=z["high"]>=a["high"] if z else None,
                             low_breached=z["low"]<a["low"] if z else None,
                             open_gap_exceeded=z["open"]/a["close"]-1>.03 if z and j==1 else None))
        historic.append(dict(code=c,name=a["name"],anchor=a["close"],trigger=a["high"],floor=a["low"],path=path))
    he=DOC+HID+"-evidence.json"
    old_events=events("fund:asc",H)
    save(he,dict(date=H,checked_at=checked_at,through=T,original=H0,prior_check=HP,path=historic,
                 historical_eastmoney=old_events,
                 actual_fills=None,verified_orderbook=False,net_returns=None))
    def h(date):
        return f"研究交易日：{date}｜发布时间：北京时间 {checked_at[:16].replace('T',' ')}（UTC+8）"
    def labels(o):
        d=o["path"][-1]; z=d["bar"]
        suffix=(f"{z['open']:.2f}/{z['high']:.2f}/{z['low']:.2f}/{z['close']:.2f}元，较原价{d['anchor_change']:+.2f}%，"
                f"{'触及' if d['high_touched'] else '未触及'}上沿、{'跌破' if d['low_breached'] else '未跌破'}下沿。") if z else "缺有效日线。"
        return f"- {o['name']}（{o['code']}），原价{ o['anchor']:.2f}、原上/下沿{o['trigger']:.2f}/{o['floor']:.2f}：T+3 开/高/低/收 "+suffix
    eo=f"供应商载荷{good.get('returned')}/{good.get('total')}项，排除北交所后{pp}只，BaoStock收盘核对{confirmed}/{pp}。" if good["valid"] else f"补取未通过：{good.get('error') or good.get('returned')}。"
    text=f"""{h(T)}

1月1日休市，不另造交易日行情或新增买点。以下增补原12月31日完整报告，不改冻结价格、候选或风控。

## 紫金矿业（601899）｜原观察，不是买点

12月31日15:00未复权收27.05元。1月4日原条件：守24.54元、随后放量站稳27.19元且有色同步；高开超过3%不追，不能收回关键位、放量滞涨或板块转弱放弃。若当日实际买入，最早1月5日卖出，跌停或停牌可能无法成交。[公司公告原文]({ZIJIN})已取得：巨龙矿区相对2024年新增备案铜资源量580.32万吨、铜储量548.62万吨；部分深部矿业权证仍在办理。备案不等于矿权手续完成、当期产量或利润，不因补核抬高资格。

## 峨眉山A（000888）｜原观察，高波动

12月31日15:00未复权收23.28元。1月4日原条件：守21.53元、随后放量站稳23.68元且旅游板块同步；高开超过3%不追，失守、量增价滞或板块不跟放弃。若当日实际买入，最早1月5日卖出。[公司刊载公告]({EMEI_DISC})说明机场通航对营收和利润影响尚不可可靠测算；12月28日公告采用的静态市盈率50.89倍，行业28.92倍。这个比对有明确时点，不是1月1日新估值。

### 主备源与跌停池补核

- BaoStock 后归档未复权日线{len(b)}/{bao['coverage']['checked']}，沪深上涨{adv}、下跌{dec}、平{len(b)-adv-dec}；成交{amount:.2f}亿元。与12月30日同代码{len(matched)}只成交变动{delta:+.2f}%。和已冻结的新浪名册重叠{len(overlap)}只，OHLCV一致{len(overlap)-len(diffs)}只；两源单边覆盖分别{len(codes_only_bao)}、{len(codes_only_sina)}只，分母不混用。未登录BaoStock。
- 仅BaoStock覆盖的301698是[深交所确认当日新上市的宇隆科技]({IPO})，成交约23.49亿元，解释两源成交差额；仍不纳入原冻结名册的情绪代理和观察组。
- 东财跌停池原排序fbt:asc返回总数{bad.get('total','缺')}、实返{bad.get('returned','缺')}；改用fund:asc，{eo}事件池与原日线代理{l['down_nonst']}只分开。它不是逐笔或排队成交数据；不能覆盖官方行情所有差异。
- 名单差异：{'、'.join(x['name']+'（'+x['code']+'）收'+f"{x['close']:.2f}元" for x in proxy_only) or '无已证的代理独有证券'}。未取得供应商为何未纳入的依据，不把差异归因于停牌或除权。
- 节后仍沿用原指数与宽度情景，不用假期标题替代1月4日竞价、板块宽度与承接。无实际成交、无新正式买点。
"""
    htext=f"""{h(H)}

补做12月28日原市场观察 T+3 路径，实际追加日2027年1月1日，终点12月31日，保持12月29日原触发线和资格。每只保存T+1至T+3的未复权OHLCV及新浪交叉；本次不确认实际成交或把后来触价回填为入场。

{chr(10).join(labels(x) for x in historic)}

百亚股份在T+1已出现日高触及原上沿且日低跌破下沿，T+2/T+3继续低于失效线；日线不判断T+1先后。另尝试补取12月28日东财跌停池，供应商返回日期{old_events.get('qdate','未取到')}，{'日期正确并通过完整性校验' if old_events['valid'] else '未通过同日校验，保留原缺项'}。

原计划若12月29日买入，最早12月30日可退出；这只是合法日期，不是可成交证据。严格条件仍需要回踩、量能和板块同步；日高低无法判断同柱先后，不计胜率或净收益。
"""
    reports=[]; runs=[]
    for rid,date,body,title,sources,kind in (
        (RID,T,text,"12月31日复盘补证｜跌停池、主备源与公告", [evidence,ORIG,E0,bp,prev,f0,CAL,ZIJIN,EMEI,EMEI_DISC,XZ,IPO,bad["url"],good["url"]],"evidence_supplement"),
        (HID,H,htext,"12月28日冻结观察｜12月31日T+3补证",[he,H0,HP,*hist_sources,old_events["url"]],"historical_validation")):
        summary=title
        (ROOT/(DOC+rid+".md")).write_text(body,encoding="utf-8")
        reports.append(dict(id=rid,task_id="market_review",track="market_review",date=date,market_date=date,
            title=title,body=body,summary=summary,sources=sources,source_urls=[s for s in sources if s.startswith("https:")],
            report_type=kind,status="completed",published_at=checked_at,recorded_at=checked_at,analysis_completed=True,
            eligible_for_integrated_research=False,run_id=rid,recommendation_ids=[],formal_candidate_count=0,
            verified_fill_count=0,actual_trade_win_rate_pct=None,actual_net_return_pct=None,buy_order_allowed=False))
        runs.append(dict(id=rid+"-receipt",run_id=rid,task_id="market_review",date=date,trigger="manual_backfill",
                        started_at=start,completed_at=checked_at,recorded_at=checked_at,status="completed",analysis_completed=True,
                        eligible_for_integrated_research=False,summary=summary,report_ids=[rid],recommendation_ids=[],sources=sources))
    save("research_backfills/linked-market-review-20261231-holiday-20270101-v1.json",dict(research=reports,task_runs=runs))
    print(text,htext)


if __name__=="__main__":
    main()
