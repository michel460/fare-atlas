"""What happens when Google refuses the free reader."""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_flights  # noqa: F401  (stubs the scraping deps, sets sys.path)
import flights

CONFIG = """
origin: DPS
adults: 1
currency: USD
alert_threshold_pct: 7
quality_max_layover_min: 360
digest_weekday: 6
serpapi_fallback_per_run: 2
trips:
- {id: LHRSYD, name: London -> Sydney, origin: LHR, dest: SYD, out: {core: '2027-05-10', window: ['2027-05-11', '2027-05-12']},
   cabins: [economy], max_stops: 1, source: fastflights, window_source: fastflights, fallback: serpapi, earliest_dep: '2027-05-10 08:00'}
"""


class TestFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = Path(self.tmp.name) / "config.yaml"
        cfg.write_text(CONFIG)
        env = mock.patch.dict(os.environ, {"FARE_CONFIG": str(cfg)})
        env.start(); self.addCleanup(env.stop)
        for m in ("tracker", "faconfig"): sys.modules.pop(m, None)
        self.t = importlib.import_module("tracker")
        self.t.DB = str(Path(self.tmp.name) / "fares.db")
        flights._failed_in_a_row = 0
        s = mock.patch.object(self.t.time, "sleep"); s.start(); self.addCleanup(s.stop)

    def row(self, date, dep="10:00", price=900):
        return self.t._row("LHRSYD", "out", date, "economy", "serpapi", airlines="QR", stops=1, via="DOH", dep=f"{date} {dep}",
                           arr=f"{date} 23:00", total_min=900, layover_min=90, price=price)

    def test_stops_asking_once_blocked(self):
        with mock.patch.object(flights, "fetch_flights_html", return_value="") as get:
            for _ in range(6): r = flights.one_way("2027-05-10", "LHR", "SYD", "economy", retries=2)
        self.assertEqual(get.call_count, flights.BLOCK_AFTER * 2)
        self.assertIn("skipped", r["error"])

    def test_serpapi_recovers_within_cap_and_leftover_is_reported(self):
        serp = mock.Mock(side_effect=lambda trip, leg, date, *a: ([self.row(date)], None))
        with mock.patch.object(self.t, "fetch_fastflights", side_effect=RuntimeError("blocked")), \
             mock.patch.object(self.t, "fetch_serpapi", serp):
            fetches, errors = self.t.collect(False)
        self.assertEqual((fetches, serp.call_count, len(errors)), (3, 2, 1))
        self.assertEqual(serp.call_args.args[-1], 2)     # one stop or fewer
        self.assertEqual(self.t.compute_metrics()[0]["total"], 900)
        msg = self.t.error_summary(errors, fetches)
        self.assertIn("1 of 3 fare checks failed", msg)
        self.assertIn("London -> Sydney: 1 failed", msg)

    def test_failed_lookup_is_not_reported_as_no_flights(self):
        with mock.patch.object(self.t, "fetch_fastflights", side_effect=RuntimeError("blocked")), \
             mock.patch.object(self.t, "fetch_serpapi", side_effect=RuntimeError("quota")):
            _, errors = self.t.collect(False)
        self.assertEqual(len(errors), 3)
        text = self.t.fmt_metric_block(self.t.compute_metrics()[0], [], None, [], True)
        self.assertIn("could not be read", text)
        self.assertNotIn("No itinerary", text)

    def test_earliest_dep(self):
        rows = [self.row("2027-05-10", "06:00"), self.row("2027-05-10", "09:00")]
        self.assertEqual([r["dep"][-5:] for r in self.t.depart_ok(self.t.CFG["trips"][0], rows)], ["09:00"])


if __name__ == "__main__":
    unittest.main()
