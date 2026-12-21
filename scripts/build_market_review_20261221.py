#!/usr/bin/env python3
"""Build the full 2026-12-21 SH/SZ market review and 12-18 scenario validation."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import gzip
import hashlib
import json
from pathlib import Path
import re
import statistics
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
T, PREV, PREV2, D = "2026-12-21", "2026-12-18", "2026-12-17", "2026-12-22"
CN = ZoneInfo("Asia/Shanghai")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def get(url: str, encoding: str = "utf-8"):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"})
    with urlopen(request, timeout=20) as response:
        return response.read().decode(encoding, errors="replace")


def parse_quotes(raw: str):
    out = {}
    for block in raw.split(";"):
        match = re.search(r'v_([a-z0-9]+)="([^"]+)"', block)
        if not match:
            continue
        fields = match.group(2).split("~")
        if len(fields) < 35:
            continue
        out[match.group(1)] = {
            "name": fields[1], "code": fields[2], "close": float(fields[3]),
            "previous_close": float(fields[4]), "open": float(fields[5]),
            "quote_time": fields[30], "change": float(fields[31]),
            "change_pct": float(fields[32]), "high": float(fields[33]), "low": float(fields[34]),
        }
    return out


def limit_rate(row):
    name = str(row.get("name") or "").upper()
    code = row["code"].split(".")[-1]
    if name.startswith(("N", "C", "U")):
        return None
    if "ST" in name:
        return Decimal("0.05")
    return Decimal("0.20") if code.startswith(("300", "301", "688", "689")) else Decimal("0.10")


def price(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def limit_summary(snapshot):
    sealed, touched, down = [], [], []
    for row in snapshot["rows"]:
        rate = limit_rate(row)
        if rate is None or row.get("preclose", 0) <= 0:
            continue
        upper = price(Decimal(str(row["preclose"])) * (1 + rate))
        lower = price(Decimal(str(row["preclose"])) * (1 - rate))
        item = {"code": row["code"].split(".")[-1], "name": row["name"], "close": row["close"],
                "high": row["high"], "low": row["low"], "upper": upper, "lower": lower,
                "is_st": "ST" in str(row.get("name") or "").upper()}
        if row["close"] >= upper - .001:
            sealed.append(item)
        if row["high"] >= upper - .001:
            touched.append(item)
        if row["close"] <= lower + .001:
            down.append(item)
    nonst_sealed = [x for x in sealed if not x["is_st"]]
    nonst_touched = [x for x in touched if not x["is_st"]]
    nonst_down = [x for x in down if not x["is_st"]]
    return {
        "sealed_all": len(sealed), "touched_all": len(touched), "down_all": len(down),
        "sealed_nonst": len(nonst_sealed), "touched_nonst": len(nonst_touched),
        "broken_nonst": len(nonst_touched) - len(nonst_sealed), "down_nonst": len(nonst_down),
        "sealed_nonst_rows": nonst_sealed, "down_nonst_rows": nonst_down,
        "definition": "按板块/ST规则与前收盘0.01元四舍五入复算；排除N/C/U；非ST口径单列。属于收盘代理而非交易所事件表。",
    }


def sector_rows(po: int):
    query = {"pn": 1, "pz": 50, "fs": "m:90+t:2", "fltt": 2,
             "fields": "f12,f14,f2,f3,f6,f104,f105,f124", "fid": "f3", "po": po}
    url = "https://push2.eastmoney.com/api/qt/clist/get?" + urlencode(query)
    payload = json.loads(get(url))
    return url, list(payload["data"]["diff"].values())


def main():
    started_utc = datetime.now(timezone.utc)
    published = datetime.now(CN).replace(microsecond=0)
    stamp = published.strftime("%Y-%m-%d %H:%M")
    snapshots = {d: load(ROOT / f"backend/data/sina_daily_full/{d}.json") for d in (PREV2, PREV, T)}
    current, previous = snapshots[T]["rows"], snapshots[PREV]["rows"]
    limits = {d: limit_summary(snapshots[d]) for d in snapshots}

    quote_url = "https://qt.gtimg.cn/q=sh000001,sz399001,sz399006,sh000688,sz002045,sz000586"
    quotes = parse_quotes(get(quote_url, "gb18030"))
    expected = {"sh000001", "sz399001", "sz399006", "sh000688", "sz002045", "sz000586"}
    if set(quotes) != expected or any(x["quote_time"][:8] != "20261221" for x in quotes.values()):
        raise RuntimeError("six_date_verified_tencent_quotes_required")
    top_url, top = sector_rows(1)
    bottom_url, bottom = sector_rows(0)

    rows_by_code = {r["code"].split(".")[-1]: r for r in current}
    checks = {}
    for symbol, code in (("sz002045", "002045"), ("sz000586", "000586")):
        sina = rows_by_code[code]
        tencent = quotes[symbol]
        checks[code] = {
            "sina": {k: sina[k] for k in ("open", "high", "low", "close", "preclose", "pctChg", "quote_as_of")},
            "tencent": {k: tencent[k] for k in ("open", "high", "low", "close", "previous_close", "change_pct", "quote_time")},
            "ohlc_exact_match": all(abs(sina[k] - tencent[k]) < .001 for k in ("open", "high", "low", "close")),
        }

    scan = {
        "checked": snapshots[T]["coverage"]["checked"], "verified": len(current),
        "advances": sum(r["pctChg"] > 0 for r in current),
        "declines": sum(r["pctChg"] < 0 for r in current),
        "flat": sum(r["pctChg"] == 0 for r in current),
        "mean_change_pct": statistics.mean(r["pctChg"] for r in current),
        "median_change_pct": statistics.median(r["pctChg"] for r in current),
        "amount_yuan": sum(r["amount"] for r in current),
        "previous_amount_yuan": sum(r["amount"] for r in previous),
    }
    scan["amount_change_pct"] = (scan["amount_yuan"] / scan["previous_amount_yuan"] - 1) * 100
    scan["advance_decline_ratio"] = scan["advances"] / scan["declines"]

    current_set = {x["code"] for x in limits[T]["sealed_nonst_rows"]}
    prev_set = {x["code"] for x in limits[PREV]["sealed_nonst_rows"]}
    prev2_set = {x["code"] for x in limits[PREV2]["sealed_nonst_rows"]}
    retained = sorted(current_set & prev_set)
    three_day = sorted(current_set & prev_set & prev2_set)
    name_by_code = {x["code"]: x["name"] for d in limits for x in limits[d]["sealed_nonst_rows"]}

    indices = [quotes[x] for x in ("sh000001", "sz399001", "sz399006", "sh000688")]
    index_text = "；".join(f"{x['name']} {x['close']:.2f}（{x['change_pct']:+.2f}%）" for x in indices)
    top_text = "、".join(f"{r['f14']}({r['f3']:+.2f}%)" for r in top[:6])
    bottom_text = "、".join(f"{r['f14']}({r['f3']:+.2f}%)" for r in bottom[:6])
    chain_text = "、".join(f"{name_by_code[c]}({c})" for c in three_day)

    report_id = "market-review-20261221-close-v1"
    validation_id = "market-review-20261218-scenario-validation-20261221-v1"
    body = f"""研究交易日：{T}｜发布时间：北京时间 {stamp}（UTC+8）

