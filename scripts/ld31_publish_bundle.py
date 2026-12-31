"""Render and link the two independent daily reports and historical supplement."""
from collections import Counter,defaultdict
import ld31_run as current
from ld24_low import *
from ld24_collect import OUT,EM

YUE="https://www.thepaper.cn/newsDetail_forward_34823971"
COPPER="https://www.whitehouse.gov/fact-sheets/2026/12/fact-sheet-president-donald-j-trump-addresses-national-security-risks-by-protecting-the-american-copper-refining-industry/"
ZG="https://static.cninfo.com.cn/finalpage/2026-12-23/1225738649.PDF"
LM="https://static.cninfo.com.cn/finalpage/2026-12-18/1225732101.PDF"
HT="https://star.sse.com.cn/disclosure/listedinfo/announcement/c/new/2026-12-29/688066_20261229_5MSF.pdf"
TP="https://static.cninfo.com.cn/finalpage/2026-12-26/1225746731.PDF#page=1"
RS="https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?CompanyCode=80175260&gather=1&id=12787141"
QC="https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?CompanyCode=10001128&gather=1&id=12788397"
DH="https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=12787361&stockid=002221"
QM="https://epaper.stcn.com/att/202612/30/ZQ30B122-XM-ZN_eBook.pdf#page=1"
LOW_RISK_CODES={"605255","002221"}
DP=BASE+"dragon-tiger-20261230-evidence.json.gz"
HP=BASE+"dragon-tiger-20261230-followup-20261231-evidence.json.gz"
HID="dragon-tiger-20261230-followup-20261231-v1"
SUMMARY="low-dragon-20261231-execution-summary-v1"
BUNDLE="research_backfills/linked-low-dragon-20261231-v1.json"
EXIT="2027-01-05"
CATEGORY=BASE+"dragon-tiger-20261231-sse-category.json.gz"

def pf(v): return f"{v:+.2f}%" if v is not None else "缺"
def linked_risk(c,a,e):
    v=risk(c,a,e)
    links=a.get(c,{}).get("flags",[])[:2]
    return v+(" 原公告："+"、".join(f"[{x['title']}]({x['url']})" for x in links)+"。" if links else "")
def grade(x):
    return ("；活动广池同行仅 "+str(x["peer_sync"]["n"])+" 只" if x.get("peer_sync") else "；缺独立行业广度")
