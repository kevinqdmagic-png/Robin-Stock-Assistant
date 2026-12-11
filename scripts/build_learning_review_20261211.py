#!/usr/bin/env python3
"""Build the 2026-12-11 learning review from the audited prior-day builder.

The inherited collector remains the single calculation path.  This wrapper
advances its immutable dates, then replaces the narrative with values taken
from the newly generated evidence so no previous-day statistic is repeated.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
template_path = ROOT / "scripts/build_learning_review_20261210.py"
source = template_path.read_text(encoding="utf-8")

# Replace through collision-proof placeholders because old T is also old D+1.
for old, marker in (
    ("2026-12-10", "__OLD_T__"),
    ("2026-12-11", "__OLD_D__"),
    ("2026-12-09", "__OLD_H__"),
    ("20261210", "__OLD_TC__"),
    ("20261211", "__OLD_DC__"),
    ("20261209", "__OLD_HC__"),
    ("12月10日", "__OLD_T_CN__"),
    ("12月11日", "__OLD_D_CN__"),
    ("12月9日", "__OLD_H_CN__"),
):
    source = source.replace(old, marker)
for marker, new in (
    ("__OLD_T__", "2026-12-11"),
    ("__OLD_D__", "2026-12-14"),
    ("__OLD_H__", "2026-12-10"),
    ("__OLD_TC__", "20261211"),
    ("__OLD_DC__", "20261214"),
    ("__OLD_HC__", "20261210"),
    ("__OLD_T_CN__", "12月11日"),
    ("__OLD_D_CN__", "12月14日"),
    ("__OLD_H_CN__", "12月10日"),
):
    source = source.replace(marker, new)

ns = {"__file__": str(Path(__file__).resolve()), "__name__": "__generated_learning_20261211__"}
exec(compile(source, str(template_path), "exec"), ns)

T, D, HIST = ns["T"], ns["D"], ns["HIST"]
snapshot = ns["snapshot"]
market = ns["market"]
horizons = ns["learning_horizons"]
incremental = ns["incremental"]
observed = ns["observed"]
incremental_summary = ns["incremental_summary"]
selected_groups = ns["selected_groups"]
display, stamp = ns["display"], ns["stamp"]
BASE = ns["BASE"]


def pct(value):
    return "—" if value is None else f"{value:+.3f}%"


def sample_headings():
    blocks = []
    for row in observed:
        slot = "09:50" if row["slot"] == "early_pair" else "14:40"
        blocks.append(
            f"## **{row['name']}（{row['code']}）**\n\n"
            f"- 资格：{HIST} {slot}原冻结影子观察的T+1复核；不是{D}候选、最终双标或正式买点。\n"
            f"- 原参考价：{row['signal_time'][0:16].replace('T', ' ')}，{row['signal_quote']:.2f}元；"
            f"{T}未复权收盘{row['target_close']:.2f}元，价格变化{row['price_change_from_quote_pct']:+.3f}%。\n"
            f"- 触发/放弃：仅按原冻结纳入；观察已经到期，不追认下单。目标日MAE"
            f"{row['target_day_mae_from_quote_pct']:+.3f}%，无成交证据；T+1最早退出日{T}只是制度日期。"
        )
    return "\n\n".join(blocks) or "本轮历史冻结样本没有取得可核验的目标日线，未补造股票。"


low = snapshot.get("low_position_summary") or {}
low_h = low.get("horizons") or {}
low_lines = []
for key in ("1", "2", "5", "10", "30"):
    row = low_h.get(key) or {}
    low_lines.append(
        f"T+{key}: N={row.get('matured_count', 0)}，正变化{row.get('positive_close_rate_pct')}%，"
        f"均值{pct(row.get('mean_close_pct'))}，中位{pct(row.get('median_close_pct'))}，"
        f"中位MAE{pct(row.get('median_intraperiod_mae_pct'))}"
    )

status = ns["get"](f"/api/daily-results?date={T}")
module_lines = []
for item in status.get("items", []):
    module_lines.append(
        f"- {item['task_id']}：{item['status']}；"
        f"{item.get('summary') or '无报告'}"
    )

history_rows = "\n".join(
    f"|{'09:50' if row['slot']=='early_pair' else '14:40'}|{row['code']}|{row['name']}|"
    f"{row['signal_time'][0:16].replace('T',' ')} / {row['signal_quote']:.2f}|"
    f"{row['target_close']:.2f}|{row['price_change_from_quote_pct']:+.3f}%|"
    f"{row['target_day_mae_from_quote_pct']:+.3f}%|{row['target_day_mfe_from_quote_pct']:+.3f}%|"
    for row in observed
)

main_body = f"""研究交易日：{T}｜发布时间：北京时间 {display}（UTC+8）