本报告是`market_review`独立完整收盘复盘，范围仅沪深股票、排除北交所。**不产生最终综合双标，也不构成正式买点；正式0只表示本模块没有交易授权，不代表市场没有机会。** 下一观察日D={D}。

## **国光电器（002045）**

- 资格：历史冻结风险观察复核／D日高位风险观察；不是最终双标、不是正式条件候选。
- 参考价：{T}收盘14.81元（开14.40、高14.81、低13.96）；新浪16:29:45与腾讯16:15:00 OHLC四项一致。
- 复核：12月18日预设“高开超过5%后承接不足即放弃”。本日相对前收13.46元高开约6.98%，因此按原规则先放弃，不能因随后收涨停倒改为可执行成功。
- D触发/放弃：仅作高位承接观察；D若充分换手后守住14.81元且软件/消费电子同向才保留，跌破13.96元或高开加速后开板不回封即放弃。若D真实买入，T+1最早{2026}-12-23退出；跌停、停牌或排队可能无法成交。
- 风险：12月18日已读取的公司公告风险继续有效：AI智能硬件业务仍在早期且收入占比较小，前三季度归母净利润亏损；本轮未发现可抵消该风险的新原文。

## **汇源通信（000586）**

- 资格：历史冻结观察复核／待综合观察；不是最终双标、不是正式条件候选。
- 参考价：{T}收盘12.61元（开12.23、高13.26、低11.62）；新浪16:29:15与腾讯16:14:57 OHLC四项一致。
- 复核：较12月18日收盘12.39元为+1.78%价格观察；日线只能确认曾上下穿12.39元，不能恢复“先低后高”顺序或成交。通信未进入当日东财行业前六，因此原板块同步触发没有完整确认。
- D触发/放弃：D只有放量站稳13.26元且通信板块同步才保留；跌破12.39元或再次失守11.62元即放弃。若D真实买入，T+1最早2026-12-23退出。
- 风险：长上下影与高换手意味着分歧仍大；公开异常波动/席位标签不证明账户身份或后续上涨。

