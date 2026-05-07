from __future__ import annotations

import unittest

from invoice_ops.slack import month_bounds


class SlackTimeBoundsTest(unittest.TestCase):
    def test_month_bounds_use_configured_timezone(self) -> None:
        oldest, latest = month_bounds("2026-05", "Asia/Tokyo")
        self.assertEqual(float(oldest), 1777561200.0)
        self.assertEqual(float(latest), 1780239600.0)


if __name__ == "__main__":
    unittest.main()
