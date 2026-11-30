# Energieprijzen NL/BE

Centrale tarieventabel met de prijsopbouw van Nederlandse en Belgische energieaanbieders: opslagen, teruglevering, belastingen en de regels om er per kwartier een all-in prijs voor afname en teruglevering van te maken.

Bedoeld als één centraal punt voor [ZEPHYR](https://github.com/cardinal808) en andere afnemers: zij halen de tabel op en rekenen zelf met hun eigen marktprijs. Er draait geen server en er is geen sleutel nodig.

> **Status:** de kern (Nederlandse aanbieders met een dynamisch contract) staat in de tabel. Publicatie via GitHub Pages volgt in P2b.

## Inhoud

| Pad | Wat |
|---|---|
| `data/tariffs.json` | De tarieventabel (format 2) |
| `energieprijzen_core/tariffs.schema.json` | Het JSON Schema van de tabel |
| `energieprijzen_core/` | Referentie-implementatie in pure Python: tabel laden en controleren, all-in prijs per kwartier berekenen |
| `tests/` | Vaste testgevallen, waaronder een testdag per aanbieder in de kern |

## De tabel

Elke waarde heeft een bron (`source`, op de site van de aanbieder zelf of van de overheid), een datum `checked`, `verified` (gecontroleerd met een factuur) en `source_incl_vat`. Is een waarde onbekend, dan staat er `null`: de afnemer vraagt de gebruiker dan om het bedrag. Een bedrag dat de gebruiker zelf invult, gaat altijd vóór de tabel.

## Rekenregels (NL)

- `buy = (markt + opslag + energiebelasting) × (1 + btw)`
- `sell` = markt (× (1 + btw) als de aanbieder btw over teruglevering betaalt) + opslag teruglevering + bonus; dit is de regel buiten saldering. Binnen het saldo (tot 1-1-2027) levert teruglevering `sell_in_saldo` = `buy` op.
- Uurprijzen worden vier gelijke kwartieren; aanbieders die per uur afrekenen krijgen het uurgemiddelde.

## Gebruiken in een afnemer

Kopieer de map `energieprijzen_core/` (inclusief `tariffs.schema.json`) en controleer `__version__`. Enige afhankelijkheid: `jsonschema`.

```python
from energieprijzen_core.tariff_table import load_table
from energieprijzen_core.pricing import resolve_rates, price_points

table = load_table("tariffs.json")
rates = resolve_rates(table, "zonneplan", date.today(), user_values)
points = price_points(market_prices, rates)
```

## Ontwikkelen

```bash
pip install -r requirements_test.txt
python -m pytest
```
