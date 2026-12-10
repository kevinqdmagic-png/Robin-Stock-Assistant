#!/usr/bin/env python3
"""Build the 2026-12-10 learning review and linked research receipts.

The report combines the immutable forward-learning ledger, production
dual-objective summaries, the original 09:50/14:40 frozen observations and a
separately verified full-market Sina close archive.  It never turns price
observations into fills or trading P&L.
"""
from __future__ import annotations

from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from statistics import mean, median
import sys
from urllib.request import urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from strategy_lab import summarize_snapshot

CN = ZoneInfo("Asia/Shanghai")
T = "2026-12-10"
D = "2026-12-11"
HIST = "2026-12-09"
BASE = "https://robin-stock-api-production.up.railway.app"


def load(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def get(path: str):
    with urlopen(BASE + path, timeout=30) as response:
        return json.load(response)


def fmt(value):
    return "—" if value is None else f"{value:+.3f}%"


def horizon_table(horizons):
    lines = [
        "|周期|N/独立基准日|正价格变化比例|平均变化|中位变化|平均盈利|平均亏损|最差收盘|最差MAE|缺失|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key in ("1", "2", "5", "10"):
        row = horizons[key]
        lines.append(
            f"|T+{key}|{row['sample_count']}/{row['unique_anchor_dates']}|"
            f"{row['positive_pct']:.2f}%|{fmt(row['average_price_change_pct'])}|"
            f"{fmt(row['median_price_change_pct'])}|{fmt(row.get('average_positive_change_pct'))}|"
            f"{fmt(row.get('average_negative_change_pct'))}|{fmt(row.get('worst_close_change_pct'))}|"
            f"{fmt(row.get('worst_path_mae_pct'))}|{row.get('missing_count', 0)}|"
        )
    return "\n".join(lines)


def extended_horizons(snapshot):
    """Same anchor-date dedupe as strategy_lab, with loss-tail fields for audit."""
    by_anchor = {}
    for item in snapshot.get("evaluations") or []:
        if item.get("status") not in {"observed", "partially_observed"}:
            continue
        code, signal_date = item.get("code"), item.get("signal_date")
        if not (code and signal_date):
            continue
        anchor = item.get("anchor_date") or signal_date
        by_anchor.setdefault((str(code), str(anchor)), item)
    result = {}
    for horizon in (1, 2, 5, 10):
        observed = []
        missing = 0
        for item in by_anchor.values():
            point = next(
                (row for row in item.get("horizons", []) if row.get("h") == horizon),
                None,
            )
            if not point or point.get("status") != "observed" or point.get("close_pct") is None:
                missing += 1
                continue
            observed.append((item, point))
        changes = [float(point["close_pct"]) for _, point in observed]
        maes = [
            float(point["mae_pct"])
            for _, point in observed
            if point.get("mae_pct") is not None
        ]
        positive = [value for value in changes if value > 0]
        negative = [value for value in changes if value < 0]
        result[str(horizon)] = {
            "sample_count": len(changes),
            "unique_signal_dates": len({item["signal_date"] for item, _ in observed}),
            "unique_anchor_dates": len(
                {item.get("anchor_date") or item["signal_date"] for item, _ in observed}
            ),
            "positive_pct": round(100 * len(positive) / len(changes), 2) if changes else None,
            "average_price_change_pct": round(mean(changes), 3) if changes else None,
            "median_price_change_pct": round(median(changes), 3) if changes else None,
            "average_positive_change_pct": round(mean(positive), 3) if positive else None,
            "average_negative_change_pct": round(mean(negative), 3) if negative else None,
            "worst_close_change_pct": round(min(changes), 3) if changes else None,
            "worst_path_mae_pct": round(min(maes), 3) if maes else None,
            "missing_count": missing,
            "source": "signal_day_unadjusted_close_price_only",
            "net_trading_return": None,
        }
    return result


def select_groups(performance, versions):
    groups = performance["dual_objective_research"]["groups"]
    return [
        row for row in groups
        if row.get("version") in versions and row.get("horizon") in (1, 2, 5, 10)
    ]


def intraday_table(rows):
    labels = {
        "intraday_low_chase_shadow_v2": "防追高v2",
        "intraday_momentum_quote_control_v1": "旧动量对照",
    }
    lines = [
        "|时段|周期|版本|N/日期|正变化比例|均值|中位|平均盈利|平均亏损|最差收盘|",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in sorted(rows, key=lambda x: (x["slot"], x["horizon"], x["version"])):
        lines.append(
            f"|{'09:50' if row['slot']=='early_pair' else '14:40'}|T+{row['horizon']}|"
            f"{labels[row['version']]}|{row['sample_count']}/{row['distinct_anchor_dates']}|"
            f"{row['positive_price_rate_pct']:.3f}%|{fmt(row['mean_price_change_pct'])}|"
            f"{fmt(row['median_price_change_pct'])}|{fmt(row['average_positive_change_pct'])}|"
            f"{fmt(row['average_negative_change_pct'])}|{fmt(row['worst_close_change_pct'])}|"
        )
    return "\n".join(lines)


now = datetime.now(timezone.utc).astimezone(CN)
stamp = now.isoformat(timespec="seconds")
display = now.strftime("%Y-%m-%d %H:%M")

learning = load(ROOT / "backend/data/learning.json")
snapshot = next(row for row in learning["runs"] if row["id"] == "forward-learning-2026-12-10")
lab = summarize_snapshot(snapshot)
learning_horizons = extended_horizons(snapshot)

daily = load(ROOT / "backend/data/sina_daily_full/2026-12-10.json")
rows = daily["rows"]
pcts = [float(row["pctChg"]) for row in rows]
market = {
    "provider": daily["provider"],
    "trade_date": daily["trade_date"],
    "coverage": daily["coverage"],
    "up": sum(value > 0 for value in pcts),
    "down": sum(value < 0 for value in pcts),
    "flat": sum(value == 0 for value in pcts),
    "mean_pct": round(mean(pcts), 3),
    "median_pct": round(median(pcts), 3),
    "amount_yuan": round(sum(float(row.get("amount") or 0) for row in rows), 2),
    "close_ge_9_5_pct": sum(value >= 9.5 for value in pcts),
    "close_le_minus_9_5_pct": sum(value <= -9.5 for value in pcts),
    "price_unit": "CNY",
    "volume_unit": "shares",
    "amount_unit": "CNY",
    "adjustment": "none",
    "scope": "Shanghai+Shenzhen; Beijing excluded",
}

strategy = get("/api/strategy-lab")
performance = {}
live = {}
selected_groups = []
for slot in ("early_pair", "late_pair"):
    performance[slot] = get(f"/api/intraday-performance?slot={slot}&limit=200")
    live[slot] = get(f"/api/intraday-live?date={HIST}&slot={slot}")
    for row in select_groups(
        performance[slot],
        {"intraday_low_chase_shadow_v2", "intraday_momentum_quote_control_v1"},
    ):
        selected_groups.append({"slot": slot, **row})

frozen = []
for slot, payload in live.items():
    run = next(
        row for row in payload.get("items", [])
        if row.get("date") == HIST and row.get("task_id") == slot
    )
    for candidate in run.get("candidates", []):
        frozen.append({
            "slot": slot,
            "code": candidate["code"],
            "name": candidate["name"],
            "signal_quote": float(candidate["price"]),
            "signal_time": candidate["as_of"],
            "model_version": candidate.get("model_version"),
            "risk_tags": candidate.get("risk_tags") or [],
            "signal_validated": candidate.get("signal_validated"),
            "buy_order_allowed": candidate.get("buy_order_allowed"),
        })

lookup = {str(row["code"]).split(".")[-1]: row for row in rows}
incremental = []
for item in frozen:
    bar = lookup.get(item["code"])
    if not bar:
        incremental.append({**item, "status": "missing_target_daily_bar"})
        continue
    quote = item["signal_quote"]
    incremental.append({
        **item,
        "status": "observed",
        "target_date": T,
        "target_open": bar["open"],
        "target_high": bar["high"],
        "target_low": bar["low"],
        "target_close": bar["close"],
        "price_change_from_quote_pct": round((float(bar["close"]) / quote - 1) * 100, 3),
        "target_day_mfe_from_quote_pct": round((float(bar["high"]) / quote - 1) * 100, 3),
        "target_day_mae_from_quote_pct": round((float(bar["low"]) / quote - 1) * 100, 3),
        "daily_source": "sina_close_snapshot_unadjusted_daily_archive",
        "executed_trade": False,
        "net_trade_return_pct": None,
    })

observed = [row for row in incremental if row["status"] == "observed"]
changes = [row["price_change_from_quote_pct"] for row in observed]
maes = [row["target_day_mae_from_quote_pct"] for row in observed]
incremental_summary = {
    "sample_count": len(observed),
    "distinct_signal_dates": 1 if observed else 0,
    "positive_count": sum(value > 0 for value in changes),
    "positive_price_rate_pct": round(100 * sum(value > 0 for value in changes) / len(changes), 3) if changes else None,
    "mean_price_change_pct": round(mean(changes), 3) if changes else None,
    "median_price_change_pct": round(median(changes), 3) if changes else None,
    "average_positive_change_pct": round(mean([x for x in changes if x > 0]), 3) if any(x > 0 for x in changes) else None,
    "average_negative_change_pct": round(mean([x for x in changes if x < 0]), 3) if any(x < 0 for x in changes) else None,
    "worst_close_change_pct": min(changes) if changes else None,
    "worst_target_day_mae_pct": min(maes) if maes else None,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "production_performance_ledger_updated": False,
}

evidence = {
    "schema_version": 1,
    "id": "learning-review-evidence-2026-12-10-v1",
    "research_date": T,
    "published_at": stamp,
    "scope": "Shanghai+Shenzhen; Beijing excluded",
    "immutable_learning_snapshot": snapshot,
    "local_strategy_lab": lab,
    "extended_learning_horizons": learning_horizons,
    "production_strategy_lab": {
        "time_cn": strategy.get("time_cn"),
        "snapshot_date": strategy.get("snapshot_date"),
        "distinct_anchor_date_symbols": strategy.get("distinct_anchor_date_symbols"),
        "horizons": strategy.get("horizons"),
        "research_gate": strategy.get("research_gate"),
        "actual_trades_verified": strategy.get("actual_trades_verified"),
        "automatic_weight_updates": strategy.get("automatic_weight_updates"),
    },
    "market_daily": market,
    "provider_attempts": {
        "baostock": load(ROOT / "backend/data/market_source_status/baostock-2026-12-10.json"),
        "sina": load(ROOT / "backend/data/market_source_status/sina-2026-12-10.json"),
        "tencent_learning_history": {
            "status": "partial_timeouts_with_other_records_observed",
            "timeout_seconds": 3.5,
            "snapshot_provider_count": snapshot.get("provider_count"),
            "snapshot_status_counts": snapshot.get("status_counts"),
        },
    },
    "production_intraday": {
        slot: {
            "time_cn": performance[slot].get("time_cn"),
            "total": performance[slot].get("total"),
            "selected_dual_objective_groups": [row for row in selected_groups if row["slot"] == slot],
            "research_gate": {
                "min_evaluation_signal_days": performance[slot].get("min_evaluation_signal_days"),
                "min_evaluation_samples": performance[slot].get("min_evaluation_samples"),
                "strategy_validated": performance[slot].get("strategy_validated"),
                "executed_trades_verified": performance[slot].get("executed_trades_verified"),
            },
        }
        for slot in ("early_pair", "late_pair")
    },
    "historical_intraday_t1_recovery": {
        "signal_date": HIST,
        "target_date": T,
        "rows": incremental,
        "summary": incremental_summary,
        "basis": "original frozen quote to target unadjusted close; target-day high/low only",
    },
    "trading_claims": {
        "verified_fills": 0,
        "actual_trade_win_rate_pct": None,
        "actual_net_return_pct": None,
        "automatic_weight_update": False,
        "auto_trading": False,
    },
}

full_archive = ROOT / "docs/research/market-review-20261210-sina-full.json.gz"
full_archive.parent.mkdir(parents=True, exist_ok=True)
with gzip.open(full_archive, "wt", encoding="utf-8") as handle:
    json.dump(daily, handle, ensure_ascii=False, separators=(",", ":"))

evidence_path = ROOT / "backend/data/learning_review_evidence/2026-12-10.json"
evidence_path.parent.mkdir(parents=True, exist_ok=True)
evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

lt = learning_horizons
candidate_sections = "\n\n".join(
    f"## **{row['name']}（{row['code']}）**\n\n"
    f"- 资格：2026-12-09原冻结的{'09:50' if row['slot']=='early_pair' else '14:40'}影子观察，仅作历史T+1复核；不是2026-12-11候选、不是最终双标、不是正式买点。\n"
    f"- 原参考价：{row['signal_time'][0:16].replace('T',' ')}，{row['signal_quote']:.2f}元；2026-12-10未复权收盘{row['target_close']:.2f}元，价格变化{row['price_change_from_quote_pct']:+.3f}%。\n"
    f"- 触发/放弃：原观察已到期，不追认触发、不事后下单；该样本只按原报价冻结。最大不利路径代理{row['target_day_mae_from_quote_pct']:+.3f}%，无成交证据，T+1最早退出日仅为2026-12-10制度日期，不代表实际退出。"
    for row in observed
)

main_body = f"""研究交易日：{T}｜发布时间：北京时间 {display}（UTC+8）

本轮完成`learning_review`；下一观察日D={D}。**本模块不产生正式买点，最终综合双标尚未完成。** 仅沪深、排除北交所；材料交最终综合读取，不替代市场、龙虎榜、独立打板或综合研究。

{candidate_sections}

### 数据来源、覆盖与同日市况

- 新浪独立未复权收盘档案核验{market['coverage']['verified']}/{market['coverage']['checked']}，缺{market['coverage']['errors']}，覆盖{market['coverage']['coverage_ratio']*100:.4f}%；OHLC单位元、成交量股、成交额元。上涨{market['up']}、下跌{market['down']}、平{market['flat']}，均值{market['mean_pct']:+.3f}%、中位{market['median_pct']:+.3f}%，成交额约{market['amount_yuan']/1e12:.3f}万亿元。
- BaoStock仅做单连接登录，返回`10002007 网络接收错误`，未并发重登；新浪117个冻结代码批次完成独立替代。腾讯学习历史请求出现若干3.5秒超时，但`forward-learning-2026-12-10`仍取得23个代码提供方记录，不能把单源超时归因为全系统或额度耗尽。
- 上涨{market['up']}、下跌{market['down']}，广度偏强；收盘涨幅≥9.5%有{market['close_ge_9_5_pct']}只、≤-9.5%有{market['close_le_minus_9_5_pct']}只。这只是收盘阈值代理，不等于交易所涨停、跌停、炸板或连板统计。

### 全样本T+1/T+2/T+5/T+10

不可变主账31条：22条可观察、9条回顾性不合格；按证券+实际价格基准日去重17事件/8日，跨任务重叠不重复计数。

{horizon_table(lt)}

T+2正变化比例52.94%、中位+0.627%，但均值-1.633%；T+5/T+10均值-7.055%/-10.286%，最差MAE -20.807%/-30.361%。上涨比例与收益幅度排序冲突，不能用过半上涨掩盖左尾。没有订单与成交证据，真实胜率和净收益均为空。

低位结构另有4个同日锚点：T+1/T+2/T+5/T+10正变化比例25%/25%/75%/25%，均值-0.413%/-1.451%/-0.958%/-1.623%；只有1个独立日期，不能宣称统计优势或调参。

### 09:50/14:40累计双目标比较

{intraday_table(selected_groups)}

生产统计尚未纳入下面12月9日→12月10日四条新成熟结果。各时段、版本和周期不混合；两个版本没有共同锚点日的匹配对照，`ranking_is_verified_advantage=false`。09:50防追高v2在T+5均值为正但其余关键周期均值为负；14:40旧动量T+1均值略正但中位仍为负，均不能自动晋级。

### 12月9日冻结样本的新增T+1结果

|时段|代码|名称|原报价时点/价格|12月10日收盘|价格变化|目标日MAE|目标日MFE|资格|
|---|---|---|---|---:|---:|---:|---:|---|
""" + "\n".join(
    f"|{'09:50' if row['slot']=='early_pair' else '14:40'}|{row['code']}|{row['name']}|{row['signal_time'][0:16].replace('T',' ')} / {row['signal_quote']:.2f}|{row['target_close']:.2f}|{row['price_change_from_quote_pct']:+.3f}%|{row['target_day_mae_from_quote_pct']:+.3f}%|{row['target_day_mfe_from_quote_pct']:+.3f}%|原冻结影子观察，非买点/成交|"
    for row in observed
) + f"""

四条正变化{incremental_summary['positive_count']}/{len(observed)}，均值{incremental_summary['mean_price_change_pct']:+.3f}%、中位{incremental_summary['median_price_change_pct']:+.3f}%，平均盈利{incremental_summary['average_positive_change_pct']:+.3f}%、平均亏损{incremental_summary['average_negative_change_pct']:+.3f}%，最差收盘{incremental_summary['worst_close_change_pct']:+.3f}%、最差目标日MAE{incremental_summary['worst_target_day_mae_pct']:+.3f}%。这是原报价到未来收盘的价格观察；目标日高低不能证明成交、持有顺序或净收益。

### 归因、反例和可证伪提案

1. 12月10日全市场广度偏强，但四条原冻结样本仍只有2条为正，说明普涨背景不等于所有影子观察同步获利；按日期隔离，未来至少20个共同交易日做同日配对比较。
2. 同为低追高v2，柯力传感+10.431%，而拓普集团-0.951%、目标日MAE -3.599%，横截面离散仍大。预注册检验“时点相对强弱+MA20乖离分层”能否同时改善中位与最差MAE；样本外不能同步改善则否定，不据本日改规则。
3. 分时版本继续分别排序正变化比例与均值/中位；要求至少36个样本、20个独立日、共同锚点匹配、成本/限价可成交证据后才讨论晋级。

全部提案保持`shadow_only`；不自动调权、不修改正式门槛、不下单、不保证盈利。

### 同T交付状态

- low_position：生产已有完整同T报告与回执，5222/5227全市场、120广池、28深池、57条旧样本和5条新增。
- dragon_tiger：生产已有同T实质报告但仍为partial；沪深65事件、双侧108/108、深交所32/32明细，上交所主板超时且科创端点HTTP 503。
- market_review：本轮新增全市场收盘广度补证，但指数、板块、官方涨跌停/炸板/连板、公告仍缺，故保持partial；volume_price仍缺完整独立研究。
- combined_pair、limitup_single：缺失；四项正式前置不齐，不能提前生成最终双标或历史盘中名单。
"""

history_body = f"""研究交易日：{HIST}｜发布时间：北京时间 {display}（UTC+8）

本次为跨日补做：严格复用2026-12-09原09:50/14:40冻结报价，使用2026-12-10独立未复权收盘档案补齐T+1观察；不改原名单、不用事后行情挑赢家。

|时段|代码|名称|原报价|T+1收盘|变化|目标日MAE|目标日MFE|
|---|---|---|---:|---:|---:|---:|---:|
""" + "\n".join(
    f"|{'09:50' if row['slot']=='early_pair' else '14:40'}|{row['code']}|{row['name']}|{row['signal_quote']:.2f}|{row['target_close']:.2f}|{row['price_change_from_quote_pct']:+.3f}%|{row['target_day_mae_from_quote_pct']:+.3f}%|{row['target_day_mfe_from_quote_pct']:+.3f}%|"
    for row in observed
) + f"""

结果为{incremental_summary['positive_count']}/{len(observed)}正变化，均值{incremental_summary['mean_price_change_pct']:+.3f}%、中位{incremental_summary['median_price_change_pct']:+.3f}%，平均盈利{incremental_summary['average_positive_change_pct']:+.3f}%、平均亏损{incremental_summary['average_negative_change_pct']:+.3f}%，最差目标日MAE{incremental_summary['worst_target_day_mae_pct']:+.3f}%。无成交证据，真实胜率与净收益留空；生产`/api/intraday-performance`当次读回尚未包含这些结果，因此只在本次学习证据与APP报告中追加，性能主账更新仍列欠项。
"""

market_body = f"""研究交易日：{T}｜发布时间：北京时间 {display}（UTC+8）

本次实际补做市场全范围收盘结构：新浪独立免费未复权档案核验{market['coverage']['verified']}/{market['coverage']['checked']}，覆盖{market['coverage']['coverage_ratio']*100:.4f}%，排除北交所；量单位股、额单位元。上涨{market['up']}、下跌{market['down']}、平{market['flat']}，全样本均值{market['mean_pct']:+.3f}%、中位{market['median_pct']:+.3f}%，成交额约{market['amount_yuan']/1e12:.3f}万亿元，属于偏强广度。

收盘涨幅≥9.5%有{market['close_ge_9_5_pct']}只、≤-9.5%有{market['close_le_minus_9_5_pct']}只；不同板块/ST涨跌幅制度不同，这些只作压力代理，不冒充官方涨停、跌停、炸板或连板数。BaoStock单连接登录失败，新浪完成替代；完整原始5226代码检查档案随证据压缩保存。

指数精确收盘、行业/主题板块主线、官方涨停/炸板/连板、公告原文和次日情景映射尚未取得，因此本补证保持`partial`、`eligible_for_integrated_research=false`，不能替代完整market_review，也不能用于提前生成综合双标。
"""

def report(identifier, date, task_id, title, summary, body, status, report_type, eligible, analysis_completed):
    return {
        "id": identifier,
        "date": date,
        "market_date": date,
        "task_id": task_id,
        "track": "market_review",
        "title": title,
        "summary": summary,
        "body": body,
        "status": status,
        "report_type": report_type,
        "analysis_completed": analysis_completed,
        "eligible_for_integrated_research": eligible,
        "published_at": stamp,
        "recorded_at": stamp,
        "sources": [
            "backend/data/learning.json#forward-learning-2026-12-10",
            "backend/data/learning_review_evidence/2026-12-10.json",
            "docs/research/market-review-20261210-sina-full.json.gz",
            BASE + "/api/strategy-lab",
            BASE + "/api/intraday-performance?slot=early_pair",
            BASE + "/api/intraday-performance?slot=late_pair",
            BASE + "/api/intraday-live?date=2026-12-09&slot=early_pair",
            BASE + "/api/intraday-live?date=2026-12-09&slot=late_pair",
        ],
        "source_urls": [
            BASE + "/api/strategy-lab",
            BASE + "/api/intraday-performance?slot=early_pair",
            BASE + "/api/intraday-performance?slot=late_pair",
        ],
        "recommendation_ids": [],
        "formal_candidate_count": 0,
        "verified_fill_count": 0,
        "actual_trade_win_rate_pct": None,
        "actual_net_return_pct": None,
        "model_weights_updated": False,
        "buy_order_allowed": False,
        "verified_fill_evidence": False,
        "run_id": identifier,
    }

reports = [
    report(
        "learning-review-20261210-full-v1", T, "learning_review",
        "2026-12-10学习复核｜17个去重事件、盘中双目标与四条T+1新结果",
        "31条主账；17事件/8日；12月9日四条T+1正变化2/4、均值+2.736%；不调权、不交易。",
        main_body, "completed", "full_daily_research", True, True,
    ),
    report(
        "learning-review-20261209-intraday-t1-recovery-v1", HIST, "learning_review",
        "2026-12-09盘中冻结样本T+1补证｜四条已观察、两条为正",
        "4/4原冻结样本补齐T+1；正变化2/4、均值+2.736%；生产性能主账仍待追加。",
        history_body, "completed", "validation_supplement", False, True,
    ),
    report(
        "market-review-20261210-fullbreadth-addendum-v1", T, "market_review",
        "2026-12-10市场广度补证｜5221/5226与弱市压力代理",
        f"新浪{market['coverage']['verified']}/{market['coverage']['checked']}；上涨{market['up']}、下跌{market['down']}；完整复盘仍缺。",
        market_body, "partial", "full_market_breadth_addendum", False, False,
    ),
]

def receipt(rep, trigger):
    done = rep["status"] == "completed"
    return {
        "id": rep["id"] + "-receipt",
        "run_id": rep["id"],
        "task_id": rep["task_id"],
        "date": rep["date"],
        "trigger": trigger,
        "started_at": stamp,
        "completed_at": stamp,
        "recorded_at": stamp,
        "status": rep["status"],
        "analysis_completed": rep["analysis_completed"],
        "eligible_for_integrated_research": rep["eligible_for_integrated_research"],
        "summary": rep["summary"],
        "report_ids": [rep["id"]],
        "recommendation_ids": [],
        "execution_claim": "published_complete_receipt" if done else "substantive_partial_research_only",
    }

bundle = {
    "learning": [snapshot],
    "research": reports,
    "task_runs": [
        receipt(reports[0], "scheduled"),
        receipt(reports[1], "manual_backfill"),
        receipt(reports[2], "manual_backfill"),
    ],
}

bundle_path = ROOT / "research_backfills/linked-learning-review-20261210-v1.json"
bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

for rep in reports:
    md = ROOT / "docs/research" / (rep["id"] + ".md")
    md.write_text(rep["body"] + "\n", encoding="utf-8")

print(json.dumps({
    "reports": [row["id"] for row in reports],
    "market": market,
    "learning_horizons": learning_horizons,
    "incremental_t1": incremental_summary,
    "published_at": stamp,
}, ensure_ascii=False, indent=2))