本轮完成`learning_review`，下一观察日D={D}。**本模块不产生正式买点；最终综合双标尚未完成。** 仅沪深、排除北交所，学习材料交最终综合读取。

{sample_headings()}

### 数据来源与覆盖

- BaoStock单连接登录一次，返回`10002007 网络接收错误`，未并发重登。
- 独立新浪未复权沪深收盘档案核验{market['coverage']['verified']}/{market['coverage']['checked']}，缺{market['coverage']['errors']}，覆盖{market['coverage']['coverage_ratio']*100:.4f}%；OHLC单位元、成交量股、成交额元。
- 同日上涨{market['up']}、下跌{market['down']}、平{market['flat']}，均值{market['mean_pct']:+.3f}%、中位{market['median_pct']:+.3f}%，成交额约{market['amount_yuan']/1e12:.3f}万亿元。收盘涨幅≥9.5%有{market['close_ge_9_5_pct']}只，≤-9.5%有{market['close_le_minus_9_5_pct']}只；这些是收盘阈值代理，不冒充官方涨跌停、炸板或连板。
- 腾讯历史日线发生有界3.5秒超时，但新快照仍取得{snapshot.get('provider_count')}个代码提供方记录；不能据此归因全系统或平台额度。

### 全样本T+1/T+2/T+5/T+10

不可变主账{snapshot.get('sample_count')}条：{snapshot.get('status_counts', {}).get('observed', 0)}条可观察、{snapshot.get('status_counts', {}).get('ineligible_retrospective', 0)}条回顾性不合格。按证券+实际价格基准日去重；上涨比例与平均/中位变化分开报告。

{ns['horizon_table'](horizons)}

长周期尾部仍明显恶化；不能用单一上涨比例掩盖均值、幅度和MAE。当前规则验证状态为`{snapshot.get('validation', {}).get('status')}`，成熟特征样本{snapshot.get('validation', {}).get('total_mature_t2_featured')}、独立日期{snapshot.get('validation', {}).get('unique_cohort_dates')}，低于36样本/20日期门槛。真实胜率与净收益为空，不调权。

低位结构独立队列（仅{low.get('unique_signal_dates')}个日期）：
""" + "\n".join(f"- {line}" for line in low_lines) + f"""

### 09:50/14:40双目标累计比较

{ns['intraday_table'](selected_groups)}

不同版本没有充分共同锚点的匹配对照；正变化比例、均值和中位排序不一致，不能声称因果优势或自动晋级。

### {HIST}冻结样本的新增T+1结果

|时段|代码|名称|原报价时点/价格|{T}收盘|价格变化|目标日MAE|目标日MFE|
|---|---|---|---|---:|---:|---:|---:|
{history_rows}

