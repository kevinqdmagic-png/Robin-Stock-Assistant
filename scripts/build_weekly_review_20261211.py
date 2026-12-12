#!/usr/bin/env python3
"""Build the 2026-12-11 weekly review and one bounded historical advance."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = ROOT / "backend/data/weekly_review_evidence/2026-12-11-v1.json"
OUT = ROOT / "research_backfills/linked-weekly-review-20261207-20261211-v1.json"
EVIDENCE = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
NOW = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
NOW_ISO = NOW.isoformat()
NOW_MINUTE = NOW.strftime("%Y-%m-%d %H:%M")


def signed(value):
    return "—" if value is None else f"{value:+.3f}%"


def pct(value):
    return "—" if value is None else f"{value:.3f}%"


def version_label(value):
    labels = {
        "intraday_low_chase_shadow_v2": "low-chase v2",
        "intraday_relative_shadow_v2": "relative v2",
        "intraday_momentum_quote_control_v1": "control v1",
    }
    return labels.get(value, value)


def weekly_table():
    lines = [
        "|时段/版本|周期|N/信号日|正价格比例|均值|中位|平均正/非正|最差/最好|",
        "|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for block in EVIDENCE["intraday_week"]:
        slot = "09:50" if block["slot"] == "early_pair" else "14:40"
        for row in block["groups"]:
            lines.append(
                f"|{slot} {version_label(row['version'])}|T+{row['horizon']}|"
                f"{row['sample_count']}/{row['distinct_signal_dates']}|{pct(row['positive_price_rate_pct'])}|"
                f"{signed(row['mean_price_change_pct'])}|{signed(row['median_price_change_pct'])}|"
                f"{signed(row['average_positive_change_pct'])} / {signed(row['average_nonpositive_change_pct'])}|"
                f"{signed(row['worst_close_change_pct'])} / {signed(row['best_close_change_pct'])}|"
            )
    return "\n".join(lines)


def cumulative_table():
    lines = [
        "|时段/版本|周期|N/独立日|正价格比例|均值|中位|平均正/负|最差|",
        "|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for row in EVIDENCE["intraday_cumulative"]:
        slot = "09:50" if row["slot"] == "early_pair" else "14:40"
        lines.append(
            f"|{slot} {version_label(row['version'])}|T+{row['horizon']}|"
            f"{row['sample_count']}/{row['distinct_anchor_dates']}|{pct(row['positive_price_rate_pct'])}|"
            f"{signed(row['mean_price_change_pct'])}|{signed(row['median_price_change_pct'])}|"
            f"{signed(row['average_positive_change_pct'])} / {signed(row['average_negative_change_pct'])}|"
            f"{signed(row['worst_close_change_pct'])}|"
        )
    return "\n".join(lines)


def market_table():
    lines = [
        "|日期|优先日线源|覆盖|涨/跌/平|均值|中位|成交额|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in EVIDENCE["market_daily"]:
        coverage = row["coverage"]
        lines.append(
            f"|{row['date']}|{row['provider']}|{coverage['verified']}/{coverage['checked']} "
            f"({coverage['coverage_ratio']*100:.4f}%)|{row['up']}/{row['down']}/{row['flat']}|"
            f"{signed(row['mean_pct'])}|{signed(row['median_pct'])}|{row['amount_trillion_cny']:.3f}万亿元|"
        )
    return "\n".join(lines)


def historical_table():
    gap = EVIDENCE["historical_gap_advanced"]
    lines = [
        "|原冻结时段/组|证券|原报价|T+2日期/收盘|价格变化|",
        "|---|---|---:|---|---:|",
    ]
    for row in gap["rows"]:
        slot = "09:50" if row["slot"] == "early_pair" else "14:40"
        lines.append(
            f"|{slot} {version_label(row['model_version'])}|{row['name']}（{row['code']}）|"
            f"{row['signal_quote']:.2f}元|{row['target_date']} / {row['target_unadjusted_close']:.2f}元|"
            f"{signed(row['price_change_from_quote_pct'])}|"
        )
    return "\n".join(lines)


def receipt(report, trigger, status="completed", analysis_completed=True):
    return {
        "id": report["id"] + "-receipt",
        "run_id": report["id"],
        "task_id": report["task_id"],
        "date": report["date"],
        "trigger": trigger,
        "started_at": NOW_ISO,
        "completed_at": NOW_ISO,
        "recorded_at": NOW_ISO,
        "status": status,
        "analysis_completed": analysis_completed,
        "eligible_for_integrated_research": False,
        "summary": report["summary"],
        "report_ids": [report["id"]],
        "recommendation_ids": [],
        "research_coverage": "full_weekly_review" if status == "completed" else "bounded_historical_evidence_partial",
    }


weekly_id = "weekly-review-20261207-20261211-v1"
weekly_body = f"""研究交易日：2026-12-11｜发布时间：北京时间 {NOW_MINUTE}（UTC+8）

