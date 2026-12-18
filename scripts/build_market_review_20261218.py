#!/usr/bin/env python3
"""Build the 2026-12-18 market review from verified public close evidence."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
CN = ZoneInfo("Asia/Shanghai")
T, D, EXIT = "2026-12-18", "2026-12-21", "2026-12-22"

SOURCES = [
    "https://fund.eastmoney.com/a/202612183958975757.html",
    "https://www.chinanews.com/cj/2026/12-18/10750997.shtml",
    "https://api3.cls.cn/share/article/2565971?app=&os=web&sv=861",
    "https://m.thepaper.cn/newsDetail_forward_34731018",
    "https://www.stcn.com/quotes/index/sh000001.html",
    "https://www.cninfo.com.cn/new/commonUrl?location=relation&url=disclosure%2Flist%2Fnotice",
    "https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?CompanyCode=10001447&gather=1&id=12769122",
    "https://vip.stock.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?CompanyCode=10000923&gather=1&id=12768075",
]


def main() -> None:
    started = datetime.now(timezone.utc)
    now = datetime.now(CN).replace(microsecond=0)
    stamp = now.strftime("%Y-%m-%d %H:%M")

    evidence = {
        "schema_version": 1,
        "market_date": T,
        "retrieved_at": now.isoformat(),
        "scope": "Shanghai+Shenzhen research only; Beijing stocks excluded from candidates",
        "indices": {
            "source_time": "2026-12-18 close",
            "items": [
                {"name": "上证指数", "close": 3619.74, "change_pct": 0.10,
                 "open": 3625.95, "high": 3641.24, "low": 3603.73, "previous_close": 3616.04},
                {"name": "深证成指", "close": 10722.55, "change_pct": -0.84},
                {"name": "创业板指", "close": 2338.39, "change_pct": -1.19},
            ],
        },
        "turnover": {"shsz_yuan": 1.3466e12, "previous_shsz_yuan": 1.351417e12,
                     "change_yuan": -4.817e9, "source": "澎湃/财联社收盘报道"},
        "breadth": {"advances": "more_than_1600", "declines": "more_than_3700",
                    "scope_note": "公开收评称全市场，未提供可排除北交所的精确沪深分母；只作弱势方向证据。"},
        "limit_board": {"sealed_up_ex_st_delisted": 50, "failed_board": 17,
                        "seal_rate_pct": 75.0, "connected_board_count": 10,
                        "previous_connected_board_count": 8, "advancement_rate_pct": 25.0,
                        "three_or_more_count": 2,
                        "leaders": ["国光电器9天5板", "诚邦股份9天5板", "电子城7天4板", "大连热电6天4板", "汇源通信3连板"],
                        "source_scope": "财联社收盘口径，不含ST、退市股"},
        "sectors": {
            "strong": ["海南自贸", "旅游及景区", "航空机场", "航运港口", "公用事业/电力"],
            "weak": ["机器人", "房屋建设/房地产", "元件", "电子化学品", "通信设备/CPO"],
            "continuity": "海南与旅游为当日事件催化新主线；前一日通信/消费电子强线在今日分化，汇源通信、国光电器仍保留高度但板块整体转弱。",
        },
        "announcement_risk": {
            "002045": {"name": "国光电器", "close": 13.46,
                       "fact": "公司公告称AI智能硬件业务仍处发展初期，2026年前三季度相关收入占比较小；前三季度营业收入54.29亿元、同比下降13.56%，归母净利润亏损1.63亿元。"},
            "000586": {"name": "汇源通信", "close": 12.39,
                       "fact": "公司公告确认12月16日至17日连续两日收盘涨幅偏离值累计超过20%，构成股票交易异常波动；未据此推断后续上涨。"},
        },
        "source_attempts": {
            "baostock": {"attempts": 1, "status": "login_failed", "error_code": "10002007", "error": "网络接收错误"},
            "sina_full_snapshot": {"status": "blocked", "detail": "5227-code bounded batch collector produced no validated file within the bounded wait and was stopped"},
            "production_data_status": {"attempts": 3, "status": "api_payload_not_ok"},
            "public_close_sources": {"status": "verified", "urls": SOURCES},
        },
        "historical_backlog": {
            "original_report": "market-review-20261217-full-daily-v1",
            "validation_day": T,
            "result": "down_scenario_triggered",
            "facts": "创业板2338.39低于预注册2361.05；全市场下跌>3700、上涨>1600，弱势比超过1.4；成交1.3466万亿元未放大。",
        },
        "limitations": [
            "没有取得同日5218/5227沪深逐股冻结OHLCV，因此不写精确沪深上涨/下跌/平盘家数。",
            "跌停精确收盘口径在公开来源间冲突，本报告不选取某一非官方数字冒充确定事实。",
            "财联社涨停/炸板/晋级口径明确排除ST与退市股，不与含ST口径混算。",
        ],
        "research_rule_version": "market_review_close_v10_public_close_crosscheck_explicit_breadth_gap",
        "sources": SOURCES,
    }

    body = f"""研究交易日：{T}｜发布时间：北京时间 {stamp}（UTC+8）

