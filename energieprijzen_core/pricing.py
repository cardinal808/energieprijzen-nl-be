"""From market prices to all-in prices for one supplier (NL, P2).

Pure Python.

Choices (documented for review):
- Import: buy = (market + markup + energy_tax) x (1 + vat), all excl. VAT
  before the VAT step. Markups stated incl. VAT are converted first.
- Export: ``sell`` follows the rule outside netting:
  market (x (1 + vat) if the supplier pays VAT on export) + markup_export
  + bonus. ``markup_export`` is the amount the customer receives on top of
  the market price as the supplier states it (negative = costs); it is not
  converted for VAT.
- Bonus: ratio x base, only when the market price is positive. The base is
  the market price, or market + markup_export. Daytime windows and yearly
  caps are not modelled.
- Within netting (NL until ``saldering_until``) the export earns the same
  as the import price; that value is given per price as ``sell_in_saldo``.
- User amounts (asked by the consumer, e.g. ZEPHYR) are EUR/kWh incl. VAT for the import markup and
  as received for the export markup, and always win over the table.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from .contract import (
    QUARTER,
    MarketPrice,
    PricePoint,
    SellParts,
    TariffValueMeta,
    nl_buy_parts,
    to_excl_vat,
)
from .tariff_table import ValueMissing, active_period, resolve

HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class SupplierRates:
    """Resolved rates for one day."""

    vat_rate: float
    energy_tax: float  # excl. VAT
    markup_import: float  # excl. VAT
    markup_export: float  # as received
    solar_bonus: float  # ratio, 0 = none
    bonus_base: str  # "market" | "market_plus_markup"
    export_vat: bool
    saldering: bool
    resolution_minutes: int
    meta: tuple[TariffValueMeta, ...]


def _meta(tv: dict[str, Any]) -> TariffValueMeta:
    return TariffValueMeta(date.fromisoformat(tv["checked"]), bool(tv["verified"]))


def _dated(entries: list[dict[str, Any]] | None, on: date, what: str) -> dict[str, Any]:
    entry = active_period(entries or [], on)
    if entry is None or entry["tariff"].get("value") is None:
        raise ValueMissing(what)
    return entry["tariff"]


def resolve_rates(
    table: dict[str, Any],
    supplier: str,
    on: date,
    user: dict[str, float] | None = None,
    *,
    country: str = "NL",
) -> SupplierRates:
    """Rates for ``supplier`` on ``on``; raises ValueMissing if unknown."""
    user = user or {}
    meta: list[TariffValueMeta] = []
    c = table["countries"].get(country)
    if c is None:
        raise ValueMissing(f"{country}.vat")

    vat_tv = _dated(c.get("vat"), on, "vat")
    vat = float(vat_tv["value"])
    meta.append(_meta(vat_tv))

    eb_tv = _dated(c.get("energy_tax"), on, "energy_tax")
    energy_tax = to_excl_vat(float(eb_tv["value"]), source_incl_vat=eb_tv["source_incl_vat"], vat_rate=vat)
    meta.append(_meta(eb_tv))

    saldering_until = c.get("saldering_until")
    saldering = saldering_until is not None and on < date.fromisoformat(saldering_until)

    s = table["suppliers"].get(supplier, {})
    period: dict[str, Any] = {}
    if s:
        period = active_period(s["contracts"]["dynamic"]["periods"], on) or {}

    def field(name: str) -> tuple[float, dict[str, Any] | None]:
        tv = period.get(name)
        value = resolve(name, tv, user.get(name))
        return value, (tv if user.get(name) is None else None)

    mi, mi_tv = field("markup_import")
    if mi_tv is not None:
        markup_import = to_excl_vat(mi, source_incl_vat=mi_tv["source_incl_vat"], vat_rate=vat)
        meta.append(_meta(mi_tv))
    else:
        markup_import = to_excl_vat(mi, source_incl_vat=True, vat_rate=vat)

    me, me_tv = field("markup_export")
    if me_tv is not None:
        meta.append(_meta(me_tv))

    bonus_tv = period.get("solar_bonus")
    solar_bonus = 0.0
    if bonus_tv is not None and bonus_tv.get("value") is not None:
        solar_bonus = float(bonus_tv["value"])
        meta.append(_meta(bonus_tv))

    return SupplierRates(
        vat_rate=vat,
        energy_tax=energy_tax,
        markup_import=markup_import,
        markup_export=me,
        solar_bonus=solar_bonus,
        bonus_base=period.get("solar_bonus_base", "market"),
        export_vat=bool(period.get("export_vat", False)),
        saldering=saldering,
        resolution_minutes=int(s.get("resolution_minutes", 15)) if s else 15,
        meta=tuple(meta),
    )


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


def price_points(prices: list[MarketPrice], rates: SupplierRates) -> list[PricePoint]:
    """All-in price per quarter."""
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
        export_vat = market * rates.vat_rate if rates.export_vat else 0.0
        bonus = 0.0
        if rates.solar_bonus and market > 0:
            base = market + rates.markup_export if rates.bonus_base == "market_plus_markup" else market
            bonus = max(base, 0.0) * rates.solar_bonus
        sell_parts = SellParts(markup=rates.markup_export, vat=export_vat, bonus=bonus)

        cursor = mp.start
        while cursor < mp.end:
            points.append(PricePoint(cursor, cursor + QUARTER, market, buy_parts, sell_parts))
            cursor += QUARTER
    return points


def sell_in_saldo(point: PricePoint, rates: SupplierRates) -> float | None:
    """Value of exported energy within the netting balance (NL until 2027)."""
    return point.buy if rates.saldering else None
