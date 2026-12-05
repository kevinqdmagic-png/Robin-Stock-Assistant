#!/usr/bin/env python3
"""Freeze the 2026-12-04 weekly-review inputs and derived statistics."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TMP = Path("/tmp")
OUT = ROOT / "backend/data/weekly_review_evidence/2026-12-04-v1.json"
WEEK_START = "2026-11-30"
WEEK_END = "2026-12-04"


def load(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def rounded(value):
    return round(value, 3) if value is not None else None


def summarize(values):
    positive = [value for value in values if value > 0]
    nonpositive = [value for value in values if value <= 0]
    return {
        "sample_count": len(values),
        "positive_count": len(positive),
        "positive_price_rate_pct": rounded(100 * len(positive) / len(values)),
        "mean_price_change_pct": rounded(mean(values)),
        "median_price_change_pct": rounded(median(values)),
        "average_positive_change_pct": rounded(mean(positive)) if positive else None,
        "average_nonpositive_change_pct": rounded(mean(nonpositive)) if nonpositive else None,
        "worst_close_change_pct": rounded(min(values)),
        "best_close_change_pct": rounded(max(values)),
    }


def daily_archive(day):
    paths = [
        ROOT / f"backend/data/baostock/{day}.json",
        ROOT / f"backend/data/sina_daily_full/{day}.json",
        ROOT / f"backend/data/sina_daily_full/{day}.json.gz",
    ]
    path = next(path for path in paths if path.exists())
    document = load(path)
    rows = document["rows"]
    changes = [float(row["pctChg"]) for row in rows if row.get("pctChg") not in (None, "")]
    amounts = [float(row["amount"]) for row in rows if row.get("amount") not in (None, "")]
    return {
        "date": day,
        "archive": str(path.relative_to(ROOT)),
        "provider": document["provider"],
        "coverage": document["coverage"],
        "up": sum(value > 0 for value in changes),
        "down": sum(value < 0 for value in changes),
        "flat": sum(value == 0 for value in changes),
        "mean_pct": rounded(mean(changes)),
        "median_pct": rounded(median(changes)),
        "amount_trillion_cny": rounded(sum(amounts) / 1_000_000_000_000),
        "price_unit": "CNY",
        "volume_unit": "shares",
        "amount_unit": "CNY",
        "adjustment": "none",
    }


def dual_source_check(day):
    primary = load(ROOT / f"backend/data/baostock/{day}.json")
    backup = load(ROOT / f"backend/data/sina_daily_full/{day}.json")
    first = {row["code"]: row for row in primary["rows"]}
    second = {row["code"]: row for row in backup["rows"]}
    common = sorted(first.keys() & second.keys())
    fields = ("open", "high", "low", "close", "volume")
    exact = {field: sum(float(first[code][field]) == float(second[code][field]) for code in common)
             for field in fields}
    return {
        "primary": "baostock",
        "backup": "sina_close_snapshot",
        "common_symbols": len(common),
        "exact_field_matches": exact,
        "primary_coverage": primary["coverage"],
        "backup_coverage": backup["coverage"],
    }


def intraday_week(document, slot):
    deduped = {}
    for row in document["items"]:
        key = (row["code"], row["signal_date"], row["task_id"], row["cohort"],
               row.get("model_version"), row["horizon"])
        deduped[key] = row
    selected = [row for row in deduped.values() if WEEK_START <= row["target_date"] <= WEEK_END]
    groups = defaultdict(list)
    for row in selected:
        groups[(row["cohort"], row.get("model_version"), row["horizon"],
                row.get("market_regime", "unknown"))].append(row)
    result = []
    for (strategy, version, horizon, regime), rows in groups.items():
        stats = summarize([row["price_change_from_quote_pct"] for row in rows])
        result.append({
            "slot": slot,
            "strategy": strategy,
            "version": version,
            "horizon": horizon,
            "market_regime": regime,
            "distinct_signal_dates": len({row["signal_date"] for row in rows}),
            "distinct_target_dates": len({row["target_date"] for row in rows}),
            "daily_fallback_count": sum(bool(row.get("daily_fallback_used")) for row in rows),
            "executed_trade_count": sum(bool(row.get("executed_trade")) for row in rows),
            "path_mae_sample_count": 0,
            **stats,
        })
    return {
        "slot": slot,
        "raw_rows": len(document["items"]),
        "deduped_week_rows": len(selected),
        "groups": sorted(result, key=lambda row: (row["horizon"], row["strategy"], row["version"] or "")),
    }


def cumulative_groups(document, slot):
    keep = {
        "intraday_low_chase_shadow_v2",
        "intraday_relative_shadow_v2",
        "intraday_momentum_quote_control_v1",
    }
    rows = []
    for group in document["dual_objective_research"]["groups"]:
        if group["horizon"] not in (1, 2, 5, 10) or group["version"] not in keep:
            continue
        rows.append({"slot": slot, **group})
    return sorted(rows, key=lambda row: (row["horizon"], row["strategy"], row["version"]))


def historical_gap():
    document = load(ROOT / "docs/research/frozen-price-observation-20261102.json")
    groups = defaultdict(list)
    for row in document["observations"]:
        for group in row.get("groups", []):
            groups[group].append(row)
    result = []
    for group, rows in groups.items():
        values = [row["close_pct"] for row in rows if row.get("close_pct") is not None]
        lows = [row["daily_low_excursion_pct"] for row in rows if row.get("daily_low_excursion_pct") is not None]
        highs = [row["daily_high_excursion_pct"] for row in rows if row.get("daily_high_excursion_pct") is not None]
        result.append({
            "group": group,
            **summarize(values),
            "close_loss_below_minus_5_count": sum(value <= -5 for value in values),
            "average_intraday_high_excursion_pct": rounded(mean(highs)),
            "average_intraday_low_excursion_pct": rounded(mean(lows)),
            "worst_intraday_low_excursion_pct": rounded(min(lows)),
        })
    return {
        "date": "2026-11-02",
        "source": "docs/research/frozen-price-observation-20261102.json",
        "expected_symbols": document["expected"]["unique"],
        "observed_symbols": document["success"],
        "missing_symbols": document["failure"],
        "groups": sorted(result, key=lambda row: row["group"]),
        "completion_boundary": "pre_frozen_2026-10-30_universe_only_not_full_2026-11-02_market",
    }


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


strategy = load(TMP / "robin-api-1.json")
early = load(TMP / "robin-api-2.json")
late = load(TMP / "robin-api-3.json")
recovery = load(TMP / "robin-api-4.json")
delivery = load(TMP / "robin-api-5.json")
daily_results = load(TMP / "robin-api-6.json")
learning = load(TMP / "robin-api-7.json")

published = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
evidence = {
    "schema_version": 1,
    "id": "weekly-review-evidence-20261130-20261204-v1",
    "research_date": WEEK_END,
    "statistics_period": {"start": WEEK_START, "end": WEEK_END},
    "published_at": published.isoformat(),
    "scope": "Shanghai+Shenzhen; Beijing excluded",
    "market_daily": [daily_archive(day) for day in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04")],
    "latest_day_dual_source": dual_source_check(WEEK_END),
    "strategy_lab": {
        "snapshot_date": strategy["snapshot_date"],
        "raw_signal_rows": strategy["raw_signal_rows"],
        "distinct_anchor_date_symbols": strategy["distinct_anchor_date_symbols"],
        "overlap_rows_excluded": strategy["overlap_rows_excluded"],
        "horizons": strategy["horizons"],
        "dual_objective_research": strategy["dual_objective_research"],
        "actual_trades_verified": strategy["actual_trades_verified"],
    },
    "intraday_week": [intraday_week(early, "early_pair"), intraday_week(late, "late_pair")],
    "intraday_cumulative": cumulative_groups(early, "early_pair") + cumulative_groups(late, "late_pair"),
    "delivery": {
        "date": delivery["date_cn"],
        "status": delivery["status"],
        "verified_count": delivery["verified_count"],
        "checked_task_count": delivery["checked_task_count"],
        "items": [{"task_id": row["task_id"], "status": row["status"],
                   "verified_receipt_id": row.get("verified_receipt_id")} for row in delivery["items"]],
        "daily_result_count": daily_results["total"],
    },
    "recovery": {
        "tracking_since": recovery["tracking_since"],
        "total": recovery["total"],
        "has_more": recovery["has_more"],
        "latest_completed_session": recovery["latest_completed_session"],
        "completion_basis": recovery["completion_basis"],
    },
    "learning_archive": {
        "snapshot_count": learning["snapshot_count"],
        "latest_id": learning["latest"]["id"],
        "latest_date": learning["latest"]["date"],
        "same_day_snapshot_missing": learning["latest"]["date"] != WEEK_END,
    },
    "historical_gap_advanced": historical_gap(),
    "endpoint_observed_times_cn": {
        "strategy_lab": strategy["time_cn"],
        "early_pair": early["time_cn"],
        "late_pair": late["time_cn"],
        "recovery": recovery["time_cn"],
        "delivery": delivery["time_cn"],
        "daily_results": daily_results["time_cn"],
        "learning": learning["time_cn"],
    },
    "source_hashes": {
        "learning_review_evidence_2026_12_04": sha256(ROOT / "backend/data/learning_review_evidence/2026-12-04.json"),
        "historical_frozen_price_observation_2026_11_02": sha256(ROOT / "docs/research/frozen-price-observation-20261102.json"),
    },
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "automatic_weight_updates": False,
    "automatic_trading": False,
}
OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(OUT)
