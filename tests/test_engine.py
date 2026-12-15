"""Unit tests for NYSE session classification and cross-issuer bps spread math."""

import unittest
from datetime import datetime, timezone

from rwa_engine import _classify_nyse_session, compute_spread_bps


def _ts_ms(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp() * 1000.0


class TestRwaEngine(unittest.TestCase):
    def test_nyse_session_weekday_open(self) -> None:
        # Monday Dec 14, 2026 16:00 UTC -> NYSE Open
        self.assertEqual(_classify_nyse_session(_ts_ms(2026, 12, 14, 16, 0)), "nyse_open")

    def test_nyse_session_weeknight(self) -> None:
        # Monday Dec 14, 2026 23:00 UTC -> Weeknight
        self.assertEqual(_classify_nyse_session(_ts_ms(2026, 12, 14, 23, 0)), "weeknight")
        # Tuesday Dec 15, 2026 08:00 UTC -> Weeknight
        self.assertEqual(_classify_nyse_session(_ts_ms(2026, 12, 15, 8, 0)), "weeknight")

    def test_nyse_session_weekend(self) -> None:
        # Saturday Dec 12, 2026 15:00 UTC -> Weekend
        self.assertEqual(_classify_nyse_session(_ts_ms(2026, 12, 12, 15, 0)), "weekend")
        # Sunday Dec 13, 2026 18:00 UTC -> Weekend
        self.assertEqual(_classify_nyse_session(_ts_ms(2026, 12, 13, 18, 0)), "weekend")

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
        # >20% outlier ignored
        self.assertEqual(compute_spread_bps(150.0, 100.0), (None, False))
        # Zero / negative inputs ignored
        self.assertEqual(compute_spread_bps(0.0, 100.0), (None, False))
        self.assertEqual(compute_spread_bps(100.0, 0.0), (None, False))


if __name__ == "__main__":
    unittest.main()