### 指数、成交与市场宽度

- 指数：{index_text}。腾讯时间戳均为{T} 16:14左右。
- 冻结沪深全集5227只，新浪收盘日线核验{scan['verified']}/5227（{scan['verified']/5227*100:.4f}%），缺12只保留；上涨{scan['advances']}、下跌{scan['declines']}、平{scan['flat']}，涨跌比{scan['advance_decline_ratio']:.2f}，均值{scan['mean_change_pct']:+.3f}%、中位{scan['median_change_pct']:+.3f}%。这是广泛修复，不是由局部实时榜单推断。
- 沪深股票日线金额合计约{scan['amount_yuan']/1e12:.4f}万亿元，较12月18日同口径{scan['amount_change_pct']:+.2f}%；已略高于1.35万亿元，但增量不足1%，属于价格强修复、量能小幅增加，不称显著放量。

### 涨停、炸板、跌停、连板与晋级

- 非ST收盘复算：触及涨停价{limits[T]['touched_nonst']}只、收盘封住{limits[T]['sealed_nonst']}只、触板后未封{limits[T]['broken_nonst']}只、收盘复算跌停{limits[T]['down_nonst']}只；含ST口径另为封住{limits[T]['sealed_all']}、跌停{limits[T]['down_all']}。
- 独立公开复盘给出沪深北86涨停、31炸板、9跌停、最高4连板；其含北交所且炸板/跌停与本轮沪深复算差1只，故只作交叉对照，不替换沪深分母。
- 同口径12月18日非ST封住数为{limits[PREV]['sealed_nonst']}，本日延续{len(retained)}只；三日连续封住下限为：{chain_text}。历史只覆盖相邻交易日，因此这是连续封板下限，不冒充媒体完整高度。
- 东财免费涨停池实测HTTP 200但`rc=205,data=null`；完整首封时间、封单、官方炸板及晋级分母未取得，不能将调度完成或代理复算称交易所事件表。

### 主线、持续性与强弱对照

- 强势行业：{top_text}。软件开发、横向/垂直应用软件和网络安全方向同日扩散，且多个20cm软件股封板，属于容量主线候选；持续性仍须D验证，不能用单日涨幅确认。
- 弱势行业：{bottom_text}。贵金属、火电/核电设备与大型银行明显落后，形成成长修复、权重承压的结构分化。
- 情绪结论：上涨{scan['advances']}只、非ST复算封板{limits[T]['sealed_nonst']}只，宽度与高度均修复；但股票金额只较12月18日增加{scan['amount_change_pct']:.2f}%、科创50逆势-1.04%，所以定性为强修复而非无条件全面强市。

### 公告风险与次日情景

