#!/usr/bin/env python3
"""Build the 2026-12-18 Sunday weekly review and one historical advance."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = ROOT / "backend/data/weekly_review_evidence/2026-12-18-v1.json"
OUT = ROOT / "research_backfills/linked-weekly-review-20261214-20261218-v1.json"
E = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
HISTORY = E["five_shadow_comparisons"]["low_position_persistence"]["historical_recovery"]
HISTORY_ELIGIBLE = HISTORY["eligible_summary"]
NOW = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
NOW_ISO = NOW.isoformat()
NOW_MINUTE = NOW.strftime("%Y-%m-%d %H:%M")


def signed(value):
    return "N/A" if value is None else f"{value:+.3f}%"


def pct(value):
    return "N/A" if value is None else f"{value:.3f}%"


def ratio(value):
    return "N/A" if value is None else f"{value:.3f}"


def label(version):
    return {
        "intraday_low_chase_shadow_v2": "防追高V2",
        "intraday_momentum_quote_control_v1": "旧动量对照",
    }.get(version, version)


def market_table():
    lines = [
        "|日期|优先日线源|覆盖|涨/跌/平|均值/中位|成交额|双源状态|",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    checks = {row["date"]: row for row in E["daily_source_checks"]}
    for row in E["market_daily"]:
        coverage = row["coverage"]
        check = checks[row["date"]]
        source_status = (
            f"共同{check['common_symbols']}只OHLCV一致"
            if check["status"] == "dual_source_verified"
            else "仅新浪独立免费备份；Bao归档缺"
        )
        lines.append(
            f"|{row['date']}|{row['provider']}|{coverage['verified']}/{coverage['checked']} "
            f"({coverage['coverage_ratio']*100:.4f}%)|{row['up']}/{row['down']}/{row['flat']}|"
            f"{signed(row['mean_pct'])}/{signed(row['median_pct'])}|{row['amount_trillion_cny']:.3f}万亿元|{source_status}|"
        )
    return "\n".join(lines)


def cumulative_table():
    lines = [
        "|时段/版本|周期|N/独立日|上涨比例|均值|中位|平均涨/跌幅|盈亏比|最差|可证实MAE|",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    rows = sorted(E["intraday_cumulative"], key=lambda r: (r["slot"], r["horizon"], r["version"]))
    for row in rows:
        slot = "09:50" if row["slot"] == "early_pair" else "14:40"
        lines.append(
            f"|{slot} {label(row['version'])}|T+{row['horizon']}|{row['sample_count']}/{row['distinct_anchor_dates']}|"
            f"{pct(row['positive_price_rate_pct'])}|{signed(row['mean_price_change_pct'])}|"
            f"{signed(row['median_price_change_pct'])}|{signed(row['average_positive_change_pct'])}/"
            f"{signed(row['average_negative_change_pct'])}|"
            f"{ratio(row.get('payoff_ratio'))}|"
            f"{signed(row['worst_close_change_pct'])}|{signed(row.get('worst_path_mae_pct'))}|"
        )
    return "\n".join(lines)


def delta_table():
    lines = [
        "|时段/版本|周期|较12月11日快照新增成熟N|新增独立日期|",
        "|---|---:|---:|---:|",
    ]
    rows = sorted(E["intraday_snapshot_deltas_since_2026_12_11"], key=lambda r: (r["slot"], r["horizon"], r["version"]))
    for row in rows:
        slot = "09:50" if row["slot"] == "early_pair" else "14:40"
        lines.append(
            f"|{slot} {label(row['version'])}|T+{row['horizon']}|{row['sample_count_delta']}|"
            f"{row['distinct_anchor_dates_delta']}|"
        )
    return "\n".join(lines)


def learning_table():
    lines = [
        "|周期|N/独立锚点日|上涨比例|均值|中位|路径不利≥5%|净收益|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for horizon in (1, 2, 5, 10):
        row = E["learning_horizons"][str(horizon)]
        lines.append(
            f"|T+{horizon}|{row['sample_count']}/{row['unique_anchor_dates']}|{pct(row['positive_pct'])}|"
            f"{signed(row['average_price_change_pct'])}|{signed(row['median_price_change_pct'])}|"
            f"{pct(row['adverse_below_minus_5_pct'])}|N/A|"
        )
    return "\n".join(lines)


weekly_id = "weekly-review-20261214-20261218-v1"
weekly_body = f"""研究交易日：2026-12-18｜发布时间：北京时间 {NOW_MINUTE}（UTC+8）

周报统计区间：2026-12-14至2026-12-18。本报告是周日`weekly_review`独立归档，`eligible_for_integrated_research=false`；不产生休市日盘中信号、新荐股或新最终双标，也不替代每日完整研究。**本周报新增推荐/观察股票0只，正式买点0只。** 12月18日原已冻结的甬金股份、邵阳液压仅保持当时“最终综合观察、非正式买点”资格，本报告不重发、不改价、不改条件。

