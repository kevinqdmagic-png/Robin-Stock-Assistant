#!/usr/bin/env python3
"""Freeze evidence for the 2026-12-14..18 weekly review.

The collector only reads immutable repository archives. Production endpoint
metadata was read separately and is recorded as an observation, not used to
manufacture market prices.
"""
from __future__ import annotations

from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend/data/weekly_review_evidence/2026-12-18-v1.json"
WEEK_DAYS = ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18")


def load(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def sha256(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rounded(value):
    return None if value is None else round(value, 3)


def archive_path(day: str, provider: str | None = None):
    bao = ROOT / f"backend/data/baostock/{day}.json"
    sina = ROOT / f"backend/data/sina_daily_full/{day}.json"
    sina_gz = ROOT / f"backend/data/sina_daily_full/{day}.json.gz"
    if provider == "baostock":
        return bao
    if provider == "sina":
        return sina if sina.exists() else sina_gz
    return bao if bao.exists() else (sina if sina.exists() else sina_gz)


def daily_market(day: str):
    path = archive_path(day)
    doc = load(path)
    changes = [float(row["pctChg"]) for row in doc["rows"] if row.get("pctChg") not in (None, "")]
    amounts = [float(row["amount"]) for row in doc["rows"] if row.get("amount") not in (None, "")]
    return {
        "date": day,
        "archive": str(path.relative_to(ROOT)),
        "provider": doc["provider"],
        "coverage": doc["coverage"],
        "up": sum(x > 0 for x in changes),
        "down": sum(x < 0 for x in changes),
        "flat": sum(x == 0 for x in changes),
        "mean_pct": rounded(mean(changes)),
        "median_pct": rounded(median(changes)),
        "amount_trillion_cny": rounded(sum(amounts) / 1_000_000_000_000),
        "price_unit": "CNY",
        "volume_unit": "shares",
        "amount_unit": "CNY",
        "adjustment": "none",
    }


def dual_source(day: str):
    bao_path = archive_path(day, "baostock")
    sina_path = archive_path(day, "sina")
    sina = load(sina_path)
    if not bao_path.exists():
        return {
            "date": day,
            "status": "independent_backup_only",
            "primary": "baostock",
            "primary_archive_missing": True,
            "backup": sina["provider"],
            "backup_coverage": sina["coverage"],
            "common_symbols": 0,
            "exact_ohlcv_matches": None,
        }
    bao = load(bao_path)
    a = {row["code"]: row for row in bao["rows"]}
    b = {row["code"]: row for row in sina["rows"]}
    common = sorted(a.keys() & b.keys())
    fields = ("open", "high", "low", "close", "volume")
    exact = {field: sum(float(a[c][field]) == float(b[c][field]) for c in common) for field in fields}
    return {
        "date": day,
        "status": "dual_source_verified",
        "primary": bao["provider"],
        "backup": sina["provider"],
        "primary_coverage": bao["coverage"],
        "backup_coverage": sina["coverage"],
        "common_symbols": len(common),
        "exact_ohlcv_matches": exact,
        "amount_max_abs_diff_yuan": rounded(max(abs(float(a[c]["amount"]) - float(b[c]["amount"])) for c in common)),
    }


def normalize(code: str):
    return code.split(".")[-1]


def rows_by_code(path: Path):
    return {normalize(row["code"]): row for row in load(path)["rows"]}


def low_position_30d_recovery():
    samples = load(ROOT / "backend/data/low_position_samples.json")["items"]
    archive_paths = []
    for day in WEEK_DAYS:
        archive_paths.append(archive_path(day))
    # Existing sample observations already preserve the path through 2026-11-12.
    # Add every available immutable full-market archive after that date.
    for directory in (ROOT / "backend/data/baostock", ROOT / "backend/data/sina_daily_full"):
        for path in directory.glob("2026-*.json*"):
            day = path.name[:10]
            if "2026-11-13" <= day <= "2026-12-18":
                archive_paths.append(path)
    # Prefer BaoStock when both exist for a day.
    chosen = {}
    for path in sorted(set(archive_paths)):
        day = path.name[:10]
        if day not in chosen or "baostock" in str(path):
            chosen[day] = path
    day_rows = {day: rows_by_code(path) for day, path in chosen.items()}

    result = []
    for sample in samples:
        code = sample["code"]
        anchor = float(sample["day0_close"])
        path_lows = []
        invalidation_hit = False
        for obs in sample.get("observations", []):
            if obs.get("low") is not None:
                path_lows.append(float(obs["low"]))
            if obs.get("initial_invalidation_triggered") is True:
                invalidation_hit = True
        for rows in day_rows.values():
            row = rows.get(code)
            if not row:
                continue
            path_lows.append(float(row["low"]))
            if sample.get("invalid_close_below") is not None and float(row["close"]) < float(sample["invalid_close_below"]):
                invalidation_hit = True
        last = day_rows["2026-12-18"].get(code)
        result.append({
            "id": sample["id"],
            "code": code,
            "name": sample["name"],
            "anchor_date": sample["date"],
            "anchor_close": anchor,
            "primary_model": sample.get("primary_model"),
            "original_snapshot_verified": bool(sample.get("original_snapshot_verified")),
            "eligible_for_model_statistics": bool(sample.get("eligible_for_model_statistics")),
            "target_date": "2026-12-18",
            "target_close": float(last["close"]) if last else None,
            "change_from_anchor_pct": rounded((float(last["close"]) / anchor - 1) * 100) if last else None,
            "path_mae_pct": rounded((min(path_lows) / anchor - 1) * 100) if path_lows else None,
            "initial_invalidation_triggered": invalidation_hit,
            "executed_trade": False,
            "net_return_pct": None,
        })
    available = [row for row in result if row["change_from_anchor_pct"] is not None]
    values = [row["change_from_anchor_pct"] for row in available]
    positive = [value for value in values if value > 0]
    nonpositive = [value for value in values if value <= 0]
    eligible = [row for row in available if row["original_snapshot_verified"] and row["eligible_for_model_statistics"]]
    eligible_values = [row["change_from_anchor_pct"] for row in eligible]
    eligible_positive = [value for value in eligible_values if value > 0]
    eligible_nonpositive = [value for value in eligible_values if value <= 0]
    return {
        "original_recovery_date": "2026-11-02",
        "source_report_id": "nov02-combined-source-20261103-low_position-report",
        "event_count": len(result),
        "distinct_security_count": len({row["code"] for row in result}),
        "distinct_anchor_dates": len({row["anchor_date"] for row in result}),
        "target_date": "2026-12-18",
        "available_count": len(available),
        "missing_count": len(result) - len(available),
        "positive_count": len(positive),
        "positive_price_rate_pct": rounded(100 * len(positive) / len(values)) if values else None,
        "mean_price_change_pct": rounded(mean(values)) if values else None,
        "median_price_change_pct": rounded(median(values)) if values else None,
        "average_positive_change_pct": rounded(mean(positive)) if positive else None,
        "average_nonpositive_change_pct": rounded(mean(nonpositive)) if nonpositive else None,
        "worst_close_change_pct": rounded(min(values)) if values else None,
        "best_close_change_pct": rounded(max(values)) if values else None,
        "invalidation_count": sum(row["initial_invalidation_triggered"] for row in result),
        "worst_path_mae_pct": min((row["path_mae_pct"] for row in result if row["path_mae_pct"] is not None), default=None),
        "eligible_summary": {
            "sample_count": len(eligible),
            "distinct_anchor_dates": len({row["anchor_date"] for row in eligible}),
            "positive_count": len(eligible_positive),
            "positive_price_rate_pct": rounded(100 * len(eligible_positive) / len(eligible_values)) if eligible_values else None,
            "mean_price_change_pct": rounded(mean(eligible_values)) if eligible_values else None,
            "median_price_change_pct": rounded(median(eligible_values)) if eligible_values else None,
            "average_positive_change_pct": rounded(mean(eligible_positive)) if eligible_positive else None,
            "average_nonpositive_change_pct": rounded(mean(eligible_nonpositive)) if eligible_nonpositive else None,
            "worst_close_change_pct": rounded(min(eligible_values)) if eligible_values else None,
            "best_close_change_pct": rounded(max(eligible_values)) if eligible_values else None,
            "invalidation_count": sum(row["initial_invalidation_triggered"] for row in eligible),
            "worst_path_mae_pct": min((row["path_mae_pct"] for row in eligible if row["path_mae_pct"] is not None), default=None),
            "minimum_sample_floor_met": len(eligible) >= 36,
            "minimum_distinct_date_floor_met": len({row["anchor_date"] for row in eligible}) >= 20,
        },
        "rows": result,
        "boundary": "historical_anchor_to_2026-12-18_unadjusted_close_and_observed_path_not_fill_or_net_return",
    }


current = load(ROOT / "backend/data/learning_review_evidence/2026-12-18.json")
prior = load(ROOT / "backend/data/weekly_review_evidence/2026-12-11-v1.json")

current_groups = []
for slot, document in current["production_intraday"].items():
    for group in document["selected_dual_objective_groups"]:
        current_groups.append({"slot": slot, **group})
prior_index = {(g["slot"], g["horizon"], g["version"]): g for g in prior["intraday_cumulative"]}
deltas = []
for group in current_groups:
    before = prior_index.get((group["slot"], group["horizon"], group["version"]), {})
    deltas.append({
        "slot": group["slot"],
        "horizon": group["horizon"],
        "version": group["version"],
        "sample_count_delta": group["sample_count"] - before.get("sample_count", 0),
        "distinct_anchor_dates_delta": group["distinct_anchor_dates"] - before.get("distinct_anchor_dates", 0),
        "comparison_boundary": "snapshot_count_delta_only; median_and_tail_cannot_be_reconstructed_from_aggregates",
    })

evidence = {
    "schema_version": 1,
    "id": "weekly-review-evidence-20261214-20261218-v1",
    "research_date": "2026-12-18",
    "statistics_period": {"start": "2026-12-14", "end": "2026-12-18"},
    "published_at": datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0).isoformat(),
    "scope": "Shanghai+Shenzhen only; Beijing excluded",
    "market_daily": [daily_market(day) for day in WEEK_DAYS],
    "daily_source_checks": [dual_source(day) for day in WEEK_DAYS],
    "learning_horizons": current["local_strategy_lab"]["horizons"],
    "learning_validation": current["immutable_learning_snapshot"]["validation"],
    "intraday_cumulative": current_groups,
    "intraday_snapshot_deltas_since_2026_12_11": deltas,
    "same_week_frozen_t1": current["historical_intraday_t1_recovery"],
    "five_shadow_comparisons": {
        "anti_chase_vs_momentum": {"source": "learning-review-20261218-full-v1", "status": "descriptive_not_matched_causal"},
        "early_vs_late": {"source": "production_intraday selected dual-objective groups", "status": "separate_slots_no_independent_day_inflation"},
        "fixed_exit_times": {"source": "close-review-20261217-fixed-exits-20261218-v1", "strict_n": 6, "price_only_excluded_n": 2, "signal_dates": 1, "status": "exploratory_not_net_return"},
        "low_position_persistence": {"source": "close-review-20261218-combined-v1", "short_horizon_n": 5, "historical_recovery": low_position_30d_recovery()},
        "dragon_tiger_layers": {"source": "close-review-20261218-lhb-v1", "ordinary_events": 74, "severe_classification_events": 3, "status": "identity_and_event_type_not_conflated"},
    },
    "production_observation_before_publish": {
        "observed_at_cn": "2026-12-20T03:04:41+08:00",
        "build_commit": "69e854caf6032e92bf2bb24c9d758f91044249e4",
        "health_ok": True,
        "strategy_snapshot_date": "2026-12-18",
        "early_total": 527,
        "late_total": 513,
        "recovery_total": 171,
        "delivery_date": "2026-12-18",
        "delivery_status": "incomplete",
        "delivery_verified_count": 5,
        "delivery_checked_task_count": 6,
        "daily_result_total": 7,
        "daily_result_completed_count": 6,
        "daily_result_published_count": 7,
        "learning_snapshot_count": 47,
        "learning_latest_id": "forward-learning-2026-12-18",
    },
    "delivery": {
        "completed": ["market_review", "volume_price", "low_position", "dragon_tiger", "combined_pair", "learning_review"],
        "partial": ["limitup_single"],
        "limitup_gap": "prior-day frozen strategy denominator and D-day auction/orderbook/executability evidence unavailable; no historical reconstruction",
    },
    "source_hashes": {
        "learning_2026_12_18": sha256(ROOT / "backend/data/learning_review_evidence/2026-12-18.json"),
        "close_final_2026_12_18": sha256(ROOT / "research_backfills/linked-close-20261218-final-v1.json"),
        "low_position_samples": sha256(ROOT / "backend/data/low_position_samples.json"),
        **{f"market_{day}": sha256(archive_path(day)) for day in WEEK_DAYS},
    },
    "actual_trade_win_rate_pct": None,
    "actual_net_return_pct": None,
    "automatic_weight_updates": False,
    "automatic_trading": False,
}
OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(OUT)
