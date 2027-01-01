"""Belgium (P5b): from Belpex prices to all-in prices, Flanders first.

Pure Python. Called through ``pricing.resolve_rates(..., country="BE",
grid_area=...)`` and ``pricing.price_points``.

Rules (low voltage, digital meter with peak metering, residential):

- buy = (factor x belpex + markup_import + certificates + network + levies)
  x (1 + vat). certificates = the supplier's bijdrage groene stroom en WKK
  per kWh (since 0.13.0; unknown counts as 0 and is listed in ``missing``);
  network = kWh tariff + public service obligations (ODV) + surcharges of
  the grid area; levies = federal levies per kWh (bijzondere accijns, which
  absorbed the energiebijdrage on 1-8-2026). VAT 6% (residential).
- sell = factor_export x belpex + markup_export, VAT-free, as received
  (negative = costs). ``factor_export`` defaults to ``factor``.
- No netting: ``saldering`` is always False, ``sell_in_saldo`` is None.
- Not per kWh, so not in ``buy``: the capacity tariff (EUR/kW/year), data
  management (EUR/year) and the supplier's fixed fee (``fixed_per_day``).
  They are on ``BeRates`` for the consumer's cost overview.
- ``buy_parts``: markup = (factor - 1) x belpex + markup_import,
  network, levies (federal levies + certificates), vat; energy_tax 0. ``sell_parts``: markup =
  (factor_export - 1) x belpex + markup_export. The sum rules hold.
- User amounts (``user``) win and are excl. VAT: ``factor``,
  ``markup_import``, ``factor_export``, ``markup_export``,
  ``fixed_per_day``, ``certificates_kwh``. A missing ``factor`` or ``markup_import`` raises
  ValueMissing; a missing ``markup_export`` only blocks ``sell`` (V17).
- Capacity tariff: every month peak counts as at least ``min_kw`` (2.5),
  then the rolling average of the last 12 known month peaks
  (``average_month_peak``).

Variable contracts (since 0.17.0, ``contract="variable"``): one price per
kWh for the whole month, from a formula on a monthly index:

- energy = factor x index_import + markup_import (excl. VAT);
  injection = max(export_min, factor_export x index_export + markup_export).
- Indices (``countries.BE.indices``) are monthly averages of the EPEX
  day-ahead price, e.g. weighted by the residential load profile
  (``epex_rlp_month``) or the solar profile (``epex_spp_month``). The actual
  value of a month is only known afterwards; until then the latest estimate
  (``estimate: true``, e.g. the VNR estimate) is used and
  ``rates.index_estimate`` is True.
- buy, sell and the parts follow the dynamic rules with factor 0, so the
  price is the same in every quarter; ``PricePoint.market`` is 0 (the price
  does not follow the quarter price). Certificates, network, levies,
  capacity tariff and VAT as for dynamic contracts.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from .contract import QUARTER, BuyParts, MarketPrice, PricePoint, SellParts, TariffValueMeta, to_excl_vat
from .tariff_table import ValueMissing, active_period

# Bidding zones for the day-ahead price the consumer must supply.
MARKET_ZONE = {"NL": "10YNL----------L", "BE": "10YBE----------2"}


@dataclass(frozen=True)
class BeRates:
    """Resolved rates for one day, Belgian supplier in one grid area."""

    vat_rate: float
    factor: float
    markup_import: float  # excl. VAT
    factor_export: float
    markup_export: float | None  # as received, VAT-free; None = unknown
    network: float  # EUR/kWh excl. VAT: kWh tariff + ODV + surcharges
    levies: float  # EUR/kWh excl. VAT (federal)
    certificates: float  # EUR/kWh excl. VAT, green power + CHP contribution; 0 if unknown
    data_management_per_year: float  # EUR/year excl. VAT
    capacity_eur_per_kw_year: float  # excl. VAT
    capacity_min_kw: float
    fixed_per_day: float | None  # EUR/day excl. VAT; None = unknown
    grid_area: str
    resolution_minutes: int
    meta: tuple[TariffValueMeta, ...]
    missing: tuple[str, ...] = ()
    saldering: bool = False
    country: str = "BE"
    # Since 0.17.0:
    contract: str = "dynamic"  # "dynamic" | "variable"
    index_values: tuple[tuple[str, float, bool], ...] = ()  # (index, value, estimate)
    index_estimate: bool = False  # True if an index value is an estimate
    # Since 0.19.0:
    estimated: tuple[str, ...] = ()  # fields whose table value is an indication (comparison sites)
    estimated_open: tuple[str, ...] = ()  # since 0.20.0: indications where the sites disagree
    per_customer: tuple[str, ...] = ()  # since 0.25.0: amount differs per customer (table: new customers)
    export_min: float | None = None  # dynamic: lowest injection price per kWh, None = no floor


def _meta(tv: dict[str, Any]) -> TariffValueMeta:
    return TariffValueMeta(date.fromisoformat(tv["checked"]), bool(tv["verified"]))


def _value(tv: dict[str, Any] | None, what: str) -> float:
    if tv is None or tv.get("value") is None:
        raise ValueMissing(what)
    return float(tv["value"])


def _dated(entries: list[dict[str, Any]] | None, on: date, what: str) -> dict[str, Any]:
    entry = active_period(entries or [], on)
    if entry is None:
        raise ValueMissing(what)
    return entry["tariff"]


def find_grid_area(table: dict[str, Any], grid_area: str) -> tuple[str, dict[str, Any]]:
    """(region, area) for a grid area key; ValueMissing('grid_area') if unknown."""
    for region, r in (table["countries"].get("BE", {}).get("regions") or {}).items():
        area = (r.get("grid_areas") or {}).get(grid_area)
        if area is not None:
            return region, area
    raise ValueMissing("grid_area")


def capacity_tariff(table: dict[str, Any], grid_area: str, on: date) -> tuple[float, float, tuple[TariffValueMeta, ...]]:
    """(EUR/kW/year excl. VAT, minimum kW, meta) for a grid area on a day."""
    _, area = find_grid_area(table, grid_area)
    period = active_period(area.get("capacity_tariff") or [], on)
    if period is None:
        raise ValueMissing("capacity_tariff")
    rate_tv, min_tv = period["eur_per_kw_year"], period["min_kw"]
    vat = _value(_dated(table["countries"]["BE"].get("vat"), on, "vat"), "vat")
    rate = to_excl_vat(_value(rate_tv, "capacity_tariff"), source_incl_vat=rate_tv["source_incl_vat"], vat_rate=vat)
    return rate, _value(min_tv, "min_kw"), (_meta(rate_tv), _meta(min_tv))


def average_month_peak(peaks_kw: Iterable[float], min_kw: float = 2.5) -> float:
    """Average month peak for the capacity tariff (Flanders).

    Every month peak counts as at least ``min_kw``; the average is over the
    last 12 known months (fewer when less history; ``min_kw`` without any).
    """
    last = [max(float(p), min_kw) for p in list(peaks_kw)[-12:]]
    return sum(last) / len(last) if last else min_kw


def resolve_be_rates(
    table: dict[str, Any],
    supplier: str,
    on: date,
    user: dict[str, float] | None = None,
    *,
    grid_area: str | None,
    contract: str = "dynamic",
) -> BeRates:
    user = user or {}
    if not grid_area:
        raise ValueMissing("grid_area")
    be = table["countries"].get("BE")
    if be is None:
        raise ValueMissing("BE.vat")
    meta: list[TariffValueMeta] = []

    vat_tv = _dated(be.get("vat"), on, "vat")
    vat = _value(vat_tv, "vat")
    meta.append(_meta(vat_tv))
    lev_tv = _dated(be.get("levies"), on, "levies")
    levies = to_excl_vat(_value(lev_tv, "levies"), source_incl_vat=lev_tv["source_incl_vat"], vat_rate=vat)
    meta.append(_meta(lev_tv))

    _, area = find_grid_area(table, grid_area)
    net = active_period(area.get("network_tariffs") or [], on)
    if net is None:
        raise ValueMissing("network_tariffs")
    network = 0.0
    for key in ("kwh", "odv_kwh", "surcharges_kwh"):
        tv = net[key]
        network += to_excl_vat(_value(tv, key), source_incl_vat=tv["source_incl_vat"], vat_rate=vat)
        meta.append(_meta(tv))
    dm_tv = net["data_management_year"]
    data_management = to_excl_vat(_value(dm_tv, "data_management_year"), source_incl_vat=dm_tv["source_incl_vat"], vat_rate=vat)
    meta.append(_meta(dm_tv))
    cap_rate, cap_min, cap_meta = capacity_tariff(table, grid_area, on)
    meta.extend(cap_meta)

    s = table["suppliers"].get(supplier, {})
    period: dict[str, Any] = {}
    if s:
        c = s["contracts"].get(contract)
        if c is None:
            raise ValueMissing(f"contract:{contract}")
        period = active_period(c["periods"], on) or {}
    elif contract != "dynamic":
        raise ValueMissing(f"contract:{contract}")

    estimated: list[str] = []
    estimated_open: list[str] = []
    per_customer: list[str] = []

    def field(name: str, *, convert: bool) -> float:
        if user.get(name) is not None:
            return float(user[name])  # excl. VAT
        tv = period.get(name)
        value = _value(tv, name)
        meta.append(_meta(tv))  # type: ignore[arg-type]
        if tv.get("per_customer"):  # type: ignore[union-attr]
            per_customer.append(name)
        if tv.get("indicative"):  # type: ignore[union-attr]
            estimated.append(name)
            if not tv.get("indicative_agree", True):  # type: ignore[union-attr]
                estimated_open.append(name)
        if convert:
            value = to_excl_vat(value, source_incl_vat=tv["source_incl_vat"], vat_rate=vat)  # type: ignore[index]
        return value

    factor = field("factor", convert=False)
    markup_import = field("markup_import", convert=True)
    missing: list[str] = []
    try:
        factor_export = field("factor_export", convert=False)
    except ValueMissing:
        factor_export = factor
    markup_export: float | None
    try:
        markup_export = field("markup_export", convert=False)  # VAT-free: as received
    except ValueMissing:
        markup_export = None
        missing.append("markup_export")
    try:
        certificates = field("certificates_kwh", convert=True)
    except ValueMissing:
        certificates = 0.0
        missing.append("certificates_kwh")
    fixed: float | None
    try:
        fixed = field("fixed_per_day", convert=True)
    except ValueMissing:
        fixed = None
        missing.append("fixed_per_day")

    index_values: list[tuple[str, float, bool]] = []
    if contract == "variable":
        def index(name: str | None) -> float:
            if not name:
                raise ValueMissing("index")
            value, estimate, tv = index_value(table, name, on)
            meta.append(_meta(tv))
            index_values.append((name, value, estimate))
            return value

        energy = factor * index(period.get("index_import")) + markup_import
        factor, markup_import = 0.0, energy
        if markup_export is not None:
            inj = factor_export * index(period.get("index_export") or period.get("index_import")) + markup_export
            floor = period.get("export_min")
            markup_export = max(float(floor), inj) if floor is not None else inj
        factor_export = 0.0

    return BeRates(
        vat_rate=vat,
        factor=factor,
        markup_import=markup_import,
        factor_export=factor_export,
        markup_export=markup_export,
        network=network,
        levies=levies,
        certificates=certificates,
        data_management_per_year=data_management,
        capacity_eur_per_kw_year=cap_rate,
        capacity_min_kw=cap_min,
        fixed_per_day=fixed,
        grid_area=grid_area,
        resolution_minutes=int(s.get("resolution_minutes", 15)) if s else 15,
        meta=tuple(meta),
        missing=tuple(missing),
        contract=contract,
        index_values=tuple(index_values),
        index_estimate=any(e for _, _, e in index_values),
        estimated=tuple(estimated),
        estimated_open=tuple(estimated_open),
        per_customer=tuple(per_customer),
        export_min=(
            float(period["export_min"])
            if contract == "dynamic" and period.get("export_min") is not None
            else None
        ),
    )


def index_value(table: dict[str, Any], name: str, on: date) -> tuple[float, bool, dict[str, Any]]:
    """(value EUR/kWh, is_estimate, tariff value) of a monthly index for ``on``.

    The actual value of the month of ``on`` wins; otherwise the latest entry
    on or before ``on`` (usually an estimate).
    """
    entries = (table["countries"].get("BE", {}).get("indices") or {}).get(name) or []
    month = on.replace(day=1).isoformat()
    actual = [e for e in entries if e["from"] == month and not e.get("estimate")]
    entry = actual[0] if actual else active_period(entries, on)
    if entry is None or entry["value"].get("value") is None:
        raise ValueMissing(f"index:{name}")
    return float(entry["value"]["value"]), bool(entry.get("estimate")), entry["value"]


def be_price_points(prices: list[MarketPrice], rates: BeRates) -> list[PricePoint]:
    """All-in price per quarter for a Belgian supplier."""
    from .pricing import to_hourly

    source = to_hourly(prices) if rates.resolution_minutes == 60 else prices
    points: list[PricePoint] = []
    variable = rates.contract == "variable"
    for mp in source:
        m = 0.0 if variable else mp.price
        markup = (rates.factor - 1.0) * m + rates.markup_import
        levies = rates.levies + rates.certificates
        excl = m + markup + rates.network + levies
        buy_parts = BuyParts(markup=markup, network=rates.network, levies=levies, vat=excl * rates.vat_rate)
        sell_markup = None if rates.markup_export is None else (rates.factor_export - 1.0) * m + rates.markup_export
        if sell_markup is not None and rates.export_min is not None:
            sell_markup = max(sell_markup, rates.export_min - m)  # 0.19.0: floor per quarter
        sell_parts = None if sell_markup is None else SellParts(markup=sell_markup)
        cursor = mp.start
        while cursor < mp.end:
            points.append(PricePoint(cursor, cursor + QUARTER, m, buy_parts, sell_parts))
            cursor += QUARTER
    return points
