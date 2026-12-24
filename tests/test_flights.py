import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

TRACKER_DIR = Path(__file__).resolve().parent.parent / "tracker"
if str(TRACKER_DIR) not in sys.path:
    sys.path.insert(0, str(TRACKER_DIR))

# Stub optional scraping deps when running unit tests outside the tracker venv.
if "selectolax.lexbor" not in sys.modules:
    selectolax_mod = types.ModuleType("selectolax")
    lexbor_mod = types.ModuleType("selectolax.lexbor")

    class _FakeNode:
        def __init__(self, text):
            self._text = text

        def text(self):
            return self._text

    class _FakeParser:
        def __init__(self, html):
            self._html = html

        def css_first(self, _selector):
            marker = '<script class="ds:1">'
            if marker not in self._html:
                return None
            body = self._html.split(marker, 1)[1].split("</script>", 1)[0]
            return _FakeNode(body)

    lexbor_mod.LexborHTMLParser = _FakeParser
    selectolax_mod.lexbor = lexbor_mod
    sys.modules["selectolax"] = selectolax_mod
    sys.modules["selectolax.lexbor"] = lexbor_mod

if "fast_flights" not in sys.modules:
    ff_mod = types.ModuleType("fast_flights")

    class _FakeQuery:
        def url(self):
            return "https://www.google.com/travel/flights/search?mock=1"

    ff_mod.FlightQuery = lambda **kw: kw
    ff_mod.Passengers = lambda **kw: kw
    ff_mod.create_query = lambda **kw: _FakeQuery()
    ff_mod.fetch_flights_html = lambda _q: ""
    sys.modules["fast_flights"] = ff_mod

import flights  # noqa: E402


def _ds1_html(payload):
    return f'<html><script class="ds:1">AF_initDataCallback({{key: "ds:1", data:{json.dumps(payload)}}});</script></html>'


class TestOneWayRetries(unittest.TestCase):
    def setUp(self):
        flights._failed_in_a_row = 0

    def test_recovers_after_transient_error_response(self):
        err_payload = [13, None, [["type.googleapis.com/travel.frontend.flights.ErrorResponse", []]]]
        seg = [None] * 23
        seg[3], seg[6] = "DPS", "MNL"
        seg[8], seg[10], seg[11], seg[17] = [10, 0], [14, 0], 240, "A321"
        seg[20], seg[21], seg[22] = [2027, 3, 1], [2027, 3, 1], ["PR536"]
        ok_flight = [["PR", ["Philippine Airlines"], [seg]], [[None, 180]]]
        ok_payload = [None, None, [[ok_flight]], [[]]]
        responses = [_ds1_html(err_payload)] * 4 + [_ds1_html(ok_payload)]

        with mock.patch.object(flights, "fetch_flights_html", side_effect=responses), \
             mock.patch.object(flights.time, "sleep") as sleep_mock:
            res = flights.one_way("2027-03-01", "DPS", "MNL", "economy")

        self.assertTrue(res["ok"])
        self.assertEqual(len(res["flights"]), 1)
        self.assertEqual(res["flights"][0]["price"], 180)
        self.assertEqual(sleep_mock.call_count, 4)

    def test_surfaces_ds1_error_response_when_retries_exhausted(self):
        err_payload = [13, None, [["type.googleapis.com/travel.frontend.flights.ErrorResponse", []]]]

        with mock.patch.object(flights, "fetch_flights_html", return_value=_ds1_html(err_payload)), \
             mock.patch.object(flights.time, "sleep") as sleep_mock:
            res = flights.one_way("2027-03-01", "DPS", "MNL", "economy", retries=3)

        self.assertFalse(res["ok"])
        self.assertIn("ds:1 ErrorResponse (code 13)", res["error"])
        self.assertEqual(sleep_mock.call_count, 2)


if __name__ == "__main__":
    unittest.main()

class TestPriceExtraction(unittest.TestCase):
    def setUp(self):
        flights._failed_in_a_row = 0

    def test_alternate_price_slot(self):
        seg = [None] * 23
        seg[3], seg[6] = "DPS", "MUC"
        seg[8], seg[10], seg[11], seg[17] = [10, 0], [14, 0], 240, "A321"
        seg[20], seg[21], seg[22] = [2027, 3, 1], [2027, 3, 1], ["SQ945"]
        # Alternate price slot: k[1] has [None, None], then [None, 618]
        ok_flight = [["SQ", ["Singapore Airlines"], [seg]], [[None, None], [None, 618]]]
        ok_payload = [None, None, [[ok_flight]], [[]]]
        
        with mock.patch.object(flights, "fetch_flights_html", return_value=_ds1_html(ok_payload)):
            res = flights.one_way("2027-03-01", "DPS", "MUC", "economy")
            self.assertTrue(res["ok"])
            self.assertEqual(res["flights"][0]["price"], 618)

    def test_unpriced_fare(self):
        seg = [None] * 23
        seg[3], seg[6] = "DPS", "MUC"
        seg[8], seg[10], seg[11], seg[17] = [10, 0], [14, 0], 240, "A321"
        seg[20], seg[21], seg[22] = [2027, 3, 1], [2027, 3, 1], ["SQ945"]
        # Unpriced fare: k[1] is None
        ok_flight = [["SQ", ["Singapore Airlines"], [seg]], None]
        ok_payload = [None, None, [[ok_flight]], [[]]]
        
        with mock.patch.object(flights, "fetch_flights_html", return_value=_ds1_html(ok_payload)):
            res = flights.one_way("2027-03-01", "DPS", "MUC", "economy")
            self.assertTrue(res["ok"])
            self.assertIsNone(res["flights"][0]["price"])