本报告完成`market_review`独立收盘复盘，研究范围仅沪深股票、排除北交所。**本模块不产生最终综合双标或正式买点；正式0只是职责与前置研究尚未完成，不代表市场确定没有机会。** 下一观察日D={D}。

## **国光电器（002045）**

- 资格：高位风险观察，不是推荐、不是最终双标、不是正式买点。
- 参考价：{T}收盘13.46元；财联社列为9天5板，公开行情列为3连板。
- 触发：D仅在不开一字、不高开加速，首次回落后重新站稳13.46元且消费电子板块同步时保留观察；强开追涨不触发。
- 放弃：高开超过5%后承接不足、开盘后失守13.46元且30分钟不能收回，或板块继续弱化即放弃。若D实际买入，A股T+1最早{EXIT}退出；跌停/停牌可能无法退出。
- 风险：公司公告称AI智能硬件业务仍处发展初期且收入占比较小；2026年前三季度营业收入同比下降13.56%，归母净利润亏损1.63亿元。

## **汇源通信（000586）**

- 资格：高位风险观察，不是推荐、不是最终双标、不是正式买点。
- 参考价：{T}收盘12.39元；财联社确认3连板。
- 触发：D仅在不开一字、不高开加速，回落换手后重新站稳12.39元并有通信板块同步修复时保留观察。
- 放弃：高开超过5%后承接不足、开盘后失守12.39元且30分钟不能收回，或通信/CPO继续领跌即放弃。若D实际买入，T+1最早{EXIT}退出。
- 风险：公司公告确认12月16日至17日连续两日涨幅偏离累计超过20%；异常波动本身不证明后续上涨。

### 指数、成交与市场宽度

- 上证指数3619.74（+0.10%），今开3625.95、最高3641.24、最低3603.73；深证成指10722.55（-0.84%），创业板指2338.39（-1.19%）。三大指数高开后分化，尾盘上证翻红不能掩盖成长端回落。
- 沪深两市成交额约1.3466万亿元，较12月17日1.3514万亿元减少约48.17亿元（约-0.36%），属于小幅缩量。
- 东方财富/中新网收盘报道分别给出上涨超过1600只、下跌超过3700只。两者描述的是“全市场”且未提供排除北交所后的精确分母，本报告只据此判断明显偏弱宽度，**不冒充精确沪深上涨/下跌家数**。

### 涨停、炸板、跌停、连板与晋级

