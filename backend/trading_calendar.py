"""Exchange calendar, verified annual notice; unknown years fail closed."""
from datetime import datetime
from zoneinfo import ZoneInfo

CN_TZ = ZoneInfo("Asia/Shanghai")
CALENDAR_SOURCE = "https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml"
CLOSURES_2026 = (
    ("2026-01-01", "2026-01-03"), ("2026-02-15", "2026-02-23"),
    ("2026-04-04", "2026-04-06"), ("2026-05-01", "2026-05-05"),
    ("2026-06-19", "2026-06-21"), ("2026-09-25", "2026-09-27"),
    ("2026-10-01", "2026-10-07"),
)
# SSE 上证函〔2026〕4229号; SZSE published its matching notice on 2026-12-23.
CALENDAR_SOURCE_2027 = "https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml"
CLOSURES_2027 = (
    ("2027-01-01", "2027-01-03"), ("2027-02-05", "2027-02-14"),
    ("2027-04-03", "2027-04-05"), ("2027-05-01", "2027-05-05"),
    ("2027-06-09", "2027-06-09"), ("2027-09-15", "2027-09-15"),
    ("2027-10-01", "2027-10-07"),
)
CLOSURES_BY_YEAR = {2026: CLOSURES_2026, 2027: CLOSURES_2027}


def is_session(day):
    closures = CLOSURES_BY_YEAR.get(day.year)
    if closures is None:
        return None
    key = day.isoformat()
    return day.weekday() < 5 and not any(start <= key <= end for start, end in closures)


def session_state(now=None):
    now = (now or datetime.now(CN_TZ)).astimezone(CN_TZ)
    day = now.date().isoformat()
    if now.weekday() >= 5:
        return {"date": day, "code": "closed", "label": "周末休市", "is_live": False}
    if is_session(now.date()) is None:
        return {"date": day, "code": "unknown", "label": "交易日待核验", "is_live": False}
    if not is_session(now.date()):
        return {"date": day, "code": "closed", "label": "节假日休市", "is_live": False}
    minutes = now.hour * 60 + now.minute
    if 570 <= minutes < 690 or 780 <= minutes < 900:
        return {"date": day, "code": "trading", "label": "交易时段", "is_live": True}
    if 690 <= minutes < 780:
        return {"date": day, "code": "lunch", "label": "午间休市", "is_live": False}
    return {"date": day, "code": "after_close" if minutes >= 900 else "before_open",
            "label": "已收盘" if minutes >= 900 else "盘前", "is_live": False}


def completed_bars(bars, now=None):
    now = (now or datetime.now(CN_TZ)).astimezone(CN_TZ)
    day = now.date().isoformat()
    # Do not admit an incomplete daily candle, even if a provider labels it today.
    complete_today = now.hour * 60 + now.minute >= 910 and session_state(now)["code"] == "after_close"
    return [b for b in bars if b.get("date", "") < day or
            (b.get("date") == day and complete_today)]