统计区间：2026-12-07至2026-12-11。本报告为周日`weekly_review`独立周总结，不产生休市日荐股、盘中信号或最终双标，也不替代每日完整研究。范围仅沪深、排除北交所。**本周报推荐/观察标的0只，正式买点0只。** 原冻结报价到未来未复权收盘只称价格观察；没有订单、成交、费用、滑点、限价可成交与T+1可退出证据，真实胜率及净收益保持N/A。

### 本周市场与数据质量

{market_table()}

- 12月7日与9日全市场偏弱，12月8日与10日明显反弹，12月11日温和偏强；周内市况交替，不能把跨日差异全归因于模型。
- 12月7日至10日BaoStock与独立新浪免费备份的共同证券OHLCV五字段逐项一致（分别5221、5220、5222、5222只）。12月11日BaoStock单次登录返回`10002007`后未并发重登，改用新浪5220/5227只收盘快照，覆盖99.8661%；缺7只保留为缺失，未补造。
- 12月11日生产交付仍为`incomplete`：六模块中只有`low_position`有完成回执；`market_review`与`dragon_tiger`为partial，`volume_price`、`combined_pair`、`limitup_single`缺失。`learning_review`独立正文已完成，但不计入六模块门禁。
- `/api/operations/recovery`本轮返回`recovery_list_unavailable`。这只代表服务端清单不可读，不代表欠项为0或已解除；周报没有清除任何跨日欠项。

### 本周成熟价格观察：上涨比例与收益幅度分开

按相同证券+信号日+时段+版本+周期去重，目标日落在本周的09:50观察79条、14:40观察75条，共154条、5个目标日。市况标签仍为`unknown`，候选深度和信号日并非严格匹配，以下是描述性比较，不是因果胜率。

{weekly_table()}

- 09:50 low-chase本周T+1正比例40.000%、均值+0.285%，高于control的20.000%/-2.323%；但low-chase最差-12.358%，且T+5正比例0%、均值-6.515%，短期排序没有跨周期稳定性。
- 14:40 low-chase本周T+1正比例30.000%、均值-0.492%，低于control的44.444%/+1.779%；T+2均值虽略好于control（-0.524% 对 -1.934%），仍为负值。
- T+10均值受极端赢家显著影响：09:50 low-chase均值+7.628%但中位仅+0.468%，最好+48.037%；14:40 control均值+0.680%但中位-4.401%，最好+67.748%、最差-27.425%。不能用均值或赢家单独晋级。
- 周内所有组执行成交数均为0、路径MAE样本为0；因此真实胜率、成本后净收益和盘中最不利路径不能填写。

### 累计样本：版本与周期不混合

{cumulative_table()}

- 累计09:50三个版本T+1均值均为负；low-chase的正比例37.838%高于control 26.415%，但均值只改善到-1.372%，最差仍为-17.719%。上涨比例改善不等于收益为正。
- 累计14:40 relative T+1均值+0.435%、T+2正比例58.333%，但各只有12只/6日；T+5与T+10均值转为-2.861%/-6.959%，不能把短周期探索结果外推。
- 跨模块策略实验室仍只有17个去重证券-基准日事件、8个基准日：T+1正比例47.06%、均值-0.804%；T+2正比例52.94%但均值-1.633%；T+5/T+10均值-7.055%/-10.286%。T+2“过半上涨”没有抵消负均值与尾部。
- 累计无真实成交；旧版本、负样本和极端亏损全部保留。所有版本继续`shadow_only`，不自动调权、不下单、不改变正式门槛。

### 本周支持、反例与停止条件

- **支持**：上涨比例与平均/中位变化必须分开；本周早盘low-chase短期改善与尾盘对照占优并不一致，必须分时段。
- **反例**：正比例较高仍可能均值为负；均值为正也可能由单个大涨抬高，T+10尤其明显。
- **仍待验证**：尾盘relative可能降低T+1负幅度，但仅6个独立日，且T+5/T+10恶化；样本外优势未成立。
- **停止**：不得以单周正均值、单一上涨比例、极端赢家或席位标签声称可盈利；不得把报价到未来收盘的价格代理称真实胜率、MAE或净收益。

### 下周预注册前推检验