- 财联社收盘口径（不含ST、退市股）：50股涨停、10只连板、17股封板未遂，封板率75%；上一交易日8只连板股，晋级率25%，三连板及以上2只。
- 高度载体：国光电器9天5板、诚邦股份9天5板、电子城7天4板、大连热电6天4板、汇源通信3连板。连板高度不等于可成交，9天5板等断续高度与连续连板分开。
- 跌停公开收盘口径存在14、22等冲突，且含ST/范围不一致；本轮不选择其中一个冒充确定沪深数字。可核验事实是绿地控股、金科股份及北特科技等出现跌停/强负反馈，房地产与机器人风险集中。

### 主线、持续性与强弱对照

- 主线：海南自贸、旅游景区、航空机场、航运港口及电力逆势较强。海南方向有新增免签与通关政策催化，康芝药业、海马汽车、海峡股份、海汽集团等形成板块涨停扩散；属于事件驱动新主线，持续性仍待D验证。
- 弱线：机器人、房地产/房屋建设、元件、电子化学品、通信设备/CPO。前一日通信与消费电子强势线今日明显分化，仅汇源通信、国光电器等高度载体延续，不能把个股连板当成板块整体强。
- 情绪：连板数8→10但前一日连板晋级率仅25%，同时超过3700只下跌，说明局部接力与广度走弱并存；情绪定性为结构抱团、整体转弱，不是普涨强市。

### 公告风险与反例

- 国光电器公告明确AI大模型产品收入占比较小、业绩亏损；概念热度与基本面兑现存在落差。
- 汇源通信公告确认异常波动，但没有为次日上涨提供保证。
- 反例：机器人方向早盘/前期强势后出现北特科技跌停、兆威机电等大跌；首开股份断板。说明“前日强势+高位连板”不能替代D日承接验证。

### D={D}三情景（事前条件，不编概率）

- 上行：上证重新站稳3641.24，深成指/创业板同步转强；成交不低于1.35万亿元，沪深精确上涨/下跌比恢复到≥1.0，海南/旅游之外至少再有一个大容量方向扩散。任一关键条件缺失不确认。
- 震荡：上证保持3603.73–3641.24，成交1.25–1.40万亿元，涨跌家数仍偏弱但不继续恶化；只观察板块内部承接，不追高三连板。
- 下行：上证有效跌破3603.73，或全市场下跌继续超过3700且成交放大；高位连板开板后不能修复、机器人/通信负反馈扩散时，优先回避高波动样本。

### 历史欠项推进

- 对12月17日报告预注册的D=12月18日情景完成验证：创业板收2338.39，低于下行情景阈值2361.05；全市场下跌>3700、上涨>1600，弱势比显著超过1.4。虽然成交未放大，但原规则为“指数跌破或宽度恶化”，因此判定**下行情景触发**。
- 该验证只评价预注册条件，不把行情结果倒推成交易盈利，不改写12月17日原报告。

### 数据覆盖、主备源与缺口

- 实际访问：东方财富收评、中新网、财联社收盘/涨停分析、证券时报指数行情、澎湃收评、巨潮/公司公告；指数3/3、成交额双源、涨停/炸板/连板口径1套、公告2份。
- BaoStock单连接一次登录失败：`10002007 网络接收错误`；未并发重登。新浪5227代码分批收盘采集在限定等待内未形成可验证文件；生产`/api/market/data-status`三次返回`api_payload_not_ok`。
- 因此本轮没有同日5218/5227逐股OHLCV冻结，也不写精确沪深涨跌家数和确定跌停数。缺口保留跨日补证；其余指数、成交、情绪、连板、主线、公告与次日情景已完成。
"""

    history_body = f"""研究交易日：2026-12-17｜补做/发布时间：北京时间 {stamp}（UTC+8）

本次推进历史欠项：验证`market-review-20261217-full-daily-v1`对D=2026-12-18的事前情景，不改原文、不补造交易。