### 一、本周市场、来源与交付层次

{market_table()}

- 五日仅12月14日为整体正广度；12月15、16、18日均值和中位为负，12月17日小幅修复。12月18日红盘1585/5218，不能因上证收红把全市场称偏强。
- 12月15—18日BaoStock与新浪独立免费备份共同证券OHLCV逐项一致，金额最大差0.5元；12月14日只有新浪5219/5227只归档，缺8只且没有伪造Bao主源交叉。
- 本次生产读回服务commit `69e854caf6032e92bf2bb24c9d758f91044249e4`，策略快照到12月18日；早/尾盘价格观察总数527/513，学习快照47份且最新为`forward-learning-2026-12-18`。
- 12月18日生产六模块5/6：市场、量价、低位、龙虎榜、综合均有完整报告/回执；独立打板仍`partial`。缺前一日真实冻结策略分母、D日竞价/60秒/队列/可成交证据，周末不能补造。因此部署健康、公开HTTP 200和综合完成均不等于打板完整。
- `/api/operations/recovery?since=2026-11-02`实际返回171项，本周报没有把清单生成当补做，也没有清除任何未验收项。

### 二、累计学习：上涨比例与收益幅度分开

{learning_table()}

17个去重证券—实际锚点事件仅8个独立锚点日。T+2上涨比例52.94%却均值-1.633%；T+5/T+10均值-7.055%/-10.286%、不利路径至少5%的比例88.24%/94.12%。这支持“多数上涨也可能被少数大亏吞没”的失败归因，不支持延长持有等解套。真实成交数0，真实胜率与成本后净收益保持N/A；样本外门槛36个合格事件/20个独立日期仍未同时满足。

### 三、防追高V2与旧动量：两时段、四周期完整保留

{cumulative_table()}

本周相对12月11日累计快照的新增成熟计数如下；这是追加数量，不从两个聚合快照反推周内中位数或尾部：

{delta_table()}

- 09:50 T+1：V2上涨34.091%、均值-1.619%、中位-1.439%，旧动量30.159%/-2.054%/-2.999%；V2方向较好，但均值仍负，且共同证券/共同日期未严格匹配。
- 14:40 T+1：V2上涨40.385%、均值-1.061%、中位-0.782%，旧动量38.983%/+0.294%/-1.423%；上涨比例与均值排序冲突，不能只按胜率或均值调权。
- T+2两时段V2均值均负；09:50 V2相对旧动量损失较小，14:40亦如此，但没有路径MAE。T+5早盘V2均值+0.620%却中位-3.226%，说明赢家抬升均值；T+10早尾盘均未形成稳定优势。
- 各组虽有若干达到36样本，但独立日、共同锚点、成交/成本、行情强弱标签和样本外验证未同时完整；全部继续`shadow_only`，不自动调权。

### 四、本周五项影子对照新增证据与反例

1. **防追高V2/旧动量**：累计表保留全部负样本和最差尾部。早盘V2最差T+1 -17.719%，尾盘V2 -10.173%；改善不能掩盖可观尾部。
2. **09:50/14:40分层**：12月17日原冻结4只V2到18日T+1全部为负，均值-4.410%、中位-5.053%、最差收盘-6.124%、最差日内不利-6.403%。同股不重复算独立日，早尾盘各只有一个信号日。
3. **次日退出时机**：已冻结8条12月17日报价并补取18日48根五分钟；6条价量全一致、2条仅价格一致并从严格组排除。固定09:45/10:00/10:30/14:00/14:40/15:00，严格6条09:45均值-1.285%、收盘-5.312%，但只有1个信号日；没有真实成交、手续费、滑点、涨跌停/排队可退出证据，不能称净收益或“最佳退出点”。
4. **低位放量与持续性**：12月16日原冻结5只到T+1为1/5上涨、均值-1.224%；T+2为2/5、均值-0.254%、中位-3.704%、最差-9.456%。电科芯片+13.735%抬升均值，兆龙量缩至锚点55.4%且跌9.456%，单日放量不能普遍外推持续。
5. **龙虎榜分层**：12月18日74个普通事件双侧原文与3个严重异常投资者分类均核验。荣联机构/股通净买仍只是下跌后反抽；海能达多日总净买但机构净卖；北特单日机构净卖并跌停。“机构”不等于“机构专用”，营业部不证明最终账户或游资身份，多日金额不套作单日。

### 五、历史欠项实际推进与下周预注册