def low_body(l,s):
    in_scope=l["new_samples"]; track=l["old_tracking"]
    a,e=l["announcement_audit"]["ok"],l["announcement_audit"]["errors"]
    text=header(T,s)+"\n\n"
    for x in [x for x in in_scope if x["code"] not in LOW_RISK_CODES][:2]:
        riskline=linked_risk(x["code"],a,e)
        peers=[p for p in l["screened"] if x.get("industry") and p.get("industry")==x["industry"] and p["code"]!=x["code"]]
        signs=sum(z["pct"]>0 for z in peers)
        riskline+=f" 同业广池{signs}/{len(peers)}只上涨；少于3只不判板块共振。" if len(peers)<3 else f" 同业广池{signs}/{len(peers)}只上涨，仅样本对照。"
        if x["code"] in {"000737","600362"}:
            riskline+=" 与另一观察股同受铜价与外部政策波动，且当日已接近主板涨停幅度；不视作分散风险或已证实的公司利好。"
        if x["code"]=="002593": riskline+=f" [12月30日公告全文镜像]({RS})为子公司融资担保进展，不视为经营催化。"
        if x["code"]=="002487" and a.get(x["code"],{}).get("matched")==0: riskline="巨潮标题查询返回0条，不能判断无公告风险。"
        text+=f"""## **{x['name']}（{x['code']}）**

资格：低位栏目待综合观察；不是最终双标或正式买点。12月31日15:00未复权收 **{x['close']:.2f}元**；{x['model']}，120日位置 {x['position120']:.1%}，RV20 {x['rvol20']:.2f}，CLV {x['clv']:.3f}。1月4日仅在守住 **{x['low']:.2f}元**、随后放量站稳 **{x['high']:.2f}元**、板块同步时继续观察；跌破不收复、高开超过3%或量增价不进则放弃。{riskline} 若1月4日实际买入，最早 {EXIT} 卖出，跌停或停牌可能无法成交。

"""
    risky=next((x for x in in_scope if x["code"]=="605255"),None)
    if risky:
        text+=f"## **天普股份（605255）**\n\n只保留为风险反例，不供综合候选。12月31日15:00收 {risky['close']:.2f} 元，RV20 {risky['rvol20']:.2f}；低区间位置和强收盘不能覆盖已披露风险。[公司风险公告]({TP})确认收到行政处罚事先告知书，不是最终处罚决定。原样本保留，不追、不设置买入触发。\n\n"
    debt=next((x for x in in_scope if x["code"]=="002221"),None)
    if debt:
        text+=f"## **东华能源（002221）**\n\n低位形态过筛但只留风险对照，不供本栏综合观察。12月31日15:00收 {debt['close']:.2f} 元、RV20 {debt['rvol20']:.2f}。[公司异动公告全文镜像]({DH})披露子公司1.70亿元逾期贷款通过授信重检、拟办理转贷，不等于清偿。保留原始形态分和跟踪，不追加买入触发。\n\n"
    failures=sum(bool(t["first_observed_invalidation"]) for t in track)
    usable=sum(x["current_ohlcv"] is not None for x in track)
    matured=[x for x in track if x["calendar_age"]>=30]
    mature_values=[x for x in matured if x["natural"][-1]["close_change_pct"] is not None]
    groups=defaultdict(list)
    for x in mature_values:
        if x["eligible"]: groups[x["model"] or "既有模型未详"].append(x)
    late=[x for x in track if x["date"]=="2026-12-30"]
    positive=sum((x["current_close_change_pct"] or 0)>0 for x in late)
    broken=sum(bool(x["first_observed_invalidation"]) for x in late)
    shape=Counter(k for x in l["screened"] for k,v in x["model_checks"].items() if v is True)
    text+=f"""### 分析与原样本

- 复用新浪沪深 **{l['coverage']['verified']}/{l['coverage']['checked']}** 条同日未复权日线，股、元口径；独立量价广池历史 {len(l["screened"])}/120。维持低位栏既有门槛：120日位置≤50%、RV20≥1.2、CLV≥0.55、当日涨幅0.5%–10.5%，剔除风险标记。已筛全120只，{len(l['all_pass_codes'])}只过单日筛选；冻结前{len(in_scope)}只作为研究样本，其余保留在原始证据。板块同行存量以量价同期样本为辅，不能代替板块宽度。形态不能证明主力身份、建仓完成或事件与上涨之间存在因果关系。
- 按五类逐项还原：低位放量、平台突破、日线分歧、回踩代理都有逐股字段；“主升第一次”缺完整波段确认，不把普通日线分歧代理等同首次分歧；真实催化只引用原文，未确认的留缺。涨停或强势收盘不证明连续承接；高量假突破、低收盘位置和未过门槛案例逐股保留，不纳入当日低位观察。
- 催化与量价分拆：[美国白宫12月30日原文]({COPPER})称自2027年1月1日起对精炼铜进口加征15%关税，属可核时间一致的行业公共事件。今日前五集中于有色链，北方铜业、江西铜业的放量与板块走强同时发生；不因此推断某公司获利或事件驱动所有个股。无公司公告证明直接影响者，个股催化维持未确认。假突破反例科安达RV20约7.43但收回前20日高点内；蒙草生态RV20约5.37却下跌15.60%，两者保留于量价反例档案。
- 冻结广池结构可重叠：低位放量代理{shape['low_volume_start_proxy']}，平台突破{shape['platform_break']}，日线分歧代理{shape['daily_disagreement_proxy']}，回踩代理{shape['pullback_proxy']}。12月30日原组{len(late)}条，今日正价格变化{positive}条、收盘跌破原失效线{broken}条。保留无触发与亏损，不事后移除风险对照。
- 旧冻结 **{len(track)}** 条，今天有收盘 **{usable}/{len(track)}**，累计观察到跌破原收盘失效线 **{failures}** 条；若历史行情有缺，记“首次可见跌破”，不冒充首次交易时点。保存自然日1/3/5/10/15/20/30与交易日5/10/20/30分开结果；自然日休市回看最近应交易日，缺数据不跨过缺失交易日。满30个自然日 {len(matured)} 条，节点价格可核 {len(mature_values)} 条；未验证原锚点仍保留，但不进模型统计。
- 30日失败只区分已观察到穿越原线、未观察到穿越但收盘负变化、或证据不足；不归因给未知资金。未验成交者的净收益和成交胜率均留空。正式买点0，系D日实际承接与最终综合尚未确认。

|本日冻结|模型|收盘|RV5/10/20|120日位置|原失效收盘线|
|---|---|---:|---|---:|---:|
"""
    for x in in_scope:
        text+=f"|{x['name']} {x['code']}|{x['model']}|{x['close']:.2f}|{fmt(x['rvol5'])}/{fmt(x['rvol10'])}/{fmt(x['rvol20'])}|{x['position120']:.1%}|{x['low']:.2f}|\n"
    text+="\n|原模型：自然日30|可核样本|正变化|平均/中位价格变化|观察到破线|\n|---|---:|---:|---|---:|\n"
    for key,xs in sorted(groups.items()):
        vv=[x["natural"][-1]["close_change_pct"] for x in xs]
        text+=f"|{key}|{len(vv)}|{sum(z>0 for z in vv)}|{pf(mean(vv))}/{pf(median(vv))}|{sum(bool(x['mature30_first_observed_invalidation']) for x in xs)}|\n"
    text+="\n同T BaoStock 未归档、未发起登录；独立新浪全域与量价逐股日线已核。巨潮标题检查不代替公告原文；有缺失逐项保留。\n"
    return text

