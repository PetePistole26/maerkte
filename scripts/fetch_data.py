#!/usr/bin/env python3
"""Holt Kurse und Schlagzeilen und schreibt site/data/{market,news}.json.

Nur Standardbibliothek. Fällt eine Quelle aus, bleibt der letzte bekannte Stand
erhalten und wird als veraltet markiert; es werden nie Werte erfunden.
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent.parent / "site" / "data"
UA = "Mozilla/5.0 (compatible; market-dashboard/1.0)"
DAYS = 183
MAX_NEWS_PER_FEED = 12

# id: Name, Einheit, Quellwährung, Yahoo-Symbol, Börsenkürzel bei Terminkontrakten
ASSETS = {
    "brent": ("Brent", "€ je Barrel", "USD", "BZ=F", "NYM"),
    "wti": ("WTI", "€ je Barrel", "USD", "CL=F", "NYM"),
    "gold": ("Gold", "€ je Feinunze", "USD", "GC=F", "CMX"),
    "basf": ("BASF", "€ je Aktie", "EUR", "BAS.DE", None),
    "bitcoin": ("Bitcoin", "€ je Bitcoin", "EUR", "BTC-EUR", None),
}
FEEDS = [
    ("tagesschau", "de", "https://www.tagesschau.de/wirtschaft/index~rss2.xml"),
    ("Spiegel", "de", "https://www.spiegel.de/wirtschaft/index.rss"),
    ("BBC", "en", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("Guardian", "en", "https://www.theguardian.com/business/rss"),
]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Kurse: jede Quelle liefert {"closes": {date: kurs}, "price", "time", "source"} ---

def parse_yahoo(raw, currency):
    res = json.loads(raw)["chart"]["result"][0]
    meta = res["meta"]
    if meta["currency"] != currency:
        raise ValueError(f"unerwartete Währung {meta['currency']}")
    tz = ZoneInfo(meta["exchangeTimezoneName"])
    day = lambda ts: datetime.fromtimestamp(ts, tz).date()
    closes = {day(t): float(c)
              for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"])
              if c is not None}
    price, ts = float(meta["regularMarketPrice"]), meta["regularMarketTime"]
    closes[day(ts)] = price
    return {"closes": closes, "price": price, "source": "Yahoo Finance",
            "time": iso(datetime.fromtimestamp(ts, timezone.utc))}


def from_yahoo(symbol, currency, period="1y"):
    q = urllib.parse.quote(symbol)
    return parse_yahoo(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{q}"
                           f"?range={period}&interval=1d"), currency)


def from_kraken_fx():
    res = json.loads(get("https://api.kraken.com/0/public/OHLC?pair=EURUSD&interval=1440"))
    rows = next(v for k, v in res["result"].items() if k != "last")
    closes = {datetime.fromtimestamp(r[0], timezone.utc).date(): float(r[4]) for r in rows}
    return {"closes": closes, "price": closes[max(closes)], "source": "Kraken",
            "time": iso(datetime.now(timezone.utc))}


def from_coinbase():
    rows = json.loads(get("https://api.exchange.coinbase.com/products/BTC-EUR/candles"
                          "?granularity=86400"))
    closes = {datetime.fromtimestamp(r[0], timezone.utc).date(): float(r[4]) for r in rows}
    return {"closes": closes, "price": closes[max(closes)], "source": "Coinbase",
            "time": iso(datetime.now(timezone.utc))}


def contract_symbols(root, exchange, today):
    """Kontrakte der nächsten Monate, z. B. BZH27.NYM."""
    for ahead in range(5):
        year, month = divmod(today.year * 12 + today.month - 1 + ahead, 12)
        yield f"{root}{'FGHJKMNQUVXZ'[month]}{year % 100:02d}.{exchange}"


def previous_in_contract(price, contracts):
    """(Tag, Schlusskurs) davor im selben Kontrakt, sonst None.

    Die Endlosreihe (z. B. BZ=F) springt beim Kontraktwechsel. Ein Vergleich über
    den Wechsel hinweg ergäbe eine Kursbewegung, die es nie gab.
    """
    best = min(contracts, key=lambda c: abs(c["price"] / price - 1), default=None)
    if best is None or abs(best["price"] / price - 1) > 0.002 or len(best["closes"]) < 2:
        return None
    day = sorted(best["closes"])[-2]
    return day, best["closes"][day]


def load_contracts(symbols):
    def load(symbol):
        try:
            return from_yahoo(symbol, "USD", "1mo")
        except Exception:  # nicht jeder Monat wird gehandelt
            return None
    with ThreadPoolExecutor(5) as pool:
        return [c for c in pool.map(load, symbols) if c]


def first_working(name, sources):
    errors = []
    for fn in sources:
        try:
            q = fn()
            if len(q["closes"]) < 30:
                raise ValueError(f"nur {len(q['closes'])} Kurse")
            if date.today() - max(q["closes"]) > timedelta(days=10):
                raise ValueError(f"letzter Kurs vom {max(q['closes'])}")
            return q
        except Exception as e:  # nächste Quelle versuchen
            errors.append(f"{type(e).__name__}: {e}")
    raise RuntimeError(f"{name}: " + " | ".join(errors))


def fx_on(fx, day):
    """USD je EUR am Tag, sonst der letzte Kurs davor (Wochenende/Feiertag)."""
    for back in range(10):
        rate = fx["closes"].get(day - timedelta(days=back))
        if rate:
            return rate
    raise ValueError(f"kein EUR/USD-Kurs für {day}")


def build(asset_id, quote, fx, today=None):
    name, unit, currency, *_ = ASSETS[asset_id]
    start = (today or date.today()) - timedelta(days=DAYS)
    days = sorted(quote["closes"])
    usd = currency == "USD"
    series = [(d, quote["closes"][d] / (fx_on(fx, d) if usd else 1))
              for d in days if d >= start]
    price = quote["price"] / (fx["price"] if usd else 1)
    series[-1] = (series[-1][0], price)
    if "previous" not in quote:
        prev = series[-2][1]
    elif quote["previous"]:
        day, close = quote["previous"]
        prev = close / fx_on(fx, day)
    else:
        prev = None
    return {
        "name": name, "unit": unit, "source": quote["source"], "stale": False,
        "price": round(price, 4), "prev_close": round(prev, 4) if prev else None,
        "price_usd": round(quote["price"], 4) if usd else None,
        "time": quote["time"],
        "series": [[d.isoformat(), round(v, 4)] for d, v in series],
    }


# --- Nachrichten ---

def parse_feed(raw, source, lang):
    items = []
    for it in ET.fromstring(raw).iter("item"):
        title = html.unescape(re.sub(r"<[^>]+>", "", it.findtext("title") or "")).strip()
        link = (it.findtext("link") or "").strip()
        try:
            when = parsedate_to_datetime(it.findtext("pubDate"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if title and link.startswith(("https://", "http://")):
            items.append({"title": title, "link": link, "source": source,
                          "lang": lang, "published": iso(when)})
    if not items:
        raise ValueError("keine Einträge")
    items.sort(key=lambda i: i["published"])
    unique = {i["title"]: i for i in items}  # Feeds enthalten teils Dubletten; neueste zählt
    return sorted(unique.values(), key=lambda i: i["published"], reverse=True)[:MAX_NEWS_PER_FEED]


# --- Ablauf ---

def previous(filename):
    """Letzter Stand: zuerst die veröffentlichte Seite, dann die Datei im Repo."""
    base = os.environ.get("PREVIOUS_URL")
    if base:
        try:
            return json.loads(get(f"{base.rstrip('/')}/data/{filename}"))
        except Exception as e:
            print(f"Kein veröffentlichter Stand von {filename}: {e}")
    path = OUT / filename
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def warn(msg):
    print(f"::warning::{msg}" if os.environ.get("GITHUB_ACTIONS") else f"WARNUNG {msg}")


def write(filename, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / filename).write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")


def main():
    now = iso(datetime.now(timezone.utc))
    fresh = 0

    old, assets, fx = previous("market.json").get("assets", {}), {}, None
    try:
        fx = first_working("EUR/USD", [lambda: from_yahoo("EURUSD=X", "USD"),
                                       from_kraken_fx])
    except RuntimeError as e:
        warn(e)
    for key, (_, _, currency, yahoo, exchange) in ASSETS.items():
        try:
            if currency == "USD" and fx is None:
                raise RuntimeError(f"{key}: ohne EUR/USD keine Umrechnung")
            sources = [lambda: from_yahoo(yahoo, currency)]
            if key == "bitcoin":
                sources.append(from_coinbase)
            quote = first_working(key, sources)
            if exchange:
                symbols = contract_symbols(yahoo[:2], exchange, date.today())
                quote["previous"] = previous_in_contract(quote["price"], load_contracts(symbols))
                if quote["previous"] is None:
                    warn(f"{key}: Kontrakt nicht erkannt, keine Veränderung angezeigt")
            assets[key] = build(key, quote, fx)
            fresh += 1
        except Exception as e:
            warn(e)
            if key in old:
                assets[key] = {**old[key], "stale": True}
    write("market.json", {"generated_at": now, "assets": assets})

    old_items, items, failed = previous("news.json").get("items", []), [], []
    for source, lang, url in FEEDS:
        try:
            items += parse_feed(get(url), source, lang)
            fresh += 1
        except Exception as e:
            warn(f"{source}: {type(e).__name__}: {e}")
            failed.append(source)
            items += [i for i in old_items if i["source"] == source]
    items.sort(key=lambda i: i["published"], reverse=True)
    write("news.json", {"generated_at": now, "failed": failed, "items": items})

    print(f"{fresh} von {len(ASSETS) + len(FEEDS)} Quellen frisch")
    return 0 if fresh else 2


if __name__ == "__main__":
    sys.exit(main())