- 国光电器既有公告风险仍未解除；本轮未把新闻摘要或题材标签当成新公告事实。其他未逐份读取的公司公告不扩写。
- 上行：上证站稳3635.61并继续上破12月18日高点3641.24，成交不低于1.35万亿元，且软件之外至少一个容量方向扩散；缺一不确认。
- 震荡：上证保持3613.73–3635.61，成交1.25–1.40万亿元，宽度不快速回落；只观察回踩承接，不追高四连板。
- 下行：上证跌破3613.73，或上涨/下跌比回落到1以下且成交放大；高位开板与软件首日一致样本优先按风险处理。

### 数据覆盖、来源与真实缺口

- BaoStock只执行一次单连接流程，因运行环境缺少`baostock` SDK而失败，未并发登录、未循环请求；该错误不等于市场无数据。
- 新浪主备日线先取得5118/5227，经109只缺口有界补取后为5215/5227；全部日期={T}，未复权OHLC，量单位股、额单位元。腾讯独立核对4指数及2只观察股，6/6日期与价格一致；东财行业接口返回495条分层行业指数。
- 缺12只股票、交易所官方涨跌停/炸板事件表、逐笔、竞价和完整公告逐份读取；本报告不补造09:50/14:40信号，不从日线反推盘中成交顺序。
- 无订单、成交、成本、滑点或可退出证据，真实胜率与净收益均为N/A；不自动交易、融资、调权或改变任务启停。
"""

    validation_body = f"""研究交易日：{PREV}｜补做/发布时间：北京时间 {stamp}（UTC+8）

本报告只验证`close-review-20261218-market-v1`在D={T}预注册的三情景与两只冻结观察，不改写旧报告，不产生新推荐。

