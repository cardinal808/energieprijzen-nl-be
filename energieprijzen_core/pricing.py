"""From market prices to all-in prices for one supplier (NL, P2).

Pure Python.

Choices (documented for review):
- Import: buy = (market + markup + energy_tax) x (1 + vat), all excl. VAT
  before the VAT step. Markups stated incl. VAT are converted first.
- Export: ``sell`` follows the rule outside netting:
  (market + markup_export) x (1 + vat) + bonus if the supplier pays VAT on
  export (``export_vat``), else market + markup_export + bonus.
  ``markup_export`` is excl. VAT, the amount on top of the market price
  (negative = costs). A table value stated incl. VAT is converted only when
  ``export_vat`` is true; without VAT on export, incl. and excl. are equal.
- ``export_vat`` (VAT paid on top of the export price) comes from the
  table per period; since 0.18.0 the user can set it (``user["export_vat"]``,
  true/false), and ``rates.export_vat_known`` is False when neither the
  table nor the user says it (then no VAT is assumed).
- ``export_vat`` only applies to ``sell`` (outside netting). Within netting
  VAT is always included (see ``sell_in_saldo``).
- Bonus: ratio x base, only when the market price is positive. The base is
  the market price, or market + the export markup as received (incl. VAT
  when ``export_vat``). With ``solar_bonus_window``
  "daylight" the bonus only counts in quarters the consumer marks as
  daylight (the consumer decides, e.g. sun up). With "monthly_hours"
  (since 0.14.0) the table gives fixed local hours per month
  (``solar_bonus_hours``, Europe/Amsterdam) and the core decides itself.
  ``solar_bonus_max`` caps the bonus per kWh (EUR, no VAT). There is no
  bonus on import.
- Yearly volume cap (since 0.14.0): ``solar_bonus_kwh_year`` kWh per
  ``solar_bonus_year`` ("delivery_year" from the contract start, or
  "calendar_year"). The consumer counts the export in the current year
  (``bonus_count_from`` gives the start) and passes it as
  ``bonus_used_kwh`` to ``price_points``; at or above the cap the bonus is
  0. Without ``bonus_used_kwh`` the bonus counts (the consumer decides).
- Money cap (since 0.15.0): ``solar_bonus_eur_year`` caps the bonus in
  EUR per counting year (same ``solar_bonus_year``). The consumer adds up
  the bonus received in the current year and passes it as
  ``bonus_used_eur``; at or above the cap the bonus is 0. ``bonus_cap_eur``
  gives the cap for a counting year that started before the cap applied
  (pro rata).
- Bonus VAT (since 0.16.0): ``solar_bonus_vat`` true means the supplier
  pays VAT on top of the bonus; ``sell_parts.bonus`` then includes it.
- Options (since 0.16.0): a period can offer ``options`` (e.g. Frank's
  "slim_terugleveren"); ``resolve_rates(..., options=[...])`` applies the
  fields of the options the user turned on.
- ``solar_bonus_since`` (since 0.15.0): start of the bonus scheme when it
  differs from the period start; null = before the table's history. Export
  before this date does not count towards a yearly cap.
- Battery (since 0.14.0): ``solar_bonus_battery`` false means the bonus
  is only for solar export, not for export from a home battery (e.g. charge
  outside the window, export inside). ``sell_battery`` gives the export
  price without the bonus for planning battery discharge.
  ``solar_bonus_battery_household`` false (since 0.15.0) is stricter: a
  household with a home battery gets no bonus at all; pass ``has_battery``
  to ``price_points``.
- The bonus only counts when its base is positive: the market price, or
  market price plus export markup for "market_plus_markup" (since 0.15.0;
  before, the market price had to be positive in both cases).
- Within netting (NL until ``saldering_until``):
  sell_in_saldo = (market + markup_export_in_saldo + energy_tax) x (1 + vat)
  + bonus. ``markup_export_in_saldo`` defaults to the import markup (the
  supplier gives the markup back when netting); a supplier that keeps an
  amount within netting states it in the table.
- A missing export markup (``null`` and no user value) does not block the
  import price: ``sell`` (and ``sell_parts``) become None and the field is
  listed in ``SupplierRates.missing``, so the consumer can show a notice.
  A missing import markup still raises ValueMissing.
- The table holds default values. User amounts (asked by the consumer,
  e.g. ZEPHYR) always win and are all EUR/kWh **excl. VAT** (since 0.7.0):
  ``markup_import``, ``markup_export`` and ``markup_export_in_saldo``. The
  consumer may convert an amount incl. VAT with ``SupplierRates.vat_rate``.
- Indications (since 0.19.0): a table value with ``indicative: true`` is an
  amount named on comparison sites, not confirmed by the supplier. It is
  used like any value, but its field is listed in ``rates.estimated`` so the
  consumer can show a notice. A user value replaces it (and is not listed).
  Since 0.20.0: ``indicative_agree`` says whether all sites named the same
  amount. If not, the field is also in ``rates.estimated_open``: the amount
  is that of the most recently updated site, ``indicative_values`` holds the
  spread, and the consumer should offer the field for the user to adjust.
- Export floor (since 0.19.0 for dynamic contracts): ``export_min`` is the
  lowest export compensation per kWh excl. VAT (market + markup_export),
  e.g. 0 when the supplier never charges for export at negative prices.
  The markup in ``sell_parts`` is raised per quarter to reach the floor;
  VAT on export and the bonus follow from the floored amount.
- Since 0.21.0: ``solar_bonus_markup`` puts the export markup inside the
  bonus (only in the bonus window, under the yearly cap, not for battery
  export; the percentage still needs market + markup > 0).
  ``export_min_supply_ratio`` lifts the compensation per quarter to at least
  ratio x (market + markup_import). Since 0.24.0 also at a negative market
  price (the floor itself can then be negative), unless the period has
  ``export_min_supply_skip_negative`` (Zonneplan: a negative market price
  gives a negative compensation in that quarter).
  Since 0.23.0 the legal 50% (``countries.NL.export_supply_ratio_floor``,
  every NL contract 2027-2029) is tested per month by
  ``export_month_correction`` (``rates.export_month_supply_ratio``), unless
  the supplier states its own method in the period (per quarter, as above).
  Both test the gross compensation: export costs (a negative markup) come
  off afterwards, so the net price can stay below the floor.
  ``export_month_correction`` applies the legal monthly floor
  (``countries.NL.export_month_floor``) to the bill of a month.
- Since 0.22.0: ``battery_tax_relief`` per supplier says whether it corrects
  the double energy tax on grid power that a home battery stores and exports
  again; ``sell_battery_grid`` adds the energy tax incl. VAT back to
  ``sell_battery`` when it does.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from .contract import (
    QUARTER,
    MarketPrice,
    PricePoint,
    SellParts,
    TariffValueMeta,
    nl_buy_parts,
    to_excl_vat,
)
from .tariff_table import ValueMissing, WrongCountry, active_period, resolve

HOUR = timedelta(hours=1)
TZ = ZoneInfo("Europe/Amsterdam")


@dataclass(frozen=True)
class SupplierRates:
    """Resolved rates for one day."""

    vat_rate: float
    energy_tax: float  # excl. VAT
    markup_import: float  # excl. VAT
    markup_export: float | None  # as received; None = unknown
    markup_export_in_saldo: float  # excl. VAT, within netting
    solar_bonus: float  # ratio, 0 = none
    solar_bonus_max: float | None  # EUR/kWh cap on the bonus, None = no cap
    bonus_base: str  # "market" | "market_plus_markup"
    bonus_window: str | None  # None = always, "daylight", "monthly_hours" (0.14.0)
    export_vat: bool
    saldering: bool
    resolution_minutes: int
    meta: tuple[TariffValueMeta, ...]
    missing: tuple[str, ...] = ()  # fields without a value; prices that need them are None
    # Since 0.14.0:
    bonus_hours: tuple[tuple[int, int], ...] | None = None  # 12 x (start, end) minutes, local
    bonus_kwh_year: float | None = None  # kWh per counting year, None = no cap
    bonus_year: str | None = None  # "delivery_year" | "calendar_year"
    bonus_from: date | None = None  # first day of the period with the bonus
    bonus_battery: bool = True  # False = no bonus on battery export
    # Since 0.15.0:
    bonus_eur_year: float | None = None  # EUR bonus per counting year, None = no cap
    bonus_battery_household: bool = True  # False = no bonus at all with a home battery
    # Since 0.16.0:
    bonus_vat: bool = False  # True = VAT is paid on top of the bonus
    options: tuple[str, ...] = ()  # supplier options applied
    options_unavailable: tuple[str, ...] = ()  # asked for, not offered in this period
    # Since 0.18.0:
    export_vat_known: bool = True  # False: the table does not say whether VAT is paid on export
    # Since 0.19.0:
    estimated: tuple[str, ...] = ()  # fields whose table value is an indication (comparison sites)
    # Since 0.20.0: indications where the sites disagree (a proposal the user should check)
    estimated_open: tuple[str, ...] = ()
    # Since 0.25.0: fields whose amount differs per customer (e.g. by start date); the table
    # value is the amount for new customers. Empty once the user has filled in the field.
    per_customer: tuple[str, ...] = ()
    export_min: float | None = None  # lowest export compensation per kWh excl. VAT, None = no floor
    # Since 0.21.0:
    export_min_supply_ratio: float | None = None  # per quarter, compensation >= ratio x (market + markup_import)
    # 0.24.0: the per-quarter floor also holds at a negative market price (then it can be
    # negative itself), unless the supplier says a negative market price gives a negative
    # compensation in that quarter (Zonneplan): then True.
    export_min_supply_skip_negative: bool = False
    bonus_markup: bool = False  # markup_export is part of the bonus (window, cap, battery)
    export_month_floor: float | None = None  # NL law: monthly weighted mean of the gross compensation >= floor
    # 0.23.0: NL law 2027-2029, monthly weighted mean of the gross compensation >= ratio x the
    # weighted mean bare supply price (market + markup_import) of the exported kWh. None when the
    # supplier states its own method (then export_min_supply_ratio applies per quarter).
    export_month_supply_ratio: float | None = None
    # Since 0.22.0: the supplier corrects the double energy tax on grid power that a home
    # battery stores and exports again (True), does not (False), or it is unknown or depends
    # on the user's setup (None). See ``sell_battery_grid``.
    battery_tax_relief: bool | None = None
    battery_tax_relief_status: str | None = None  # table: yes | pending | planned | no
    battery_tax_relief_requires: tuple[str, ...] = ()  # battery_link | supplier_steering | supplier_battery
    battery_tax_relief_settlement: str | None = None  # monthly | yearly | None (unknown)


def _meta(tv: dict[str, Any]) -> TariffValueMeta:
    return TariffValueMeta(date.fromisoformat(tv["checked"]), bool(tv["verified"]))


def _dated(entries: list[dict[str, Any]] | None, on: date, what: str) -> dict[str, Any]:
    entry = active_period(entries or [], on)
    if entry is None or entry["tariff"].get("value") is None:
        raise ValueMissing(what)
    return entry["tariff"]


def country_rates(
    table: dict[str, Any], on: date, country: str = "NL"
) -> tuple[float, float, bool, tuple[TariffValueMeta, ...]]:
    """VAT rate, energy tax (excl. VAT), netting yes/no and their meta for a day."""
    c = table["countries"].get(country)
    if c is None:
        raise ValueMissing(f"{country}.vat")
    vat_tv = _dated(c.get("vat"), on, "vat")
    vat = float(vat_tv["value"])
    eb_tv = _dated(c.get("energy_tax"), on, "energy_tax")
    energy_tax = to_excl_vat(float(eb_tv["value"]), source_incl_vat=eb_tv["source_incl_vat"], vat_rate=vat)
    saldering_until = c.get("saldering_until")
    saldering = saldering_until is not None and on < date.fromisoformat(saldering_until)
    return vat, energy_tax, saldering, (_meta(vat_tv), _meta(eb_tv))


def resolve_rates(
    table: dict[str, Any],
    supplier: str,
    on: date,
    user: dict[str, float] | None = None,
    *,
    country: str = "NL",
    grid_area: str | None = None,
    options: Iterable[str] = (),
    contract: str = "dynamic",
) -> Any:
    """Rates for ``supplier`` on ``on``; raises ValueMissing if unknown.

    ``options`` (since 0.16.0, NL) are ids of supplier options the user has
    turned on (see ``available_options``), e.g. "slim_terugleveren". Their
    fields replace the period's fields. An option the period does not offer
    is skipped and listed in ``rates.options_unavailable``.

    ``contract`` (since 0.17.0): "dynamic" (default) or, for BE only,
    "variable" (monthly price from an index formula, see ``be``).

    Raises WrongCountry if the supplier belongs to another country than
    ``country`` (a BE supplier is never computed with the NL rules).
    NL returns ``SupplierRates``; BE (needs ``grid_area``) returns
    ``be.BeRates``. ``price_points`` and ``sell_in_saldo`` accept both.
    """
    user = user or {}
    s_country = table["suppliers"].get(supplier, {}).get("country")
    if s_country is not None and s_country != country:
        raise WrongCountry(supplier, s_country, country)
    if country == "BE":
        from .be import resolve_be_rates

        return resolve_be_rates(table, supplier, on, user, grid_area=grid_area, contract=contract)
    if contract != "dynamic":
        raise ValueError("contract 'variable' is only for BE")
    vat, energy_tax, saldering, country_meta = country_rates(table, on, country)
    meta: list[TariffValueMeta] = list(country_meta)

    s = table["suppliers"].get(supplier, {})
    period: dict[str, Any] = {}
    if s:
        c = s["contracts"].get("dynamic")
        if c is None:
            raise ValueMissing("contract:dynamic")
        period = active_period(c["periods"], on) or {}
    period, applied, unavailable = _apply_options(period, options)

    estimated: list[str] = []
    estimated_open: list[str] = []
    per_customer: list[str] = []

    def note_estimate(name: str, tv: dict[str, Any] | None) -> None:
        if tv is not None and tv.get("per_customer"):
            per_customer.append(name)
        if tv is not None and tv.get("indicative") and tv.get("value") is not None:
            estimated.append(name)
            if not tv.get("indicative_agree", True):
                estimated_open.append(name)

    def field(name: str) -> tuple[float, dict[str, Any] | None]:
        tv = period.get(name)
        value = resolve(name, tv, user.get(name))
        used = tv if user.get(name) is None else None
        note_estimate(name, used)
        return value, used

    mi, mi_tv = field("markup_import")
    if mi_tv is not None:
        markup_import = to_excl_vat(mi, source_incl_vat=mi_tv["source_incl_vat"], vat_rate=vat)
        meta.append(_meta(mi_tv))
    else:
        markup_import = mi  # user value, excl. VAT
    # VAT on export (0.18.0): the user's choice wins; otherwise the table.
    # A period without "export_vat" means the supplier does not say: no VAT,
    # but export_vat_known is False so the consumer can show a notice.
    if user.get("export_vat") is not None:
        export_vat, export_vat_known = bool(user["export_vat"]), True
    elif "export_vat" in period:
        export_vat, export_vat_known = bool(period["export_vat"]), True
    else:
        export_vat, export_vat_known = False, False

    missing: list[str] = []
    me: float | None
    try:
        me, me_tv = field("markup_export")
    except ValueMissing:
        me, me_tv = None, None
        missing.append("markup_export")
    if me_tv is not None:
        meta.append(_meta(me_tv))
        if export_vat and me is not None:
            me = to_excl_vat(me, source_incl_vat=me_tv["source_incl_vat"], vat_rate=vat)

    ms_tv = period.get("markup_export_in_saldo")
    if user.get("markup_export_in_saldo") is not None:
        markup_export_in_saldo = float(user["markup_export_in_saldo"])  # excl. VAT
    elif ms_tv is not None and ms_tv.get("value") is not None:
        markup_export_in_saldo = to_excl_vat(
            float(ms_tv["value"]), source_incl_vat=ms_tv["source_incl_vat"], vat_rate=vat
        )
        meta.append(_meta(ms_tv))
        note_estimate("markup_export_in_saldo", ms_tv)
    else:
        markup_export_in_saldo = markup_import

    bonus_tv = period.get("solar_bonus")
    solar_bonus = 0.0
    if bonus_tv is not None and bonus_tv.get("value") is not None:
        solar_bonus = float(bonus_tv["value"])
        meta.append(_meta(bonus_tv))
        note_estimate("solar_bonus", bonus_tv)
    max_tv = period.get("solar_bonus_max")
    solar_bonus_max: float | None = None
    if solar_bonus and max_tv is not None and max_tv.get("value") is not None:
        solar_bonus_max = float(max_tv["value"])
        meta.append(_meta(max_tv))

    bonus_hours = None
    if solar_bonus and period.get("solar_bonus_window") == "monthly_hours":
        hours = period.get("solar_bonus_hours")
        if not hours or len(hours) != 12:
            raise ValueMissing("solar_bonus_hours")
        bonus_hours = tuple((_minutes(a), _minutes(b)) for a, b in hours)
    cap_tv = period.get("solar_bonus_kwh_year")
    bonus_kwh_year: float | None = None
    if solar_bonus and cap_tv is not None and cap_tv.get("value") is not None:
        bonus_kwh_year = float(cap_tv["value"])
        meta.append(_meta(cap_tv))
    eur_tv = period.get("solar_bonus_eur_year")
    bonus_eur_year: float | None = None
    if solar_bonus and eur_tv is not None and eur_tv.get("value") is not None:
        bonus_eur_year = float(eur_tv["value"])
        meta.append(_meta(eur_tv))

    return SupplierRates(
        vat_rate=vat,
        energy_tax=energy_tax,
        markup_import=markup_import,
        markup_export=me,
        markup_export_in_saldo=markup_export_in_saldo,
        solar_bonus=solar_bonus,
        solar_bonus_max=solar_bonus_max,
        bonus_base=period.get("solar_bonus_base", "market"),
        bonus_window=period.get("solar_bonus_window"),
        export_vat=export_vat,
        saldering=saldering,
        resolution_minutes=int(s.get("resolution_minutes", 15)) if s else 15,
        meta=tuple(meta),
        missing=tuple(missing),
        bonus_hours=bonus_hours,
        bonus_kwh_year=bonus_kwh_year,
        bonus_year=(
            period.get("solar_bonus_year")
            if bonus_kwh_year is not None or bonus_eur_year is not None
            else None
        ),
        bonus_from=_bonus_from(period) if solar_bonus else None,
        bonus_battery=bool(period.get("solar_bonus_battery", True)),
        bonus_eur_year=bonus_eur_year,
        bonus_battery_household=bool(period.get("solar_bonus_battery_household", True)),
        bonus_vat=bool(period.get("solar_bonus_vat", False)),
        export_vat_known=export_vat_known,
        options=applied,
        options_unavailable=unavailable,
        estimated=tuple(estimated),
        estimated_open=tuple(estimated_open),
        per_customer=tuple(per_customer),
        export_min=float(period["export_min"]) if period.get("export_min") is not None else None,
        export_min_supply_ratio=(
            float(period["export_min_supply_ratio"])
            if period.get("export_min_supply_ratio") is not None
            else None
        ),
        export_min_supply_skip_negative=bool(period.get("export_min_supply_skip_negative", False)),
        export_month_supply_ratio=(
            None if period.get("export_min_supply_ratio") is not None else _supply_ratio_floor(table, on, country)
        ),
        bonus_markup=bool(period.get("solar_bonus_markup", False)),
        export_month_floor=_month_floor(table, on, country),
        **_battery_tax_relief(s, on, user),
    )


# Requirements the core cannot check: the consumer (who steers the battery itself) only
# gets the correction if the supplier steers it, or it is the supplier's own battery.
_RELIEF_NEEDS_USER = ("supplier_steering", "supplier_battery")


def _battery_tax_relief(supplier: dict[str, Any], on: date, user: dict[str, Any]) -> dict[str, Any]:
    """0.22.0: double energy tax on grid power through a home battery.

    yes / pending (announced from ``from``, awaiting the tax office, applied
    retroactively) give True, no gives False, planned (no start date) gives
    None. A correction that needs supplier steering or the supplier's own
    battery gives None: it depends on the user's setup. ``user
    ["battery_tax_relief"]`` (bool) always wins.
    """
    entry = active_period(supplier.get("battery_tax_relief") or [], on)
    status = entry["status"] if entry else None
    requires = tuple(entry.get("requires") or ()) if entry else ()
    relief: bool | None = {"yes": True, "pending": True, "no": False}.get(status) if status else None
    if relief and any(r in _RELIEF_NEEDS_USER for r in requires):
        relief = None
    if user.get("battery_tax_relief") is not None:
        relief = bool(user["battery_tax_relief"])
    return {
        "battery_tax_relief": relief,
        "battery_tax_relief_status": status,
        "battery_tax_relief_requires": requires,
        "battery_tax_relief_settlement": entry.get("settlement") if entry else None,
    }


def _supply_ratio_floor(table: dict[str, Any], on: date, country: str) -> float | None:
    """Legal minimum share of the bare supply price (0.23.0, NL 2027-2029), None outside it."""
    entry = active_period(table["countries"].get(country, {}).get("export_supply_ratio_floor") or [], on)
    if entry is None or entry["tariff"].get("value") is None:
        return None
    return float(entry["tariff"]["value"])


def _month_floor(table: dict[str, Any], on: date, country: str) -> float | None:
    """Legal monthly floor of the export compensation (0.21.0), None before it applies."""
    entry = active_period(table["countries"].get(country, {}).get("export_month_floor") or [], on)
    if entry is None or entry["tariff"].get("value") is None:
        return None
    return float(entry["tariff"]["value"])


def _apply_options(period: dict[str, Any], options: Iterable[str]) -> tuple[dict[str, Any], tuple[str, ...], tuple[str, ...]]:
    offered = period.get("options") or {}
    merged = {k: v for k, v in period.items() if k != "options"}
    applied: list[str] = []
    unavailable: list[str] = []
    for opt in options:
        if opt in offered:
            merged.update(offered[opt].get("fields", {}))
            applied.append(opt)
        else:
            unavailable.append(opt)
    return merged, tuple(applied), tuple(unavailable)


def available_options(table: dict[str, Any], supplier: str, on: date) -> list[dict[str, Any]]:
    """Options the supplier offers on ``on`` (since 0.16.0).

    Each item: ``id``, ``label``, ``description``, ``source``, ``checked``
    and ``fields`` (the period fields the option replaces).
    """
    s = table["suppliers"].get(supplier)
    if not s:
        return []
    c = s["contracts"].get("dynamic")
    period = (active_period(c["periods"], on) or {}) if c else {}
    return [{"id": k, **v} for k, v in (period.get("options") or {}).items()]


def _bonus_from(period: dict) -> date | None:
    """Start of the bonus scheme: ``solar_bonus_since`` (0.15.0) or the period start.

    ``solar_bonus_since: null`` means the scheme started before the table
    knows; export then counts from the start of the counting year.
    """
    if "solar_bonus_since" in period:
        v = period["solar_bonus_since"]
        return date.fromisoformat(v) if v else None
    return date.fromisoformat(period["from"]) if period.get("from") else None


def bonus_cap_eur(rates: SupplierRates, on: date, contract_start: date | None = None) -> float | None:
    """Money cap for the counting year that contains ``on`` (0.15.0).

    If the counting year started before the cap applied (``bonus_from``),
    the cap is pro rata: cap x days from ``bonus_from`` to the end of the
    counting year / 365.
    """
    if rates.bonus_eur_year is None:
        return None
    start = bonus_count_from(rates, on, contract_start)
    if rates.bonus_year == "delivery_year":
        assert contract_start is not None
        year_start = _anniversary(contract_start, on.year)
        if year_start > on:
            year_start = _anniversary(contract_start, on.year - 1)
        year_end = _anniversary(contract_start, year_start.year + 1)
    else:
        year_start, year_end = date(on.year, 1, 1), date(on.year + 1, 1, 1)
    if start is None or start <= year_start:
        return rates.bonus_eur_year
    return rates.bonus_eur_year * (year_end - start).days / 365


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_bonus_hours(rates: SupplierRates, start: datetime) -> bool:
    """True if ``start`` lies in the fixed bonus hours of its month (local time)."""
    if rates.bonus_hours is None:
        return True
    local = start.astimezone(TZ)
    a, b = rates.bonus_hours[local.month - 1]
    return a <= local.hour * 60 + local.minute < b


def bonus_count_from(rates: SupplierRates, on: date, contract_start: date | None = None) -> date | None:
    """First day from which export counts towards the yearly bonus cap.

    "delivery_year": the last anniversary of ``contract_start`` on or before
    ``on`` (needs ``contract_start``); "calendar_year": 1 January. Export
    before the bonus period started does not count (``bonus_from``).
    None if there is no yearly cap.
    """
    if rates.bonus_kwh_year is None and getattr(rates, "bonus_eur_year", None) is None:
        return None
    if rates.bonus_year == "delivery_year":
        if contract_start is None:
            raise ValueError("contract_start is needed for a cap per delivery year")
        start = _anniversary(contract_start, on.year)
        if start > on:
            start = _anniversary(contract_start, on.year - 1)
    else:
        start = date(on.year, 1, 1)
    if rates.bonus_from is not None and start < rates.bonus_from:
        start = rates.bonus_from
    return start


def _anniversary(d: date, year: int) -> date:
    try:
        return d.replace(year=year)
    except ValueError:  # 29 February
        return date(year, 2, 28)


def sell_battery(point: PricePoint, rates: Any) -> float | None:
    """Export price for energy from a home battery.

    Equals ``point.sell`` unless the supplier excludes battery export from
    the bonus (``solar_bonus_battery`` false); then the bonus is left out.
    """
    if point.sell_parts is None:
        return None
    if getattr(rates, "bonus_battery", True):
        return point.sell
    value = point.sell - point.sell_parts.bonus
    ratio = getattr(rates, "export_min_supply_ratio", None)
    skip = getattr(rates, "export_min_supply_skip_negative", False)
    if ratio is not None and (point.market >= 0 or not skip) and rates.markup_export is not None:
        # 0.21.0: the legal floor also holds for battery export (no bonus).
        # 0.23.0: on the gross compensation; export costs come off afterwards.
        agreed = 0.0 if getattr(rates, "bonus_markup", False) else rates.markup_export
        floor = getattr(rates, "export_min", None)
        if floor is not None:
            agreed = max(agreed, floor - point.market)
        gross = point.market + max(agreed, 0.0)
        need = ratio * (point.market + rates.markup_import)
        target = agreed + max(need - gross, 0.0)
        lift = target - point.sell_parts.markup
        if lift > 0:
            value += lift * (1 + rates.vat_rate) if rates.export_vat else lift
    return value


def sell_battery_grid(point: PricePoint, rates: Any) -> float | None:
    """Export price for grid power that the home battery stored and exports again (0.22.0).

    Equals ``sell_battery`` plus the energy tax incl. VAT that was paid when
    charging, if the supplier corrects the double energy tax
    (``rates.battery_tax_relief`` is True). Otherwise equals
    ``sell_battery``: the tax paid at charging is lost. Solar power through
    the battery is ``sell_battery``; no tax was paid on it. Energy used at
    home is taxed once, whatever the supplier does.
    """
    value = sell_battery(point, rates)
    if value is None or getattr(rates, "battery_tax_relief", None) is not True:
        return value
    return value + rates.energy_tax * (1 + rates.vat_rate)


def to_hourly(prices: list[MarketPrice]) -> list[MarketPrice]:
    """Average quarter prices per hour (for suppliers that bill per hour)."""
    buckets: dict[datetime, list[MarketPrice]] = {}
    for p in prices:
        if p.end - p.start == HOUR:
            buckets.setdefault(p.start, []).append(p)
            continue
        hour = p.start.replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour, []).append(p)
    out = []
    for hour in sorted(buckets):
        items = buckets[hour]
        out.append(MarketPrice(hour, hour + HOUR, sum(i.price for i in items) / len(items)))
    return out


def price_points(
    prices: list[MarketPrice],
    rates: Any,
    daylight: Callable[[datetime], bool] | None = None,
    *,
    bonus_used_kwh: float | None = None,
    bonus_used_eur: float | None = None,
    has_battery: bool | None = None,
    contract_start: date | None = None,
) -> list[PricePoint]:
    """All-in price per quarter.

    ``daylight(start)`` tells whether a quarter is daylight; it is needed
    when the supplier's bonus only counts in daylight. ``bonus_used_kwh``
    is the export already counted towards the yearly bonus cap,
    ``bonus_used_eur`` the bonus already received (money cap, 0.15.0).
    ``has_battery`` matters for suppliers that give no bonus at all to a
    household with a home battery (0.15.0); None counts as no battery.
    ``contract_start`` lets the core apply a pro rata money cap
    (``bonus_cap_eur``) for a counting year that started before the cap.
    """
    from .be import BeRates, be_price_points

    if isinstance(rates, BeRates):
        return be_price_points(prices, rates)
    if rates.solar_bonus and rates.bonus_window == "daylight" and daylight is None:
        raise ValueError("daylight is needed for a bonus with window 'daylight'")
    eur_cap = rates.bonus_eur_year
    if eur_cap is not None and prices and (rates.bonus_year != "delivery_year" or contract_start):
        eur_cap = bonus_cap_eur(rates, prices[0].start.astimezone(TZ).date(), contract_start)
    cap_reached = (
        rates.bonus_kwh_year is not None
        and bonus_used_kwh is not None
        and bonus_used_kwh >= rates.bonus_kwh_year
    ) or (
        eur_cap is not None
        and bonus_used_eur is not None
        and bonus_used_eur >= eur_cap
    ) or (not rates.bonus_battery_household and bool(has_battery))
    source = to_hourly(prices) if rates.resolution_minutes == 60 else prices
    points: list[PricePoint] = []
    for mp in source:
        market = mp.price
        buy_parts = nl_buy_parts(
            market=market,
            markup=rates.markup_import,
            energy_tax=rates.energy_tax,
            vat_rate=rates.vat_rate,
        )
        me = rates.markup_export
        floor = getattr(rates, "export_min", None)
        if me is not None and floor is not None:
            me = max(me, floor - market)  # 0.19.0: export compensation never below the floor
        bonus_markup = bool(getattr(rates, "bonus_markup", False))
        bonus: float | None = 0.0
        if rates.solar_bonus and not cap_reached:
            if rates.bonus_base == "market_plus_markup":
                received = None if me is None else me * (1 + rates.vat_rate) if rates.export_vat else me
                base = None if received is None else market + received
            else:
                base = market
            bonus = None if base is None else (base * rates.solar_bonus if base > 0 else 0.0)
            if bonus is not None and rates.solar_bonus_max is not None:
                bonus = min(bonus, rates.solar_bonus_max)
            if bonus and rates.bonus_vat:
                bonus *= 1 + rates.vat_rate
        ratio = getattr(rates, "export_min_supply_ratio", None)

        cursor = mp.start
        while cursor < mp.end:
            b = bonus
            in_window = True
            if rates.bonus_window == "daylight" and rates.solar_bonus and not daylight(cursor):  # type: ignore[misc]
                in_window = False
            if rates.bonus_window == "monthly_hours" and not in_bonus_hours(rates, cursor):
                in_window = False
            if b and not in_window:
                b = 0.0
            m_part = me
            if bonus_markup and me is not None and b is not None:
                # 0.21.0: the markup is part of the bonus (Zonneplan 2027)
                in_bonus = in_window and not cap_reached and bool(rates.solar_bonus)
                b = b + (me if in_bonus else 0.0)
                m_part = 0.0
            if m_part is not None and b is not None and ratio is not None and (
                market >= 0 or not rates.export_min_supply_skip_negative
            ):
                # 0.21.0: at least ratio x bare supply price (excl. energy tax and VAT).
                # 0.23.0: tested on the gross compensation; a negative markup (export
                # costs) may not be netted against it and comes off afterwards.
                bonus_excl = b / (1 + rates.vat_rate) if rates.bonus_vat else b
                gross = market + max(m_part, 0.0) + bonus_excl
                need = ratio * (market + rates.markup_import)
                if gross < need:
                    m_part = m_part + (need - gross)
            if m_part is None:
                export_vat = 0.0
            else:
                export_vat = (market + m_part) * rates.vat_rate if rates.export_vat else 0.0
            sell_parts = (
                None
                if rates.markup_export is None or b is None
                else SellParts(markup=m_part, vat=export_vat, bonus=b)
            )
            points.append(PricePoint(cursor, cursor + QUARTER, market, buy_parts, sell_parts))
            cursor += QUARTER
    return points


def export_month_correction(
    points: list[PricePoint], kwh: list[float], rates: Any
) -> float:
    """Correction for the legal monthly floor of the export compensation (0.21.0).

    ``points`` are the quarters of one calendar month (Europe/Amsterdam) with
    export, ``kwh`` the exported energy per quarter. The gross compensation
    per quarter is market + positive markup + bonus (a negative markup is a
    sales fee, not part of the compensation). If its weighted mean over the
    month is below ``rates.export_month_floor``, the return value is the
    amount (EUR, as received: incl. VAT on export when the supplier pays it)
    that lifts the month to the floor. 0 when no floor applies. For the
    monthly bill only, not for planning.

    Since 0.23.0 the floor of the month is also at least
    ``rates.export_month_supply_ratio`` (the legal 50%) x the weighted mean
    bare supply price (market + markup_import) of the exported kWh. Export
    costs (a negative markup) still come off: the net month can stay
    negative.
    """
    floor = getattr(rates, "export_month_floor", None)
    ratio = getattr(rates, "export_month_supply_ratio", None)
    if (floor is None and ratio is None) or not points:
        return 0.0
    if len(points) != len(kwh):
        raise ValueError("points and kwh must have the same length")
    months = {(p.start.astimezone(TZ).year, p.start.astimezone(TZ).month) for p in points}
    if len(months) != 1:
        raise ValueError("points must lie in one calendar month")
    total_kwh = sum(kwh)
    if total_kwh <= 0:
        return 0.0
    gross = 0.0
    supply = 0.0
    for p, e in zip(points, kwh):
        if p.sell_parts is None:
            raise ValueError("export price unknown for a quarter")
        sp = p.sell_parts
        bonus_excl = sp.bonus / (1 + rates.vat_rate) if getattr(rates, "bonus_vat", False) else sp.bonus
        gross += (p.market + max(sp.markup, 0.0) + bonus_excl) * e
        supply += (p.market + rates.markup_import) * e
    need = floor * total_kwh if floor is not None else float("-inf")
    if ratio is not None:
        need = max(need, ratio * supply)  # 0.23.0: legal 50% over the month
    short = need - gross
    if short <= 0:
        return 0.0
    return short * (1 + rates.vat_rate) if rates.export_vat else short


def sell_in_saldo(point: PricePoint, rates: Any) -> float | None:
    """Value of exported energy within the netting balance (NL until 2027).

    (market + markup_export_in_saldo + energy_tax) x (1 + vat) + bonus;
    None after netting ends.
    """
    if not getattr(rates, "saldering", False):
        return None
    if point.sell_parts is not None:
        bonus = point.sell_parts.bonus
    elif rates.solar_bonus:
        return None  # bonus depends on the unknown export markup
    else:
        bonus = 0.0
    excl = point.market + rates.markup_export_in_saldo + rates.energy_tax
    return excl * (1 + rates.vat_rate) + bonus
