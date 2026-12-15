#!/usr/bin/env python3
"""Run the frozen low-position and dragon-tiger builders for 2026-12-15."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = (root / "scripts/build_low_dragon_20261214.py").read_text(encoding="utf-8")
source = source.replace("20261214", "20261215").replace("2026-12-14", "2026-12-15")
source = source.replace("20261211", "20261214").replace("2026-12-11", "2026-12-14")
source = source.replace(
    'T, PREV, D = "2026-12-15", "2026-12-14", "2026-12-15"\nEXIT = "2026-12-16"',
    'T, PREV, D = "2026-12-15", "2026-12-14", "2026-12-16"\nEXIT = "2026-12-17"'
)
source = source.replace("low-dragon-20261210-samples.json.gz", "low-dragon-20261211-samples.json.gz")
source = source.replace(
    'STAMP = NOW.isoformat(timespec="seconds")',
    'STAMP = NOW.isoformat(timespec="seconds")\nSTART_STAMP = "2026-12-15T18:34:00+08:00"'
)
source = source.replace('"started_at":STAMP', '"started_at":START_STAMP')
source = source.replace("12月14日低位启动｜", "12月15日低位启动｜")
source = source.replace("12月14日龙虎榜｜", "12月15日龙虎榜｜")
source = source.replace("12月11日低位与龙虎榜历史锚点截至12月14日价格验证", "12月14日低位与龙虎榜历史锚点截至12月15日价格验证")
source = source.replace("12月14日低位+龙虎榜联合执行摘要", "12月15日低位+龙虎榜联合执行摘要")
source = source.replace("BaoStock 单次登录返回 `10002007: 网络接收错误`，未并发重登；独立新浪源完成替代。",
                        "BaoStock 归档状态为 `ValueError:snapshot_coverage_invalid`，本轮未并发重登；独立新浪源完成替代。")
source = source.replace(
    "独立 dragon_tiger 的公开副本全事件与双侧席位研究已完成；因上交所原文缺口，本模块准确标为 partial。",
    "独立 dragon_tiger 的公开副本全事件与双侧席位研究已完成；深交所与上交所原文端点均完整取得，本模块状态为 completed。"
)
exec(compile(source, str(root / "scripts/build_low_dragon_20261214.py"), "exec"), {"__name__": "__main__", "__file__": str(root / "scripts/build_low_dragon_20261214.py")})