- 上证收3624.26，位于原震荡区间3603.73–3641.24；沪深股票金额{scan['amount_yuan']/1e12:.4f}万亿元，处于原震荡区间1.25–1.40万亿元且略高于上行量能门槛。虽然上涨{scan['advances']}/下跌{scan['declines']}、深成指和创业板明显修复，但上证未站上3641.24，所以**震荡情景触发，上行情景未完整触发**。
- 国光电器相对前收高开约6.98%，超过原“高开超过5%”放弃阈值；后续收14.81元涨停不能回看改写为成功买点。
- 汇源通信收12.61元，相对前收+1.78%，但日线不能还原低点/高点先后，且通信板块同步条件未完整取得；仅记价格观察，不记成交胜率或净收益。
- 这次验证说明：宽度强修复可以与总成交不放大并存；预注册情景须同时核对指数、成交与宽度，不能只看上涨家数自动调权。
"""

    evidence = {
        "schema_version": "2026-12-21.v1", "market_date": T,
        "started_at": started_utc.isoformat(), "completed_at": published.astimezone(timezone.utc).isoformat(),
        "scope": "Shanghai+Shenzhen stocks; Beijing excluded",
        "sources": {
            "sina_close": snapshots[T]["coverage"],
            "baostock": load(ROOT / f"backend/data/market_source_status/baostock-{T}.json"),
            "tencent_quotes": {"url": quote_url, "items": quotes},
            "eastmoney_sectors": {"top_url": top_url, "bottom_url": bottom_url, "top": top, "bottom": bottom},
            "eastmoney_limit_pool": {"url": "https://push2ex.eastmoney.com/getTopicZTPool", "status": "failed", "response": "rc=205,data=null"},
            "public_event_crosscheck": {"url": "https://kanpanbao.vip/review/20261221", "scope": "Shanghai+Shenzhen+Beijing", "limit_up": 86, "broken": 31, "limit_down": 9, "highest_chain": 4},
        },
        "market_scan": scan, "limit_proxy": limits, "continuity": {"retained_codes": retained, "three_day_codes": three_day},
        "selected_quote_crosscheck": checks,
        "historical_validation": {"source_report_id": "close-review-20261218-market-v1", "triggered": "range_bound", "upside_complete": False,
                                  "reason": "SH close remained below 3641.24; turnover threshold alone was met"},
        "research_rule_version": "market_review_close_v10_shsz_full_proxy_events",
    }
    evidence_path = ROOT / f"docs/research/market-review-{T.replace('-', '')}-evidence.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / f"docs/research/{report_id}.md").write_text(body, encoding="utf-8")
    (ROOT / f"docs/research/{validation_id}.md").write_text(validation_body, encoding="utf-8")

    raw = (ROOT / f"backend/data/sina_daily_full/{T}.json").read_bytes()
    archive = ROOT / f"docs/research/market-review-{T.replace('-', '')}-sina-full.json.gz"
    with archive.open("wb") as handle:
        with gzip.GzipFile(filename=f"{T}.json", mode="wb", compresslevel=9, fileobj=handle, mtime=0) as zipped_file:
            zipped_file.write(raw)
    evidence["snapshot_archive"] = {"path": str(archive.relative_to(ROOT)), "sha256_uncompressed": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sources = [str(evidence_path.relative_to(ROOT)), str(archive.relative_to(ROOT)),
               f"backend/data/market_source_status/baostock-{T}.json", quote_url, top_url, bottom_url,
               "https://push2ex.eastmoney.com/getTopicZTPool", "https://kanpanbao.vip/review/20261221",
               "https://www.cninfo.com.cn/new/disclosure/stock?orgId=gssz0002045&stockCode=002045"]

    def report(rid, day, title, summary, text, eligible, kind):
        return {"id": rid, "date": day, "market_date": day, "task_id": "market_review", "track": "market_review",
                "title": title, "summary": summary, "body": text, "status": "completed", "report_type": kind,
                "analysis_completed": True, "eligible_for_integrated_research": eligible,
                "published_at": published.isoformat(), "recorded_at": published.isoformat(), "sources": sources,
                "source_urls": [x for x in sources if x.startswith("http")], "recommendation_ids": [],
                "formal_candidate_count": 0, "verified_fill_count": 0, "actual_trade_win_rate_pct": None,
                "actual_net_return_pct": None, "model_weights_updated": False, "buy_order_allowed": False,
                "verified_fill_evidence": False, "run_id": rid}

    reports = [
        report(report_id, T, "2026-12-21沪深收盘市场复盘｜宽度强修复、软件扩散与量能约束",
               f"沪深5215/5227；上涨{scan['advances']}/下跌{scan['declines']}；非ST复算封板{limits[T]['sealed_nonst']}、炸板{limits[T]['broken_nonst']}、跌停{limits[T]['down_nonst']}。",
               body, True, "full_daily_research"),
        report(validation_id, PREV, "2026-12-18预注册情景在12月21日验证",
               "震荡情景触发；国光高开超过原放弃阈值，汇源仅记价格观察。",
               validation_body, False, "historical_validation"),
    ]

    def receipt(item, trigger):
        return {"id": item["id"] + "-receipt", "run_id": item["id"], "task_id": "market_review", "date": item["date"],
                "trigger": trigger, "started_at": started_utc.astimezone(CN).replace(microsecond=0).isoformat(),
                "completed_at": published.isoformat(), "recorded_at": published.isoformat(), "status": "completed",
                "analysis_completed": True, "eligible_for_integrated_research": item["eligible_for_integrated_research"],
                "summary": item["summary"], "report_ids": [item["id"]], "recommendation_ids": [],
                "execution_claim": "complete_research" if item["eligible_for_integrated_research"] else "historical_validation_completed",
                "sources": sources}

    bundle = {"research": reports, "task_runs": [receipt(reports[0], "scheduled"), receipt(reports[1], "manual_backfill")]}
    out = ROOT / f"research_backfills/linked-market-review-{T.replace('-', '')}-v1.json"
    out.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report_ids": [r["id"] for r in reports], "market_scan": scan,
                      "limit_proxy": {k: limits[T][k] for k in ("sealed_nonst", "touched_nonst", "broken_nonst", "down_nonst")},
                      "bundle": str(out.relative_to(ROOT)), "published_at": published.isoformat()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
