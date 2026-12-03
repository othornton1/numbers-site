"""Date helpers. Behaviour matches public/js/util.js (golden tests keep them in lockstep)."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_INT = re.compile(r"^\d+$")


def norm(s) -> str:
    """Case/space-insensitive key used to match names and question titles."""
    return " ".join(str(s if s is not None else "").split()).lower()


def parse_date(s: str) -> date:
    y, m, d = (int(x) for x in s.split("-"))
    return date(y, m, d)


def is_date(s) -> bool:
    if not isinstance(s, str) or not _ISO.match(s):
        return False
    y = int(s[:4])
    if y < 100:          # JavaScript's Date.UTC maps years 0-99 to 19xx, so the JS check rejects them
        return False
    try:
        return parse_date(s).isoformat() == s
    except ValueError:
        return False


def add_days(s: str, n: int) -> str:
    return (parse_date(s) + timedelta(days=n)).isoformat()


def week_start(s: str, starts_on: int = 1) -> str:
    js_dow = (parse_date(s).weekday() + 1) % 7      # JS getUTCDay(): Sunday = 0
    return add_days(s, -((js_dow - starts_on + 7) % 7))


def month_key(s: str) -> str:
    return s[:7]


def is_non_neg_int(v) -> bool:
    return bool(_INT.match(str(v if v is not None else "").strip()))


def to_datetime(v) -> datetime:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    s = str(v).strip().replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def local_date(v, tz: str) -> str:
    return to_datetime(v).astimezone(ZoneInfo(tz)).date().isoformat()


def iso_utc(v) -> str:
    return to_datetime(v).astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def today_local(tz: str) -> str:
    return datetime.now(ZoneInfo(tz)).date().isoformat()


def new_id(prefix: str = "e") -> str:
    return prefix + uuid.uuid4().hex[:12]
