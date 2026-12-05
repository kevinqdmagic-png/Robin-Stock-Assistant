#!/usr/bin/env python3
"""Build the 2026-12-04 weekly review and two bounded recovery advances."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = ROOT / "backend/data/weekly_review_evidence/2026-12-04-v1.json"
OUT = ROOT / "research_backfills/linked-weekly-review-20261130-20261204-v1.json"
EVIDENCE = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
NOW = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
NOW_ISO = NOW.isoformat()
NOW_MINUTE = NOW.strftime("%Y-%m-%d %H:%M")


def signed(value):
    if value is None:
        return "—"
    return f"{value:+.3f}%"


def pct(value):
    if value is None:
        return "—"
    return f"{value:.3f}%"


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
        "|日期|日线源|覆盖|涨/跌/平|均值|中位|成交额|",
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
    lines = [
        "|原冻结组|N|正价格比例|均值|中位|最差/最好|收盘≤-5%|平均高/低点偏移|最差低点偏移|",
        "|---|---:|---:|---:|---:|---|---:|---|---:|",
    ]
    for row in EVIDENCE["historical_gap_advanced"]["groups"]:
        lines.append(
            f"|{row['group']}|{row['sample_count']}|{pct(row['positive_price_rate_pct'])}|"
            f"{signed(row['mean_price_change_pct'])}|{signed(row['median_price_change_pct'])}|"
            f"{signed(row['worst_close_change_pct'])} / {signed(row['best_close_change_pct'])}|"
            f"{row['close_loss_below_minus_5_count']}|{signed(row['average_intraday_high_excursion_pct'])} / "
            f"{signed(row['average_intraday_low_excursion_pct'])}|{signed(row['worst_intraday_low_excursion_pct'])}|"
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


weekly_id = "weekly-review-20261130-20261204-v1"
weekly_body = f"""研究交易日：2026-12-04｜发布时间：北京时间 {NOW_MINUTE}（UTC+8）

统计区间：2026-11-30至2026-12-04。本报告为周日`weekly_review`独立周总结，不产生休市日荐股、盘中信号或最终双标，也不替代每日完整研究。范围仅沪深、排除北交所。**本周报推荐/观察标的0只，正式买点0只。** 原冻结报价到未来未复权收盘只称价格观察；没有订单、成交、费用、滑点、限价可成交与T+1可退出证据，真实胜率及净收益保持N/A。

### 本周市场与数据质量

{market_table()}

- 11月30日广度强、12月1日转弱、12月2日至3日回升，12月4日急剧转弱：12月4日上涨449、下跌4750、平21，均值-3.944%、中位-4.234%。这说明本周不是单一市况，不能把跨日收益差异全归因于模型。
- 12月4日BaoStock与独立新浪免费日线共同覆盖5220/5226；共同5220只的OHLCV五字段逐项完全一致，未复权、价格单位元、成交量单位股。缺6只仍保留为缺失，未补造。
- 生产六模块门禁五日均未完整：11月30日2/6、12月1日1/6、12月2日至4日各2/6。12月4日只有`volume_price`与`low_position`完成，`market_review`、`dragon_tiger`、`combined_pair`、`limitup_single`仍未验收；跨日恢复清单127项，周报不解除欠项。
- `/api/learning`仍只有36个快照，最新为`forward-learning-2026-12-03`；12月4日同日不可变快照缺失。已完成的12月4日学习正文基于全市场日线、12月3日不可变快照和新成熟盘中观察，未假造同日学习主账。

### 本周成熟价格观察：上涨比例与幅度分开

按相同证券+信号日+时段+版本+周期去重，`target_date`落入本周计入：09:50共77条、14:40共75条，覆盖5个目标日。市况标签均为`unknown`，不同版本的候选深度与信号日不完全匹配，以下是描述性比较而非因果检验。

{weekly_table()}

本周09:50 low-chase T+1正比例44.444%、均值-0.298%，与control的22.222%/-0.241%出现“上涨比例较高但均值略差”的背离；low-chase T+2/T+5均值为+7.212%/+12.253%，但各只有5/4个信号日，且分别有-9.939%/-9.372%的负样本，不能晋级。09:50 relative本周只有1个信号日，任何排序都不可靠。

14:40 low-chase T+1正比例40.000%、均值-1.470%，均未超过control的37.500%/-0.036%；T+2/T+5虽转正，但control均值更高。T+10 control的+12.245%被单个最高+76.698%显著抬高，中位+9.921%、最差-16.232%，必须保留尾部而不能只看均值。所有盘中组路径MAE样本为0，执行成交数为0。

### 累计样本：版本和周期不混合

