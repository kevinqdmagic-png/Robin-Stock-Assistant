#!/usr/bin/env python3
"""Build the 2026-12-04 learning review from immutable local and production evidence."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from strategy_lab import summarize_snapshot

T = "2026-12-04"
PUBLISHED = "2026-12-05T03:18:00+08:00"
HIST = "2026-11-02"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def group_rows(rows):
    out = []
    groups = defaultdict(list)
    for row in rows:
        groups[(row.get("task_id"), row.get("horizon"), row.get("model_version"))].append(row)
    for (slot, horizon, version), values in sorted(groups.items()):
        changes = [float(x["price_change_from_quote_pct"]) for x in values]
        pos = [x for x in changes if x > 0]
        neg = [x for x in changes if x < 0]
        out.append({
            "slot": slot, "horizon": horizon, "version": version,
            "sample_count": len(changes),
            "positive_rate_pct": round(100 * len(pos) / len(changes), 2),
            "mean_pct": round(mean(changes), 3),
            "median_pct": round(median(changes), 3),
            "average_positive_pct": round(mean(pos), 3) if pos else None,
            "average_negative_pct": round(mean(neg), 3) if neg else None,
            "worst_pct": round(min(changes), 3),
        })
    return out


def table(groups):
    labels = {
        "intraday_low_chase_shadow_v2": "防追高v2",
        "intraday_relative_shadow_v2": "相对强弱v2",
        "intraday_momentum_quote_control_v1": "旧动量对照",
    }
    lines = ["|时段|周期|版本|N|正变化比例|均值|中位|平均盈利|平均亏损|极端亏损|",
             "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    fmt = lambda x: "—" if x is None else f"{x:+.3f}%"
    for g in groups:
        lines.append(f"|{'09:50' if g['slot']=='early_pair' else '14:40'}|T+{g['horizon']}|{labels.get(g['version'],g['version'])}|{g['sample_count']}|{g['positive_rate_pct']:.2f}%|{fmt(g['mean_pct'])}|{fmt(g['median_pct'])}|{fmt(g['average_positive_pct'])}|{fmt(g['average_negative_pct'])}|{fmt(g['worst_pct'])}|")
    return "\n".join(lines)


learning = load(ROOT / "backend/data/learning.json")
latest = learning["runs"][-1]
historical = next(x for x in learning["runs"] if x["id"] == "forward-learning-2026-11-02")
latest_lab = summarize_snapshot(latest)
hist_lab = summarize_snapshot(historical)

daily = load(ROOT / "backend/data/baostock/2026-12-04.json")
rows = daily["rows"]
pcts = [float(x["pctChg"]) for x in rows if str(x.get("pctChg", "")) not in ("", "None")]
amount = sum(float(x.get("amount") or 0) for x in rows)
market = {
    "checked": daily["coverage"]["checked"],
    "verified": daily["coverage"]["verified"],
    "errors": daily["coverage"]["errors"],
    "coverage_ratio": daily["coverage"]["coverage_ratio"],
    "up": sum(x > 0 for x in pcts), "down": sum(x < 0 for x in pcts),
    "flat": sum(x == 0 for x in pcts),
    "mean_pct": round(mean(pcts), 3), "median_pct": round(median(pcts), 3),
    "amount_trillion_cny": round(amount / 1_000_000_000_000, 3),
    "provider": "baostock", "price_unit": "CNY", "volume_unit": "shares",
    "amount_unit": "CNY", "collection_method": daily.get("collection_method"),
}

perf = []
cum_groups = []
for slot in ("early_pair", "late_pair"):
    p = load(Path(f"/tmp/api_intraday-performance_slot_{slot}.json"))
    perf.extend([x for x in p.get("items", []) if x.get("target_date") == T])
    cum_groups.extend(p.get("dual_objective_research", {}).get("groups", []))
target_groups = group_rows(perf)

frozen = []
for live_path in (Path("/tmp/intraday-early-1204.json"), Path("/tmp/api_intraday-live_date_2026-12-04.json")):
    live = load(live_path)
    for item in live.get("items", []):
        if item.get("date") == T and item.get("task_id") in ("early_pair", "late_pair"):
            for candidate in item.get("candidates", []):
                frozen.append({
                    "slot": item["task_id"], "code": candidate.get("code"),
                    "name": candidate.get("name"), "price": candidate.get("price"),
                    "as_of": candidate.get("as_of"), "model_version": candidate.get("model_version"),
                    "signal_validated": candidate.get("signal_validated"),
                    "buy_order_allowed": candidate.get("buy_order_allowed"),
                })

evidence = {
    "schema_version": 1,
    "id": "learning-review-evidence-2026-12-04",
    "research_date": T,
    "published_at": PUBLISHED,
    "scope": "Shanghai+Shenzhen; Beijing excluded",
    "market_daily": market,
    "provider_attempts": {
        "baostock": {"status": daily.get("status"), "coverage": daily.get("coverage"), "errors": daily.get("errors")},
        "tencent_daily_rerun": {"status": "timed_out", "observed_errors": ["000420", "000887", "000973", "002074", "002487", "002520", "002683", "002727", "002812"], "timeout_seconds": 3.5},
    },
    "latest_immutable_learning_snapshot": latest,
    "latest_strategy_lab": latest_lab,
    "snapshot_gap": {"expected_id": "forward-learning-2026-12-04", "present": False, "last_present": latest["id"], "daily_learning_workflow_latest_run_date": "2026-12-03", "claim": "missing_snapshot_not_silently_completed"},
    "intraday_target_date": T,
    "intraday_target_rows": perf,
    "intraday_target_groups": target_groups,
    "intraday_frozen_pending": frozen,
    "cumulative_dual_objective_groups": cum_groups,
    "historical_recovery": {"snapshot": historical, "strategy_lab": hist_lab, "immutable": True, "later_prices_used": False},
    "trading_claims": {"verified_fills": 0, "actual_trade_win_rate_pct": None, "actual_net_return_pct": None, "automatic_weight_update": False, "auto_trading": False},
}

h = latest_lab["horizons"]
hist_h = hist_lab["horizons"]
ht = lambda data: "\n".join([
    "|周期|N/独立基准日|正价格变化比例|平均变化|中位变化|MAE≤-5%比例|",
    "|---|---:|---:|---:|---:|---:|",
] + [f"|T+{k}|{v['sample_count']}/{v['unique_anchor_dates']}|{v['positive_pct']:.2f}%|{v['average_price_change_pct']:+.3f}%|{v['median_price_change_pct']:+.3f}%|{v['adverse_below_minus_5_pct']:.2f}%|" for k,v in data.items()])

body = f"""研究交易日：{T}｜发布时间：北京时间 2026-12-05 03:18（UTC+8）

