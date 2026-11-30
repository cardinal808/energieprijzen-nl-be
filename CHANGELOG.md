# Changelog

## 0.1.0 (P1)

- Skeleton van de integratie `energieprijzen_nl_be`: manifest, config flow en options flow. Nog geen sensoren (die komen in P2).
- Contract schema 1 (`core/contract.py`): prijs per kwartier met `buy_parts` en `sell_parts`, attributen voor de afname- en de terugleversensor, lijst met attributen buiten de recorder.
- Tarieventabel format 2 met JSON Schema (`data/tariffs.schema.json`) en lader (`core/tariff_table.py`): controle tegen het schema, terugval op de laatste goede tabel en op de tabel uit de release.
- Onbekende waarden mogen `null` zijn in de tabel. De config flow vraagt de gebruiker die bedragen in te vullen. Een eigen bedrag gaat altijd vóór de tabel en is later aan te passen via de opties.
- Tests voor de vaste gevallen uit de opdracht: som van de onderdelen, teken van `sell`, NL-formule met negatieve marktprijs, `source_incl_vat`, `tariff_checked`/`tariff_verified`, zomertijd (92/100 kwartieren), uurprijzen naar vier kwartieren, ongeldige tabel niet gebruiken.
- Tests voor de config flow en de options flow in Home Assistant (eigen aanbieder, verplicht veld bij `null`, dubbele aanbieder, eigen bedragen wijzigen).
- CI: pytest (kern), pytest met Home Assistant (config flow), hassfest en de HACS-controle.
