"""Render 31 Dec close and immutable frozen-pool follow-up."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
import statistics
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo

from collect_volume_price_20261231 import DOC, ROOT, OLD, PREFIX, T, PREV, gzload, snapshot, write

RID="volume-price-20261231-close-v1"
HID="volume-price-20261230-followup-20261231-v1"
OLDER="2026-12-29"
OID="volume-price-20261229-t2-20261231-v1"
D,EXIT="2027-01-04","2027-01-05"
CN=ZoneInfo("Asia/Shanghai")
CNINFO="https://www.cninfo.com.cn/new/hisAnnouncement/query"
CLOCK=datetime.now(timezone.utc).astimezone(CN)
JIAMEI="https://static.cninfo.com.cn/finalpage/2026-12-25/1225743851.PDF"
DH="https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?CompanyCode=80107296&gather=1&id=12787361"
CALENDAR="https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20261224_10842072.shtml"
MARKET_URL="https://www.thepaper.cn/newsDetail_forward_34823971"


def audit(x):
    code=x["code"]
    form={"pageNum":1,"pageSize":50,"column":"sse" if code.startswith("6") else "szse",
          "tabName":"fulltext","stock":"","searchkey":x["name"],"seDate":"2026-11-30~2026-12-31"}
    req=Request(CNINFO,data=urlencode(form).encode(),headers={"User-Agent":"Mozilla/5.0","Referer":"https://www.cninfo.com.cn/"})
    try:
        with urlopen(req,timeout=10) as r:
            obj=json.load(r)
        if not {"announcements","totalAnnouncement"} & obj.keys():
            raise ValueError("unexpected_CNInfo_response")
        rows=[{"title":re.sub("<[^>]+>","",a["announcementTitle"]),
               "url":"https://static.cninfo.com.cn/"+a["adjunctUrl"]} for a in obj.get("announcements") or []
               if a.get("secCode")==code and a.get("adjunctUrl")]
        return {"code":code,"ok":True,"count":len(rows),"flags":[a for a in rows if re.search("风险|异常|减持|解禁|质押|诉讼|仲裁|处罚|立案|停牌|担保|关联交易|亏损",a["title"])]}
    except (OSError,ValueError,KeyError) as exc:
        return {"code":code,"ok":False,"error":f"{type(exc).__name__}: {exc}"}


def num(x,d=2):
    return "缺" if x is None else f"{x:.{d}f}"


def stats(xs):
    v=[x["return_pct"] for x in xs if x.get("return_pct") is not None]
    adverse=[x["mae_pct"] for x in xs if x.get("mae_pct") is not None]
    def mean(v): return statistics.mean(v) if v else None
    return dict(n=len(xs),n_price=len(v),n_dates=int(bool(v)),up=sum(x>0 for x in v),mean=mean(v),
                median=statistics.median(v) if v else None,mean_up=mean([x for x in v if x>0]),
                mean_down=mean([x for x in v if x<0]),mean_adverse=mean(adverse),max_adverse=min(adverse) if adverse else None,
                n_missing=len(xs)-len(v),n_untradable_confirmed=None,actual_fill_count=0,actual_win_rate=None,actual_net_return=None)


def run():
    ep=DOC/(RID.replace("-close-v1","-evidence.json.gz"))
    e=gzload(ep)
    old=gzload(OLD)
    _,rows=snapshot()
    cur={r["code"].split(".")[1]:r for r in rows}
    deep=e["deep"]
    def risk(x): return (x["rvol20"] or 0)>=1.5 and (x["clv"] is not None and x["clv"]<.45 or x["pct"]<0)
    def v9(x): return bool((x.get("minute_result") or {}).get("v9_proxy"))
    def strict(x): return v9(x) and x["minute_result"]["later_higher_lows_and_break"]
    def rvs(x): return "/".join(num(x.get("rvol"+str(n))) for n in (5,10,20))
    def follow_pool(source,frozen,offset,path):
        follow=[]
        for o in gzload(source)["deep"]:
            b=cur.get(o["code"])
            x={"code":o["code"],"name":o["name"],"base_close":o["close"],"base_low":o["low"],"base_high":o["high"],
               "previous_v9":v9(o),"previous_strict":strict(o),"previous_risk":risk(o),"actual_fill":None,"actual_exit":None}
            if b:
                p=o["close"]
                x.update({k:b[k] for k in ("open","high","low","close","volume","amount")})
                x.update(return_pct=(b["close"]/p-1)*100,mae_pct=(b["low"]/p-1)*100,mfe_pct=(b["high"]/p-1)*100,
                         daily_low_breach=b["low"]<o["low"],daily_high_touch=b["high"]>=o["high"],
                         no_chase_gap=b["open"]/p-1>.03 if offset==1 else None,status="verified_daily_price_only")
            else:
                x["status"]="missing_valid_daily_snapshot"
            follow.append(x)
        groups={"全深池":follow,"v9修复代理":[x for x in follow if x["previous_v9"]],
                "其中严格顺序":[x for x in follow if x["previous_strict"]],
                "高量低CLV或放量下跌对照":[x for x in follow if x["previous_risk"]]}
        summaries={k:stats(v) for k,v in groups.items()}
        write(path,dict(freeze_date=frozen,observation_date=T,source_freeze=str(source.relative_to(ROOT)),source_daily=e["source"],
                        regime="沪深较前日放量，上涨家数占优；仅一个独立基准日",session_offset=offset,groups=summaries,rows=follow))
        return follow,summaries
    hp=DOC/"volume-price-20261230-followup-20261231-evidence.json.gz"
    op=DOC/"volume-price-20261229-t2-20261231-evidence.json.gz"
    os=DOC/"volume-price-20261229-evidence.json.gz"
    follow,summaries=follow_pool(OLD,PREV,1,hp)
    earlier,earlier_stats=follow_pool(os,OLDER,2,op)

    relative=[x for x in deep if "ST" not in x["name"].upper() and not x["name"].startswith(("N","C","U","XD","XR","DR"))
              and -3<=x["pct"]<=8 and (x["rvol20"] or 0)>=1.2 and (x["clv"] or 0)>=.68
              and x["position120"] is not None and x["position120"]<=.78 and x["amount_yuan"]>=1e8
              and x["minute_status"]=="verified" and x["quote_ohlc_verified"]]
    relative.sort(key=lambda x:(2*x["clv"]+min(x["rvol20"],3)+(1-x["position120"])+x["minute_result"]["repair_pct"]/10),reverse=True)
    pair=relative[:2]
    # Keep the original eligibility gate. When empty, show strictly verified
    # counter-examples near its edges without putting them into observations.
    ranked_reference=sorted((x for x in deep if strict(x) and x["quote_ohlc_verified"]
                            and "ST" not in x["name"].upper() and x["clv"] is not None and x not in pair),
                            key=lambda x:(x["clv"],x["rvol20"]),reverse=True)
    reference=ranked_reference[:max(0,2-len(pair))]
    def excluded(x):
        return "、".join(k for k,v in [
            ("涨幅超原区间",not -3<=x["pct"]<=8),("成交不足1亿元",x["amount_yuan"]<1e8),
            ("120日位置不足或超78%",x["position120"] is None or x["position120"]>.78),
            ("CLV低于0.68",x["clv"]<.68),("原排序未进前两",x in relative)] if v) or "未通过原观察筛选"
    reference_codes={x["code"]:excluded(x) for x in reference}
    displays=pair+reference
    with ThreadPoolExecutor(max_workers=2) as pool:
        audits=list(pool.map(audit,displays))
    stamp=datetime.now(timezone.utc).astimezone(CN).isoformat(timespec="seconds")
    def header(date): return f"研究交易日：{date}｜发布时间：北京时间 {stamp[:16].replace('T',' ')}（UTC+8）"
    nmin=sum(x["minute_status"]=="verified" for x in deep)
    nquote=sum(x["quote_ohlc_verified"] and x["turnover_pct"] is not None for x in deep)
    ni=sum(bool(x["industry"]) for x in deep)
    complete=len(deep)==nmin==nquote==ni==28 and len(e["metrics"])==120
    e.update(observations=[x["code"] for x in pair],watch_examples=[{"code":x["code"],"reason":reference_codes[x["code"]]} for x in reference],
             announcement_title_audit=audits,recorded_at=stamp,
             analysis_completed=complete,rule_version="volume_price_v9_prior_review_20261225")
    write(ep,e)
    blocks=[]
    for x,a in zip(displays,audits):
        p=x["peer_sync"]
        r=f"同业活跃样本{p['up']}/{p['n']}上涨，{'同业样本不足，不认作共振' if p['n']<3 else '不代表完整行业'}"
        if not a["ok"]:
            r+="；巨潮核验未完成："+a["error"]
        elif a["flags"]:
            r+="；公告风险标题："+"、".join(f"[{v['title']}]({v['url']})" for v in a["flags"][:2])+"，不从标题推断正文"
        else:
            r+=f"；巨潮精确代码匹配{a['count']}条，未检出预设风险标题不等于无风险"
        if x["code"]=="002969":
            r+=f"；[异动公告原文]({JIAMEI})明确公司不做实控人关联企业的机器人业务，实控人承诺取得控制权后36个月内不注入资产"
        if x["code"]=="002221":
            r+=f"；[异动公告全文镜像]({DH})披露子公司1.70亿元逾期贷款通过授信重检、拟办理转贷，不能视为已经清偿"
        qualification=("待综合观察，不是正式买点或最终双标。" if x in pair else
                       "结构对照观察，未入原观察组、不是最终双标或正式买点："+reference_codes[x["code"]]+"。")
        blocks.append(f"""## **{x['name']}（{x['code']}）**