def dragon_historical(cur, prior=DP, original="2026-12-30", path=HP):
    rows=get(prior)["events"]; anchors={}
    for x in rows:
        z=anchors.setdefault(x["code"],{"code":x["code"],"name":x["name"],"anchor":x["close"],"trade_ids":[]})
        if abs(z["anchor"]-x["close"])>.011: z["ambiguous_anchor"]=True
        z["trade_ids"].append(x["trade_id"])
    bydate={T:cur}
    for x in anchors.values():
        x["checks"]={}
        for day,bycode in bydate.items():
            r=bycode.get(x["code"])
            if r and x["anchor"]>0 and not x.get("ambiguous_anchor"):
                x["checks"][day]={"bar":{k:r[k] for k in ("open","high","low","close","volume")},
                    "price_close_change_pct":(r["close"]/x["anchor"]-1)*100,
                    "day_high_pct":(r["high"]/x["anchor"]-1)*100,"day_low_pct":(r["low"]/x["anchor"]-1)*100}
            else: x["checks"][day]=None
    diagnostic={"code":"688066","date":T,"sina":"insufficient_or_stale_history","eastmoney":"code=688066,same_date_bars=0,expected=1",
                "tencent":{"url":"https://qt.gtimg.cn/q=sh688066","as_of":"20261231161456","open":0,"high":0,"low":0,"displayed_close":.96,"preclose":.96},
                "risk_notice":HT,"conclusion":"No validated traded OHLCV; no suspension conclusion from quote alone"}
    result={"date":original,"checked_as_of":T,"original_event_count":len(rows),"price_anchors":list(anchors.values()),
        "missing_688066_diagnostics":diagnostic if "688066" in anchors and anchors["688066"]["checks"][T] is None else None,
        "actual_fill_rate":None,"net_return":None}
    write(path,result)
    return result
