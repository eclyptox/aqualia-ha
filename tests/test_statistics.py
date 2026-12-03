"""Tests for the dated long-term statistic fed to the Energy dashboard."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest

from aqualia.statistics import (
    async_clear_statistics,
    async_update_statistics,
    build_rows,
    statistic_id,
)
from tests.conftest import make_reading
from tests.ha_stubs import RECORDER

MADRID = ZoneInfo("Europe/Madrid")


def _entry() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "01JABCDEF"
    entry.title = "Aqualia 333"
    return entry


def _hass(recorder: bool = True) -> MagicMock:
    hass = MagicMock()
    hass.config.components = {"recorder"} if recorder else set()
    return hass


@pytest.fixture(autouse=True)
def _reset_recorder():
    RECORDER.last, RECORDER.added, RECORDER.cleared = {}, [], []
    yield


class TestBuildRows:
    TOTALS = {
        date(2026, 11, 28): (100.0, False),
        date(2026, 11, 29): (120.0, True),
        date(2026, 11, 30): (80.0, False),
        date(2026, 12, 1): (50.0, False),
    }

    def test_one_row_per_day_at_local_midnight(self):
        rows = build_rows(self.TOTALS, MADRID, None, 0.0, date(2026, 12, 1))
        assert [r["start"] for r in rows] == [
            datetime(2026, 11, 27, 23, tzinfo=UTC),
            datetime(2026, 11, 28, 23, tzinfo=UTC),
            datetime(2026, 11, 29, 23, tzinfo=UTC),
        ]
        assert [r["state"] for r in rows] == [100.0, 120.0, 80.0]
        assert [r["sum"] for r in rows] == [100.0, 220.0, 300.0]

    def test_today_waits_until_it_is_complete(self):
        rows = build_rows(self.TOTALS, MADRID, None, 0.0, date(2026, 12, 1))
        assert all(r["start"] < datetime(2026, 11, 30, 23, tzinfo=UTC) for r in rows)

    def test_continues_after_last_imported_day(self):
        last = datetime(2026, 11, 28, 23, tzinfo=UTC)  # 29 Nov already in
        rows = build_rows(self.TOTALS, MADRID, last, 1000.0, date(2026, 12, 2))
        assert [r["state"] for r in rows] == [80.0, 50.0]
        assert [r["sum"] for r in rows] == [1080.0, 1130.0]

    def test_nothing_new(self):
        last = datetime(2026, 11, 30, 23, tzinfo=UTC)
        assert build_rows(self.TOTALS, MADRID, last, 1.0, date(2026, 12, 5)) == []

    def test_half_hour_zone_floors_to_the_hour(self):
        kolkata = ZoneInfo("Asia/Kolkata")  # UTC+5:30
        rows = build_rows({date(2026, 11, 28): (1.0, False)}, kolkata, None, 0.0, date(2026, 12, 1))
        start = rows[0]["start"]
        assert (start.minute, start.second) == (0, 0)


class TestUpdateStatistics:
    @staticmethod
    def _readings(days: int, end_days_ago: int = 1) -> list[dict]:
        end = datetime.now(UTC) - timedelta(days=end_days_ago)
        return [
            make_reading(end - timedelta(days=days - 1 - i), 100.0, 1000.0 + 100 * i)
            for i in range(days)
        ]

    @pytest.mark.asyncio
    async def test_first_run_backfills_and_adds_metadata(self):
        backfill = AsyncMock(return_value=self._readings(10))
        added = await async_update_statistics(
            _hass(), _entry(), self._readings(3), UTC, backfill
        )
        backfill.assert_awaited_once()
        assert added == 10
        metadata, rows = RECORDER.added[0]
        assert metadata["statistic_id"] == "aqualia:01jabcdef_water"
        assert metadata["source"] == "aqualia"
        assert metadata["has_sum"] is True
        assert metadata["unit_of_measurement"] == "L"
        assert metadata["unit_class"] == "volume"
        assert rows[-1]["sum"] == pytest.approx(1000.0)

    @pytest.mark.asyncio
    async def test_first_run_falls_back_to_poll_readings(self):
        added = await async_update_statistics(
            _hass(), _entry(), self._readings(3), UTC, AsyncMock(return_value=None)
        )
        assert added == 3

    @pytest.mark.asyncio
    async def test_incremental_run_appends_only_new_days(self):
        readings = self._readings(5)
        third_day = datetime.fromisoformat(readings[2]["DateTimeConsumptionCurve"])
        last_start = datetime(third_day.year, third_day.month, third_day.day, tzinfo=UTC)
        RECORDER.last = {
            "aqualia:01jabcdef_water": [{"start": last_start.timestamp(), "sum": 500.0}]
        }
        backfill = AsyncMock()
        added = await async_update_statistics(_hass(), _entry(), readings, UTC, backfill)
        backfill.assert_not_awaited()
        assert added == 2
        _, rows = RECORDER.added[0]
        assert [r["sum"] for r in rows] == [600.0, 700.0]

    @pytest.mark.asyncio
    async def test_gap_wider_than_poll_window_uses_backfill(self):
        last_start = datetime.now(UTC) - timedelta(days=30)
        RECORDER.last = {
            "aqualia:01jabcdef_water": [{"start": last_start.timestamp(), "sum": 0.0}]
        }
        backfill = AsyncMock(return_value=self._readings(40))
        added = await async_update_statistics(
            _hass(), _entry(), self._readings(5), UTC, backfill
        )
        backfill.assert_awaited_once()
        assert added >= 28

    @pytest.mark.asyncio
    async def test_skipped_without_recorder(self):
        backfill = AsyncMock()
        added = await async_update_statistics(
            _hass(recorder=False), _entry(), self._readings(3), UTC, backfill
        )
        assert added == 0
        assert RECORDER.added == []

    @pytest.mark.asyncio
    async def test_clear_on_remove(self):
        await async_clear_statistics(_hass(), _entry())
        assert RECORDER.cleared == [statistic_id(_entry())]
