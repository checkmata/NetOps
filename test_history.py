import unittest
from live import recovery


class HistoryTests(unittest.TestCase):
    events = [("baseline", None, 10), ("failover", "primary_admin_down", 13.25),
              ("restored", None, 20.75)]

    def test_observed_duration(self):
        self.assertEqual(recovery(self.events)["duration_seconds"], 7.5)

    def test_incomplete_or_reordered(self):
        self.assertIsNone(recovery(self.events[:2]))
        self.assertIsNone(recovery(self.events[::-1]))

    def test_bad_clock(self):
        with self.assertRaises(ValueError):
            recovery(self.events[:2] + [("restored", None, 11)])