共{incremental_summary['sample_count']}条、{incremental_summary['distinct_signal_dates']}个独立信号日；正变化{incremental_summary['positive_count']}/{incremental_summary['sample_count']}，均值{pct(incremental_summary['mean_price_change_pct'])}、中位{pct(incremental_summary['median_price_change_pct'])}，平均盈利{pct(incremental_summary['average_positive_change_pct'])}、平均亏损{pct(incremental_summary['average_negative_change_pct'])}，最差收盘{pct(incremental_summary['worst_close_change_pct'])}、最差目标日MAE{pct(incremental_summary['worst_target_day_mae_pct'])}。这是原报价到未来收盘的价格观察，不是成交净收益。

### 归因与预注册检验

1. 将“上涨比例”和“平均/中位变化、尾部MAE”继续作为两个独立目标；任一目标改善而另一目标恶化均不晋级。
2. 预注册按早/尾盘、策略版本、共同锚点日和有证据市场强弱分层；至少36个样本、20个独立日期并有成本/限价可成交证据后才讨论正式晋级。
3. 保留全部负样本和不可成交记录；若样本外中位与最差MAE不能同时改善，则否定新增过滤假设。

全部提案保持`shadow_only`，不修改正式门槛、不自动调权、不下单、不保证盈利。

### 同T交付状态

""" + "\n".join(module_lines)

history_body = f"""研究交易日：{HIST}｜发布时间：北京时间 {display}（UTC+8）

本次为跨日补做：严格复用{HIST}原09:50/14:40冻结报价，以{T}独立未复权收盘档案补齐T+1观察；不改原名单、不用事后行情挑赢家。

|时段|代码|名称|原报价|T+1收盘|变化|目标日MAE|目标日MFE|
|---|---|---|---:|---:|---:|---:|---:|
""" + "\n".join(
    f"|{'09:50' if row['slot']=='early_pair' else '14:40'}|{row['code']}|{row['name']}|"
    f"{row['signal_quote']:.2f}|{row['target_close']:.2f}|{row['price_change_from_quote_pct']:+.3f}%|"
    f"{row['target_day_mae_from_quote_pct']:+.3f}%|{row['target_day_mfe_from_quote_pct']:+.3f}%|"
    for row in observed
) + f"""

结果为{incremental_summary['positive_count']}/{incremental_summary['sample_count']}正变化，均值{pct(incremental_summary['mean_price_change_pct'])}、中位{pct(incremental_summary['median_price_change_pct'])}，最差目标日MAE{pct(incremental_summary['worst_target_day_mae_pct'])}。无成交证据，真实胜率与净收益留空。
"""

reports = ns["reports"]
reports[0].update(
    title=f"{T}学习复核｜成熟全样本与{HIST}四条盘中T+1补证",
    summary=(f"主账{snapshot.get('sample_count')}条；成熟T+2特征样本"
             f"{snapshot.get('validation', {}).get('total_mature_t2_featured')}；"
             f"历史冻结{incremental_summary['sample_count']}条T+1正变化"
             f"{incremental_summary['positive_count']}条；不调权、不交易。"),
    body=main_body,
)
reports[1].update(
    title=f"{HIST}盘中冻结样本T+1补证｜{incremental_summary['sample_count']}条已观察",
    summary=(f"原冻结样本{incremental_summary['sample_count']}条补齐T+1；正变化"
             f"{incremental_summary['positive_count']}条、均值"
             f"{pct(incremental_summary['mean_price_change_pct'])}；无成交证据。"),
    body=history_body,
)

bundle = ns["bundle"]
bundle["research"] = reports
for receipt, report in zip(bundle["task_runs"], reports):
    receipt["summary"] = report["summary"]

bundle_path = ROOT / "research_backfills/linked-learning-review-20261211-v1.json"
bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
for report in reports:
    path = ROOT / "docs/research" / (report["id"] + ".md")
    path.write_text(report["body"] + "\n", encoding="utf-8")

print(json.dumps({
    "reports": [row["id"] for row in reports],
    "published_at": stamp,
    "learning_horizons": horizons,
    "incremental_t1": incremental_summary,
}, ensure_ascii=False, indent=2))