{cumulative_table()}

- 累计09:50三个版本都没有稳定跨周期优势：T+1均值均为负；relative T+10为14只/7日、正比例0%、均值-16.396%；low-chase T+10的均值+2.513%却中位-3.187%，是少数大涨抬高均值的典型反例。
- 累计14:40 relative T+1均值+0.435%、T+2中位+0.791%，但分别只有12只/6日；T+5/T+10均值转为-2.861%/-6.959%。尾盘短周期描述性优势没有延伸到中长周期。
- 跨模块策略实验室仍为17个去重证券-基准日事件、8个基准日：T+1正比例47.06%、均值-0.804%；T+2正比例52.94%但均值-1.633%；T+5/T+10均值-7.055%/-10.286%。T+2“过半上涨”不能掩盖负均值和尾部。
- 真实成交胜率、成本后净收益、不可成交与T+1不可退出数量均无证据，继续为空；未自动调权，所有新旧版本保持`shadow_only`。

### 本周支持、推翻与停止

- **较可靠**：上涨比例与平均/中位变化必须分开；12月4日极弱市让短期负尾部重新暴露；T+5/T+10风险未被短期反弹消除。
- **被削弱**：早盘low-chase稳定改善短期风险。本周T+1均值不优于control，累计T+1也为-1.986%，最差-17.719%。
- **仍待验证**：尾盘relative可能降低短周期负幅度；累计T+1平均负幅度-1.705%、最差-3.235%，但仅6个独立日且候选深度不同。
- **应停止**：用单周正均值、单一上涨比例、极端赢家、席位标签或盘中高点宣称可盈利；把价格代理称真实胜率或净收益。

### 下周预注册前推清单

1. 同时段、同日期继续冻结2只影子与2只control；至少36个成熟事件、20个独立日期后，才联合比较正比例、均值、中位、平均盈亏与最差5%尾部。
2. 早盘low-chase风险假设：T+1平均负幅度与最差跌幅必须同时不差于匹配control；若连续两周不满足，停止“防追高降低尾部”表述。
3. 尾盘relative风险假设：正比例不低于匹配control超过10个百分点，同时平均负幅度更小；T+5/T+10若持续转负，不作短周期优势外推。
4. 从未来信号开始冻结分钟路径、涨跌停/停牌/无成交及T+1不可退出证据，才能计算可证实MAE与成本后净收益。
5. 市况只使用信号时点已冻结的全市场广度分层，缺失即`unknown`；继续`shadow_only`，不自动调权、不改正式门槛、不下单。

本周新增的是双源全市场核验、152条周内成熟观察、累计版本对照及失败反例，不是保证获利结论。材料可供后续综合读取，但综合仍须等待同T四份完整上游研究。
"""

weekly = {
    "id": weekly_id,
    "date": "2026-12-04",
    "market_date": "2026-12-04",
    "task_id": "weekly_review",
    "track": "market_review",
    "run_id": weekly_id,
    "title": "周总结｜11月30日至12月4日双源核验、双目标背离与长周期尾部",
    "summary": "双源5220只OHLCV完全一致；周内成熟观察152条。短期反弹未形成跨版本稳定优势，T+5/T+10尾部仍大，保持shadow_only。",
    "body": weekly_body,
    "sources": [
        "backend/data/weekly_review_evidence/2026-12-04-v1.json",
        "backend/data/learning_review_evidence/2026-12-04.json",
        "backend/data/baostock/2026-12-04.json",
        "backend/data/sina_daily_full/2026-12-04.json",
        "https://robin-stock-api-production.up.railway.app/api/strategy-lab",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=early_pair",
        "https://robin-stock-api-production.up.railway.app/api/intraday-performance?slot=late_pair",
        "https://robin-stock-api-production.up.railway.app/api/operations/recovery?since=2026-11-02",
    ],
    "status": "completed",
    "analysis_completed": True,
    "eligible_for_integrated_research": False,
    "report_type": "weekly_research",
    "provenance": "weekly_review_from_immutable_archives_and_production_forward_results",
    "research_rule_version": "weekly_dual_objective_review_v1",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-12-04T15:00:00+08:00",
    "statistics_period_start": "2026-11-30",
    "statistics_period_end": "2026-12-04",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "model_weights_updated": False,
    "buy_order_allowed": False,
}


market_id = "market-review-20261204-fullbreadth-addendum-v1"
market_body = f"""研究交易日：2026-12-04｜发布时间：北京时间 {NOW_MINUTE}（UTC+8）