本轮完成最新已收盘沪深交易日T={T}的`learning_review`，下一观察日D=2026-12-07；仅沪深、排除北交所。**本模块正式买点0只、最终综合双标尚未完成。** 学习材料交最终编排读取，不替代市场、龙虎榜、打板或综合研究。

### 12月4日原时点冻结观察（仅影子，T+1尚未成熟）

## **凯龙高科（300912）**
待学习观察｜09:50原报价15.86元（2026-12-04 09:50:12，北京时间）；`signal_validated=false`、`buy_order_allowed=false`。T+1最早观察日为12月7日；缺真实成交、排队与盘中路径证据，不构成买点。放弃条件：原冻结日线/报价来源无法复核或后续样本显示成本后不利。

## **博思软件（300525）**
待学习观察｜09:50原报价7.84元（2026-12-04 09:50:12，北京时间）；仅`intraday_low_chase_shadow_v2`影子记录。T+1最早观察日为12月7日；无成交证据，正式资格为空。

## **信隆健康（002105）**
待学习观察｜14:40原报价4.91元（2026-12-04 14:40:15，北京时间）；仅部分股票池相对优选，非全市场正式筛选。T+1最早观察日为12月7日；若冻结记录、成交能力或风险条件不完整则放弃。

## **豪威集团（603501）**
待学习观察｜14:40原报价85.32元（2026-12-04 14:40:13，北京时间）；`signal_validated=false`、`buy_order_allowed=false`。T+1最早观察日为12月7日；不把后续收盘变化当可成交净收益。