def dragon_body(d,l,s):
    events=d["events"]; summary=d["summary"]; audit=d["announcement_audit"]
    uniq=sorted((x for x in events if x.get("score") is not None),key=lambda x:x["score"],reverse=True)
    seq=[]
    for c in d["confirmed_observations"]:
        seq.append(next(x for x in uniq if x["code"]==c))
    body=header(T,s)+"\n\n"
    for x in seq[:2]:
        q=x["price_ohlcv"]; b=x["seat"]
        m=x.get("volume_price",{})
        position=fmt(m["position120"]*100)+"%" if m.get("position120") is not None else "未核"
        detail_risk=linked_risk(x["code"],audit["ok"],audit["errors"])
        if x["code"]=="000938":
            detail_risk+=f" [巨潮原文]({ZG})确认子公司已签两笔对优特香港担保，分别涉及最高主债权本金2亿元人民币和贷款本金1450万美元；不等于已发生等额损失。"
        if x["code"]=="603993":
            detail_risk+=f" [巨潮原文]({LM})确认多项新增担保列于前期预计额度内，公告日披露逾期担保0；不是经营催化。卖侧最大席位占比58.2%，需防集中卖压。"
        if x["code"]=="000837": detail_risk+=f" [12月30日异常波动公告全文镜像]({QC})；叠加高位和集中度，不追加速。"
        body+=f"""## **{x['name']}（{x['code']}）**

资格：龙虎榜独立观察，非最终双标或正式买点。12月31日15:00未复权收 **{q['close']:.2f}元**。单日普通席位买 **{b['buy']/1e8:.2f}亿**、卖 **{b['sell']/1e8:.2f}亿**、净 **{b['net']/1e8:+.2f}亿**；机构专用净 **{b['institution_net']/1e8:+.2f}亿**、股通净 **{b['connect_net']/1e8:+.2f}亿**。买侧最大席位占披露并集买额 {x['buy_concentration']:.1%}，卖侧 {x['sell_concentration']:.1%}。行业 {m.get('industry') or '未核'}，RV20 {fmt(m.get('rvol20'))}、120日区间位置 {position}，席位不确认最终账户。

1月4日观察先守住 **{q['low']:.2f}元**、再放量站稳 **{q['high']:.2f}元**并确认板块承接；高开超过3%不追，失守不能收复或放量滞涨时放弃。{detail_risk} 若1月4日实际进入，最早 {EXIT} 退出；跌停、停牌或排队可能无法退出。

"""
    n=Counter(x["period"] for x in events); dup=sum(x.get("duplicate") is True for x in events)
    funding=[x for x in events if "融资买入数量" in x["reason"]]
    cats=[x["name"] for x in events if x["period"]=="严重异常分类"]
    rest=[x for x in events if x.get("seat") and x["change_pct"]<0 and x["seat"]["net"]>0 and x["period"]=="单日" and not x.get("duplicate")]
    rest.sort(key=lambda x:x["seat"]["net"],reverse=True)
    body+=f"""### 名单、成交口径与反证

- 东财当日公开名单全部市场 {summary['raw_list_total']} 项，过滤后沪深 **{len(events)}** 项，范围外记录不下载席位。沪深个股请求 **{summary['sides_obtained']}/{summary['side_requests']}** 个买卖侧；初取失败：{summary["side_first_attempt_errors"] or "无"}；补取后仍缺：{summary["side_remaining_errors"] or "无"}。逐TRADE_ID独立处理，单日 {n['单日']}、普通多日 {n['多日']}、严重异常分类 {n['严重异常分类']}。普通事件两侧齐全 {summary['ordinary_with_two_sides']}/{summary['ordinary']}，且与交易所同类披露的两侧逐项金额核对 {summary['amount_match']}/{summary['ordinary']}。不将买榜卖额和卖榜买额遗漏；按同一区间精确去两侧重复，另有 {dup} 个同一区间重合原因只计一次。不同区间不相加。
- 深交所分页 **{summary['szse_pages'][0]}/{summary['szse_pages'][1]}**、明细 **{summary['szse_details'][0]}/{summary['szse_details'][1]}**，上交所主板 {summary['sse_main_parsed']} 个两侧披露段，科创板 {summary['sse_star_parsed']} 条原文记录。若首取失败，先用同日官方参数复核；实际首错与补证结果见原始档案。主板席位元、科创板万元折元；科创板四舍五入逐席容差50元，深交所披露取整容差1元。严重异常投资者分类另存，不计算普通席位净额或集中度。
- 融资买入特项 {len(funding)} 条，按原名单单独保留，不与普通席位混算。严重异常分类：{'、'.join(cats) or '无'}，不把 A00 与子类相加。交易所源错误：{summary["official_errors"] or "无"}。深市明细缺项：{summary["szse_detail_errors"] or "无"}；其他披露类型的空载荷保留在原始证据，不当作成功分类。
- *ST亿晶分类初次超时，按原十日跌幅分类 Z6 精确重取；成功也只代表投资者分类公开，不转成机构专用或普通营业部席位。两只观察均为单日披露，洛阳钼业买卖侧集中度均超过一半，较紫光股份更集中。
- 板块/位置对照：优先复用量价广池，同日缺项为展示候选有界补取，仍缺即保留。不把行业标签当行业扩散。[澎湃收评]({YUE})记录计算机、铜与汽车链较强，银行偏弱；不代表高位自动有承接。公告正文未核的风险单列，不以标题判断具体影响。
- 净买为正并非有效承接：对照净买与收盘走弱的背离，以及买席占比过高带来的集中风险。
- 若观察股处在120日区间顶部，须单列位置和席位集中风险；低位且披露净买，也须等待次日回踩与板块同步。
- 收盘下跌而单日披露并集净买为正的对照仍保留：{('；'.join(x['name']+' '+pf(x['change_pct'])+' / 净'+f"{x['seat']['net']/1e8:+.2f}亿" for x in rest[:5]) or '本次无此类已核对照')}。净买、席位上榜和资金行为没有确定因果；营业部画像只统计披露名称出现频次，不识别真实账户或持仓周期。正式买点0，仍无D日真实竞价、盘口、实盘成交证据。

|代码|原始事件|类型|买/卖/净（亿元）|机构净/股通净（亿元）|最大买/卖席位占比|交易所核对|
|---|---|---|---|---|---|---|
"""
    for x in events:
        z=x.get("seat") or {}; toamt=lambda k:fmt(z[k]/1e8) if k in z else "不适用"
        c1,c2=x.get("buy_concentration"),x.get("sell_concentration")
        period_label="融资买入特项" if "融资买入数量" in x["reason"] else x["period"]
        body+=f"|{x['code']}|{x['reason']}|{period_label}{'/同区间重复' if x.get('duplicate') else ''}|{toamt('buy')}/{toamt('sell')}/{toamt('net')}|{toamt('institution_net')}/{toamt('connect_net')}|{fmt(c1*100 if c1 is not None else None)}/{fmt(c2*100 if c2 is not None else None)}%|{','.join(m['source'] for m in x['official_amount_matches']) or ('分类原文' if x.get('official_classifications') else '未匹配')}|\n"
    return body

