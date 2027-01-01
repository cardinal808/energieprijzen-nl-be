# Changelog

## Kern 0.25.0 en tabel 2027-01-01 (bedrag per klant)

Aanleiding: melding van Gratiz (NextEnergy, inkoopvergoeding 2,19 ct). NextEnergy schrijft: "Je inkoopvergoeding is afhankelijk van het moment waarop je klant bent geworden."

- Nieuw veld `per_customer` bij een bedrag (`x-downgrade: drop`): het bedrag verschilt per klant; `value` is het bedrag voor nieuwe klanten.
- `rates.per_customer` (NL en BE): de velden met die vlag, zolang de gebruiker ze niet zelf invult.
- Testvectoren hebben `per_customer`; `check_vectors` controleert het.
- NextEnergy: `markup_import` (beide perioden) en `markup_export` vanaf 2027 ("Terugleveringsprijs (= Beursprijs voor nieuwe contracten)"). Bedragen ongewijzigd (2,1 ct incl. btw; 0 vanaf 2027). Notities bijgewerkt (ook #49).
- Bij andere aanbieders niets gevonden dat zegt dat het bedrag per klant verschilt.
- `min_core` 0.25.0.

## Kern 0.24.0 en tabel 2026-12-31 (50% ook bij een negatieve marktprijs)

Aanleiding: melding over de releasenotes van ZEPHYR 2026.12.3b4. De formule 50% × (markt + opslag levering), excl. energiebelasting en btw, geldt ook als de marktprijs 0 of lager is. Losse kwartieren kunnen negatief zijn; alleen het gewogen maandgemiddelde niet.

- De ondergrens per kwartier of uur (`export_min_supply_ratio`, eigen werkwijze van de aanbieder) geldt nu ook bij een negatieve marktprijs. Hij kan dan zelf negatief zijn. Geldt ook voor `sell_battery`.
- Nieuw veld per periode `export_min_supply_skip_negative` (`rates.export_min_supply_skip_negative`): de aanbieder zegt dat een negatieve beursprijs een negatieve vergoeding in dat kwartier geeft. Zonneplan: `true` (eigen voorwaarden 2027). NextEnergy ("elk uur minstens 50%"): niet gezet, dus ook bij negatieve prijzen.
- De maandtoets (standaard) telde negatieve kwartieren al mee; die verandert niet.
- `data/consumers.json`: bèta 2026.12.3b4 met kern 0.23.0.
- `min_core` 0.24.0.

## Kern 0.23.0 en tabel 2026-12-30 (wettelijke 50% voor elk contract)

Aanleiding: melding van Fire71. De 50%-regel is wet (Energiewet art. 2.34, amendement Grinwis) en geldt van 1-1-2027 tot 1-1-2030 voor elk type contract, niet alleen voor Zonneplan en NextEnergy.

Kern:
- `countries.NL.export_supply_ratio_floor` (0,5 van 2027-01-01, `null` vanaf 2030-01-01) geldt voor elk NL-contract.
- Standaard per kalendermaand (`rates.export_month_supply_ratio`, in `export_month_correction`): gewogen gemiddelde bruto vergoeding van de teruggeleverde kWh ≥ 50% × gewogen gemiddelde van (markt + opslag levering). Met de maandregel geldt het hoogste van 0 en die 50%. Het rekenvoorbeeld van Tibber (Tibber Magazine 28-12-2026: gewone beursprijs per kwartier) past daarbij.
- Per kwartier of uur alleen bij aanbieders die die werkwijze zelf noemen (`export_min_supply_ratio` per periode: Zonneplan, NextEnergy); dan vervalt de maandtoets.
- Formule: 50% × (markt + opslag levering), niet 50% × markt + opslag.
- De toetsen gaan over de **bruto** vergoeding (markt + positieve opslag + bonus). Terugleverkosten (negatieve opslag) gaan er daarna af; netto kan negatief blijven. Voorheen trok de kern per kwartier het netto bedrag op. Bij Zonneplan en NextEnergy veranderde daardoor niets, want hun opslag is niet negatief.
- `sell_battery` per kwartier op dezelfde manier (alleen met eigen werkwijze).
- Vaste en variabele contracten: `feed_in` is minstens 50% van het leveringstarief van het kwartier; `feed_in_cost` gaat er daarna af (`FixedRates.export_min_supply_ratio`).
- `min_core` 0.23.0.

Publicatie:
- `/v2/next/` volgt nu `beta_core` uit `data/consumers.json` (met `beta_commit`), net als `/v2/` de stabiele kern volgt: downgraden en controleren met die kern. Een nieuwe kern breekt de build dus niet meer; de nieuwe velden komen in `next` zodra een bèta de kern heeft. Nu: bèta 2026.12.3b1 met kern 0.22.0, dus `next` laat `export_supply_ratio_floor` nog weg.

## Kern 0.22.0 en tabel 2026-12-29 (dubbele energiebelasting bij thuisbatterijen)

Aanleiding: het kabinet laat aanbieders vanaf 1-1-2027 de dubbele energiebelasting voorkomen op netstroom die een thuisbatterij opslaat en weer teruglevert (Kamerbrief 7-12-2026). Niet verplicht; elke aanbieder kiest zelf, met eigen voorwaarden.

Kern:
- Per aanbieder `battery_tax_relief` (gedateerd: `status`, `settlement`, `requires`, bron, `checked`, `note`), `x-downgrade: drop`.
- `rates.battery_tax_relief` (`True`/`False`/`None`), `battery_tax_relief_status`, `battery_tax_relief_requires`, `battery_tax_relief_settlement`; `user_values["battery_tax_relief"]` gaat voor.
- `sell_battery_grid(punt, rates)`: `sell_battery` + energiebelasting incl. btw als de aanbieder corrigeert.
- Testvectoren: `sell_battery_grid` in elk punt; gevallen EnergyZero (ja), Hegg (alleen met eigen aansturing: onbekend, en met bevestiging van de gebruiker), DELTA (nee).
- `min_core` 0.22.0. Het stabiele kanaal `/v2/` blijft op de kern van ZEPHYR stable en laat het veld weg.
- `data/consumers.json` noemt ook de bèta (2026.12.3b1, kern 0.22.0). De build faalt als `/v2/next/` een nieuwere kern vraagt dan de bèta heeft; `next/meta.json` noemt `beta_release`.

Tabel (eigen bronnen, gecontroleerd 29-12-2026):
- `yes` vanaf 1-1-2027: EnergyZero en SolarEdge Energie (batterij gekoppeld, per maand), Hegg Energy (Hegg Intelligence stuurt aan, per maand), Sunergy (SlimmeRik stuurt aan).
- `pending` vanaf 1-1-2027: Frank Energie (beide), NextEnergy (eigen aansturing, per contractjaar), Vattenfall (koppelen via de app, per jaar).
- `planned` zonder datum: Zonneplan (eigen batterij en contract), Essent (Slim Sturen), Budget Thuis (eigen Thuisbatterij), Tibber, Pure Energie.
- `no`: DELTA Energie (voorlopig geen oplossing).
- Overige aanbieders: niets op de eigen site gevonden; leeg (onbekend).

## Kern 0.21.0 en tabel 2026-12-29 (teruglevering 2027: maandregel, 50%, Zonnebonus Zonneplan)

Aanleiding: VERZOEK van ZEPHYR (issue #884), getoetst aan de eigen pagina's van Zonneplan (productvoorwaarden 2027 en Zonnebonus, bewerkt 30-11-2026), en uitgezocht voor alle Nederlandse dynamische contracten.

Kern:
- `countries.NL.export_month_floor` (wet) en `rates.export_month_floor`; functie `export_month_correction(points, kwh, rates)` voor de maandrekening.
- `export_min_supply_ratio` per periode en `rates.export_min_supply_ratio`: per kwartier minstens ratio × (markt + opslag levering) bij een marktprijs ≥ 0. Ook in `sell_battery`.
- `solar_bonus_markup` per periode en `rates.bonus_markup`: opslag teruglevering hoort bij de bonus (venster, jaargrens, batterij). De voorwaarde "basis > 0" geldt alleen voor het percentage.
- Testvectoren: `market_low`-gevallen (Zonneplan, ook boven de jaargrens; NextEnergy; Tibber) en `month_vectors` (Budget Thuis, Eneco, Zonneplan); `check_vectors` controleert ze.
- `min_core` 0.21.0.
- Nieuw: `energieprijzen_core.compat.downgrade(table, schema, target)` en `x-downgrade` (`drop`/`nullify`) in het schema.

Publicatie (twee kanalen):
- `/v2/` volgt de kern van de laatste stabiele ZEPHYR-release (`data/consumers.json`: 2026.12.2, kern 0.20.0), zodat stabiele gebruikers geen melding "werk ZEPHYR bij" krijgen zonder dat er een update is. Aanleiding: na #43 vroeg `/v2/` kern 0.20.0 terwijl 2026.12.1 (kern 0.19) de stabiele versie was.
- `/v2/next/`: de volledige tabel voor de nieuwste kern.
- De build controleert `/v2/` met de oudere kern uit git (schema en testvectoren); CI checkt de volledige geschiedenis uit.
- Stabiel bij kern 0.20.0: `export_month_floor`, `export_min_supply_ratio` en `solar_bonus_markup` vallen weg (gedrag zoals in 0.20). Zie `/v2/downgrade.json`.

Tabel:
- `countries.NL.export_month_floor` 0 vanaf 2027-01-01 (Energiewet art. 2.34 lid 7; ACM-besluit modelcontracten rn. 70).
- Zonneplan 2027: `solar_bonus_markup`, `export_min_supply_ratio` 0,5.
- NextEnergy 2027: `export_min_supply_ratio` 0,5 ("terugleveringstarief per uur minstens 50% van de kale leveringsprijs").
- Budget Thuis: `export_min` 0 per kwartier vervalt. Productvoorwaarden Dynamisch van 26-10-2026, art. 12.1: "gemiddeld gewogen over een periode van een maand niet negatief" — dat is de maandregel.
- Tibber 2027: verkoopvergoeding vervalt (Tibber Magazine 26-11-2026: "de huidige verkoopvergoeding vervalt"), `markup_export` 0.

Onderzoek andere aanbieders (eigen bronnen):
- Maandregel genoemd door Budget Thuis, Zonneplan, NextEnergy, Tibber en Innova; Eneco (maandgemiddelde marktprijs naar 0) en Essent (art. 47: maandgemiddelde kale leveringstarief negatief → vergoeding 0) noemen een vergelijkbare regel. De wet geldt voor alle kleine aansluitingen, dus de tabel zet hem op landniveau.
- 50% per kwartier of uur: alleen Zonneplan en NextEnergy zeggen hoe ze het toepassen. Essent rekent de 50% over een maandgemiddelde (art. 46-47); dat is niet gemodelleerd. Frank, Tibber, Innova en anderen noemen de 50% alleen als wettelijke regel, zonder rekenwijze; niet toegepast.

## Kern 0.20.0 en tabel 2026-12-29 (indicaties: eens of oneens)

Nieuwe regel (Bjorn, 29-12-2026): spreken vergelijkingssites elkaar tegen, dan geldt het bedrag van de meest recent bijgewerkte site als voorstel, en mag de gebruiker het aanpassen. Noemen alle sites hetzelfde, dan geldt de indicatie als vast. Een bedrag van de aanbieder zelf gaat nog steeds voor.

Kern:
- `indicative_agree` (verplicht bij een indicatie): alle sites hetzelfde of niet.
- `indicative_values` (verplicht): per site bron, bedrag en datum.
- `rates.estimated_open` (NL en BE): de indicaties waar de sites het oneens zijn. Testvectoren hebben `estimated_open`; `check_vectors` controleert het.
- `min_core` 0.20.0.

Tabel, eens (vast): Vandebron verkoop −1,36 ct, Greenchoice −2,24 ct, Oxxio −2,24 ct.
Tabel, oneens (voorstel, aanpasbaar): Powerpeers verkoop wordt −1,21 ct (Energievergelijk 17-12, meest recent; 1,00 ct bij drie andere sites, 1,21 = 1,00 met btw), plus:

| Aanbieder | Veld | Indicatie | Meest recent | Spreiding |
|---|---|---|---|---|
| Budget Thuis (2027) | inkoop | € 0,0179 incl. btw | Keuze.nl, 23-12 | Selectra € 0,0168 (1-12) |
| Vandebron | inkoop | € 0,0150 | Energievergelijk, 27-12 | Stroomstoringkaart € 0,02571 (21-12), Zonvolt € 0,020 (22-10) |
| Pure Energie | inkoop | € 0,0199 incl. btw | zonneplan.nl-overzicht, nov. | Salderingswijzer € 0,018 (sept.) |
| Pure Energie | verkoop | −1,99 ct | Energievergelijk, 17-12 | zonneplan.nl € 0,0145 (nov.), Keuze.nl 3,07 ct (juni) |
| Eneco | verkoop | −2,24 ct | Energievergelijk, 17-12 | Keuze.nl 2,92 ct (juni), zonneplan.nl € 0,0292 (nov.) |
| Mega | verkoop | −3,03 ct | Energievergelijk, 17-12 | Keuze.nl 2,50 ct (juni), zonneplan.nl € 0,0250 (nov.) |
| Noord Energie | verkoop | −1,815 ct | Zonnestroomcheck 1,8 ct (20-12) en Energievergelijk 1,815 ct (17-12) | Keuze.nl € 0,0194 (zomer) |

Niet ingevuld:
- Coolblue verkoop: Energievergelijk noemt −2,00 ct, maar Coolblue zegt zelf "geen terugleverkosten" en marktprijs + inkoopvergoeding. Het eigen bedrag gaat voor, dus geen indicatie.
- Maar één site: ENGIE inkoop (Selectra 1,90 ct), Innova inkoop (3,06 ct), Greenchoice inkoop (2,24 ct), Mega inkoop (2,50 ct), Samsam verkoop (kale marktprijs). Het schema eist twee bronnen voor een indicatie.
- Geen site: Qurrent, Energie VanOns, Groenpand, SolarEdge Energie, Groenestroom Lokaal; in België Ecofix, TotalEnergies-injectie, Mega en Servolt.

## Tabel 2026-12-28 (jaarwisseling 2027)

- **Energiebelasting 2027 definitief:** € 0,08802 per kWh excl. btw (was 0,0880 afgerond uit de fiscale sleuteltabel). De Eerste Kamer nam het pakket Belastingplan 2027 aan op 15 december 2026; bedrag uit 'Belangrijkste wijzigingen belastingen 2027' van het ministerie van Financiën (tabel 8). De tabel van de Belastingdienst noemt 2027 nog niet.
- **ANWB Energie per 1 januari 2027:** inkoopkosten € 0,017 per kWh voor aansluitingen met teruglevering (standaard) en € 0,015 zonder teruglevering (optie `zonder_teruglevering`). Teruglevering: marktprijs van dat moment, geen terugleverkosten. Nieuwe pagina-URL.
- **Hegg Energy:** het helpcenter met de tarieven per variant is gesloten. De verkoopvergoeding (€ 0,02242) blijft voorlopig staan; eigen pagina's noemen vanaf 2027 alleen "een terugleververgoeding ter hoogte van de beursprijs". Zie de notitie bij het bedrag.
- **Wase Wind 2027:** de tarievenpagina 2027 (vol dynamisch) als bron bij de injectie; de controle-uitkomst (7,8778 c€ bij 93,78 €/MWh) klopt met de tabel.
- Bronnencontrole 28-12: verder alleen actuele prijzen op de pagina's (ter info). Nog geen januarikaarten bij de Belgische leveranciers.

## Documentatie 2026-12-28 (eigen contract BE)

- README: hoe een gebruiker met een eigen Belgisch contract (vaste afnameprijs, injectie op Belpex) rekent met eigen bedragen: `factor` 0, `markup_import` = vaste prijs, plus `factor_export`/`markup_export` uit de injectieformule. Geen kernwijziging (werkt vanaf kern 0.13.0); tests in `tests/test_be_fixed_import.py`.
- Let op: de drager-leverancier mag zelf geen `export_min` hebben (die is geen gebruikerswaarde); de test controleert dat voor de vier dragers.

## Tabel 2026-12-24 (controle lege velden)

- TotalEnergies myDynamic: `certificates_kwh` 0. Voetnoot 0 op de eigen tariefkaart (december 2026) zegt dat de tariefformule de Bijdrage Groene Energie (1,57 c€/kWh) al bevat; apart optellen zou dubbel tellen.
- Verder niets nieuws: geen eigen bedragen gevonden bij de overige lege velden; nog geen tariefkaarten voor januari 2027 bij TotalEnergies, Ecofix en Mega (BE); Servolt nog steeds alleen in het voorstel. De vergelijkingssites spreken elkaar nog steeds tegen over de inkoopvergoeding van Budget Thuis (1,68 tegenover 1,79 ct).

## Kern 0.19.0 en tabel 2026-12-20 (indicaties en ondergrens teruglevering)

Kern:
- **Indicaties:** een tabelwaarde met `indicative: true` (en minstens twee `indicative_sources`) is een bedrag van vergelijkingssites, niet van de aanbieder. De kern rekent ermee en zet het veld in `rates.estimated` (NL en BE). Een eigen bedrag van de gebruiker vervangt het. Het schema eist `verified: false` en de bronnen. De testvectoren hebben per geval `estimated`; `check_vectors` controleert het.
- **Ondergrens teruglevering voor dynamische contracten:** `export_min` (bestond sinds 0.17.0 alleen voor BE variabel) werkt nu per kwartier in NL en BE dynamisch: markt + opslag teruglevering komt niet onder de grens. Staat in `rates.export_min`.
- `min_core` wordt 0.19.0: een oudere kern zou indicaties als gewone bedragen gebruiken en de ondergrens negeren.
- Bronnencontrole: indicaties worden niet gevolgd (vergelijkingssites zijn geen bron).

Tabel:
- Budget Thuis: `export_min` 0 (2026 en 2027). Productvoorwaarden Dynamisch (19 januari 2026), art. 12.1: "De terugleververgoeding mag vanaf 1 januari 2026 niet negatief zijn (in geval van een negatieve beursprijs)." Bron in `export_rule`.
- Indicaties voor de verkoopvergoeding (opslag teruglevering), alleen waar minstens twee vergelijkingssites hetzelfde bedrag noemen en geen gevonden site iets anders zegt:

| Aanbieder | Indicatie | Sites |
|---|---|---|
| Vandebron | −1,36 ct | Energievergelijk, Keuze.nl, Zonneplan-overzicht |
| Greenchoice | −2,24 ct | Energievergelijk, Keuze.nl, Zonneplan-overzicht |
| Oxxio | −2,24 ct | Keuze.nl (2×), Energievergelijk |
| Powerpeers | −1,00 ct | Keuze.nl, Stroomstoringkaart, Zonnesom (Energievergelijk: 1,21 ct = 1,00 met btw) |

- Niet ingevuld omdat de sites elkaar tegenspreken: Eneco (2,24 tegenover 2,92 ct), Pure Energie (1,45 / 1,99 / 3,07 ct), Mega (2,50 tegenover 3,03 ct), Noord Energie (1,94 tegenover 1,815 ct), Coolblue (0 tegenover 2,00 ct); inkoopvergoeding Budget Thuis (1,68 tegenover 1,79 ct), Vandebron (2,0 / 2,21 / 2,571 ct) en Pure Energie (1,80 tegenover 1,99 ct). Slechts één site: ENGIE en Innova (inkoop), Samsam (teruglevering).
- België: geen indicaties (de tariefkaarten zijn van de aanbieders zelf; ontbrekende velden blijven open).

## Kern 0.18.0 en tabel 2026-12-18 (btw over teruglevering)

Kern:
- `user_values["export_vat"]` (ja/nee): de gebruiker bepaalt of de aanbieder btw over teruglevering betaalt; gaat vóór de tabel.
- `rates.export_vat_known`: onwaar als tabel en gebruiker niets zeggen (de kern rekent dan zonder btw). Geen nieuw tabelveld; `min_core` blijft 0.17.0.

Tabel (alleen eigen bronnen; de bron staat in `export_rule`):
- **Zonneplan 2027: geen btw over teruglevering.** Hun pagina over de terugleververgoeding (bewerkt 27-10-2026) zegt dat je vanaf 2027 de 'kale' prijs krijgt, exclusief btw en energiebelasting. Tot nu toe stond `export_vat` op waar. De opslag vanaf 2027 is daarom 0,0165 (excl. btw, zoals op de Zonnebonus-pagina) in plaats van 0,02.
- Expliciet geen btw over teruglevering (2027): Eneco, Energiedirect, Greenchoice, Oxxio, Hegg Energy, Coolblue, easyEnergy (en DELTA, al zo).
- Bij de overige aanbieders zegt de eigen site niets: `export_vat_known` is onwaar.

## Tabel 2026-12-18 (teruglevering 2027, NL-ronde)

Alle Nederlandse aanbieders zonder bedrag voor teruglevering nagelopen op hun eigen site (23). Ingevuld waar de aanbieder zelf een bedrag of regel noemt:

| Aanbieder | Teruglevering (opslag op de marktprijs) | Bron |
|---|---|---|
| Energiedirect | 0 vanaf 1-1-2027 ("verkoopvergoeding € 0 per kWh") | pagina salderingsregeling 2027 |
| NextEnergy | 0 vanaf 1-1-2027 ("geen terugleverkosten"), plus Zonnebonus | nextenergy.nl/2027 |
| ENGIE | −1,9 ct (verkoopvergoeding) | pagina dynamisch met zonnepanelen |
| Frank Energie (uur en kwartier) | +1,82 ct (positieve vergoeding, geen terugleverkosten) | kennisbank |
| Hegg Energy | −2,242 ct (0 bij batterij- of V2G-sturing, nog geen optie in de tabel) | supportartikel tarieven |
| Sunergy | −2,242 ct; inkoopvergoeding 2,242 ct (btw niet vermeld, als excl. aangenomen) | pagina dynamische energie |
| Qurrent | 0 ("je krijgt de stroomprijs van dat moment") | pagina dynamisch |
| Innova Energie | 0 vanaf 1-1-2027 ("geen terugleverkosten" bij dynamisch) | kennisbank energierekening 2027 |

- Coolblue: geen bedrag, wel de regel vanaf 2027 (marktprijs + inkoopvergoeding); opmerking en bron bijgewerkt.
- Nog leeg (geen bedrag op de eigen site): Eneco, Oxxio, Greenchoice, Vandebron, Pure Energie, Powerpeers, Samsam, Mega, SolarEdge Energie, Groenestroom Lokaal, Noord Energie, Energie VanOns, Groenpand. Vaak alleen in het persoonlijke aanbod of de contractbevestiging.
## Kern 0.17.0 en tabel 2026-12-16 (variabele contracten in België)

`min_core` is nu 0.17.0.

Kern:
- Variabele Belgische contracten: `resolve_rates(..., country="BE", grid_area=..., contract="variable")`. Eén prijs per kWh per maand: `factor` × maandindex + `markup_import`; injectie `factor_export` × maandindex + `markup_export`, met ondergrens `export_min`. `PricePoint.market` is 0.
- Maandindexen in `countries.BE.indices` (`epex_rlp_month`, `epex_spp_month`), werkelijk of geschat (`estimate`). `be.index_value`; `rates.index_values` en `rates.index_estimate`.
- Nieuwe periodevelden `index_import`, `index_export`, `export_min`.
- Een aanbieder mag nu alleen een variabel contract hebben; de basiscontrole kijkt naar elk contract. Een dynamisch contract vragen bij zo'n aanbieder geeft `ValueMissing("contract:dynamic")`; `contract="variable"` in NL geeft een `ValueError`.
- Testvectoren: Ecopower Groene Burgerstroom (Fluvius West) op beide vectordagen, met `contract: "variable"`.

Tabel:
- Nieuw: Ecopower Groene Burgerstroom (meetregime 1). Tot en met december 2026: 50% × 0,17 euro + 50% × EPEX RLP; injectie 50% × 0,02 + 50% × (0,9 × EPEX SPP − 0,01), nooit negatief; GSC + WKK 1,492 c€. Vanaf 1-1-2027 (inschatting-tariefkaart december 2026): 0,5 × A + 10,2 c€ incl. GSC/WKK; injectie 0,3 × B + 0,5 c€. Controle: november (0,2039 en 0,1084 euro/kWh) en de schatting voor 2027 (18,32 en 4,55 c€) komen exact uit de tabel.
- Indexen: RLP en SPP van november 2026 (werkelijk) en de VNR-inschatting voor de komende 12 maanden (16,2402 en 13,5134 c€/kWh).
- Ecopower Dynamische Burgerstroom: bron is de nieuwere kaart 1-11 t/m 31-12-2026 (bedragen gelijk; abonnement 5 euro/maand).

## Kern 0.16.0 en tabel 2026-12-11 (V16: opties per aanbieder; Frank Slim Terugleveren)

`min_core` is nu 0.16.0.

Kern:
- Opties per periode (`options`, V16): `available_options(tabel, aanbieder, dag)` en `resolve_rates(..., options=[...])`. De velden van een aangezette optie vervangen die van de periode. Onbekende opties staan in `rates.options_unavailable`; `rates.options` noemt de toegepaste.
- `solar_bonus_vat`: btw bovenop de bonus (`sell_parts.bonus` is dan incl. btw).
- Testvectoren: Frank Energie met `options: ["slim_terugleveren"]` op beide vectordagen.

Tabel (Frank Energie, per uur en per kwartier):
- Optie `slim_terugleveren`: terugleverbonus ongeveer 15% van de marktprijs (productpagina; uitgekeerd uit het handelsresultaat, geen vast percentage), alleen overdag en bij positieve marktprijs, binnen en buiten de saldering, niet over teruglevering uit een thuisbatterij of andere terugleverende apparaten, tot 7.500 kWh per kalenderjaar, met btw over de bonus (gebruiksvoorwaarden Slim Terugleveren).

## Kern 0.15.0 en tabel 2026-12-11 (bonusregels Zonneplan en NextEnergy)

`min_core` is nu 0.15.0.

Kern:
- `solar_bonus_eur_year` (grens in euro's per telperiode) met `price_points(..., bonus_used_eur=..., contract_start=...)` en `bonus_cap_eur` (naar rato als het contractjaar al liep voordat de grens gold).
- `solar_bonus_battery_household: false`: geen bonus voor een huishouden met thuisbatterij; `price_points(..., has_battery=...)`.
- `solar_bonus_since`: begin van de bonusregeling als dat niet de periodestart is (`null` = onbekend, vóór de tabel). `bonus_count_from` kapt daar af.
- De bonus telt als de basis positief is. Bij `market_plus_markup` is dat marktprijs + opslag (Zonneplan: "marktprijs + € 0,02 positief"); voorheen moest de marktprijs zelf positief zijn.
- Testvectoren: NextEnergy op 5-1-2027 met `has_battery` false/true en `bonus_used_eur` 75 (`bonus_args`).

Tabel:
- Zonneplan (beide perioden): jaargrens 7.500 kWh per kalenderjaar. De pagina sluit alleen de Zonneplan-thuisbatterij uit; over een batterij van een ander merk staat er niets, dus `solar_bonus_battery` blijft open (opmerking in de tabel).
- NextEnergy: Zonnebonus 50% op de beursprijs, 06:00–22:00 (vaste uren, elke maand), alleen bij een positieve beursprijs, per contractjaar. Tot 1-1-2027 maximaal 6.000 kWh; vanaf 1-1-2027 maximaal € 75 per contractjaar (naar rato). Een huishouden met (plug-in)thuisbatterij krijgt geen Zonnebonus. Bronnen: productpagina Zonnebonus en de Aanvullende Voorwaarden per Energieproduct (30-11-2026), art. 10. Het percentage en het maximum kunnen per contractbevestiging verschillen.

## Onderhoud 2026-12-11 (bronnencontrole: minder ruis)

Naar aanleiding van issue #30 (run van 7 december): vier "wijzigingen" waren ruis en de nieuwe kaart van Wase Wind stond al in de tabel.

- Webpagina's vragen alleen nog aandacht als een tabelbedrag dat eerst op de pagina stond (ook als cent of zonder minteken) er niet meer staat. Andere verschillen (actuele prijzen bij Tibber, voorbeeldprijzen bij Essent en Energiedirect, het aantal reviews bij Frank) staan als "ter info" in het rapport.
- Een kandidaat voor de volgende kaart die al als bron in de tabel staat, wordt niet meer gemeld.
- De status staat op de eigen tak `bronnen-status` en schuift elke run mee, zodat dezelfde verschillen niet elke week terugkomen. Geen takken per datum meer; `data/source_state.json` in main is het startpunt (bijgewerkt naar 7 december).
- Een issue alleen als iets aandacht vraagt.

Controle van #30: Essent en Energiedirect tonen nieuwe voorbeeldprijzen die precies de opslagen uit de tabel bevatten (verschil 0,00478 = 0,02528 − 0,0205); de opslag van Tibber (0,0180) staat nog op de pagina. Geen tabelwijziging.

## Kern 0.14.0 en tabel 2026-12-11 (ZonneBonus Budget Thuis)

Aanleiding: feedback van een gebruiker over de ZonneBonus van Budget Thuis (actievoorwaarden 20 oktober 2026). `min_core` is nu 0.14.0.

Kern:
- Nieuw tijdvak `solar_bonus_window: "monthly_hours"` met `solar_bonus_hours` (12 × [van, tot), Nederlandse tijd). De kern bepaalt zelf of een kwartier in het tijdvak valt (`in_bonus_hours`); een daglicht-functie is dan niet nodig.
- Jaargrens: `solar_bonus_kwh_year` (eenheid `kWh/year`) en `solar_bonus_year` (`delivery_year` of `calendar_year`). `price_points(..., bonus_used_kwh=...)`: vanaf de grens geen bonus. `bonus_count_from(rates, dag, contractstart)` geeft de dag vanaf waar de afnemer telt (leveringsjaar, niet vóór de start van de bonus).
- Batterij: `solar_bonus_battery: false` en `sell_battery(punt, rates)`, de terugleverprijs zonder bonus.
- `SupplierRates` heeft nieuwe velden met standaardwaarden (`bonus_hours`, `bonus_kwh_year`, `bonus_year`, `bonus_from`, `bonus_battery`); bestaande aanroepen blijven werken.
- Testvectoren: `sell_battery` per kwartier en een vector met de jaargrens bereikt (`bonus_used_kwh`). `check_vectors` slaat `sell_battery` over in oudere vectordocumenten.

Tabel (Budget Thuis, periode vanaf 2027-01-01):
- Bron is nu de pdf met de actievoorwaarden.
- Tijdvak per maand in plaats van zonsopkomst–zonsondergang: jan 09–17, feb 08–18, mrt 07–19, apr 07–21, mei 06–21, jun 05–22, jul 06–22, aug 06–21, sep 07–20, okt 08–19, nov 08–17, dec 09–17.
- Jaargrens 5.000 kWh per leveringsjaar; geen bonus op teruglevering uit een thuisbatterij.
- 30%, maximaal € 0,06 per kWh (beursprijs tot € 0,20) en geen bonus bij een prijs van nul of lager waren er al.

## Tabel 2026-12-06 (bronnencontrole: eerste ronde)

Naar aanleiding van issue #28, de eerste run van de bronnencontrole.

- Wase Wind: nieuwe periode vanaf 2027-01-01 uit de eigen tariefkaart Vol Dynamisch particulier 2027 (WW-DY-HH-2700): 0,106 × Belpex + 0,69 c€/kWh incl. btw (= 1,0 × Belpex + 0,651 c€ excl.), injectie 0,1 × Belpex − 1,5 c€, certificaten 1,13 + 0,33 c€ incl. btw, abonnement 65 €/jaar. De schatting op de kaart (19,7733 en 7,8778 c€) volgt exact uit de tabel (test).
- Luminus: de pagina met prijzen en voorwaarden geeft 404. Bron is nu het vaste adres van de actuele kaart Dynamic Online Vlaanderen (december 2026, zelfde bedragen).
- Zonneplan: bron van de terugleveropslag gaf 404; nu de Zonnebonus-pagina (0,0165 € excl. btw = 0,02 incl.). Opmerking toegevoegd dat de opslag vanaf 2027 onder de Zonnebonus-voorwaarden valt; dat is niet gemodelleerd.
- `data/source_state.json`: de basis van de eerste run (tak `bronnen/2026-12-06`).

## Onderhoud 2026-12-06 (P6, reparatie)

- Bronnencontrole: de eerste run zag het nieuwe statusbestand niet als wijziging (`git diff` negeert nieuwe bestanden), waardoor er geen tak en geen issue kwam. Nu met `git status`. Het rapport staat voortaan ook in het log van de run.

## Onderhoud 2026-12-06 (P6: bronnencontrole)

Geen wijziging in kern of tabel.

- Nieuw: `scripts/check_sources.py`. Haalt alle bron-URL's uit de tabel op, vergelijkt een vingerafdruk met `data/source_state.json`, probeert de URL van de volgende maandkaart en meldt verouderde leveranciers. Past nooit bedragen aan.
- Nieuwe workflow *Bronnencontrole*: dag 1 t/m 3 van de maand en elke maandag, of met de hand. Bij een wijziging komt de status op tak `bronnen/<datum>` en volgt een issue (label `bronnen`). Er wordt niets gemerged.
- De eerste run legt de basis vast: alle bronnen staan dan als "nieuw" in het issue.
- Workflows: acties naar versies op Node 24 (checkout v6, setup-python v6, configure-pages v6, upload-pages-artifact v5, deploy-pages v5); weg met de waarschuwing over Node 20.

## Tabel 2026-12-06 (P5b-2, deel 3: overige Belgische leveranciers)

Alleen data; kern 0.13.0. Eigen tariefkaarten december 2026 (Wase Wind: tarief 2026), Vlaanderen, kwartier, `verified: false`.

| Leverancier | Afname (excl. btw) | Injectie | Certificaten | Vast |
|---|---|---|---|---|
| Ebem Groen Dyn@mic | 1,08 × Belpex + 1,625 c€ | 0,925 × Belpex − 1,10 c€ | 1,520 c€ excl. | 66,04 €/jaar excl. |
| Ecofix Motion | 1,00 × Belpex + 1,102 c€ | 0,884 × Belpex − 0,5 c€ | – | 60 €/jaar |
| Ecofix Motion Online | 1,01 × Belpex + 0,74 c€ | 0,884 × Belpex − 0,5 c€ | – | 10 €/jaar |
| Energy Knights Agilior Online | 1,03 × Belpex + 0,7 c€ | 1,0 × Belpex − 1,2 c€ | 1,52 c€ incl. | 25 €/jaar |
| EnergyVision Dynamisch | 1,05 × Belpex + 1,5 c€ | 1,0 × Belpex − 1,5 c€ | 1,554 c€ incl. | 50 €/jaar |
| Evident Energie | 1,0 × Belpex + 2,2 c€ | 1,0 × Belpex − 2,0 c€ | 1,601 c€ incl. | 120 €/jaar |
| Power2You | 1,0 × Belpex + 1,2 c€ | 1,0 × Belpex − 1,5 c€ | 1,601 c€ incl. | 60 €/jaar |
| Smappee Smiles Smart | 1,0 × Belpex + 1,2 c€ | 1,0 × Belpex − 1,7 c€ | 1,601 c€ incl. | 60 €/jaar |
| Smappee Smiles Sunplus | 1,0 × Belpex + 1,0 c€ | 1,0 × Belpex − 1,5 c€ | 1,601 c€ incl. | 60 €/jaar |
| Trevion Dynamisch | 1,07 × Belpex + 1,3 c€ | 0,86 × Belpex − 0,5 c€ | 1,611 c€ incl. | 39 €/jaar |
| Wase Wind Vol dynamisch | 1,0 × Belpex + 1,5 c€ | 1,0 × Belpex − 1,5 c€ | 1,4575 c€ incl. | 65 €/jaar |
| Servolt | factor 1,0; opslag alleen in persoonlijk voorstel | – | – | – |

- Controle: bij Ebem, Ecofix (beide), Energy Knights, Trevion en Wase Wind volgt de geschatte energieprijs op de kaart exact uit de tabelwaarden (nieuwe test).
- Ecofix: kaarten hebben geen veldlabels; de certificaten (1,60/3,05 zonder label) zijn niet ingevuld.
- Alle bedragen "incl. btw" zijn vaste vergoedingen en certificaten; de kern rekent om.

## Tabel 2026-12-06 (P5b-2, deel 2: populaire leveranciers en leveranciers met bron)

Alleen data; kern blijft 0.13.0, `min_core` 0.13.0. Eigen tariefkaarten december 2026 (Ecopower: kaart vanaf 1-8-2026), Vlaanderen, `verified: false`.

| Leverancier | Afname (excl. btw) | Injectie | Certificaten | Vast | Resolutie |
|---|---|---|---|---|---|
| ENGIE | 1,039 × Belpex + 0,7134 c€ | 1,000 × Belpex − 1,3135 c€ | 1,582 c€ incl. | 100,70 €/jaar incl. | 15 |
| Luminus | 1,019 × Belpex + 3,4208 c€ | 1,019 × Belpex − 1,2737 c€ | 0 (in de prijs) | 75 €/jaar incl. | 60 |
| Mega | null (geen formule op de kaart) | 1,0 × Belpex − 1,2 c€ | 1,554 c€ incl. | 85 €/jaar incl. | 60 |
| Frank Energie | 1,068 × Belpex + 1,5 c€ | 1,0 × Belpex − 1,15 c€ | 1,537 c€ incl. | 2,92 €/maand incl. | 60 |
| Bolt | 1,168 × Belpex + 1,69 c€ | 0,94 × Belpex − 1,133 c€ | 1,56 c€ incl. | 8,99 €/maand incl. | 15 |
| Ecopower | 1,02 × Belpex + 0,4 c€ | 0,98 × Belpex − 1,5 c€ | 1,492 c€ excl. | 5 €/maand excl. | 15 |
| OCTA+ Dynamic | 1,094 × Epex + 0,552 c€ | 0,922 × Epex − 1,309 c€ | 1,596 c€ incl. | 65 €/jaar incl. | 15 |
| OCTA+ ECODYNAMIC | 1,094 × Epex + 1,252 c€ | 0,922 × Epex − 1,309 c€ | 1,596 c€ incl. | 150 €/jaar incl. | 15 |

- Controle: de geschatte energieprijs op de kaarten van ENGIE (18,642 c€), Luminus (21,16 c€) en Frank (20,6825 c€) volgt exact uit de tabelwaarden (nieuwe test).
- Mega vermeldt dat de injectieprijzen "te verhogen zijn met btw"; de kern rekent injectie in België btw-vrij. Staat in de `note`.

## 0.13.0 en tabel 2026-12-06 (P5b-2, deel 1: certificaten en eerste leveranciers)

- **Nieuw veld `certificates_kwh`** per periode: de bijdrage groene stroom en WKK die Vlaamse leveranciers per kWh afname rekenen. Die zit in `buy` (in `buy_parts.levies`). Kern 0.12 rekende die niet mee: de afnameprijs viel ongeveer 1,5 c€/kWh te laag uit. Onbekend = 0 en het veld staat in `missing`, zodat de afnemer om de waarde kan vragen. Eigen waarde excl. btw. `min_core` 0.13.0.
- **Eneco BE:** certificaten 1,51 c€/kWh incl. btw (eigen kaart december 2026).
- **Energie.be** (dynamisch online, december 2026, eigen kaart): 1,02 × Belpex + 0,34 c€, injectie 1,01 × Belpex − 0,98 c€, certificaten 1,17 + 0,39 c€ incl. btw, vaste vergoeding 15 €/jaar incl. btw; kwartier.
- **TotalEnergies myDynamic** (december 2026, eigen kaart): 1,024 × Belpex + 3,5 c€ excl. btw, vaste vergoeding 90 €/jaar incl. btw; per uur. Injectie en certificaten niet op de kaart gevonden (`null`).
- Controle: de kaart van TotalEnergies toont voor Fluvius West incl. btw 6,70 c€/kWh netwerk, 60,53 €/kW/jaar capaciteit en 4,47 c€/kWh federale bijdrage; de tabel geeft exact dezelfde bedragen (nieuwe test).

## 0.12.0 (P5b-1: België rekenen, Vlaanderen)

- **Rekenregels BE** in de nieuwe module `be`: `resolve_rates(..., country="BE", grid_area=...)` geeft `BeRates`; `price_points` en `sell_in_saldo` werken ermee. `buy = (factor × belpex + markup_import + netwerk + heffingen) × 1,06`, `sell = factor_export × belpex + markup_export` (btw-vrij), geen saldering.
- **Tabel:**
  - `countries.BE.vat`: 6% (residentieel, sinds 1-4-2023).
  - `countries.BE.levies`: federale heffingen per kWh, excl. btw. 0,04941 (2026, energiebijdrage + bijzondere accijns), 0,046 vanaf 1-8-2026 (energiebijdrage opgenomen in de accijns), 0,0422 vanaf 1-11-2026, 0,0392 vanaf 1-1-2027 en 0,0362 vanaf 1-1-2028 (wet energienorm, BS 30-10-2026).
  - `network_tariffs` per Fluvius-gebied voor 2026 en 2027 (kWh-tarief, ODV, toeslagen, databeheer), uit dezelfde tarieflijsten als het capaciteitstarief.
  - `factor_export` per periode; Eneco BE 1,00.
- **Hulpfuncties:** `be.capacity_tariff`, `be.average_month_peak` (2,5 kW per maand, gemiddelde over de laatste 12 bekende maanden) en `be.MARKET_ZONE`.
- **Testvectoren:** blok `be_vectors` (Eneco BE in Fluvius West en Antwerpen, ENGIE met eigen waarden), gecontroleerd door `check_vectors`.
- **`min_core` 0.12.0:** een oudere kern weigert de tabel met de melding uit 0.10.0. Schema: nieuwe velden met `x-since: 0.12.0` en eenheid `EUR/year`.
- Niet opgenomen: de Vlaamse bijdrage energiefonds (residentieel € 0 per maand sinds 2023) en het maximumtarief voor netkosten (geldt alleen bij zeer laag verbruik, niet per kwartier te rekenen).

## 0.11.0 en tabel 2026-12-05 (P5a: België in de tabel)

Voor het paneel *Tarieven* in ZEPHYR (land, gewest, netgebied). Het formaat blijft 2, `min_core` blijft 0.8.0: er komen geen nieuwe velden bij.

- **Netgebieden Vlaanderen** onder `countries.BE.regions.VL.grid_areas`: de acht Fluvius-gebieden (Antwerpen, Halle-Vilvoorde, Imewo, Kempen, Limburg, Midden-Vlaanderen, West, Zenne-Dijle), elk met `capacity_tariff` voor 2026 en 2027. Bron: de tarieflijsten periodieke distributienettarieven van de Vlaamse Nutsregulator, rubriek 1.2 *Gemiddelde maandpiek*, excl. btw. `min_kw` 2,5 (de minimale bijdrage in de lijst is precies 2,5 kW × het tarief; een test controleert dat per gebied en jaar). Wallonië en Brussel volgen later.
- **23 Belgische leveranciers** met een dynamisch contract (`country: "BE"`), uit de inventarisatie van 5-12-2026. Sleutels botsen niet met NL (`eneco_be`, `engie_be`, `mega_be`, `frank_energie_be`). Merken van Energy Together (Power2You, Smappee Smiles, Servolt, Evident) hebben `parent: "energy_together"`.
  - Alleen Eneco (Zon & Wind Dynamisch) heeft al waarden, uit de eigen tariefkaart van december 2026: `factor` 1,02, `markup_import` 0,01027 excl. btw, `markup_export` −0,013 (injectie, factor 1,00), `fixed_per_day` 100 €/jaar incl. btw.
  - Bij de andere staan `factor`, `markup_import`, `markup_export` en `fixed_per_day` op `null`: de cijfers van vergelijkers tellen niet als bron.
- **Kern 0.11.0:** `resolve_rates` geeft `WrongCountry` (nieuw, in `tariff_table`) als het land van de leverancier niet het gevraagde land is. Een BE-leverancier wordt zo nooit met de NL-regels doorgerekend. De BE-rekenregels (a × Belpex + b, heffingen per gewest) komen in P5b.

## Tabel 2026-12-02 (Frank Energie per uur of per kwartier)

Alleen data; de kern blijft 0.10.0 en `min_core` 0.8.0.

- Bij Frank Energie kiest de klant zelf tussen uur- en kwartierprijzen (per maand te wisselen); uur is de standaard. Frank staat daarom twee keer in de lijst:
  - `frank_energie`: nu "Frank Energie (per uur)", `resolution_minutes` 60. Wie hem al gekozen had, houdt de standaard van Frank.
  - `frank_energie_kwartier` (nieuw): "Frank Energie (per kwartier)", `resolution_minutes` 15, verder hetzelfde contract.
- Nieuwe test: varianten van dezelfde aanbieder (`RESOLUTION_VARIANTS`) moeten gelijke bedragen hebben en mogen alleen in resolutie en notes verschillen. Een vergeten regel geeft een rode build.
- Testvectoren krijgen vanzelf een vector voor `frank_energie_kwartier`.

## 0.10.0 (compatibiliteit met oudere kernen)

- Nieuw veld `min_core` in de tabel: de laagste kernversie die de tabel goed rekent (nu 0.8.0, door `solar_bonus_max`). Velden in het schema die later zijn bijgekomen, dragen `x-since`; een test in CI dwingt af dat `min_core` minstens de hoogste `x-since` van de gebruikte velden is.
- Een kern die te oud is, weigert de tabel met een duidelijke melding vóór de schemacontrole: `TableTooNew` (subklasse van `TableInvalid`), `core_supports()`, `required_core()`. `choose_table` geeft dan `needs_core` terug, zodat de afnemer de gebruiker kan vragen bij te werken; hij valt intussen terug op de laatste goede of de meegeleverde tabel.
- Let op: kernen vóór 0.10.0 kennen `min_core` niet. Met `jsonschema` weigeren ze de tabel (onbekend veld); zonder rekenen ze, maar missen `solar_bonus_max` (Budget Thuis vanaf 2027). Afnemers moeten dus naar 0.10.0. Vanaf 0.10.0 breekt een nieuw veld een oudere kern niet meer stil.

## 0.9.0 (V18, vast of variabel contract)

- Nieuw module `fixed`: een vast of variabel contract als catch-all. De gebruiker vult zelf in (alles per kWh excl. btw): `supply`, optioneel `supply_offpeak`, `feed_in` en `feed_in_cost`. Energiebelasting, btw en saldering komen uit de tabel.
- `fixed_rates`, `fixed_price_points` (met `offpeak`-functie; `nl_offpeak` als standaardregel), `fixed_sell_in_saldo`. Uitvoer in dezelfde `PricePoint`-vorm, met `market` 0.
- Ontbrekende `feed_in`: alleen `sell` is leeg (zoals V17), `missing = ("feed_in",)`.
- Testvectoren: nieuw blok `fixed_vectors` (contract 0,10 / dal 0,08 / vergoeding 0,05 / kosten 0,02) plus de dalregel; `check_vectors` controleert ze mee. Het formaat van het bestand blijft 1 (alleen een toevoeging).
- `pricing.country_rates` (btw, energiebelasting, saldering voor een dag) apart beschikbaar. De tabel zelf verandert niet.

## Tabel 2026-12-01 (P3c, kleinere aanbieders)

Alleen data; de kern blijft 0.8.0.

- Energiek: inkoopvergoeding 0,0149 excl. btw, beursprijs-afslag bij teruglevering 0,0149; kwartier.
- Noord Energie: inkoopvergoeding 0,016 excl. btw (tarievenblad Dynamisch 12/2026), teruglevering `null`; kwartier.
- SamenOm: inkoopvergoeding levering 0,025 incl. btw (0,13585 incl. btw en EB), teruglevering 0,025; kwartier.
- Innova Energie (uur), Energie VanOns (via EnergyZero, uur), Mega (kwartier), GroenPand (tarieven alleen in klantenportaal): bedragen niet gepubliceerd (`null`).
- Niet opgenomen: NieuweStroom (zakelijk; consumenten via easyEnergy), Balans (contract alleen bij de eigen thuisbatterij, geen openbaar tarief), Quatt en Tinq (geen eigen dynamisch contract gevonden), HalloStroom (vervallen).

## Tabel 2026-12-01 (P3c, EnergyZero-familie)

Alleen data; de kern blijft 0.8.0. Merken die via EnergyZero leveren (`parent: energyzero`):

- SamSam: inkoopvergoeding 0,021118 incl. btw (eigen pagina); uur.
- Hegg Energy: inkoopvergoeding 0,022 excl. btw (eigen pagina; met Hegg Intelligence 0,017, optie zie V16); kwartier.
- Sunergy, SolarEdge Energie, GroeneStroomLokaal: geen eenduidig eigen bedrag (`null`). Sunergy levert ook via OpenSource Energie; de site van GroeneStroomLokaal was niet bereikbaar.

## 0.8.0 (P3, grote leveranciers)

- Nieuw optioneel veld `solar_bonus_max` (EUR/kWh): maximum voor de bonus per kWh.
- Twaalf aanbieders met een dynamisch contract toegevoegd, alleen met eigen bronnen (anders `null`):
  - Vattenfall: inkoopvergoeding 0,015 incl. btw (tariefopbouw), verkoopvergoeding 0; uur.
  - Powerpeers (Vattenfall): inkoopvergoeding 0,01 incl. btw (bevestigd met de prijswidget); kwartier.
  - Eneco en Oxxio (Eneco): inkoopvergoeding 0,01898 excl. btw, afgeleid uit de getoonde all-in uurprijzen (beide gelijk); uur.
  - Essent: inkoopvergoeding 0,02528 incl. btw en verkoopvergoeding 0,02089 (tariefopbouw); uur.
  - Budget Thuis: teruglevering tegen beursprijs; vanaf 1-1-2027 ZonneBonus 30% overdag, max. € 0,06 per kWh; uur.
  - Greenchoice Dynamisch (geleverd door EnergyZero), Qurrent, Vandebron, Pure Energie, Coolblue Energie, ENGIE: bedragen niet gepubliceerd (`null`), wel resolutie en regels in de notes.

## 0.7.0 (verzoeken uit de reactie op P4)

- `jsonschema` is optioneel. Zonder het pakket draaien `validate`, `validation_errors`, `load_table` en `choose_table` alleen basiscontroles (`format` 2, `countries.NL`, elke aanbieder heeft `contracts.dynamic.periods`); `schema=True/False` dwingt een keuze af. De publicatie gebruikt altijd het volledige schema.
- **Breuk:** alle eigen waarden van de gebruiker (`markup_import`, `markup_export`, `markup_export_in_saldo`) zijn **excl. btw**. Voorheen waren `markup_import` en `markup_export_in_saldo` incl. btw.
- `markup_export` is excl. btw. Met `export_vat` geldt `sell = (markt + opslag) × (1 + btw) + bonus`; een tabelwaarde incl. btw wordt dan omgerekend. Zonder btw over teruglevering verandert er niets. De uitkomsten voor de huidige tabel zijn gelijk; bij Zonneplan 2027 is `sell_parts.markup` nu het bedrag excl. btw en zit de btw in `sell_parts.vat`.
- Testvectoren: `user_values` excl. btw (`markup_import` 0,02, `markup_export_in_saldo` −0,018).

## 0.6.0 (V17)

- Een ontbrekende `markup_export` (`null` en geen eigen waarde) blokkeert niet meer de hele berekening. `buy` en `sell_in_saldo` worden gewoon berekend; `sell` en `sell_parts` zijn `None` en `SupplierRates.missing` bevat `"markup_export"`, zodat de afnemer een melding kan tonen. Een ontbrekende `markup_import` geeft nog steeds `ValueMissing`.
- Bij een bonus over markt + opslag teruglevering is ook `sell_in_saldo` `None` als die opslag ontbreekt.
- Testvectoren: NextEnergy, Energiedirect en Frank Energie hebben nu `sell: null` en geen eigen waarden meer.

## Tabel 2026-11-30 (P3, deel 2)

- NextEnergy: `markup_import` 0,021 incl. btw, uit de eigen pagina Dynamische energie. `markup_export` blijft `null`: de verkoopvergoeding staat volgens de voorwaarden alleen in de contractbevestiging.
- easyEnergy: `markup_import` 0,02178 incl. btw en `markup_export` 0 (geen extra kosten voor teruglevering), uit de eigen pagina Onze tarieven.
- Frank Energie: `markup_import` 0,015 excl. btw (0,01815 incl.), afgeleid uit de markt- en all-in-prijzen op frankenergie.nl; klopt voor elk uur van 29-11 t/m 1-12-2026. `markup_export` blijft `null`.
- Tibber: `markup_import` 0,018 incl. btw, `markup_export` −0,018 en `markup_export_in_saldo` 0, uit de FAQ op tibber.com/nl/stroomprijs (verkoopvergoeding 0,0180, even hoog als de inkoopvergoeding).
- Energiedirect: `markup_import` 0,0205 incl. btw uit de tariefopbouw op de eigen pagina; `resolution_minutes` 60 (gemiddelde van vier kwartierprijzen). De verkoopvergoeding wordt niet gepubliceerd: `markup_export` blijft `null`.

## 0.5.0 (P3, rekenregels na de reactie van ZEPHYR)

- R1: nieuw veld `solar_bonus_window` (`"daylight"` of `null`). `price_points()` krijgt een `daylight`-functie van de afnemer; bij een venster zonder daglichtinformatie volgt een fout. Zonneplan staat op `"daylight"`.
- R2: `sell_in_saldo = (markt + markup_export_in_saldo + energiebelasting) × (1 + btw) + bonus`. Nieuw veld `markup_export_in_saldo`, standaard de opslag afname; een eigen waarde van de gebruiker (incl. btw) gaat voor.
- R3: geen bonus meer in `buy` en `buy_parts`.
- R5: `export_vat` geldt alleen voor `sell` buiten de saldering (vastgelegd in de documentatie).
- Testvectoren: per kwartier een veld `daylight` (vaste regel 08:00–17:00 lokale tijd, staat in het document) en een extra vector met een ongelijke opslag binnen de saldering.

## Tabel 2026-11-30 (P3, deel 1)

Alleen data; de kern blijft 0.4.0.

- DELTA Energie: inkoopvergoeding 0,012548 incl. btw en teruglevering tegen beursprijs (`markup_export` 0, `export_vat` false), uit de consumentenfolder van 23-4-2026.
- EnergyZero: `markup_export` −0,02242 buiten saldering, uit de eigen supportpagina.
- Nog `null` (geen bedrag op de eigen site gevonden): NextEnergy, easyEnergy, Energiedirect, Tibber, Frank Energie.

## 0.4.0 (P2b)

- Publicatie naar GitHub Pages onder `/v2/`: `tariffs.json`, `tariffs.schema.json`, `meta.json` (datum, versie, commit, sha256) en `testvectors.json`. De workflow publiceert alleen als de tests slagen en de tabel het schema haalt.
- `energieprijzen_core/vectors.py`: testvectoren bouwen en controleren (`check_vectors`). Twee vaste dagen (1-12-2026 met saldering, 5-1-2027 zonder), per NL-aanbieder en voor een eigen aanbieder; bij `null`-waarden staan de gebruikte eigen bedragen in de vector.
- `scripts/build_site.py`: bouwt de site lokaal of in CI.

## 0.3.0 (P2c)

Nieuwe opzet (opdracht v3): één centrale tarieventabel die ZEPHYR uitleest, geen integratie per gebruiker.

- HA-integratie verwijderd: config flow, sensoren, coordinator, service, manifest, vertalingen, HACS-metadata en de bijbehorende tests en CI-jobs.
- `core/` is nu het losse pakket `energieprijzen_core/` (met `__version__` en het schema), bedoeld om te kopiëren in afnemers.
- De tabel staat in `data/tariffs.json`.
- `load_bundled()` vervangen door `load_table(path)`; `choose_table()` vraagt nu altijd de meegeleverde tabel van de afnemer.
- `MarketPrice` verhuisd naar `contract.py`. De ENTSO-E-parser blijft voor een eventuele variant B, maar wordt niet gebruikt.

## 0.2.0 (P2a)

- Marktprijs uit ENTSO-E (day-ahead, A44): API-sleutel in de config flow, controle met één verzoek, reauth als de sleutel niet meer werkt. Parser voor kwartier- en uurprijzen en voor ontbrekende posities (A03).
- NL-berekening (`core/pricing.py`): `buy = (markt + opslag + energiebelasting) × (1 + btw)`; `sell` volgens de regel buiten saldering, met optionele bonus en btw over teruglevering per aanbieder. Uuraanbieders krijgen het uurgemiddelde over vier gelijke kwartieren.
- Twee sensoren per aanbieder: afnameprijs en terugleverprijs (€/kWh), met de attributen van schema 1. Per kwartier ook `sell_in_saldo`: wat teruglevering binnen het saldo oplevert (tot 1-1-2027).
- Service `energieprijzen_nl_be.get_prices` geeft de prijzen voor een periode terug.
- Tarieventabel gevuld met NL (btw, energiebelasting 2026 en 2027) en de kern van 9 dynamische aanbieders. Alleen bedragen van de site van de aanbieder zelf; onbekend = `null`, die vult de gebruiker in.
- Tabel: nieuwe velden `solar_bonus_base` en `export_vat`.

## 0.1.0 (P1)

- Skeleton van de integratie `energieprijzen_nl_be`: manifest, config flow en options flow. Nog geen sensoren (die komen in P2).
- Contract schema 1 (`core/contract.py`): prijs per kwartier met `buy_parts` en `sell_parts`, attributen voor de afname- en de terugleversensor, lijst met attributen buiten de recorder.
- Tarieventabel format 2 met JSON Schema (`data/tariffs.schema.json`) en lader (`core/tariff_table.py`): controle tegen het schema, terugval op de laatste goede tabel en op de tabel uit de release.
- Onbekende waarden mogen `null` zijn in de tabel. De config flow vraagt de gebruiker die bedragen in te vullen. Een eigen bedrag gaat altijd vóór de tabel en is later aan te passen via de opties.
- Tests voor de vaste gevallen uit de opdracht: som van de onderdelen, teken van `sell`, NL-formule met negatieve marktprijs, `source_incl_vat`, `tariff_checked`/`tariff_verified`, zomertijd (92/100 kwartieren), uurprijzen naar vier kwartieren, ongeldige tabel niet gebruiken.
- Tests voor de config flow en de options flow in Home Assistant (eigen aanbieder, verplicht veld bij `null`, dubbele aanbieder, eigen bedragen wijzigen).
- CI: pytest (kern), pytest met Home Assistant (config flow), hassfest en de HACS-controle.