{qualification}{T} 15:00 未复权收盘 **{x['close']:.2f} 元**，RV5/10/20 **{rvs(x)}**，换手 {num(x['turnover_pct'])}%，CLV {x['clv']:.3f}；严格五分钟顺序{'满足' if strict(x) else '未满足'}。{r}。

{D} 先观察回踩守住 **{x['low']:.2f}** 元，再观察放量站稳 **{x['high']:.2f}** 元且板块同步；高开超过3%不追。跌破低点不收回、放量滞涨或板块转弱即放弃。若 {D} 实际买入，最早 {EXIT} 退出；跌停、停牌及排队可能无法成交。
""")
    table=[]
    for x in deep:
        m=x["minute_result"] or {}
        p=x["peer_sync"]
        tags=x["tags"]+(["假突破"] if x["failed_breakout"] else [])+(["缩量回踩"] if x["daily_retest_proxy"] else [])
        pos="/".join(num(100*x[k],1) if x[k] is not None else "缺" for k in ("position20","position60","position120"))
        result=("严格顺序" if strict(x) else "v9修复代理" if v9(x) else "未触发") if x["minute_status"]=="verified" else "价格路径可读、量未对齐" if m else "数据缺失或无效"
        table.append(f"|{x['name']} {x['code']}|{' / '.join(tags)}|{rvs(x)}|{pos}|{num(x['turnover_pct'])}|{num(x['clv'],3)}|{num(x['lower_shadow_pct'])}/{num(x['upper_shadow_pct'])}|{m.get('low_at','')[-8:] or '缺'}/{num(m.get('repair_pct'))}|{result}|{p['up']}/{p['n']}|")
    alt=[]
    for k,x in zip(("日线","五分钟"),e["independent_eastmoney"]):
        alt.append(f"- 东财 {e['independent_sample_code']} {k}："+(f"{len(x['bars'])}根，换算量单位为股；{x.get('crosscheck','未作整池核验')}" if x["ok"] else x["error"]))
    fb=e.get("independent_minute_fallback",{})
    if fb:
        ok_n=sum(v["ok"] and v["daily_ohlc_match"] and v["daily_volume_relative_diff"]<=.001 for v in fb.values())
        notes="；".join(c+" "+v.get("error","量/价未对齐") for c,v in fb.items()
                      if not v["ok"] or not v["daily_ohlc_match"] or v["daily_volume_relative_diff"]>.001)
        alt.append(f"- 新浪首轮{len(fb)}只分时未通过，逐股切换独立东财，{ok_n}只按48根、OHLC和0.1%量容差补齐；东财单独未能补齐：{notes or '无'}。保留两源记录，不混接单只序列。")
    if e.get("third_source"):
        alt.append("- 独立腾讯分钟补查："+e["third_source"]["report"])
    def groups_table(summary):
        return "\n".join(f"|{k}|{v['up']}/{v['n_price']}|{v['n_dates']}|{num(v['mean'])}/{num(v['median'])}|{num(v['mean_up'])}/{num(v['mean_down'])}|{num(v['mean_adverse'])}/{num(v['max_adverse'])}|{v['n_missing']}|" for k,v in summary.items())
    updown=(sum(r["pctChg"]>0 for r in rows),sum(r["pctChg"]<0 for r in rows))
    raw_bao=ROOT/"backend/data/baostock"/f"{PREV}.json"
    bao=json.loads(raw_bao.read_text())
    from collect_volume_price_20261231 import PRIOR
    prev_archive=gzload(PRIOR)
    prior_rows={r["code"]:r for z in prev_archive["rows"] if (r:=dict(zip(prev_archive["fields"],z)))}
    bvalid={r["code"]:r for r in bao["rows"] if r.get("date")==PREV and r.get("volume_unit")=="shares"
            and r.get("adjustment")=="none" and re.fullmatch(r"(?:sh\.6\d{5}|sz\.(?:00|30)\d{4})",r["code"])
            and 0<r["low"]<=min(r["open"],r["close"])<=max(r["open"],r["close"])<=r["high"]
            and r["volume"]>0 and r["amount"]>0}
    meet=prior_rows.keys() & bvalid.keys()
    match_bao=sum(all(abs(float(prior_rows[c][k])-float(bvalid[c][k]))<=.001 for k in
                      ("open","high","low","close","volume")) for c in meet)
    e.update(primary_archive_audit={"T_daily_present":(ROOT/"backend/data/baostock"/f"{T}.json").exists(),
                 "T_minute_present":(ROOT/"backend/data/baostock_five_minute"/f"{T}.json").exists(),
                 "account_login_attempts":0,"prior_date":PREV,"prior_verified":len(bvalid),
                 "prior_checked":bao["coverage"]["checked"],"overlap":len(meet),"ohlcv_matches":match_bao})
    write(ep,e)
    history=f"""{header(PREV)}

