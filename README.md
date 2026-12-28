# Märkte und Wirtschaft

Statische Seite mit Öl (Brent, WTI), Gold, BASF und Bitcoin in Euro über 6 Monate sowie Wirtschaftsnachrichten.

## Einrichten

1. Dateien auf den Branch `main` eines öffentlichen GitHub-Repositories legen.
2. **Settings → Pages → Source** auf **GitHub Actions** stellen.
3. Unter **Actions** den Workflow einmal mit **Run workflow** starten.

Danach holt der Workflow etwa alle 30 Minuten neue Daten. GitHub garantiert den Zeitplan nicht, Läufe können sich verspäten oder ausfallen.
Bitcoin lädt der Browser zusätzlich jede Minute direkt von Coinbase.

## Lokal ansehen

    python3 scripts/fetch_data.py
    python3 -m http.server -d site 8000

## Quellen

Kurse: Yahoo Finance (inoffizielle Schnittstelle), Ersatz Coinbase für Bitcoin und Kraken für EUR/USD. Für Öl, Gold und BASF gibt es keine Ersatzquelle. Nachrichten: RSS von tagesschau, Spiegel, BBC, Guardian.
Fällt eine Quelle aus, zeigt die Seite den letzten Stand und kennzeichnet ihn. Die Nutzungsbedingungen der Quellen vor einer größeren Verbreitung prüfen.