def package():
    l=get(LPE); d=get(DTE); _,cur=snapshot(); h=dragon_historical(cur)
    t2src=BASE+"dragon-tiger-20261229-evidence.json.gz"
    t2path=BASE+"dragon-tiger-20261229-t2-20261231-evidence.json.gz"
    t2=dragon_historical(cur,t2src,"2026-12-29",t2path)
    s=stamp(); raw=get(OUT)
    lpbody=low_body(l,s); dtbody=dragon_body(d,l,s)
    st=[l["status"],d["status"]]; comb="completed" if all(x=="completed" for x in st) else "partial"
    ht=header("2026-12-30",s)+"\n\n12月31日补验：沿用原龙虎榜日期收盘锚点，按股票去重，不把同股多事件当独立收益。本次只报告T+1，不与其他期限混算。\n\n"
    hl=[]
    for day in (T,):
        vals=[r["checks"][day]["price_close_change_pct"] for r in h["price_anchors"] if r["checks"][day]]
        n=len(h["price_anchors"]); hl.append(len(vals)==n)
        absent=[r["code"] for r in h["price_anchors"] if not r["checks"][day]]
        if vals: ht+=f"- {day}：{len(vals)}/{n}只取得日线，正变化{sum(v>0 for v in vals)}只；均值{pf(mean(vals))}，中位{pf(median(vals))}；缺失{'、'.join(absent) or '无'}。\n"
        else: ht+=f"- {day}：0/{n}只，日线证据缺失。\n"
    ht+=f"\n*ST航图：新浪日线无有效同日记录，东财返回0根，腾讯显示0.96元等于昨收且开高低均为0，不计为成交或零涨跌。{('[此前风险公告]('+HT+')')}不证明12月31日停牌，状态保留为缺有效日线。\n\n无真实委托、顺序或成交证据，涨跌幅均为价格观察，实际成交胜率与净收益为空。负样本和缺失全部保留。\n"
    actual2=[r["checks"][T]["price_close_change_pct"] for r in t2["price_anchors"] if r["checks"][T]]
    n2=len(t2["price_anchors"])
    missing2=[r["code"] for r in t2["price_anchors"] if not r["checks"][T]]
    older=header("2026-12-29",s)+f"\n\n保留12月29日原名单和原价，新增12月31日T+2：可核{len(actual2)}/{n2}只，正价格变化{sum(v>0 for v in actual2)}只，均值{pf(mean(actual2) if actual2 else None)}、中位{pf(median(actual2) if actual2 else None)}。缺失：{'、'.join(missing2) or '无'}。不覆盖既有T+1、不补实际成交，涨跌幅不等于策略收益。\n"
    def report(rid,day,task,title,summary,body,sources,status,kind,eligible=False):
        (ROOT/(BASE+rid+".md")).write_text(body,encoding="utf-8")
        return {"id":rid,"task_id":task,"track":task if task!="low_dragon" else "market_review","date":day,"market_date":day,
            "title":title,"body":body,"summary":summary,"sources":sources,"source_urls":[p for p in sources if p.startswith("https://")],
            "evidence_files":[p for p in sources if not p.startswith("https://")],"report_type":kind,"status":status,
            "recorded_at":s,"published_at":s,"analysis_completed":status=="completed","eligible_for_integrated_research":eligible,
            "run_id":rid,"recommendation_ids":[],"formal_candidate_count":0,"actual_trade_win_rate_pct":None,
            "actual_net_return_pct":None,"buy_order_allowed":False}
    ls=[LPE,SNAP,VOL,BAO,CAL,AUD,COPPER]+([DH] if any(x["code"]=="002221" for x in l["new_samples"]) else [])+([TP] if any(x["code"]=="605255" for x in l["new_samples"]) else [])+([RS] if any(x["code"]=="002593" for x in l["new_samples"]) else [])+l["origin_paths"]+list(l["archive_paths"].values())
    ds=[DTE,OUT,SNAP,VOL,AUD,YUE,EM,CAL]+([ZG] if "000938" in d["confirmed_observations"] else [])+([LM] if "603993" in d["confirmed_observations"] else [])+([QC] if "000837" in d["confirmed_observations"] else [])+([CATEGORY] if (ROOT/CATEGORY).exists() else [])+[raw[k]["url"] for k in ("sse_main","sse_star") if raw.get(k,{}).get("ok")]
    if (ROOT/CATEGORY).exists(): ds.extend(v["url"] for v in get(CATEGORY)["ok"].values())
    ds.extend(v["url"] for v in d["additional_candidate_price"]["histories"].values())
    ls.extend(v["url"] for x in l["announcement_audit"]["ok"].values() for v in x["flags"][:2])
    ds.extend(v["url"] for x in d["announcement_audit"]["ok"].values() for v in x["flags"][:2])
    ds += [raw["szse"]["pages"]["1"]["url"]] if raw.get("szse",{}).get("pages",{}).get("1") else []
    reports=[report(LP,T,"low_position","12月31日低位启动｜广池与原冻结全样本",f"沪深{l['coverage']['verified']}/{l['coverage']['checked']}；广池120只，旧样本{len(l['old_tracking'])}条、新冻结{len(l['new_samples'])}只。",lpbody,ls,st[0],"full_daily_research",st[0]=="completed"),
        report(DT,T,"dragon_tiger","12月31日龙虎榜｜沪深原文对账与独立观察",f"{d['summary']['event_count']}项、普通对账{d['summary']['amount_match']}/{d['summary']['ordinary']}、分类单列。",dtbody,ds,st[1],"full_daily_research",st[1]=="completed"),
        report(HID,"2026-12-30","dragon_tiger","12月30日原龙虎榜队列价格补验","原披露代码去重后逐股核对12月31日。",ht,[HP,DP,SNAP,HT],"completed" if all(hl) else "partial","historical_validation"),
        report("dragon-tiger-20261229-t2-20261231-v1","2026-12-29","dragon_tiger","12月29日龙虎榜全队列T+2补证","原队列按证券去重，核对T+2收盘、风险与缺失。",older,[t2path,t2src,SNAP,HT],"completed" if not missing2 else "partial","historical_validation"),
        report(SUMMARY,T,"low_dragon","12月31日低位与龙虎榜联合执行摘要",f"低位{st[0]}，龙虎榜{st[1]}。",
            header(T,s)+f"\n\n- low_position：{st[0]}，正文 `{LP}`，回执 `{LP}-receipt`。\n- dragon_tiger：{st[1]}，正文 `{DT}`，回执 `{DT}-receipt`。\n- 仅编排，不替代两份报告，不具备综合候选资格。\n",[LPE,DTE],comb,"execution_summary")]
    receipts=[]
    for i,r in enumerate(reports):
        receipts.append({"id":r["id"]+"-receipt","run_id":r["id"],"task_id":r["task_id"],"date":r["date"],
            "trigger":"manual_backfill" if r["date"]!=T else "scheduled","started_at":raw["run_started_at"],
            "completed_at":s,"recorded_at":s,"status":r["status"],"analysis_completed":r["analysis_completed"],
            "eligible_for_integrated_research":r["eligible_for_integrated_research"],"summary":r["summary"],"report_ids":[r["id"]],
            "sources":r["sources"],"recommendation_ids":[]})
    write(BUNDLE,{"research":reports,"task_runs":receipts})
    print([(r["id"],r["status"]) for r in reports],flush=True)
if __name__=="__main__": package()
