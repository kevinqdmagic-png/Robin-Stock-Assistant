#!/usr/bin/env python3
"""Freeze the 2026-12-11 weekly-review inputs and derived statistics."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend/data/weekly_review_evidence/2026-12-11-v1.json"
WEEK_START = "2026-12-07"
WEEK_END = "2026-12-11"
API = Path("/tmp")


def load(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def rounded(value):
    return round(value, 3) if value is not None else None


def summarize(values):
    positive = [value for value in values if value > 0]
    nonpositive = [value for value in values if value <= 0]
    return {
        "sample_count": len(values),
        "positive_count": len(positive),
        "positive_price_rate_pct": rounded(100 * len(positive) / len(values)) if values else None,
        "mean_price_change_pct": rounded(mean(values)) if values else None,
        "median_price_change_pct": rounded(median(values)) if values else None,
        "average_positive_change_pct": rounded(mean(positive)) if positive else None,
        "average_nonpositive_change_pct": rounded(mean(nonpositive)) if nonpositive else None,
        "worst_close_change_pct": rounded(min(values)) if values else None,
        "best_close_change_pct": rounded(max(values)) if values else None,
    }


def archive_path(day):
    primary = ROOT / f"backend/data/baostock/{day}.json"
    backup = ROOT / f"backend/data/sina_daily_full/{day}.json"
    return primary if primary.exists() else backup


def daily_archive(day):
    path = archive_path(day)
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
    primary_path = ROOT / f"backend/data/baostock/{day}.json"
    backup_path = ROOT / f"backend/data/sina_daily_full/{day}.json"
    if not primary_path.exists():
        backup = load(backup_path)
        return {
            "date": day,
            "status": "backup_only",
            "primary": "baostock",
            "primary_error": "archive_missing_after_single_login_failure_10002007",
            "backup": backup["provider"],
            "backup_coverage": backup["coverage"],
            "common_symbols": 0,
            "exact_field_matches": {},
        }
    primary = load(primary_path)
    backup = load(backup_path)
    first = {row["code"]: row for row in primary["rows"]}
    second = {row["code"]: row for row in backup["rows"]}
    common = sorted(first.keys() & second.keys())
    fields = ("open", "high", "low", "close", "volume")
    exact = {
        field: sum(float(first[code][field]) == float(second[code][field]) for code in common)
        for field in fields
    }
    return {
        "date": day,
        "status": "dual_source_verified",
        "primary": primary["provider"],
        "backup": backup["provider"],
        "common_symbols": len(common),
        "exact_field_matches": exact,
        "primary_coverage": primary["coverage"],
        "backup_coverage": backup["coverage"],
    }


def intraday_week(document, slot):
    deduped = {}
    for row in document["items"]:
        key = (
            row["code"], row["signal_date"], row["task_id"], row["cohort"],
            row.get("model_version"), row["horizon"],
        )
        deduped[key] = row
    selected = [row for row in deduped.values() if WEEK_START <= row["target_date"] <= WEEK_END]
    groups = defaultdict(list)
    for row in selected:
        groups[(row["cohort"], row.get("model_version"), row["horizon"],
                row.get("market_regime", "unknown"))].append(row)
    result = []
    for (strategy, version, horizon, regime), rows in groups.items():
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
            **summarize([row["price_change_from_quote_pct"] for row in rows]),
        })
    return {
        "slot": slot,
        "api_total": document["total"],
        "api_returned_rows": len(document["items"]),
        "deduped_week_rows": len(selected),
        "groups": sorted(result, key=lambda row: (row["horizon"], row["version"] or "")),
    }


def cumulative_groups(document, slot):
    keep = {
        "intraday_low_chase_shadow_v2",
        "intraday_relative_shadow_v2",
        "intraday_momentum_quote_control_v1",
    }
    return sorted(
        ({"slot": slot, **group} for group in document["dual_objective_research"]["groups"]
         if group["horizon"] in (1, 2, 5, 10) and group["version"] in keep),
        key=lambda row: (row["horizon"], row["strategy"], row["version"]),
    )


def historical_gap(early, late):
    selected = []
    for slot, document in (("early_pair", early), ("late_pair", late)):
        for row in document["items"]:
            if row["signal_date"] == "2026-12-09" and row["horizon"] == 2:
                selected.append({"slot": slot, **row})
    deduped = {(row["slot"], row["code"], row["signal_date"], row["cohort"]): row for row in selected}
    rows = sorted(deduped.values(), key=lambda row: (row["slot"], row["cohort"], row["code"]))
    groups = []
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["slot"], row["cohort"], row["model_version"])].append(row)
    for (slot, cohort, version), members in grouped.items():
        groups.append({
            "slot": slot,
            "cohort": cohort,
            "version": version,
            "distinct_signal_dates": 1,
            **summarize([row["price_change_from_quote_pct"] for row in members]),
        })
    return {
        "signal_date": "2026-12-09",
        "target_date": "2026-12-11",
        "horizon": 2,
        "dedupe_basis": "slot+security+signal_date+cohort",
        "sample_count": len(rows),
        "rows": rows,
        "groups": sorted(groups, key=lambda row: (row["slot"], row["cohort"])),
        "actual_trade_count": 0,
        "path_mae_sample_count": 0,
        "boundary": "frozen_quote_to_future_unadjusted_close_price_observation_not_fill_or_net_return",
    }


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


strategy = load(API / "robin-weekly-api-1.json")
early = load(API / "robin-weekly-api-2.json")
late = load(API / "robin-weekly-api-3.json")
recovery = load(API / "robin-weekly-api-4.json")
delivery = load(API / "robin-weekly-api-5.json")
daily_results = load(API / "robin-weekly-api-6.json")
learning = load(API / "robin-weekly-api-7.json")
health = load(API / "robin-weekly-api-8.json")

published = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
days = ("2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11")
evidence = {
    "schema_version": 1,
    "id": "weekly-review-evidence-20261207-20261211-v1",
    "research_date": WEEK_END,
    "statistics_period": {"start": WEEK_START, "end": WEEK_END},
    "published_at": published.isoformat(),
    "scope": "Shanghai+Shenzhen only; Beijing excluded",
    "market_daily": [daily_archive(day) for day in days],
    "daily_source_checks": [dual_source_check(day) for day in days],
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
        "daily_result_completed_count": daily_results["completed_count"],
        "daily_result_published_count": daily_results["published_count"],
    },
    "recovery": {
        "ok": recovery.get("ok"),
        "status": recovery.get("status"),
        "item_count": len(recovery.get("items", [])),
        "boundary": "endpoint unavailable; absence of items does not prove absence or completion of debt",
    },
    "learning_archive": {
        "snapshot_count": learning["snapshot_count"],
        "latest_id": learning["latest"]["id"],
        "latest_date": learning["latest"]["date"],
        "same_day_snapshot_missing": learning["latest"]["date"] != WEEK_END,
    },
    "historical_gap_advanced": historical_gap(early, late),
    "production_health_at_collection": health,
    "endpoint_observed_times_cn": {
        "strategy_lab": strategy["time_cn"],
        "early_pair": early["time_cn"],
        "late_pair": late["time_cn"],
        "delivery": delivery["time_cn"],
        "daily_results": daily_results["time_cn"],
        "learning": learning["time_cn"],
        "health": health["time_cn"],
    },
    "source_hashes": {
        "learning_review_evidence_2026_12_11": sha256(ROOT / "backend/data/learning_review_evidence/2026-12-11.json"),
        **{f"daily_archive_{day}": sha256(archive_path(day)) for day in days},
    },
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "automatic_weight_updates": False,
    "automatic_trading": False,
}
OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(OUT)