### 数据来源、覆盖与故障分层

- BaoStock未复权日线单连接检查{market['checked']}只、验证{market['verified']}只、缺{market['errors']}只，覆盖{market['coverage_ratio']*100:.4f}%；OHLC单位元、成交量股、成交额元。上涨{market['up']}、下跌{market['down']}、平{market['flat']}，均值{market['mean_pct']:+.3f}%、中位{market['median_pct']:+.3f}%，成交额约{market['amount_trillion_cny']:.3f}万亿元。
- 本轮重跑腾讯日线至少9个代码连续3.5秒超时，已停止循环请求；未把单源超时推断为全系统或额度失败。独立同日BaoStock归档足以验证全市场收盘结构，但`forward-learning-2026-12-04`不可变快照未由定时工作流生成；最新快照仍为`{latest['id']}`。因此不伪造新快照，当前报告把“快照缺失”明确留档。
- 生产API可读，但发布前仍运行旧构建，`/api/daily-results?date={T}`中learning_review=missing；HTTP 200不等于学习交付完成。

### 全样本T+1/T+2/T+5/T+10（最新不可变快照）

31条原记录按证券+实际价格基准日去重17事件/8日，排除5条跨任务重叠。因所有这些旧信号在12月3日已成熟，12月4日快照缺失不会改变其数值，但会阻断“已生成同日主账”的声明。

{ht(h)}

T+2正变化比例52.94%、中位+0.627%，但均值-1.633%；T+5/T+10均值-7.055%/-10.286%，MAE≤-5%为88.24%/94.12%。上涨比例和收益幅度排序冲突，不能用过半上涨掩盖左尾。无订单与成交证据，真实胜率、净收益均为空。

### 12月4日新成熟盘中价格观察

按原冻结证券+信号日去重后，本日成熟{len(perf)}条；各周期来自不同信号日，不拼成单一交易路径。路径MAE样本仍为0，极端收盘变化不能冒充MAE。

{table(target_groups)}

最新成熟切片仍显示强正尾部可抬高均值，而中位数与极端亏损可能相反；旧动量仅为Level-1报价对照，筛选深度不同，不能据此声明因果优势或自动晋级。

### 成功/失败归因与可证伪假设

1. **中期左尾未消失**：全样本T+5/T+10仍为负均值。若按日期隔离的后续20个独立日中，中位数仍≤0或MAE≤-5%仍过半，则否定“短期正变化可外推中期优势”。
2. **均值受少数极端样本驱动**：下一轮并列报告中位数、20%截尾均值、最差样本；任何仅均值领先且独立日<20的版本保持探索。
3. **12月4日四只冻结观察尚未成熟**：12月7日后再按原报价更新T+1，若无法验证原价或交易日收盘则保留missing，不用事后赢家替换。

全部假设保持`shadow_only`；不自动调权、不修改正式门槛、不下单、不保证盈利。

### 同T上游状态

- volume_price、low_position：生产已有完整同T报告及完成回执。
- dragon_tiger：partial，深交所资料已取，上交所主板/科创端点HTTP 503仍缺。
- market_review、combined_pair、limitup_single：生产发布前仍缺；仓库局部报告或waiting不能冒充完整交付。
- 因此本学习报告可供最终编排读取，但不能提前生成最终双标。
"""

hist_body = f"""研究交易日：{HIST}｜发布时间：北京时间 2026-12-05 03:18（UTC+8）

本次推进Issue #25相关的一项历史学习证据复核，严格复用不可变快照`forward-learning-2026-11-02`，不抓取后来价格、不改写11月2日盘中名单、不生成推荐；`eligible_for_integrated_research=false`。

{ht(hist_h)}