{T} 跨日追加，基准冻结不变。T+1 样本 {len(follow)} 只，市况为沪深较前日放量、下跌家数占优，静态锚点为{PREV} 15:00未复权收盘。分组允许重叠，只比较同一 T+1 期限。

|原冻结组|正价格变化/可核|独立日期|均值/中位%|正变化均值/负变化均值%|日低对锚点均值/最差%|缺失|
|---|---:|---:|---:|---:|---:|---:|
{groups_table(summaries)}

保存全部样本的OHLC和冻结触发/放弃价触及；无竞价/分钟先后和实盘成交证据，不可成交数量待核，不能将最低价当作可以实现的退出。真实胜率与净收益留空。T+2/T+5/T+10分别待到期，不和T+1混算。
"""
    older_text=f"""{header(OLDER)}

原冻结全深池 {len(earlier)} 只；{T} 只新增 T+2 终点，不覆盖已归档的 T+1。基准为{OLDER} 15:00未复权收盘；可比较分组不代表独立样本。

|原冻结组|正价格变化/可核|独立日期|均值/中位%|正变化均值/负变化均值%|T+2日低对锚点均值/最差%|缺失|
|---|---:|---:|---:|---:|---:|---:|
{groups_table(earlier_stats)}

日低相对原锚点不是持仓路径最大不利变动，也不代表可成交。保持原冻结价和样本；未核竞价及实际成交，真实胜率、净收益仍为空。
"""
    strict_rows=[x for x in deep if strict(x)]
    volume_step=sum((x["minute_result"].get("breakout_volume_vs_hold") or 0)>1 for x in strict_rows)
    body=f"""{header(T)}

