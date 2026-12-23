#!/usr/bin/env python3
"""Build 2026-12-23 market review from the frozen v11 builder."""
from pathlib import Path

root=Path(__file__).resolve().parents[1]
source=(root/"scripts/build_market_review_20261222.py").read_text(encoding="utf-8")

# Protect date substitutions from cascading.
for old,token in [("20261222","__D23C__"),("2026-12-22","__D23H__"),("20261221","__D22C__"),("2026-12-21","__D22H__"),("20261218","__D21C__"),("2026-12-18","__D21H__")]:
    source=source.replace(old,token)
source=source.replace("__D23C__","20261223").replace("__D23H__","2026-12-23")
source=source.replace("__D22C__","20261222").replace("__D22H__","2026-12-22")
source=source.replace("__D21C__","20261221").replace("__D21H__","2026-12-21")
source=source.replace("import build_market_review_20261222 as base","import build_market_review_20261221 as base")
source=source.replace('T, PREV, PREV2, D, EXIT = "2026-12-23", "2026-12-22", "2026-12-21", "2026-12-23", "2026-12-24"',
                      'T, PREV, PREV2, D, EXIT = "2026-12-23", "2026-12-22", "2026-12-21", "2026-12-24", "2026-12-25"')
source=source.replace('for code, name, anchor, keep, abandon in (("002045", "国光电器", 14.81, 14.81, 13.96), ("000586", "汇源通信", 12.61, 13.26, 12.39)):',
                      'for code, name, anchor, keep, abandon in (("002368", "太极股份", 17.07, 17.33, 16.35), ("000700", "模塑科技", 19.71, 20.17, 18.50)):')
old='''    if sh["close"] > 3641.24 and scan["amount_yuan"] >= 1.35e12:\n        scenario = "上行情景满足指数与成交两项；仍需D检验板块扩散"\n    elif 3613.73 <= sh["close"] <= 3641.24 and 1.25e12 <= scan["amount_yuan"] <= 1.40e12:\n        scenario = "震荡情景触发"\n    elif sh["close"] < 3613.73 or (scan["advance_decline_ratio"] < 1 and scan["amount_change_pct"] > 0):\n        scenario = "下行情景触发"\n    else:\n        scenario = "三项预注册情景均未完整触发，保留混合状态"'''
new='''    if sh["close"] > 3627.822 and scan["amount_yuan"] >= 1433866689377.11 and scan["advance_decline_ratio"] >= 1:\n        scenario = "上行情景完整触发"\n    elif sh["close"] >= 3595.259 and scan["amount_yuan"] >= 1.25e12:\n        scenario = "震荡情景触发"\n    elif sh["close"] < 3595.259 and scan["advance_decline_ratio"] < 1:\n        scenario = "下行情景触发"\n    else:\n        scenario = "三项预注册情景均未完整触发，保留混合状态"'''
source=source.replace(old,new)
source=source.replace('"source_report_id": "market-review-20261222-close-v1"','"source_report_id": "market-review-20261222-close-v1"')
source=source.replace("本次把12月21日预注册情景与两只冻结观察推进到","本次把12月22日预注册情景与两只冻结观察推进到")
source=source.replace("2026-12-21情景与观察截至12月22日验证","2026-12-22情景与观察截至12月23日验证")
source=source.replace("2026-12-22沪深收盘市场复盘","2026-12-23沪深收盘市场复盘")
source=source.replace('"schema_version": "2026-12-22.v1"','"schema_version": "2026-12-23.v1"')
exec(compile(source,str(root/"scripts/build_market_review_20261222.py"),"exec"),{"__name__":"__main__","__file__":str(root/"scripts/build_market_review_20261222.py")})
