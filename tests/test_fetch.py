import json
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fetch_data as f


class Tests(unittest.TestCase):
    def test_euro_conversion_uses_rate_of_each_day(self):
        d = [date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 5)]
        q = {"closes": dict(zip(d, [100, 110, 120])), "price": 120, "time": "x", "source": "s"}
        fx = {"closes": {d[0]: 1.0, d[2]: 1.25}, "price": 1.2}
        r = f.build("brent", q, fx, today=date(2026, 1, 5))
        # 3.1.: Kurs vom 2.1. weiterverwendet; letzter Punkt mit aktuellem Kurs
        self.assertEqual([v for _, v in r["series"]], [100, 110, 100])
        self.assertEqual((r["price"], r["prev_close"], r["price_usd"]), (100, 110, 120))

    def test_contract_change_does_not_create_fake_move(self):
        a, b = date(2026, 12, 24), date(2026, 12, 28)
        feb = {"closes": {a: 90.80, b: 90.73}, "price": 90.73}
        mar = {"closes": {a: 88.22, b: 88.58}, "price": 88.58}
        self.assertEqual(f.previous_in_contract(88.60, [feb, mar]), (a, 88.22))
        self.assertIsNone(f.previous_in_contract(80, [feb, mar]))
        self.assertEqual(list(f.contract_symbols("BZ", "NYM", b))[:4],
                         ["BZZ26.NYM", "BZF27.NYM", "BZG27.NYM", "BZH27.NYM"])

    def test_series_limited_to_six_months(self):
        t = date(2026, 7, 1)
        q = {"closes": {t - timedelta(days=i): 50 for i in range(365)},
             "price": 50, "time": "x", "source": "s"}
        r = f.build("basf", q, None, today=t)
        self.assertEqual(r["series"][0][0], (t - timedelta(days=183)).isoformat())

    def test_yahoo_skips_gaps_and_checks_currency(self):
        ts = [int(datetime(2026, 1, x, 9, tzinfo=timezone.utc).timestamp()) for x in (5, 6, 7)]
        raw = json.dumps({"chart": {"result": [{
            "meta": {"currency": "EUR", "exchangeTimezoneName": "Europe/Berlin",
                     "regularMarketPrice": 44, "regularMarketTime": ts[2]},
            "timestamp": ts, "indicators": {"quote": [{"close": [42, None, 43]}]}}]}})
        self.assertEqual(f.parse_yahoo(raw, "EUR")["closes"],
                         {date(2026, 1, 5): 42, date(2026, 1, 7): 44})
        with self.assertRaises(ValueError):
            f.parse_yahoo(raw, "USD")

    def test_outdated_source_is_rejected(self):
        old = date.today() - timedelta(days=60)
        q = {"closes": {old - timedelta(days=i): 1 for i in range(40)}}
        with self.assertRaises(RuntimeError):
            f.first_working("x", [lambda: q])

    def test_feed_drops_unsafe_links_and_markup(self):
        item = "<item><title>{}</title><link>{}</link><pubDate>Mon, 05 Jan 2026 10:00:00 +0100</pubDate></item>"
        raw = ("<rss><channel>" + item.format("A &amp;amp; &lt;b&gt;B&lt;/b&gt;", "https://e.org/1")
               + item.format("A &amp;amp; B", "https://e.org/1")
               + item.format("böse", "javascript:alert(1)") + "</channel></rss>").encode()
        r = f.parse_feed(raw, "S", "de")
        self.assertEqual([(i["title"], i["published"]) for i in r],
                         [("A & B", "2026-01-05T09:00:00Z")])


if __name__ == "__main__":
    unittest.main()