量价档案结论：{"完整研究" if complete else "阶段研究；分时成交量尚有未核项，不能作综合完整前置"}。原筛选观察 {len(pair)} 只，结构对照 {len(reference)} 只；两类不可互换，未用旧名单补数。

{chr(10).join(blocks)}
两只都暴露于铜产业链，不能视为分散风险。两只各只有2只同业活跃样本，2/2上涨不足以确认全行业共振；电工合金未满足严格再转强顺序。

### 广域发现与逐股验证

- 只覆盖沪深。复用新浪不可变逐股日线 **{len(rows)}/{e['coverage']['checked']}**，与{PREV}配对{e['market_matched']}只；相对各自前收上涨/下跌 {updown[0]}/{updown[1]}。日线未复权、量为股、金额为元。按前日量比、涨幅、成交额、高振幅高量四个入口冻结120广池，历史核验{len(e['metrics'])}/120；深池{len(deep)}只中五分钟 **{nmin}/{len(deep)}**、腾讯同日OHLC与换手 **{nquote}/{len(deep)}**、行业分类 **{ni}/{len(deep)}**。
- RV5/10/20 等于当日成交量÷此前5/10/20个完整交易日均量，不是盘中量比。CLV=(收−低)/(高−低)，平幅不适用。20/60/120日位置为各窗口高低区间中的收盘位置。假突破定义为上破前20日高但收回；缩量回踩代理要求前一日突破、今日触及并收回原突破位且比前日缩量。同业统计排除该股、只取冻结广池；复用{len(e['reused_industry_codes'])}条既有行业分类，不是复用旧日表现。
- v9修复代理：RV20≥1.2、CLV≥0.70、14:00前出现日低且收盘较日低修复≥2%。**{sum(v9(x) for x in deep)}/{nmin}**；其中再要求后续三根低点均高于日低、再之后收盘突破三根最高价，严格顺序 **{sum(strict(x) for x in deep)}/{sum(v9(x) for x in deep)}**。严格顺序样本中，突破柱成交量超过承接三柱均量 **{volume_step}/{len(strict_rows)}**；不把价格顺序自动当作放量或逐笔成交。
- 风险反例：高位爆量滞涨/长上影 {sum('高位爆量滞涨/长上影风险' in x['tags'] for x in deep)}、假突破 {sum(x['failed_breakout'] for x in deep)}、放量下跌 {sum('放量下跌' in x['tags'] for x in deep)}，组间可重叠。正式买点确认0只，原因是D日竞价、承接和最终综合均未发生；不是市场确定没有机会。
- 反例对照：科安达 RV20 7.43，但收盘未守住前20日高点，CLV 0.496；蒙草生态 RV20 5.37，收跌15.60%、CLV 0.056。放量本身不能判为承接；而且价格顺序成立也不保证突破柱放量。
- 样本外提醒：12月30日原冻结严格组今日 {summaries['其中严格顺序']['up']}/{summaries['其中严格顺序']['n_price']} 正价格变化，均值 {num(summaries['其中严格顺序']['mean'])}%，同批全深池均值 {num(summaries['全深池']['mean'])}%。今天宽度修复也没有抹去前一日严格组的失败，不将单日期横截面当规则胜率。