1. 同时段、同信号日继续冻结影子与control；至少36个成熟事件、20个独立日期后，再联合比较正比例、均值、中位、平均盈亏和最差5%尾部。
2. 09:50 low-chase假设：T+1均值与平均负幅度须同时不差于同日control；若连续两周任一不满足，停止“防追高改善短期风险”的表述。
3. 14:40 relative假设：T+1正比例至少高于同日control 10个百分点，且平均负幅度更小；若T+5/T+10继续转负，不作中长周期外推。
4. 从未来信号起冻结分钟路径、停牌/涨跌停/无成交与T+1不可退出证据，只有这样才能计算可证实MAE、可成交胜率和成本后净收益。
5. 市况只使用信号时点已冻结的全市场广度；没有证据即标`unknown`。继续免费源、沪深范围、`shadow_only`，不自动调权、不改风控。

本周新增的是五日全市场数据核验、154条成熟观察、累计版本对照、失败反例及一项12月9日冻结样本的T+2补记，不是保证获利结论。材料可供最终综合读取，但12月11日四份正式上游研究尚不完整，不能产生最终综合双标。
"""

weekly = {
    "id": weekly_id,
    "date": "2026-12-11",
    "market_date": "2026-12-11",
    "task_id": "weekly_review",
    "track": "market_review",
    "run_id": weekly_id,
    "title": "周总结｜12月7日至11日五日核验、双目标背离与长周期尾部",
    "summary": "五日沪深全市场核验；周内成熟价格观察154条。早尾盘短期排序不一致，T+5/T+10风险未消除，保持shadow_only。",
    "body": weekly_body,
    "sources": [
        "backend/data/weekly_review_evidence/2026-12-11-v1.json",
        "backend/data/learning_review_evidence/2026-12-11.json",
        "backend/data/sina_daily_full/2026-12-11.json",
        "https://robin-stock-api-production.up.railway.app/api/strategy-lab",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=early_pair",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=late_pair",
        "https://robin-stock-api-production.up.railway.app/api/operations/recovery?since=2026-11-02",
        "https://robin-stock-api-production.up.railway.app/api/operations/delivery?date=2026-12-11",
    ],
    "status": "completed",
    "analysis_completed": True,
    "eligible_for_integrated_research": False,
    "report_type": "weekly_research",
    "provenance": "weekly_review_from_immutable_archives_and_production_forward_results",
    "research_rule_version": "weekly_dual_objective_review_v1",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-12-11T15:00:00+08:00",
    "statistics_period_start": "2026-12-07",
    "statistics_period_end": "2026-12-11",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "model_weights_updated": False,
    "buy_order_allowed": False,
}


historical_id = "learning-review-20261209-intraday-t2-recovery-v1"
historical_body = f"""研究交易日：2026-12-09｜补做/发布时间：北京时间 {NOW_MINUTE}（UTC+8）

本次推进一项历史欠项：对12月9日09:50与14:40已冻结影子/对照报价，补记其12月11日T+2未复权收盘价格观察。按时段+证券+信号日+组别去重，共8条；没有用事后行情挑选证券，也不改原冻结记录。

{historical_table()}

09:50 low-chase 2只均为正，均值+7.858%；control 2只一正一负，均值+11.700%，主要由峨眉山A +25.391%抬高。14:40 low-chase一正一负，均值+0.263%；control一正一负，均值+4.314%。每组只有2只、1个信号日，无法进行样本外判断，更不能据此调整权重。

这些结果是原报价到未来收盘的价格变化，不是成交收益；执行成交数0，分钟路径MAE样本0，费用、滑点、限价可成交与T+1退出证据缺失。故本项只完成T+2价格观察补记，状态保持`partial`，真实胜率与净收益继续为空。
"""
historical = {
    "id": historical_id,
    "date": "2026-12-09",
    "task_id": "learning_review",
    "track": "market_review",
    "run_id": historical_id,
    "title": "12月9日盘中冻结样本补做｜8条T+2价格观察",
    "summary": "补记12月9日早尾盘冻结样本的8条T+2价格观察；每组仅2只/1日且无成交或路径MAE，保持partial。",
    "body": historical_body,
    "sources": [
        "backend/data/weekly_review_evidence/2026-12-11-v1.json",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=early_pair",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=late_pair",
    ],
    "status": "partial",
    "analysis_completed": False,
    "eligible_for_integrated_research": False,
    "report_type": "recovery_research",
    "provenance": "historical_frozen_quote_t2_price_observation",
    "research_rule_version": "intraday_forward_price_only_v1",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-12-11T15:00:00+08:00",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
}


bundle = {
    "research": [weekly, historical],
    "task_runs": [
        receipt(weekly, "scheduled"),
        receipt(historical, "manual_backfill", status="partial", analysis_completed=False),
    ],
}
OUT.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(OUT)
