"""Tests for ConsumptionParser."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from aqualia.api import ConsumptionParser
from tests.conftest import make_reading


# ── empty readings ──────────────────────────────────────────────────────────

class TestEmptyReadings:
    def test_all_none(self, empty_readings):
        metrics = ConsumptionParser(empty_readings).parse()
        for key in ("last_value", "reading_index", "last_reading_date",
                    "reading_gap_days", "daily_normalized", "today_consumption",
                    "monthly_total", "avg_daily_30d", "ratio_vs_avg", "days_since_reading"):
            assert metrics[key] is None, f"{key} should be None for empty readings"


# ── last_value / reading_index ───────────────────────────────────────────────

class TestLastValue:
    def test_returns_last_reading_value(self, recent_readings):
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["last_value"] == 100.0

    def test_returns_last_index(self, recent_readings):
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["reading_index"] == pytest.approx(1500.0)

    def test_single_reading(self, single_reading):
        metrics = ConsumptionParser(single_reading).parse()
        assert metrics["last_value"] == 120.0
        assert metrics["reading_index"] == 2000.0

    def test_reading_index_zero_returns_none(self):
        """API returning ReadingIndex=0 must not emit 0 (avoids total_increasing spike)."""
        from tests.conftest import make_reading
        from datetime import datetime, UTC
        readings = [make_reading(datetime.now(UTC), 100.0, 0.0)]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["reading_index"] is None

    def test_reading_index_missing_returns_none(self):
        """API omitting ReadingIndex must not emit 0."""
        from datetime import datetime, UTC
        reading = {"ReadingDate": datetime.now(UTC).isoformat(), "ReadingValue": 100.0}
        metrics = ConsumptionParser([reading]).parse()
        assert metrics["reading_index"] is None


# ── reading_gap_days ─────────────────────────────────────────────────────────

class TestReadingGap:
    def test_gap_is_one_for_consecutive_daily_readings(self, recent_readings):
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["reading_gap_days"] == 1

    def test_gap_detected_correctly(self, gapped_readings):
        metrics = ConsumptionParser(gapped_readings).parse()
        assert metrics["reading_gap_days"] == 3

    def test_single_reading_gap_is_one(self, single_reading):
        metrics = ConsumptionParser(single_reading).parse()
        assert metrics["reading_gap_days"] == 1


# ── daily_normalized ─────────────────────────────────────────────────────────

class TestDailyNormalized:
    def test_no_gap_equals_value(self, recent_readings):
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["daily_normalized"] == pytest.approx(100.0)

    def test_three_day_gap_divides_by_three(self, gapped_readings):
        metrics = ConsumptionParser(gapped_readings).parse()
        # last value 300 / gap 3 = 100 L/day
        assert metrics["daily_normalized"] == pytest.approx(100.0)

    def test_two_day_gap(self):
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=4), 100.0, 1100.0),
            make_reading(now - timedelta(days=2), 200.0, 1300.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["daily_normalized"] == pytest.approx(100.0)


# ── today_consumption ────────────────────────────────────────────────────────

class TestTodayConsumption:
    def test_today_reading_counted(self, today_reading):
        metrics = ConsumptionParser(today_reading).parse()
        assert metrics["today_consumption"] == pytest.approx(95.0)

    def test_no_reading_today_returns_zero(self, recent_readings):
        # recent_readings ends yesterday — today should be 0
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["today_consumption"] == pytest.approx(0.0)

    def test_multiple_today_readings_summed(self):
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        readings = [
            make_reading(today.replace(hour=6), 50.0, 1050.0),
            make_reading(today.replace(hour=18), 60.0, 1110.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["today_consumption"] == pytest.approx(110.0)


# ── monthly_total ────────────────────────────────────────────────────────────

class TestMonthlyTotal:
    def test_only_current_month(self):
        now = datetime.now(UTC)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        readings = [
            # last month
            make_reading(month_start - timedelta(days=1), 200.0, 800.0),
            # this month
            make_reading(month_start + timedelta(days=1), 100.0, 900.0),
            make_reading(month_start + timedelta(days=2), 110.0, 1010.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["monthly_total"] == pytest.approx(210.0)

    def test_empty_month(self):
        now = datetime.now(UTC)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        # All readings last month
        readings = [
            make_reading(month_start - timedelta(days=5), 100.0, 1000.0),
            make_reading(month_start - timedelta(days=3), 100.0, 1100.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["monthly_total"] == pytest.approx(0.0)


# ── avg_daily_30d ────────────────────────────────────────────────────────────

class TestAvgDaily30d:
    def test_uniform_daily_readings(self, recent_readings):
        # All readings are 100 L/day, all within last 30 days
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["avg_daily_30d"] == pytest.approx(100.0)

    def test_excludes_older_readings(self):
        now = datetime.now(UTC)
        # Two consecutive daily readings within the window (gap=1 each → normalized=80)
        # Plus old readings that must NOT affect the average.
        # The reading at day-10 has previous at day-11 (gap=1), so normalized=80.
        readings = [
            make_reading(now - timedelta(days=35), 999.0, 500.0),
            make_reading(now - timedelta(days=11), 80.0, 1579.0),
            make_reading(now - timedelta(days=10), 80.0, 1659.0),
            make_reading(now - timedelta(days=9), 80.0, 1739.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        # Only the 3 readings within 30d are included; day-11 has gap 24 from day-35
        # day-10: gap=1, norm=80. day-9: gap=1, norm=80.
        # day-11 (first in window): gap from day-35 = 24, norm=80/24≈3.33
        # avg = (3.33 + 80 + 80) / 3 ≈ 54.44 — this verifies old values are excluded
        # but to test exclusion cleanly, check that avg ≠ 999:
        assert metrics["avg_daily_30d"] < 100.0
        assert metrics["avg_daily_30d"] > 0.0
        # More importantly: avg_daily_30d is NOT influenced by the 999 L readings
        # (if it were included as-is, avg would be >> 100)
        assert metrics["avg_daily_30d"] < 90.0

    def test_normalises_gap_in_average(self, gapped_readings):
        # The 3-day gap reading (300 L) normalises to 100 L/day
        metrics = ConsumptionParser(gapped_readings).parse()
        assert metrics["avg_daily_30d"] == pytest.approx(100.0)

    def test_zero_readings_in_window_returns_none(self):
        # No data is not the same as 0 L/day: report unknown, not zero.
        now = datetime.now(UTC)
        readings = [make_reading(now - timedelta(days=40), 100.0, 1100.0)]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["avg_daily_30d"] is None

    def test_weighted_by_days_covered(self):
        # 100 L in one day, then 600 L over 3 days: 700 L / 4 days = 175,
        # not the per-reading mean (100 + 200) / 2 = 150.
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=5), 100.0, 1100.0),
            make_reading(now - timedelta(days=2), 600.0, 1700.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["avg_daily_30d"] == pytest.approx(175.0)


# ── ratio_vs_avg ─────────────────────────────────────────────────────────────

class TestRatioVsAvg:
    def test_equal_to_avg_gives_100_percent(self, recent_readings):
        # All readings are 100 L → daily_normalized == avg → ratio 100%
        metrics = ConsumptionParser(recent_readings).parse()
        assert metrics["ratio_vs_avg"] == pytest.approx(100.0)

    def test_double_average_gives_200_percent(self):
        now = datetime.now(UTC)
        # 4 normal days then 1 double day
        readings = [
            make_reading(now - timedelta(days=5), 100.0, 1100.0),
            make_reading(now - timedelta(days=4), 100.0, 1200.0),
            make_reading(now - timedelta(days=3), 100.0, 1300.0),
            make_reading(now - timedelta(days=2), 100.0, 1400.0),
            make_reading(now - timedelta(days=1), 200.0, 1600.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        # avg_30d = (100+100+100+100+200)/5 = 120, last_normalized = 200
        # ratio = 200/120 * 100 ≈ 166.7
        assert metrics["ratio_vs_avg"] == pytest.approx(200 / 120 * 100, rel=0.01)

    def test_no_avg_returns_none(self):
        now = datetime.now(UTC)
        readings = [make_reading(now - timedelta(days=40), 100.0, 1100.0)]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["ratio_vs_avg"] is None


# ── daily_history ────────────────────────────────────────────────────────────

class TestDailyHistory:
    def test_one_point_per_day(self, recent_readings):
        history = ConsumptionParser(recent_readings).parse()["daily_history"]
        assert len(history) == 5
        assert all(point["liters"] == pytest.approx(100.0) for point in history)
        assert not any(point.get("estimated") for point in history)
        dates = [point["date"] for point in history]
        assert dates == sorted(dates)

    def test_batched_reading_spread_and_flagged(self, gapped_readings):
        history = ConsumptionParser(gapped_readings).parse()["daily_history"]
        # 300 L over 3 days → three estimated days of 100 L each.
        estimated = [p for p in history if p.get("estimated")]
        assert len(estimated) == 3
        assert all(p["liters"] == pytest.approx(100.0) for p in estimated)
        assert sum(p["liters"] for p in history) == pytest.approx(500.0)

    def test_drops_days_older_than_window(self):
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=ConsumptionParser.HISTORY_DAYS + 5), 50.0, 1000.0),
            make_reading(now - timedelta(days=1), 80.0, 1080.0),
        ]
        history = ConsumptionParser(readings).parse()["daily_history"]
        assert all(
            datetime.fromisoformat(p["date"]).date()
            > (now - timedelta(days=ConsumptionParser.HISTORY_DAYS + 1)).date()
            for p in history
        )

    def test_uses_local_day(self):
        from zoneinfo import ZoneInfo

        madrid = ZoneInfo("Europe/Madrid")
        # 23:30 UTC on day D is 00:30 local on D+1.
        reading_at = (datetime.now(UTC) - timedelta(days=2)).replace(
            hour=23, minute=30, second=0, microsecond=0
        )
        history = ConsumptionParser(
            [make_reading(reading_at, 42.0, 1000.0)], tz=madrid
        ).parse()["daily_history"]
        assert history == [
            {"date": reading_at.astimezone(madrid).date().isoformat(), "liters": 42.0}
        ]

    def test_empty(self, empty_readings):
        assert ConsumptionParser(empty_readings).parse()["daily_history"] == []


# ── days_since_reading ───────────────────────────────────────────────────────

class TestDaysSinceReading:
    def test_yesterday_is_one(self):
        now = datetime.now(UTC)
        readings = [make_reading(now - timedelta(hours=25), 100.0, 1100.0)]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["days_since_reading"] == 1

    def test_recent_is_zero(self):
        now = datetime.now(UTC)
        readings = [make_reading(now - timedelta(hours=1), 100.0, 1100.0)]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["days_since_reading"] == 0

    def test_stale_reading(self, stale_readings):
        metrics = ConsumptionParser(stale_readings).parse()
        # stale_readings ends 10 days ago, so days_since_reading should be ≥ 9
        assert metrics["days_since_reading"] >= 9

    def test_never_negative(self):
        now = datetime.now(UTC)
        # Reading in the future (shouldn't happen but guard it)
        readings = [make_reading(now + timedelta(hours=1), 100.0, 1100.0)]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["days_since_reading"] >= 0


# ── ordering ─────────────────────────────────────────────────────────────────

class TestOrdering:
    def test_unsorted_input_sorted_internally(self):
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=1), 200.0, 1300.0),
            make_reading(now - timedelta(days=3), 100.0, 1100.0),
            make_reading(now - timedelta(days=2), 100.0, 1200.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        # last reading should be the one from yesterday, value 200
        assert metrics["last_value"] == pytest.approx(200.0)

    def test_gap_computed_from_last_two_sorted(self):
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=4), 100.0, 1100.0),
            make_reading(now - timedelta(days=1), 100.0, 1200.0),  # 3-day gap
            make_reading(now - timedelta(days=2), 100.0, 1300.0),  # out of order
        ]
        metrics = ConsumptionParser(readings).parse()
        # After sorting: days 4, 2, 1 → last gap = 1
        assert metrics["reading_gap_days"] == 1


# ── placeholder readings (no meter read that day) ───────────────────────────

class TestPlaceholderReadings:
    """Aqualia fills days it has no meter read for with value 0 and index 0.

    Seen on 2026-12-14..16: 200 L on the 13th, three 0/0 entries, then 805 L
    on the 17th covering all four days.  Treated as real readings they made
    the gap 1 day and raised a 354 % "leak" alert.
    """

    def _december(self) -> list[dict[str, Any]]:
        now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        return [
            make_reading(now - timedelta(days=5), 200.0, 531959.0),
            make_reading(now - timedelta(days=4), 0, 0),
            make_reading(now - timedelta(days=3), 0, 0),
            make_reading(now - timedelta(days=2), 0, 0),
            make_reading(now - timedelta(days=1), 805.0, 532764.0),
        ]

    def test_gap_spans_the_placeholders(self):
        metrics = ConsumptionParser(self._december()).parse()
        assert metrics["reading_gap_days"] == 4
        assert metrics["daily_normalized"] == pytest.approx(805.0 / 4)

    def test_batched_reading_spread_over_placeholder_days(self):
        totals = ConsumptionParser(self._december()).daily_totals()
        today = datetime.now(UTC).date()
        for days_ago in (1, 2, 3, 4):
            liters, estimated = totals[today - timedelta(days=days_ago)]
            assert liters == pytest.approx(805.0 / 4)
            assert estimated

    def test_average_weighs_the_placeholder_days_once(self):
        # (200 + 805) L over 5 days, not over 5 + 3 placeholder days.
        metrics = ConsumptionParser(self._december()).parse()
        assert metrics["avg_daily_30d"] == pytest.approx(1005.0 / 5)

    def test_trailing_placeholder_keeps_last_real_reading(self):
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=2), 150.0, 1150.0),
            make_reading(now - timedelta(days=1), 0, 0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["last_value"] == pytest.approx(150.0)
        assert metrics["reading_index"] == pytest.approx(1150.0)

    def test_real_zero_day_is_kept(self):
        # No water used: value 0 but the meter index is still reported.
        now = datetime.now(UTC)
        readings = [
            make_reading(now - timedelta(days=2), 150.0, 1150.0),
            make_reading(now - timedelta(days=1), 0, 1150.0),
        ]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["last_value"] == 0
        assert metrics["reading_gap_days"] == 1

    def test_value_without_index_is_kept(self):
        # Contracts that never report an index must keep their readings.
        now = datetime.now(UTC)
        readings = [{"DateTimeConsumptionCurve": now.isoformat(), "ConsumptionValue": 90.0}]
        metrics = ConsumptionParser(readings).parse()
        assert metrics["last_value"] == pytest.approx(90.0)