这是12月4日`market_review`的跨日证据补强，不恢复原时点推荐、不改冻结记录。BaoStock与独立新浪免费日线均验证5220/5226只沪深股票（北交所排除），共同5220只的开高低收和成交量逐项完全一致；未复权，价格单位元、成交量单位股、成交额单位元。

全市场相对前收上涨449、下跌4750、平21，均值-3.944%、中位-4.234%，成交额2.023万亿元。已存盘指数为上证3618.69（-1.24%）、深证10701.06（-3.03%）、创业板2354.09（-4.48%）、科创50 1361.08（-1.60%）。广度与指数共同表明收盘环境极弱；这不是盘中可成交信号。

本次实质新增是把自动任务120只局部池升级为5220只双源全市场OHLCV与相对前收广度，并核验单位及覆盖率。仍缺可复核的全行业/题材广度、官方涨停/炸板/跌停与连板梯队、重大公告逐项原文，因此状态继续`partial`，不能作为综合正式前置，也不能据此生成次日双标。
"""
market = {
    "id": market_id,
    "date": "2026-12-04",
    "task_id": "market_review",
    "track": "market_review",
    "run_id": market_id,
    "title": "12月4日市场复盘补强｜5220只双源广度与指数共振",
    "summary": "把120只局部池补强为5220/5226只双源一致OHLCV；449涨/4750跌/21平。行业、官方涨跌停与公告原文仍缺，保持partial。",
    "body": market_body,
    "sources": [
        "backend/data/weekly_review_evidence/2026-12-04-v1.json",
        "backend/data/baostock/2026-12-04.json",
        "backend/data/sina_daily_full/2026-12-04.json",
        "/api/research/scheduled-research-20261204-47405721486-market_review-report",
    ],
    "status": "partial",
    "analysis_completed": False,
    "eligible_for_integrated_research": False,
    "report_type": "recovery_research",
    "provenance": "cross_day_dual_source_full_breadth_addendum",
    "research_rule_version": "market_review_v1_evidence_addendum",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-12-04T15:00:00+08:00",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
}


historical_id = "volume-price-recovery-20261102-tail-analysis-v2"
historical_body = f"""研究交易日：2026-11-02｜发布时间：北京时间 {NOW_MINUTE}（UTC+8）

本次继续推进11月2日历史欠项，只分析10月30日原时点已冻结的166只集合；成功取得164只未复权日线，缺2只。它不是11月2日当日全市场名单，不能解除完整量价研究欠项，也不重建09:50/14:40推荐。

{historical_table()}

新增结论：冻结广池118只虽正价格比例60.17%、均值+1.376%，仍有4只收盘跌幅不小于5%，最差-9.990%，最差日内低点偏移-11.062%；深池28只有2只收盘不小于-5%，最差同为-9.990%。低位旧样本51只与影子3只未出现收盘≤-5%，但这是预冻结选择集合，不代表全市场胜率，更没有成交与T+1退出证据。

因此本项只把历史量价欠项从“均值/中位摘要”推进到上涨比例、盈亏幅度、收盘尾部和日内不利偏移的完整描述；仍缺11月2日全市场独立冻结分母、行业同步和当时分钟可成交证据，状态保持`partial`。原冻结、原价与历史报告不改写。
"""
historical = {
    "id": historical_id,
    "date": "2026-11-02",
    "task_id": "volume_price",
    "track": "volume_price",
    "run_id": historical_id,
    "title": "11月2日量价欠项推进｜164只原冻结集合尾部与日内不利偏移",
    "summary": "对10月30日预冻结166只中的164只补做上涨比例、盈亏幅度与日内尾部；因非11月2日全市场冻结分母，继续partial。",
    "body": historical_body,
    "sources": [
        "docs/research/frozen-price-observation-20261102.json",
        "backend/data/weekly_review_evidence/2026-12-04-v1.json",
    ],
    "status": "partial",
    "analysis_completed": False,
    "eligible_for_integrated_research": False,
    "report_type": "recovery_research",
    "provenance": "historical_pre_frozen_universe_tail_analysis",
    "research_rule_version": "volume_price_historical_recovery_v2",
    "published_at": NOW_ISO,
    "recorded_at": NOW_ISO,
    "market_data_cutoff_at": "2026-11-02T15:00:00+08:00",
    "recommendation_ids": [],
    "formal_candidate_count": 0,
    "verified_fill_count": 0,
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
}


bundle = {
    "research": [weekly, market, historical],
    "task_runs": [
        receipt(weekly, "scheduled"),
        receipt(market, "manual_backfill", status="partial", analysis_completed=False),
        receipt(historical, "manual_backfill", status="partial", analysis_completed=False),
    ],
}
OUT.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(OUT)
