# Energieprijzen NL/BE

Centrale tarieventabel met de prijsopbouw van Nederlandse en Belgische energieaanbieders: opslagen, teruglevering, belastingen en de regels om er per kwartier een all-in prijs voor afname en teruglevering van te maken.

Bedoeld als één centraal punt voor [ZEPHYR](https://github.com/cardinal808) en andere afnemers: zij halen de tabel op en rekenen zelf met hun eigen marktprijs. Er draait geen server en er is geen sleutel nodig.

> **Status:** de kern (Nederlandse aanbieders met een dynamisch contract) staat in de tabel en wordt gepubliceerd via GitHub Pages.

## Ophalen

| URL | Wat |
|---|---|
| `https://cardinal808.github.io/energieprijzen-nl-be/v2/tariffs.json` | De tabel (format 2) |
| `https://cardinal808.github.io/energieprijzen-nl-be/v2/tariffs.schema.json` | Het schema |
| `https://cardinal808.github.io/energieprijzen-nl-be/v2/meta.json` | `updated`, `core_version`, `commit` en `sha256` van de tabel; goedkoop om te zien of er iets nieuws is |
| `https://cardinal808.github.io/energieprijzen-nl-be/v2/testvectors.json` | Testvectoren: vaste marktdagen met de verwachte `buy` en `sell` per aanbieder |

| `https://cardinal808.github.io/energieprijzen-nl-be/v2/next/tariffs.json` | Bètakanaal: de volledige tabel voor de nieuwste kern (ook `next/meta.json`, `next/testvectors.json`, `next/tariffs.schema.json`) |

**Twee kanalen (sinds 29-12-2026).** `/v2/` is het stabiele kanaal: de tabel vraagt nooit een nieuwere kern dan de laatste stabiele ZEPHYR-release heeft (`data/consumers.json`, nu kern 0.20.0 in ZEPHYR 2026.12.2). Velden die die kern nog niet kent, worden weggelaten of leeg gemaakt volgens `x-downgrade` in het schema (`drop`: de oude kern rekent zoals vóór het veld; `nullify`: de gebruiker vult het bedrag in). Wat er is aangepast, staat in `/v2/downgrade.json`. De build controleert het stabiele kanaal met die oudere kern zelf (uit git): schema en testvectoren. Een nieuw veld zonder `x-downgrade` kan niet naar een oudere kern en laat de build falen. `/v2/next/` is voor bèta's en ontwikkeling. Bij een stabiele ZEPHYR-release met een nieuwere kern: `stable_core` en `core_commit` in `data/consumers.json` bijwerken. `/v2/next/` volgt op dezelfde manier `beta_core` (de laatste bèta, `beta_commit`): velden die de bèta niet kent, staan dan in `/v2/next/downgrade.json`.

Er wordt alleen gepubliceerd als alle tests slagen en de tabel het schema haalt. Bij een breuk in het formaat komt er een nieuw pad (`/v3/`); `/v2/` blijft dan nog minstens een jaar staan.

## Inhoud

| Pad | Wat |
|---|---|
| `data/tariffs.json` | De tarieventabel (format 2) |
| `energieprijzen_core/tariffs.schema.json` | Het JSON Schema van de tabel |
| `energieprijzen_core/` | Referentie-implementatie in pure Python: tabel laden en controleren, all-in prijs per kwartier berekenen |
| `tests/` | Vaste testgevallen, waaronder een testdag per aanbieder in de kern |

## De tabel

Elke waarde heeft een bron (`source`, op de site van de aanbieder zelf of van de overheid), een datum `checked`, `verified` (gecontroleerd met een factuur) en `source_incl_vat`. De waarden zijn standaardwaarden: een afnemer laat de gebruiker elk veld aanpassen, en een eigen bedrag gaat altijd vóór de tabel. Eigen bedragen zijn altijd **excl. btw** (sinds kern 0.7.0). Is een waarde onbekend, dan staat er `null` en moet de gebruiker het bedrag zelf invullen. Ontbreekt alleen de opslag teruglevering, dan berekent de kern `buy` gewoon en is alleen `sell` leeg (`None`); het veld staat dan in `SupplierRates.missing`.

**Indicaties (kern 0.19.0).** Noemt een aanbieder een bedrag niet zelf, maar noemen minstens twee vergelijkingssites een bedrag, dan staat het in de tabel met `indicative: true` en de sites in `indicative_sources`. Noemen ze hetzelfde bedrag, dan is dat de indicatie; spreken ze elkaar tegen, dan geldt het bedrag van de meest recent bijgewerkte site (regel sinds 29-12-2026). Sinds kern 0.20.0 zegt `indicative_agree` of alle sites hetzelfde noemen, en staat de spreiding per site (bedrag en datum) in `indicative_values`. Bij `indicative_agree: false` staat het veld ook in `rates.estimated_open`: een voorstel dat de afnemer als aanpasbaar veld met de spreiding toont. Bij `true` geldt de indicatie als vast; de afnemer toont alleen de melding. Een bedrag van de aanbieder zelf spreekt een vergelijkingssite altijd tegen: dan geen indicatie; `verified` is dan altijd `false`. De kern rekent ermee, maar zet het veld in `rates.estimated`, zodat de afnemer een melding kan tonen ("indicatie van vergelijkingssites, controleer met je contract"). Een eigen bedrag van de gebruiker vervangt de indicatie. Vergelijkingssites zijn nooit een gewone bron: een bedrag van de aanbieder zelf of een factuur gaat altijd voor, en de bronnencontrole volgt deze sites niet.

## Rekenregels (NL)

- `buy = (markt + opslag + energiebelasting) × (1 + btw)`
- `sell` = (markt + opslag teruglevering) × (1 + btw) + bonus als de aanbieder btw over teruglevering betaalt (`export_vat`), anders markt + opslag teruglevering + bonus; dit is de regel buiten saldering. `export_vat` geldt alleen hier. De opslag teruglevering is excl. btw.
- Bonus: alleen bij een positieve marktprijs; met `solar_bonus_window: "daylight"` alleen in kwartieren die de afnemer als daglicht aanmerkt (`price_points(..., daylight=...)`). Met `"monthly_hours"` (kern 0.14.0) staan vaste uren per maand in de tabel (`solar_bonus_hours`, Nederlandse tijd, van–tot) en beslist de kern zelf. `solar_bonus_max` begrenst de bonus per kWh. Geen bonus op afname.
- Jaargrens op de bonus (kern 0.14.0): `solar_bonus_kwh_year` kWh per `solar_bonus_year` (`delivery_year` vanaf de start van het contract, of `calendar_year`). De afnemer telt de teruglevering vanaf `bonus_count_from(rates, vandaag, contractstart)` en geeft die mee als `price_points(..., bonus_used_kwh=...)`; vanaf de grens is de bonus 0.
- Batterij (kern 0.14.0): bij `solar_bonus_battery: false` geldt de bonus niet voor teruglevering uit een thuisbatterij. `sell_battery(punt, rates)` geeft de terugleverprijs zonder bonus, voor het plannen van ontladen. Strenger (kern 0.15.0): bij `solar_bonus_battery_household: false` krijgt een huishouden met thuisbatterij helemaal geen bonus (`price_points(..., has_battery=True)`).
- Grens in euro's (kern 0.15.0): `solar_bonus_eur_year` begrenst de bonus per telperiode. De afnemer telt de ontvangen bonus en geeft die mee als `bonus_used_eur`; met `contract_start` rekent de kern een grens naar rato als het contractjaar al liep voordat de grens gold (`bonus_cap_eur`).
- Btw over teruglevering (kern 0.18.0): `export_vat` per periode in de tabel, met de bron in `export_rule`. Ontbreekt het, dan rekent de kern zonder btw en is `rates.export_vat_known` onwaar. De gebruiker kan het zelf instellen (`user_values["export_vat"]`, ja/nee); dat gaat vóór de tabel.
- Teruglevering vanaf 2027 (kern 0.21.0):
  - **Maandregel (wet, alle Nederlandse aanbieders):** de terugleververgoeding mag gemiddeld gewogen over een kalendermaand niet negatief zijn (Energiewet art. 2.34 lid 7). In de tabel: `countries.NL.export_month_floor` vanaf 2027-01-01. Per kwartier mag de prijs wel negatief zijn. De afnemer rekent de correctie achteraf uit met `export_month_correction(points, kwh, rates)` (punten en kWh van één kalendermaand). Grondslag is de bruto vergoeding: markt + positieve opslag + bonus; een verkoopvergoeding (negatieve opslag) telt niet mee.
  - **50% van de kale leveringsprijs** (wet, kern 0.23.0): van 1-1-2027 tot 1-1-2030 is de terugleververgoeding minstens 50% × (markt + opslag levering), excl. energiebelasting en btw, voor elk Nederlands contract (`countries.NL.export_supply_ratio_floor`). De wet noemt geen periode. De kern toetst standaard per kalendermaand, in `export_month_correction`: het gewogen gemiddelde van de bruto vergoeding over de teruggeleverde kWh is minstens 50% van het gewogen gemiddelde van (markt + opslag levering) (`rates.export_month_supply_ratio`). Samen met de maandregel geldt dan het hoogste van 0 en die 50%. Noemt de aanbieder zelf een werkwijze per kwartier of uur (Zonneplan, NextEnergy: `export_min_supply_ratio` per periode, sinds 0.21.0), dan geldt die en vervalt de maandtoets. Die ondergrens 50% × (markt + opslag levering) geldt sinds 0.24.0 ook bij een negatieve marktprijs en kan dan zelf negatief zijn: een los kwartier of uur kan dus negatief uitkomen, alleen het maandgemiddelde niet. Uitzondering: `export_min_supply_skip_negative` (Zonneplan zegt dat de vergoeding in een kwartier met een negatieve beursprijs negatief is). Vaste en variabele contracten: `feed_in` ≥ 50% van het leveringstarief van het kwartier (bij één tarief hetzelfde als per maand). De toets gaat over de bruto vergoeding (markt + positieve opslag + bonus): terugleverkosten (een negatieve opslag, `feed_in_cost`) mogen er niet mee worden verrekend en gaan er daarna af. Netto kan de prijs dus onder de grens of onder 0 blijven, ook over een maand.
  - **Opslag als deel van de bonus** (`solar_bonus_markup`): de opslag teruglevering geldt alleen binnen het bonusvenster, onder de jaargrens en niet voor batterij-export; hij staat dan in `sell_parts.bonus` (Zonneplan vanaf 2027).
- Bedrag per klant (kern 0.25.0): `per_customer: true` bij een bedrag betekent dat de aanbieder zegt dat het per klant verschilt, bijvoorbeeld naar het moment van klant worden. `value` is dan het bedrag voor nieuwe klanten. `rates.per_customer` noemt die velden, zolang de gebruiker ze niet zelf heeft ingevuld. Nu: NextEnergy (inkoopvergoeding, en de verkoopvergoeding vanaf 2027).
- Dubbele energiebelasting bij een thuisbatterij (kern 0.22.0): netstroom die de batterij laadt en later weer teruglevert, is bij het laden belast. Vanaf 2027 mag een aanbieder die belasting corrigeren, maar dat hoeft niet. Per aanbieder staat in de tabel `battery_tax_relief` (alleen uit de eigen bron van de aanbieder): `status` `yes` (vanaf `from`), `pending` (aangekondigd vanaf `from`, met terugwerkende kracht, wacht op de Belastingdienst), `planned` (zonder datum) of `no`; verder `settlement` (`monthly`/`yearly`) en `requires` (`battery_link`: batterij gekoppeld, `supplier_steering`: de aanbieder stuurt de batterij aan, `supplier_battery`: alleen de eigen batterij van de aanbieder). Ontbreekt het, dan is het onbekend.
  - `rates.battery_tax_relief`: `True` bij `yes`/`pending`, `False` bij `no`, anders `None`. Vraagt de aanbieder eigen aansturing of een eigen batterij, dan ook `None`: dat hangt af van de situatie van de gebruiker. `user_values["battery_tax_relief"]` (ja/nee) gaat altijd voor.
  - `sell_battery_grid(punt, rates)`: terugleverprijs voor netstroom uit de batterij. Bij `True` is dat `sell_battery` + energiebelasting × (1 + btw), anders `sell_battery`. Zonnestroom uit de batterij blijft `sell_battery`; netstroom die je zelf gebruikt is altijd één keer belast.
- Ondergrens teruglevering (kern 0.19.0 voor dynamische contracten): `export_min` is de laagste terugleververgoeding per kWh excl. btw (markt + opslag teruglevering), bijvoorbeeld 0 als de aanbieder bij een negatieve prijs niets in rekening brengt (Budget Thuis). De kern verhoogt de opslag in `sell_parts` per kwartier tot de grens; btw over teruglevering volgt uit het begrensde bedrag. Staat in `rates.export_min`.
- Btw op de bonus (kern 0.16.0): bij `solar_bonus_vat: true` betaalt de aanbieder btw bovenop de bonus; `sell_parts.bonus` is dan incl. btw.
- Opties per aanbieder (kern 0.16.0, V16): een periode kan `options` hebben, bijvoorbeeld `slim_terugleveren` bij Frank Energie. `available_options(tabel, aanbieder, dag)` geeft ze (id, label, beschrijving, bron); `resolve_rates(..., options=["slim_terugleveren"])` past de velden van de aangezette opties toe. Een optie die de periode niet kent, staat in `rates.options_unavailable`.
- `solar_bonus_since` (kern 0.15.0): begin van de bonusregeling als dat niet het begin van de periode is; `null` = al voor de tabel bestond. Bonus is er alleen als de basis positief is (marktprijs, of marktprijs + opslag bij `market_plus_markup`).
- Binnen het saldo (tot 1-1-2027): `sell_in_saldo = (markt + markup_export_in_saldo + energiebelasting) × (1 + btw) + bonus`. Zonder eigen waarde is `markup_export_in_saldo` de opslag afname, dus `buy` + bonus.
- Uurprijzen worden vier gelijke kwartieren; aanbieders die per uur afrekenen krijgen het uurgemiddelde.

### Vast of variabel contract (catch-all)

Voor elk contract dat niet dynamisch is, vult de gebruiker zijn eigen bedragen in, allemaal per kWh excl. btw: leveringstarief (`supply`, excl. energiebelasting), eventueel daltarief (`supply_offpeak`), terugleververgoeding (`feed_in`, zoals ontvangen) en terugleverkosten (`feed_in_cost`). Energiebelasting, btw en saldering komen uit de tabel.

- `buy = (tarief + energiebelasting) × (1 + btw)`, met het daltarief in de daluren (`nl_offpeak`: ma–vr 23:00–07:00 en het hele weekend; feestdagen niet).
- `sell = feed_in − feed_in_cost × (1 + btw)` (buiten saldering).
- `sell_in_saldo = buy − feed_in_cost × (1 + btw)` (tot 1-1-2027).
- `market` is 0: het contract volgt de markt niet. Zonder `feed_in` is alleen `sell` leeg.

## Rekenregels (BE, Vlaanderen)

Digitale meter, residentieel contract, per kwartier, met `belpex` de Belgische dagmarktprijs (zone `10YBE----------2`, zie `be.MARKET_ZONE`) excl. btw:

- `buy = (factor × belpex + markup_import + netwerk + heffingen) × 1,06`. Netwerk = kWh-tarief + openbaredienstverplichtingen + toeslagen van het netgebied (tarieflijsten Vlaamse Nutsregulator); heffingen = bijzondere accijns (federaal, per kWh).
- `sell = factor_export × belpex + markup_export`, btw-vrij. Zonder `factor_export` geldt `factor`.
- Geen saldering: `rates.saldering` is `False`, `sell_in_saldo` is `None`.
- Apart, niet per kWh: capaciteitstarief (€/kW/jaar), databeheer (€/jaar) en de vaste vergoeding van de leverancier. Ze staan op `BeRates`.
- Capaciteitstarief: elke maandpiek telt voor minstens 2,5 kW, daarna het gemiddelde van de laatste 12 bekende maanden (`be.average_month_peak`).

```python
rates = resolve_rates(table, "eneco_be", date.today(), user, country="BE", grid_area="fluvius_west")
points = price_points(belpex_prices, rates)
```

Wallonië en Brussel volgen later in dezelfde structuur (gewest → netgebied → perioden).


### Variabele contracten (BE, kern 0.17.0)

Naast dynamische contracten kent de tabel voor België ook variabele contracten (`contracts.variable`): één prijs per kWh voor de hele maand, uit een formule op een maandindex.

- energie = `factor` × index + `markup_import`; injectie = max(`export_min`, `factor_export` × index + `markup_export`).
- De indexen staan in `countries.BE.indices`: maandgemiddelden van de EPEX day-ahead, gewogen met het afnameprofiel (`epex_rlp_month`) of het zonneprofiel (`epex_spp_month`). De werkelijke waarde van een maand is pas achteraf bekend; tot dan geldt de laatste schatting (`estimate: true`, bijvoorbeeld die van de VNR) en is `rates.index_estimate` waar.
- `resolve_rates(..., country="BE", grid_area=..., contract="variable")`. Certificaten, nettarieven, heffingen, capaciteitstarief en btw zoals bij dynamisch. De prijs is elk kwartier gelijk; `PricePoint.market` is 0.
- Eerste contract: Ecopower Groene Burgerstroom.

### Eigen contract (BE): vaste afnameprijs, injectie op Belpex

Staat het contract van de gebruiker niet in de tabel, bijvoorbeeld een vaste energieprijs voor afname met een variabele injectieprijs, dan vult de gebruiker alle bedragen van de leverancier zelf in (excl. 6% btw). Elke Vlaamse leverancier uit de tabel dient dan alleen als drager; netkosten, heffingen en capaciteitstarief komen gewoon per netgebied uit de tabel.

| Veld | Vaste afnameprijs | Voorbeeld |
|---|---|---|
| `factor` | 0 | 0 |
| `markup_import` | vaste energieprijs per kWh | 0,12 |
| `certificates_kwh` | bijdrage groene stroom en WKK (0 als die al in de energieprijs zit) | 0,015 |
| `fixed_per_day` | vaste vergoeding per jaar / 365 | 60 / 365 |
| `factor_export` | factor op Belpex uit de injectieformule | 0,98 |
| `markup_export` | vast deel van de injectieformule (negatief = inhouding) | −0,015 |

Dan is `buy` elk kwartier gelijk, en volgt `sell` de Belpex-prijs. De drager mag zelf geen `export_min` hebben, want die is geen gebruikerswaarde (Eneco, ENGIE, TotalEnergies en Bolt hebben er geen). Werkt vanaf kern 0.13.0. Een injectie per maand op een index (zoals SPP) kan zo nog niet; daarvoor is een variabel contract in de tabel nodig (zie hierboven). Zie `tests/test_be_fixed_import.py`.

## Gebruiken in een afnemer

Kopieer de map `energieprijzen_core/` (inclusief `tariffs.schema.json`) en controleer `__version__`. Geen verplichte afhankelijkheden. Met `jsonschema` controleert de kern een tabel tegen het volledige schema; zonder (bijvoorbeeld in Home Assistant) alleen de basisstructuur. De volledige controle draait altijd in de CI hier, vóór publicatie. Draai in de eigen tests `check_vectors()` op de gepubliceerde testvectoren:

De tabel noemt in `min_core` de laagste kernversie die hem goed rekent. Een oudere kern weigert de tabel met `TableTooNew`; `choose_table(...).needs_core` is dan gezet, zodat de afnemer de gebruiker kan vragen bij te werken. Stabiele releases lezen `/v2/`, bèta's `/v2/next/`; zo krijgt een stabiele gebruiker geen `TableTooNew` voordat er een stabiele update is. Volgorde bij een nieuwe kern: eerst de kern in een stabiele afnemer-release, dan `data/consumers.json` bijwerken.

```python
from energieprijzen_core.vectors import check_vectors

assert check_vectors(testvectors, table) == []
```

```python
from energieprijzen_core.tariff_table import load_table
from energieprijzen_core.pricing import resolve_rates, price_points

table = load_table("tariffs.json")
rates = resolve_rates(table, "zonneplan", date.today(), user_values)
points = price_points(market_prices, rates)

# vast of variabel contract
from energieprijzen_core.fixed import FixedContract, fixed_rates, fixed_price_points, nl_offpeak

contract = FixedContract(supply=0.11, supply_offpeak=0.09, feed_in=0.05, feed_in_cost=0.02)
frates = fixed_rates(table, date.today(), contract)
fpoints = fixed_price_points(market_prices, frates, nl_offpeak)  # alleen de tijden tellen
```

## Bronnencontrole (onderhoud)

`scripts/check_sources.py` controleert de bronnen van de tabel. De workflow *Bronnencontrole* draait op de eerste drie dagen van elke maand (dan verschijnen de Belgische kaarten) en elke maandag, en is ook met de hand te starten.

- Elke bron-URL wordt opgehaald. Bij een PDF telt de uitgepakte inhoud (zonder metadata); bij een webpagina tellen de getallen met decimalen in de tekst. Het rapport noemt welke getallen erbij kwamen of verdwenen.
- Staat er een maand of jaar in de URL (`202612`, `12-2026`, `1226`, `122026`, `tarieven-2026`), dan probeert het script ook de URL van de volgende maand of het volgende jaar.
- Belgische leveranciers waarvan de nieuwste kaart van voor deze maand is, en Nederlandse die langer dan 90 dagen niet gecontroleerd zijn, staan onder "Mogelijk verouderd".
- De status (het vergelijkingspunt) staat op de tak `bronnen-status` en schuift elke run mee; `data/source_state.json` in main is alleen het startpunt. Alleen als iets aandacht vraagt (een PDF is anders, er staat een nieuwe kaart klaar, of een tabelbedrag dat eerst op een webpagina stond is verdwenen) opent of vult de workflow een issue met label `bronnen`. Andere verschillen op webpagina's, zoals actuele prijzen, staan alleen als "ter info" in het rapport.

Het script past nooit bedragen aan en raakt main niet aan. Bedragen komen alleen uit de eigen bron van de leverancier en gaan met de hand in een PR.

Lokaal: `python scripts/check_sources.py` (rapport op het scherm), met `--update` om de status bij te werken.

## Ontwikkelen

```bash
pip install -r requirements_test.txt
python -m pytest
```
