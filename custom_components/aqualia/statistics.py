"""Long-term statistics with the real consumption date, for the Energy dashboard.

Aqualia publishes readings 2-3 days late and sometimes batched.  The
``total_increasing`` sensor can only record them when they arrive, so the
Energy dashboard files Monday's water under Wednesday.  Here each day's
litres go into an external statistic at that day's start instead, the way
the utility integrations in HA core (Opower) do it.

Rows are only ever appended after the last imported day: the running sum
continues from it, and today's (possibly partial) day waits until tomorrow.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta, tzinfo
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant

from .api import ConsumptionParser
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

RECORDER = "recorder"


def statistic_id(entry: ConfigEntry) -> str:
    """External statistic id for an entry (``aqualia:<entry>_water``)."""
    return f"{DOMAIN}:{entry.entry_id.lower()}_water"


def build_rows(
    totals: dict[date, tuple[float, bool]],
    tz: tzinfo,
    last_start: datetime | None,
    last_sum: float,
    today: date,
) -> list[dict[str, Any]]:
    """Turn daily totals into statistic rows after ``last_start``.

    One row per day, at the hour holding local midnight (floored to the UTC
    hour so zones with half-hour offsets stay valid).  Days already imported
    are skipped and the sum carries on from ``last_sum``.
    """
    rows: list[dict[str, Any]] = []
    running = last_sum
    for day, (liters, _estimated) in sorted(totals.items()):
        if day >= today:
            continue
        start = (
            datetime(day.year, day.month, day.day, tzinfo=tz)
            .astimezone(UTC)
            .replace(minute=0, second=0, microsecond=0)
        )
        if last_start is not None and start <= last_start:
            continue
        running += liters
        rows.append({"start": start, "state": round(liters, 1), "sum": round(running, 1)})
    return rows


def _metadata(entry: ConfigEntry, stat_id: str) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "has_sum": True,
        "name": f"{entry.title} · consumo de agua",
        "source": DOMAIN,
        "statistic_id": stat_id,
        "unit_of_measurement": UnitOfVolume.LITERS,
    }
    try:  # HA 2025.x replaced has_mean with mean_type and added unit_class
        from homeassistant.components.recorder.models import StatisticMeanType
        from homeassistant.util.unit_conversion import VolumeConverter
    except ImportError:
        metadata["has_mean"] = False
    else:
        metadata["mean_type"] = StatisticMeanType.NONE
        metadata["unit_class"] = VolumeConverter.UNIT_CLASS
    return metadata


def _as_datetime(value: Any) -> datetime | None:
    """``start`` is a UTC timestamp on current HA, a datetime on old ones."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromtimestamp(float(value), UTC)


async def async_update_statistics(
    hass: HomeAssistant,
    entry: ConfigEntry,
    readings: list[dict[str, Any]],
    tz: tzinfo,
    fetch_backfill: Callable[[], Awaitable[list[dict[str, Any]] | None]],
) -> int:
    """Append the days not imported yet; returns how many rows were added.

    ``fetch_backfill`` brings a longer history than the regular poll: it is
    awaited on the first run, and when the poll window no longer reaches the
    last imported day.
    """
    if RECORDER not in hass.config.components:
        return 0

    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import (
        async_add_external_statistics,
        get_last_statistics,
    )

    stat_id = statistic_id(entry)
    last = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, stat_id, True, {"sum"}
    )
    if last and last.get(stat_id):
        row = last[stat_id][0]
        last_start = _as_datetime(row.get("start"))
        last_sum = float(row.get("sum") or 0.0)
    else:
        last_start, last_sum = None, 0.0
        readings = (await fetch_backfill()) or readings

    totals = ConsumptionParser(readings, tz=tz).daily_totals()
    if last_start is not None and totals:
        # HA was off for longer than the poll window: fetch the gap too.
        first_day = next(iter(totals))
        if first_day > last_start.astimezone(tz).date() + timedelta(days=1):
            longer = await fetch_backfill()
            if longer:
                totals = ConsumptionParser(longer, tz=tz).daily_totals()
    rows = build_rows(totals, tz, last_start, last_sum, datetime.now(tz).date())
    if not rows:
        return 0
    async_add_external_statistics(hass, _metadata(entry, stat_id), rows)
    _LOGGER.debug("Aqualia: %d días importados en %s", len(rows), stat_id)
    return len(rows)


async def async_clear_statistics(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Drop the entry's statistic when the integration is removed."""
    if RECORDER not in hass.config.components:
        return
    from homeassistant.components.recorder import get_instance

    get_instance(hass).async_clear_statistics([statistic_id(entry)])
