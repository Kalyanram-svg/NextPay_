"""Time-zone aware date ranges.

Timestamps are stored in UTC (timestamptz). Calendar boundaries ("today", a day bucket, a week)
are computed in the user's IANA time zone, sent by the browser; Asia/Kolkata by default.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fastapi import HTTPException

DEFAULT_TZ = "Asia/Kolkata"
PRESETS = ("today", "last_7_days", "last_30_days", "last_90_days", "this_month", "previous_month")
_VALID = None


# Legacy ("backward") IANA names that browsers still report - e.g. Chrome reports Asia/Calcutta for
# India - mapped to their current names. Some PostgreSQL builds only know the current names.
LEGACY_ALIASES = {
    "Asia/Calcutta": "Asia/Kolkata", "Asia/Katmandu": "Asia/Kathmandu", "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Asia/Rangoon": "Asia/Yangon", "Asia/Dacca": "Asia/Dhaka", "Asia/Thimbu": "Asia/Thimphu",
    "Asia/Ulan_Bator": "Asia/Ulaanbaatar", "Asia/Ujung_Pandang": "Asia/Makassar", "Asia/Macao": "Asia/Macau",
    "Asia/Chongqing": "Asia/Shanghai", "Asia/Harbin": "Asia/Shanghai", "Asia/Tel_Aviv": "Asia/Jerusalem",
    "Europe/Kiev": "Europe/Kyiv", "Europe/Belfast": "Europe/London", "Atlantic/Faeroe": "Atlantic/Faroe",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires", "America/Indianapolis": "America/Indiana/Indianapolis",
    "America/Louisville": "America/Kentucky/Louisville", "America/Godthab": "America/Nuuk",
    "Pacific/Truk": "Pacific/Chuuk", "Pacific/Ponape": "Pacific/Pohnpei", "Pacific/Enderbury": "Pacific/Kanton",
    "Australia/ACT": "Australia/Sydney", "Australia/NSW": "Australia/Sydney", "US/Eastern": "America/New_York",
    "US/Central": "America/Chicago", "US/Mountain": "America/Denver", "US/Pacific": "America/Los_Angeles",
}
_DB_ZONES: set[str] | None = None


def _database_zones() -> set[str]:
    """Zone names PostgreSQL accepts (loaded once). Empty set if the database can't be asked."""
    global _DB_ZONES
    if _DB_ZONES is None:
        try:
            from sqlalchemy import text

            from app.database import SessionLocal
            with SessionLocal() as db:
                _DB_ZONES = set(db.execute(text("SELECT name FROM pg_timezone_names")).scalars())
        except Exception:
            return set()
    return _DB_ZONES


def resolve_tz(name: str | None) -> str:
    """Validates an IANA zone name (legacy names are normalised); returns the default when empty.
    Raises 422 - never a server error - for a zone Python or PostgreSQL does not know."""
    global _VALID
    if not name:
        return DEFAULT_TZ
    name = LEGACY_ALIASES.get(name, name)
    if _VALID is None:
        _VALID = available_timezones()
    db_zones = _database_zones()
    if name not in _VALID or (db_zones and name not in db_zones):
        raise HTTPException(status_code=422, detail=f"Unknown time zone '{name}'. Use an IANA name such as Asia/Kolkata.")
    return name


def local_today(tz: str, now: datetime | None = None) -> date:
    now = now or datetime.now(timezone.utc)
    return now.astimezone(ZoneInfo(tz)).date()


def preset_range(preset: str, tz: str, now: datetime | None = None) -> tuple[date, date]:
    """Inclusive local-date range for a preset."""
    today = local_today(tz, now)
    if preset == "today":
        return today, today
    if preset in ("last_7_days", "last_30_days", "last_90_days"):
        days = int(preset.split("_")[1])
        return today - timedelta(days=days - 1), today
    if preset == "this_month":
        return today.replace(day=1), today
    if preset == "previous_month":
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    raise HTTPException(status_code=422, detail=f"Unknown preset '{preset}'. Use one of: {', '.join(PRESETS)}.")


def resolve_range(preset: str | None, start: date | None, end: date | None, tz: str,
                  now: datetime | None = None) -> tuple[date | None, date | None]:
    if preset:
        return preset_range(preset, tz, now)
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="Start date must be on or before end date.")
    return start, end


def utc_bounds(start: date | None, end: date | None, tz: str) -> tuple[datetime | None, datetime | None]:
    """[start 00:00 local, (end+1) 00:00 local) converted to UTC."""
    zone = ZoneInfo(tz)
    lo = datetime.combine(start, time.min, tzinfo=zone).astimezone(timezone.utc) if start else None
    hi = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc) if end else None
    return lo, hi


def previous_period(start: date | None, end: date | None) -> tuple[date, date] | None:
    """The equal-length period immediately before [start, end]."""
    if not (start and end):
        return None
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)
