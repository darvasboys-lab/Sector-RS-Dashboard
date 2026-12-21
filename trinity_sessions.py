"""Regular India equity sessions. Times passed here must be IST.
NSE/CMTR/71775 https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf
Scope starts in December 2026. A deployment can override each calendar year
with a reviewed JSON array of regular trading dates, including closures.
Special sessions require a separate intraday schedule.
"""
from datetime import date, time, timedelta
import json
import os
from pathlib import Path


def session_day(day):
    directory = os.environ.get('TRINITY_CALENDAR_DIR')
    if directory:
        file = Path(directory) / f'{day.year}.json'
        if file.exists():
            rows = json.loads(file.read_text(encoding='utf8'))
            if not isinstance(rows, list) or not rows or any(
                    date.fromisoformat(item).year != day.year for item in rows):
                raise ValueError('Invalid exchange calendar')
            return day.weekday() < 5 and day.isoformat() in rows
    if (day.year, day.month) != (2026, 12):
        raise ValueError('Refresh reviewed NSE trading calendar')
    return day.weekday() < 5 and day.day != 25


def previous(day):
    for n in range(1, 15):
        candidate = day - timedelta(days=n)
        if session_day(candidate):
            return candidate.isoformat()
    raise ValueError('No prior session in calendar')


def market_open(now):
    try:
        return time(9, 15) <= now.time() < time(15, 30) and session_day(now.date())
    except (OSError, ValueError, TypeError):
        return False


def production_target(now, reported, cached, verified):
    # Match the release verifier's IST cut-off. An older provider response
    # must never cause the refresh to truncate a completed production cache.
    today=now.date()
    expected=today.isoformat() if session_day(today) and (now.hour,now.minute)>=(15,45) else previous(today)
    if reported>expected or (cached>expected and verified):
        raise RuntimeError("Session ahead of reviewed calendar; expected "+expected)
    if reported<expected:
        print("Index probe behind calendar:",reported,"| required session:",expected,flush=True)
    return expected