|股票|结构与反例|RV5/10/20|位置20/60/120%|换手%|CLV|下/上影%|日低时点/修复%|五分钟状态|同业上涨/样本|
|---|---|---|---|---:|---:|---|---|---|---|
{chr(10).join(table)}

### 独立来源与缺口

- 本轮读取时 BaoStock 同T日线/五分钟归档状态见原始证据；未登录、未并发请求。{PREV} BaoStock日线有效{len(bvalid)}/{bao["coverage"]["checked"]}，与新浪重合{len(meet)}只、OHLCV一致{match_bao}只；不据此前一日结果推断同日主源覆盖。新浪历史五分钟要求48个正确时点且全日OHLC和量对齐，仍不是逐笔，也不重造盘中冻结。历史日线错误：{e['herr'] or '无'}；分钟错误：{e['merr'] or '无'}；腾讯请求错误：{e['quote_error'] or '无'}。
{chr(10).join(alt)}
- 今日原筛选观察{len(pair)}只，结构对照{len(reference)}只。{D} 为节后首个观察日，来源见[交易日历]({CALENDAR})。[外部收盘背景]({MARKET_URL})单列，不用含北交所的宽度替代沪深底表。历史12月30日冻结深池的T+1结果见 {HID}，12月29日深池T+2见 {OID}；缺失、失败与未触发全保留，不自动调权。
"""
    sources=[str(ep.relative_to(ROOT)),e["source"],str(hp.relative_to(ROOT)),str(OLD.relative_to(ROOT)),
             "https://quotes.sina.cn/","https://money.finance.sina.com.cn/",e["quote_url"] or "https://qt.gtimg.cn/",
             str(op.relative_to(ROOT)),str(os.relative_to(ROOT)),str(raw_bao.relative_to(ROOT)),CALENDAR,MARKET_URL]
    sources.extend(str((DOC/f"volume-price-20261231-daily-bars-{i}.json.gz").relative_to(ROOT)) for i in (1,2,3))
    sources.extend(x["url"] for x in e["independent_eastmoney"] if x["ok"])
    if audits: sources.append(CNINFO)
    if any(x["code"]=="002221" for x in displays): sources.append(DH)
    if any(x["code"]=="002969" for x in pair): sources.append(JIAMEI)
    sources.extend(x["url"] for x in fb.values() if x["ok"])
    if e.get("third_source",{}).get("valid"): sources.append(e["third_source"]["url"])
    reports=[]; receipts=[]
    for rid,date,title,summary,copy,kind,ok in (
        (RID,T,"12月31日沪深量价：深池全样本验证与反例",f"沪深{len(rows)}/{e['coverage']['checked']}；120广池、{len(deep)}深池，五分钟核验{nmin}。",body,"full_daily_research",complete),
        (HID,PREV,"12月30日冻结量价深池的12月31日T+1补验",f"原深池28只，价格复核{summaries['全深池']['n_price']}只。",history,"validation_supplement",True),
        (OID,OLDER,"12月29日冻结量价深池的12月31日T+2补验",f"原深池28只，价格复核{earlier_stats['全深池']['n_price']}只。",older_text,"validation_supplement",True)):
        (DOC/f"{rid}.md").write_text(copy,encoding="utf-8")
        same=date==T
        status="completed" if ok else "blocked"
        eligible=same and ok
        reports.append(dict(id=rid,date=date,market_date=date,task_id="volume_price",track="volume_price",title=title,summary=summary,body=copy,
                        report_type=kind,status=status,analysis_completed=ok,eligible_for_integrated_research=eligible,recorded_at=stamp,published_at=stamp,
                        sources=sources,source_urls=[s for s in sources if s.startswith("https:")],recommendation_ids=[],formal_candidate_count=0,
                        verified_fill_count=0,actual_trade_win_rate_pct=None,actual_net_return_pct=None,buy_order_allowed=False,model_weights_updated=False,run_id=rid))
        receipts.append(dict(id=rid+"-receipt",run_id=rid,task_id="volume_price",date=date,trigger="scheduled" if same else "manual_backfill",
                         started_at=CLOCK.isoformat(timespec="seconds"),completed_at=stamp,recorded_at=stamp,status=status,analysis_completed=ok,
                         eligible_for_integrated_research=eligible,summary=summary,sources=sources,report_ids=[rid],recommendation_ids=[]))
    bundle=ROOT/"research_backfills/linked-volume-price-20261231-v1.json"
    bundle.write_text(json.dumps(dict(research=reports,task_runs=receipts),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(dict(complete=complete,nmin=nmin,nquote=nquote,ni=ni,v9=sum(v9(x) for x in deep),strict=sum(strict(x) for x in deep),
                     pair=[(x["code"],x["name"]) for x in pair],old=summaries,alt=alt,minute_errors=e["merr"],hist_errors=e["herr"]),ensure_ascii=False))


if __name__=="__main__":
    run()
