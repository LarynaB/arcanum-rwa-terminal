"""Unit tests for NYSE session classification, bps spread math, and weekend gap scorecard."""

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from rwa_engine import _classify_nyse_session, compute_spread_bps, score_weekend_series

NY_TZ = ZoneInfo("America/New_York")


def _ts_utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp() * 1000.0


def _ts_ny(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=NY_TZ).timestamp() * 1000.0


class TestRwaEngine(unittest.TestCase):
    def test_nyse_session_weekday_open(self) -> None:
        # Monday Dec 14, 2026 11:00 ET (16:00 UTC) -> NYSE Open
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 12, 14, 16, 0)), "nyse_open")

    def test_nyse_session_dst_aware(self) -> None:
        # July (EDT, UTC-4): 13:30 UTC is 09:30 ET -> nyse_open
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 7, 6, 13, 30)), "nyse_open")
        # December (EST, UTC-5): 13:30 UTC is 08:30 ET -> weeknight
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 12, 14, 13, 30)), "weeknight")

    def test_nyse_session_weeknight(self) -> None:
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 12, 14, 23, 0)), "weeknight")
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 12, 15, 8, 0)), "weeknight")

    def test_nyse_session_weekend(self) -> None:
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 12, 12, 15, 0)), "weekend")
        self.assertEqual(_classify_nyse_session(_ts_utc(2026, 12, 13, 18, 0)), "weekend")

    def test_spread_bps_normal(self) -> None:
        gap, alert = compute_spread_bps(100.25, 100.0)
        self.assertEqual(gap, 25.0)
        self.assertFalse(alert)

    def test_spread_bps_dislocation_alert(self) -> None:
        gap, alert = compute_spread_bps(100.60, 100.0)
        self.assertEqual(gap, 60.0)
        self.assertTrue(alert)
        gap_neg, alert_neg = compute_spread_bps(99.40, 100.0)
        self.assertEqual(gap_neg, -60.0)
        self.assertTrue(alert_neg)

    def test_spread_bps_outlier_and_zero_guards(self) -> None:
        self.assertEqual(compute_spread_bps(150.0, 100.0), (None, False))
        self.assertEqual(compute_spread_bps(0.0, 100.0), (None, False))
        self.assertEqual(compute_spread_bps(100.0, 0.0), (None, False))

    def test_weekend_scorecard_held_and_not_held(self) -> None:
        # Weekend 1 (Nov 20 -> Nov 23, 2026): +200 bps weekend, +150 bps Mon 1h -> HELD
        # Weekend 2 (Nov 27 -> Nov 30, 2026): +200 bps weekend, +50 bps Mon 1h (<50%) -> NOT HELD
        pts = [
            [_ts_ny(2026, 11, 20, 15, 30), 100.0],
            [_ts_ny(2026, 11, 22, 20, 0), 102.0],
            [_ts_ny(2026, 11, 23, 10, 30), 101.5],
            [_ts_ny(2026, 11, 27, 15, 30), 100.0],
            [_ts_ny(2026, 11, 29, 20, 0), 102.0],
            [_ts_ny(2026, 11, 30, 10, 30), 100.5],
        ]
        res = score_weekend_series(pts, max_weekends=8)
        self.assertEqual(res["weekends_scored"], 2)
        self.assertEqual(res["held_count"], 1)
        self.assertEqual(res["hold_rate_pct"], 50.0)
        self.assertFalse(res["sufficient_sample"])

    def test_weekend_scorecard_missing_point_skipped(self) -> None:
        # Missing Monday 1h point -> weekend must be skipped, never faked
        pts = [
            [_ts_ny(2026, 11, 20, 15, 30), 100.0],
            [_ts_ny(2026, 11, 22, 20, 0), 103.0],
        ]
        res = score_weekend_series(pts, max_weekends=8)
        self.assertEqual(res["weekends_scored"], 0)
        self.assertIsNone(res["hold_rate_pct"])

    def test_weekend_scorecard_dst_transition_weekend(self) -> None:
        # US DST spring-forward weekend: Fri Mar 6 -> Mon Mar 9, 2026 (DST starts Sun Mar 8)
        pts = [
            [_ts_ny(2026, 3, 6, 15, 30), 100.0],
            [_ts_ny(2026, 3, 8, 20, 0), 98.0],   # -200 bps
            [_ts_ny(2026, 3, 9, 10, 30), 98.5],  # -150 bps (same sign, >=50% -> HELD)
        ]
        res = score_weekend_series(pts, max_weekends=8)
        self.assertEqual(res["weekends_scored"], 1)
        self.assertEqual(res["held_count"], 1)
        self.assertEqual(res["hold_rate_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
