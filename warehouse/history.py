"""Occupancy history, derived from the pallet ledger rather than stored.

Definition of a daily value (for day D in the warehouse time zone):

* ``occupied`` = pallets that were in stock at the *end* of D, i.e.
  ``loaded_at < end(D)`` and (still in stock or ``unloaded_at >= end(D)``).
  For today the value is the live, current occupancy.
* ``free`` = storage capacity (24) minus ``occupied``.
* ``loads`` / ``unloads`` = movements that happened during D.

Because every value comes from the same ``Pallet`` rows the map reads, the
chart cannot drift from the current state: today's bar always equals the
live counts, and yesterday's bar changes only if history itself changes.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from warehouse.models import IN_STOCK, STORAGE_CAPACITY, Pallet

HISTORY_DEFINITION = (
    "Each past day shows how many storage locations were occupied at the end of that day "
    "(midnight, warehouse time); today shows the live value. Free = 24 storage locations minus occupied."
)


def warehouse_tz() -> ZoneInfo:
    return ZoneInfo(settings.WAREHOUSE_TIME_ZONE)


def start_of_day(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=warehouse_tz())


def occupancy_history(days: int = 7, now: datetime | None = None) -> list[dict]:
    """Return one entry per calendar day, oldest first, ending with today.

    All values are computed in a single aggregate query (3 conditional
    counts per day), which stays cheap regardless of history size.
    """
    now = now or timezone.now()
    today = timezone.localtime(now, warehouse_tz()).date()
    dates = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]

    aggregates = {"live": Count("pk", filter=IN_STOCK)}
    for i, day in enumerate(dates):
        start, end = start_of_day(day), start_of_day(day + timedelta(days=1))
        aggregates[f"occupied_{i}"] = Count(
            "pk", filter=Q(loaded_at__lt=end) & (IN_STOCK | Q(unloaded_at__gte=end))
        )
        aggregates[f"loads_{i}"] = Count("pk", filter=Q(loaded_at__gte=start, loaded_at__lt=end))
        aggregates[f"unloads_{i}"] = Count("pk", filter=Q(unloaded_at__gte=start, unloaded_at__lt=end))
    counts = Pallet.objects.aggregate(**aggregates)

    history = []
    for i, day in enumerate(dates):
        is_today = day == today
        occupied = counts["live"] if is_today else counts[f"occupied_{i}"]
        history.append(
            {
                "date": day.isoformat(),
                "occupied": occupied,
                "free": STORAGE_CAPACITY - occupied,
                "loads": counts[f"loads_{i}"],
                "unloads": counts[f"unloads_{i}"],
                "is_today": is_today,
            }
        )
    return history
