# Energieprijzen NL/BE

Home Assistant-integratie (HACS) die voor Nederlandse en Belgische energieaanbieders de prijs per kwartier levert: de marktprijs en de all-in prijs voor afname en teruglevering, in één vast sensorformaat (schema 1).

> **Status: P2a.** Nederlandse aanbieders met een dynamisch contract, marktprijs uit ENTSO-E. EnergyZero en de Nord Pool-sensor als bron zonder sleutel volgen in P2b; België in P3.

## Installeren

1. Voeg deze repo toe als custom repository in HACS (categorie *Integration*) en installeer.
2. Vraag een gratis API-sleutel aan op [transparency.entsoe.eu](https://transparency.entsoe.eu) (account aanmaken, daarna "Restful API access" aanvragen).
3. **Instellingen → Apparaten en diensten → Integratie toevoegen → Energieprijzen NL/BE**. Kies je aanbieder en vul de sleutel in. Staat een bedrag niet in de tabel, dan vraagt de integratie het je.

## Sensoren

Per gekozen aanbieder twee sensoren:

- **afname**: all-in prijs nu (`buy`) in €/kWh, met alle attributen: `prices` per kwartier voor vandaag en morgen, met de onderdelen in `buy_parts` en `sell_parts`.
- **teruglevering**: all-in terugleverprijs nu (`sell`) in €/kWh. Positief = je ontvangt, negatief = je betaalt.

Grote attributen (`prices`, `raw_today`, `raw_tomorrow`, `check`) gaan niet de recorder in.

## Tarieventabel

De opslagen en belastingen staan in `custom_components/energieprijzen_nl_be/data/tariffs.json` (format 2), met per getal een bron, een datum `checked`, `verified` (gecontroleerd met een factuur) en `source_incl_vat`. Het formaat ligt vast in `tariffs.schema.json`; een tabel die het schema niet haalt, wordt niet gebruikt.

Is een waarde onbekend, dan staat er `null`. De integratie vraagt je dan om het bedrag zelf in te vullen. Een eigen bedrag gaat altijd vóór de tabel en kun je later wijzigen via **Instellingen → Apparaten en diensten → Energieprijzen NL/BE → Configureren**.

## Ontwikkelen

```bash
pip install -r requirements_test.txt
python -m pytest
```

De kern (`core/`) heeft geen Home Assistant nodig en is los te testen.
