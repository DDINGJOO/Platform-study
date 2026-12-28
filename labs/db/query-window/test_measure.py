import json
import unittest
from pathlib import Path

import measure


class WindowTest(unittest.TestCase):
    def test_schedule_counts_and_windows(self):
        events = measure.schedules()
        self.assertEqual(len(events), 2 * measure.TOTAL)
        self.assertEqual(events, sorted(events))
        for name, low, high, zero in (("steady", 2, 3, 0), ("burst", 0, 59, 95)):
            stats = measure.summarize([t for t, source in events if source == name])
            self.assertEqual(stats["mean_qps"], 2.94)
            self.assertEqual((stats["min"], stats["max"], stats["zero_seconds"]),
                             (low, high, zero))

    def test_late_or_missing_result_cannot_pass(self):
        for times in ([0] * 293, [0] * 293 + [100 * measure.NS], [-1] + [0] * 293):
            with self.assertRaises(ValueError):
                measure.summarize(times)

    def test_published_counts(self):
        record = json.loads(Path(__file__).with_name("observed.json").read_text())
        self.assertEqual(record["window_seconds"], 100)
        self.assertEqual(set(record["results"]), {"steady", "burst"})
        for stats in record["results"].values():
            counts = stats["per_second"]
            self.assertEqual(len(counts), 100)
            self.assertEqual(sum(counts), stats["total"])
            self.assertEqual(stats["total"], 294)
            self.assertEqual(sum(counts) / 100, stats["mean_qps"])
            self.assertEqual((min(counts), max(counts), counts.count(0)),
                             (stats["min"], stats["max"], stats["zero_seconds"]))


if __name__ == "__main__":
    unittest.main()