本轮将11月2日低位旧样本欠项从当日价格快照推进为截至12月18日的完整成熟横截面：{HISTORY['event_count']}个原事件/{HISTORY['distinct_security_count']}只证券均取得目标收盘；其中原快照已核且可入统计{HISTORY_ELIGIBLE['sample_count']}个、{HISTORY_ELIGIBLE['distinct_anchor_dates']}个独立原日期。合格组上涨{HISTORY_ELIGIBLE['positive_count']}/{HISTORY_ELIGIBLE['sample_count']}={HISTORY_ELIGIBLE['positive_price_rate_pct']:.3f}%，均值{signed(HISTORY_ELIGIBLE['mean_price_change_pct'])}、中位{signed(HISTORY_ELIGIBLE['median_price_change_pct'])}，平均上涨{signed(HISTORY_ELIGIBLE['average_positive_change_pct'])}、平均非正{signed(HISTORY_ELIGIBLE['average_nonpositive_change_pct'])}，最差/最好{signed(HISTORY_ELIGIBLE['worst_close_change_pct'])}/{signed(HISTORY_ELIGIBLE['best_close_change_pct'])}，{HISTORY_ELIGIBLE['invalidation_count']}个曾触发原失效线，最差可证实路径不利{signed(HISTORY_ELIGIBLE['worst_path_mae_pct'])}。极端赢家没有扭转中位和大面积失效；日期数仍低于20，不称验证策略。独立历史报告与回执随本周报原子追加。

下周前推注册：

1. 只在同日期、同证券或预先定义匹配层内比较V2与旧动量；分别报告上涨比例、均值、中位、平均盈亏、最差5%尾部和可证实MAE。
2. 09:50与14:40各自累计，重复股票只算一个独立信号日；T+1/T+2先扩到共同锚点，再看T+5/T+10稳定性。
3. 继续固定六退出时点；只有未来真实限价可成交、停牌/涨跌停、费用和滑点齐全时才计算成本后净收益。
4. 低位样本冻结多周期量能、位置、承接和原失效线，继续T+5/T+10/T+30；任何反弹都不删除旧失败。
5. 龙虎榜按单日/多日、机构专用/股通/普通营业部、公告事件分层；缺交易所原文或身份不可证即留空。

本周方向没有达到正式晋级条件。维持免费源、沪深范围、正式门槛、`shadow_only`、无自动交易/融资/调权。
"""

weekly = {
    "id": weekly_id,
    "date": "2026-12-18",
    "market_date": "2026-12-18",
    "task_id": "weekly_review",
    "track": "market_review",
    "run_id": weekly_id,
    "title": "周总结｜12月14日至18日：防追高对照、退出反例与30日低位尾部",
    "summary": (
        "五日沪深核验；早尾盘V2与旧动量排序冲突，17个学习事件长周期尾部偏弱；"
        f"新增{HISTORY_ELIGIBLE['sample_count']}个合格低位旧事件30日成熟反例。"
    ),
    "body": weekly_body,
    "sources": [
        "backend/data/weekly_review_evidence/2026-12-18-v1.json",
        "backend/data/learning_review_evidence/2026-12-18.json",
        "research_backfills/linked-close-20261218-final-v1.json",
        "backend/data/low_position_samples.json",
        "https://robin-stock-api-production.up.railway.app/api/strategy-lab",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=early_pair",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=late_pair",
        "https://robin-stock-api-production.up.railway.app/api/operations/recovery?since=2026-11-02",
        "https://robin-stock-api-production.up.railway.app/api/operations/delivery?date=2026-12-18",
    ],
    "status": "completed",
    "analysis_completed": True,
    "eligible_for_integrated_research": False,
    "report_type": "weekly_research",
    "provenance": "weekly_review_from_immutable_archives_production_readback_and_preserved_negative_samples",
    "research_rule_version": "weekly_shadow_comparison_v2_20261218",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-12-18T15:00:00+08:00",
    "statistics_period_start": "2026-12-14",
    "statistics_period_end": "2026-12-18",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "model_weights_updated": False,
    "buy_order_allowed": False,
}


history = HISTORY
eligible = history["eligible_summary"]
eligible_rows = [
    row
    for row in history["rows"]
    if row["original_snapshot_verified"] and row["eligible_for_model_statistics"]
]
worst = sorted(eligible_rows, key=lambda row: row["change_from_anchor_pct"])[:5]
best = sorted(eligible_rows, key=lambda row: row["change_from_anchor_pct"], reverse=True)[:5]


def examples(rows):
    lines = ["|代码/名称|原日期/原收盘|12月18日收盘|变化|路径MAE|失效触发|", "|---|---|---:|---:|---:|---|"]
    for row in rows:
        lines.append(
            f"|{row['code']} {row['name']}|{row['anchor_date']} / {row['anchor_close']:.2f}|"
            f"{row['target_close']:.2f}|{signed(row['change_from_anchor_pct'])}|{signed(row['path_mae_pct'])}|"
            f"{'是' if row['initial_invalidation_triggered'] else '否'}|"
        )
    return "\n".join(lines)


history_id = "learning-review-20261102-low-position-30d-recovery-v1"
history_body = f"""研究交易日：2026-11-02｜补做/发布时间：北京时间 {NOW_MINUTE}（UTC+8）