- 实际：上证3619.74（+0.10%）、深成指10722.55（-0.84%）、创业板2338.39（-1.19%）；沪深成交1.3466万亿元。
- 判定：创业板低于原下行情景阈值2361.05；公开收评为下跌>3700、上涨>1600，弱势比超过1.4。成交没有放大，但原条件为“指数跌破或宽度恶化”，故下行情景触发。
- 限制：涨跌家数为全市场范围边界，不当作精确沪深计数；本验证不是策略成交、胜率或净收益。
"""

    report_id = "market-review-20261218-full-daily-v1"
    history_id = "market-review-20261217-scenario-validation-20261218-v1"
    common = {
        "task_id": "market_review", "track": "market_review", "status": "completed",
        "analysis_completed": True, "published_at": now.isoformat(), "recorded_at": now.isoformat(),
        "sources": ["docs/research/market-review-20261218-evidence.json", *SOURCES],
        "source_urls": SOURCES, "recommendation_ids": [], "formal_candidate_count": 0,
        "verified_fill_count": 0, "actual_trade_win_rate_pct": None, "actual_net_return_pct": None,
        "model_weights_updated": False, "buy_order_allowed": False, "verified_fill_evidence": False,
    }
    reports = [
        {**common, "id": report_id, "run_id": report_id, "date": T, "market_date": T,
         "title": "2026-12-18沪深收盘市场完整日报｜指数分化与结构抱团",
         "summary": "上证+0.10%、深成指-0.84%、创业板-1.19%；沪深成交1.3466万亿元；50股涨停、17股封板未遂、晋级率25%。",
         "body": body, "report_type": "full_daily_research", "eligible_for_integrated_research": True},
        {**common, "id": history_id, "run_id": history_id, "date": "2026-12-17", "market_date": "2026-12-17",
         "title": "2026-12-17次日情景验证｜下行情景触发",
         "summary": "以12月18日实际收盘验证12月17日预注册情景：创业板跌破阈值且宽度显著转弱。",
         "body": history_body, "report_type": "historical_validation", "eligible_for_integrated_research": False},
    ]

    def receipt(report: dict, trigger: str) -> dict:
        rid = report["id"]
        return {
            "id": rid + "-receipt", "run_id": rid, "task_id": "market_review", "date": report["date"],
            "trigger": trigger, "started_at": started.astimezone(CN).replace(microsecond=0).isoformat(),
            "completed_at": now.isoformat(), "recorded_at": now.isoformat(), "status": "completed",
            "analysis_completed": True, "eligible_for_integrated_research": report["eligible_for_integrated_research"],
            "summary": report["summary"], "report_ids": [rid], "recommendation_ids": [],
            "execution_claim": "complete_research" if report["eligible_for_integrated_research"] else "historical_validation_completed",
            "sources": report["sources"],
        }

    docs = ROOT / "docs/research"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "market-review-20261218-evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (docs / "market-review-20261218-full-daily-v1.md").write_text(body, encoding="utf-8")
    (docs / "market-review-20261217-scenario-validation-20261218-v1.md").write_text(history_body, encoding="utf-8")
    status_dir = ROOT / "backend/data/market_source_status"
    status_dir.mkdir(parents=True, exist_ok=True)
    (status_dir / "baostock-2026-12-18.json").write_text(json.dumps({
        "provider": "baostock", "trade_date": T, "attempted_at": now.isoformat(), "ok": False,
        "status": "login_failed", "attempts": 1, "error_code": "10002007", "error": "网络接收错误",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (status_dir / "sina-2026-12-18.json").write_text(json.dumps({
        "provider": "sina_close_snapshot", "trade_date": T, "attempted_at": now.isoformat(), "ok": False,
        "status": "bounded_collection_no_validated_file", "checked_universe": 5227,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bundle = {"research": reports, "task_runs": [receipt(reports[0], "scheduled"), receipt(reports[1], "manual_backfill")]}
    out = ROOT / "research_backfills/linked-market-review-20261218-v1.json"
    out.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report_ids": [x["id"] for x in reports], "receipt_ids": [x["id"] for x in bundle["task_runs"]], "published_at": now.isoformat()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