该历史切片同样只有17个去重事件、8个实际价格基准日；T+2虽有52.94%正变化，中位+0.627%，均值却为-1.633%，T+5/T+10左尾明显。此证据仅确认学习模块当时已完成全样本价格代理复核，不能解除11月2日市场、量价、低位、龙虎榜仍为partial以及综合/打板blocked的跨日欠项。历史原时点盘口不可复原，继续保留blocked，不用事后行情补造。
"""

report = {
    "task_id": "learning_review", "track": "market_review", "recommendation_ids": [],
    "formal_candidate_count": 0, "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None, "actual_net_return_pct": None,
    "model_weights_updated": False, "buy_order_allowed": False,
    "published_at": PUBLISHED, "recorded_at": PUBLISHED, "status": "completed",
    "analysis_completed": True, "provenance": "manual_daily_learning_review_from_repository_archives_and_production_outcomes",
    "research_rule_version": "forward_learning_v1+dual_objective_intraday_v2",
    "verified_fill_evidence": False, "id": "learning-review-20261204-full-v1",
    "date": T, "market_date": T, "run_id": "learning-review-20261204-full-v1",
    "title": "2026-12-04学习复核｜同日主账缺失、成熟样本左尾与四只待验观察",
    "summary": f"BaoStock {market['verified']}/{market['checked']}；全样本17事件/8日；新增{len(perf)}条成熟盘中观察；同日学习主账缺失已明示，无成交不调权。",
    "body": body,
    "sources": ["backend/data/learning.json#forward-learning-2026-12-03", "backend/data/baostock/2026-12-04.json", "backend/data/market_source_status/baostock-2026-12-04.json", "backend/data/learning_review_evidence/2026-12-04.json", "https://robin-stock-api-production.up.railway.app/api/learning", "https://robin-stock-api-production.up.railway.app/api/strategy-lab", "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=early_pair", "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=late_pair"],
    "eligible_for_integrated_research": True, "report_type": "full_daily_research",
    "planned_observation_date": "2026-12-07", "sample_count": 31,
    "learning_snapshot_id": latest["id"], "same_day_learning_snapshot_present": False,
}

hist_report = {
    "task_id": "learning_review", "track": "market_review", "recommendation_ids": [],
    "formal_candidate_count": 0, "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None, "actual_net_return_pct": None,
    "model_weights_updated": False, "buy_order_allowed": False,
    "published_at": PUBLISHED, "recorded_at": PUBLISHED, "status": "completed",
    "analysis_completed": True, "provenance": "immutable_historical_learning_evidence_recheck",
    "research_rule_version": "forward_learning_v1", "verified_fill_evidence": False,
    "id": "learning-evidence-recovery-20261102-20261205-v1", "date": HIST,
    "market_date": HIST, "run_id": "learning-evidence-recovery-20261102-20261205-v1",
    "title": "2026-11-02学习补证｜正变化比例与负均值冲突仍在",
    "summary": "不可变17事件/8日；T+2正变化52.94%但均值-1.633%；不解除其他模块历史欠项。",
    "body": hist_body,
    "sources": ["backend/data/learning.json#forward-learning-2026-11-02", "backend/data/learning_review_evidence/2026-12-04.json", "https://github.com/kevinqdmagic-png/Robin-Stock-Assistant/issues/25"],
    "eligible_for_integrated_research": False,
    "report_type": "historical_learning_delivery_recovery", "sample_count": 31,
    "learning_snapshot_id": "forward-learning-2026-11-02",
}

def receipt(r, trigger):
    return {"id": r["id"] + "-receipt", "run_id": r["run_id"], "task_id": "learning_review",
            "date": r["date"], "trigger": trigger, "started_at": PUBLISHED,
            "completed_at": PUBLISHED, "recorded_at": PUBLISHED, "status": "completed",
            "analysis_completed": True, "eligible_for_integrated_research": r["eligible_for_integrated_research"],
            "summary": r["summary"], "report_ids": [r["id"]], "recommendation_ids": []}

bundle = {"research": [report, hist_report], "task_runs": [receipt(report, "scheduled"), receipt(hist_report, "manual_backfill")]}

(ROOT / "backend/data/learning_review_evidence/2026-12-04.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(ROOT / "research_backfills/linked-learning-review-20261204-v1.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"evidence": evidence["id"], "reports": [x["id"] for x in bundle["research"]], "intraday_target_rows": len(perf), "frozen_candidates": frozen, "market": market, "latest_lab": latest_lab["horizons"], "historical_lab": hist_lab["horizons"]}, ensure_ascii=False, indent=2))