本次推进`/api/operations/recovery`中的11月2日低位欠项。只沿用原`low_position_samples`52个事件/51只证券及原价、原失效线，不重选股票、不补造11月2日盘中信号。12月18日未复权收盘52/52可得；路径用原逐日观察加现存免费全市场档案，仍不是成交路径。

合格统计组为原快照已核且`eligible_for_model_statistics=true`的{eligible['sample_count']}个事件、{eligible['distinct_anchor_dates']}个独立原日期：上涨{eligible['positive_count']}/{eligible['sample_count']}={eligible['positive_price_rate_pct']:.3f}%，均值{signed(eligible['mean_price_change_pct'])}、中位{signed(eligible['median_price_change_pct'])}；平均上涨{signed(eligible['average_positive_change_pct'])}、平均非正{signed(eligible['average_nonpositive_change_pct'])}，最差/最好{signed(eligible['worst_close_change_pct'])}/{signed(eligible['best_close_change_pct'])}；{eligible['invalidation_count']}个曾触发原失效，最差路径不利{signed(eligible['worst_path_mae_pct'])}。事件数是否达到36：{'是' if eligible['minimum_sample_floor_met'] else '否'}；独立日期是否达到20：{'是' if eligible['minimum_distinct_date_floor_met'] else '否'}，门槛未同时满足。

最差五例：

{examples(worst)}

最好五例（保留但不挑赢家）：

{examples(best)}

结论：正价格比例不足三成，均值和中位均负，{eligible['invalidation_count']}/{eligible['sample_count']}曾失效；{signed(eligible['best_close_change_pct'])}等赢家不能覆盖大面积失效和{signed(eligible['worst_path_mae_pct'])}路径不利。原报告所缺的30日成熟横截面与失败尾部已补，但11月2日当日全市场新低位独立冻结分母、原时点可成交与完整上游仍不可复原，故原日完整研究继续`partial`，不从恢复清单移除。

无订单、成交、费用、滑点和可执行退出证据，真实胜率/净收益N/A。本项只作历史价格观察和失败归因，不改旧资格、正式门槛、权重或交易状态。
"""

historical = {
    "id": history_id,
    "date": "2026-11-02",
    "market_date": "2026-11-02",
    "task_id": "learning_review",
    "track": "market_review",
    "run_id": history_id,
    "title": "11月2日历史欠项推进｜51只低位旧样本30日成熟与尾部",
    "summary": (
        f"原{history['event_count']}事件/{history['distinct_security_count']}证券全部取得12月18日收盘；"
        f"合格{eligible['sample_count']}事件/{eligible['distinct_anchor_dates']}日，上涨"
        f"{eligible['positive_price_rate_pct']:.3f}%、中位{signed(eligible['median_price_change_pct'])}，"
        f"{eligible['invalidation_count']}个曾失效，原日仍partial。"
    ),
    "body": history_body,
    "sources": [
        "backend/data/weekly_review_evidence/2026-12-18-v1.json",
        "backend/data/low_position_samples.json",
        "docs/research/frozen-price-observation-20261102.json",
        "backend/data/sina_daily_full/2026-12-18.json",
        "backend/data/baostock/2026-12-18.json",
    ],
    "status": "partial",
    "analysis_completed": False,
    "eligible_for_integrated_research": False,
    "report_type": "recovery_research",
    "provenance": "historical_preserved_low_position_events_to_30d_plus_close_and_path_observations",
    "research_rule_version": "low_position_30d_failure_preserving_v1",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-12-18T15:00:00+08:00",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "model_weights_updated": False,
    "buy_order_allowed": False,
}


def receipt(report, trigger, status, completed):
    return {
        "id": report["id"] + "-receipt",
        "run_id": report["run_id"],
        "task_id": report["task_id"],
        "date": report["date"],
        "trigger": trigger,
        "started_at": NOW_ISO,
        "completed_at": NOW_ISO,
        "recorded_at": NOW_ISO,
        "status": status,
        "analysis_completed": completed,
        "eligible_for_integrated_research": False,
        "summary": report["summary"],
        "report_ids": [report["id"]],
        "recommendation_ids": [],
        "research_coverage": "full_weekly_review" if completed else "historical_low_position_30d_advance_partial",
    }


bundle = {
    "research": [weekly, historical],
    "task_runs": [
        receipt(weekly, "scheduled", "completed", True),
        receipt(historical, "manual_backfill", "partial", False),
    ],
}
OUT.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(OUT)
