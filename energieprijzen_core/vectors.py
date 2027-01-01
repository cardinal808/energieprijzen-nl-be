"""Test vectors: fixed market days with the expected all-in prices.

Published next to the table. A consumer (ZEPHYR) runs ``check_vectors``
in its own tests, so its copy of the rules stays equal to this reference.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from . import __version__
from .contract import MarketPrice, quarters_in_day
from .fixed import FixedContract, fixed_price_points, fixed_rates, fixed_sell_in_saldo, nl_offpeak
from .pricing import export_month_correction, price_points, resolve_rates, sell_battery, sell_battery_grid, sell_in_saldo
from .tariff_table import ValueMissing

TZ = ZoneInfo("Europe/Amsterdam")
TOLERANCE = 1e-6
DECIMALS = 8

# Fixed amounts for suppliers whose table values are null (the consumer
# would ask the user for these).
# User values are excl. VAT (since 0.7.0).
USER_VALUES_FOR_NULL = {"markup_import": 0.02, "markup_export": -0.0218}

VECTOR_DAYS = (date(2026, 12, 1), date(2027, 1, 5))

# Fixed daylight rule for the vectors only (the consumer uses sun up/down):
# local time from 08:00 up to 17:00.
DAYLIGHT_LOCAL_HOURS = (8, 17)

# Extra vector: a custom supplier with a different markup within netting.
SALDO_CASE = {"markup_import": 0.02, "markup_export": -0.0218, "markup_export_in_saldo": -0.018}

# Fixed or variable contract (V18): the user's own amounts, excl. VAT.
BE_USER_VALUES = {"factor": 1.0, "markup_import": 0.02, "markup_export": -0.02, "fixed_per_day": 0.2}
# Belgian cases (P5b): supplier, user values, grid area.
BE_CASES = (
    ("eneco_be", {}, "fluvius_west"),
    ("eneco_be", {}, "fluvius_antwerpen"),
    ("engie_be", BE_USER_VALUES, "fluvius_west"),
)
# Since 0.17.0: Belgian variable contracts (monthly index): supplier, grid area.
BE_VARIABLE_CASES = (("ecopower_groene_burgerstroom", "fluvius_west"),)
# Yearly bonus cap reached (0.14.0): supplier, export already counted (kWh).
BONUS_CAP_CASES = (("budget_thuis", 5000.0),)
# Since 0.15.0: extra bonus arguments for price_points (money cap, battery).
BONUS_ARG_CASES = (
    ("nextenergy", {"has_battery": False}),
    ("nextenergy", {"bonus_used_eur": 75.0}),
    ("nextenergy", {"has_battery": True}),
)
# Since 0.16.0: supplier options turned on (V16).
OPTION_CASES = (("frank_energie", ("slim_terugleveren",)),)
FIXED_CASE = {"supply": 0.10, "supply_offpeak": 0.08, "feed_in": 0.05, "feed_in_cost": 0.02}


def vector_daylight(start: datetime) -> bool:
    h = start.astimezone(TZ).hour
    return DAYLIGHT_LOCAL_HOURS[0] <= h < DAYLIGHT_LOCAL_HOURS[1]


def market_day(day: date) -> list[MarketPrice]:
    """Deterministic quarter prices for a local day, including negatives."""
    start = datetime(day.year, day.month, day.day, tzinfo=TZ).astimezone(timezone.utc)
    n = quarters_in_day(day, TZ)
    out = []
    for i in range(n):
        # Evening peak, midday dip below zero.
        price = 0.11 + 0.0015 * ((i * 7) % 23) - (0.16 if 44 <= i < 56 else 0.0)
        s = start + timedelta(minutes=15 * i)
        out.append(MarketPrice(s, s + timedelta(minutes=15), round(price, 5)))
    return out


def market_low(day: date) -> list[MarketPrice]:
    """Quarter prices around zero (0.21.0): exercises the 50 % floor and the bonus window."""
    start = datetime(day.year, day.month, day.day, tzinfo=TZ).astimezone(timezone.utc)
    cycle = (0.005, 0.010, -0.010, 0.060, 0.0, -0.030)
    out = []
    for i in range(quarters_in_day(day, TZ)):
        s = start + timedelta(minutes=15 * i)
        out.append(MarketPrice(s, s + timedelta(minutes=15), cycle[(i // 4) % len(cycle)]))
    return out


# Since 0.21.0: export rules 2027 (bonus markup, 50 % floor) on low prices.
EXPORT_RULE_CASES = (
    ("zonneplan", date(2027, 3, 1), None),
    ("zonneplan", date(2027, 3, 1), 7500.0),  # yearly cap reached: no Zonnebonus at all
    ("nextenergy", date(2027, 3, 1), None),
    ("tibber", date(2027, 3, 1), None),
)
# Since 0.22.0: correction of the double energy tax on battery export (supplier, day, user override)
BATTERY_TAX_CASES = (
    ("energyzero", date(2027, 3, 1), None),  # yes, battery linked to the contract
    ("hegg_energy", date(2027, 3, 1), None),  # yes, but only if Hegg steers the battery: unknown
    ("hegg_energy", date(2027, 3, 1), True),  # the user says Hegg steers it
    ("delta_energie", date(2027, 3, 1), None),  # no
)
# Since 0.21.0: legal monthly floor; (supplier, month start, price per quarter, kWh per quarter)
MONTH_CASES = (
    ("budget_thuis", date(2027, 1, 1), -0.02, 0.5),  # negative month: correction
    ("eneco", date(2027, 1, 1), -0.01, 0.5),  # sales fee is not part of the gross compensation
    ("zonneplan", date(2027, 1, 1), 0.05, 0.5),  # positive month: no correction
)


def _month_case(table, supplier, first: date, price: float, kwh: float, user) -> dict[str, Any]:
    start = datetime(first.year, first.month, 1, tzinfo=TZ).astimezone(timezone.utc)
    nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    end = datetime(nxt.year, nxt.month, 1, tzinfo=TZ).astimezone(timezone.utc)
    n = int((end - start) / timedelta(minutes=15))
    market = [MarketPrice(start + timedelta(minutes=15 * i), start + timedelta(minutes=15 * (i + 1)), price) for i in range(n)]
    rates = resolve_rates(table, supplier, first, user)
    pts = price_points(market, rates, vector_daylight)
    return {"quarters": n, "correction": _r(export_month_correction(pts, [kwh] * len(pts), rates))}


def _minimal_user(table, supplier, day) -> dict[str, float]:
    """No user values unless the import markup is unknown (export-rule and month cases)."""
    try:
        resolve_rates(table, supplier, day, {})
        return {}
    except ValueMissing:
        return {"markup_import": USER_VALUES_FOR_NULL["markup_import"]}


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, DECIMALS)


def _compute(
    table, supplier, day, user, market, grid_area=None, bonus_used_kwh=None, bonus_args=None, options=(), contract="dynamic"
):
    if grid_area is not None:
        rates = resolve_rates(table, supplier, day, user, country="BE", grid_area=grid_area, contract=contract)
        pts = price_points(market, rates, vector_daylight)
    else:
        rates = resolve_rates(table, supplier, day, user, options=options)
        pts = price_points(market, rates, vector_daylight, bonus_used_kwh=bonus_used_kwh, **(bonus_args or {}))
    return [
        {
            "start": p.start.isoformat(),
            "daylight": vector_daylight(p.start),
            "market": _r(p.market),
            "buy": _r(p.buy),
            "sell": _r(p.sell),
            "sell_in_saldo": _r(sell_in_saldo(p, rates)),
            "sell_battery": _r(sell_battery(p, rates)),
            "sell_battery_grid": _r(sell_battery_grid(p, rates)),
            "buy_parts": {k: _r(v) for k, v in p.buy_parts.as_dict().items()},
            "sell_parts": None
            if p.sell_parts is None
            else {k: _r(v) for k, v in p.sell_parts.as_dict().items()},
        }
        for p in pts
    ]


def _compute_fixed(
    table: dict[str, Any], day: date, values: dict[str, float], grid: list[MarketPrice]
) -> list[dict[str, Any]]:
    rates = fixed_rates(table, day, FixedContract.from_dict(values))
    return [
        {
            "start": p.start.isoformat(),
            "offpeak": nl_offpeak(p.start),
            "buy": _r(p.buy),
            "sell": _r(p.sell),
            "sell_in_saldo": _r(fixed_sell_in_saldo(p, rates)),
        }
        for p in fixed_price_points(grid, rates, nl_offpeak)
    ]


def _estimated(table, supplier, day, user, options=()) -> list[str]:
    """Fields resting on an indication from comparison sites (0.19.0)."""
    return list(resolve_rates(table, supplier, day, user, options=options).estimated)


def _estimated_open(table, supplier, day, user, options=()) -> list[str]:
    """Indications where the sites disagree (0.20.0)."""
    return list(resolve_rates(table, supplier, day, user, options=options).estimated_open)


def _per_customer(table, supplier, day, user, options=()) -> list[str]:
    """Fields whose amount differs per customer (0.25.0)."""
    return list(resolve_rates(table, supplier, day, user, options=options).per_customer)


def _grid(market: list[MarketPrice]) -> list[dict[str, str]]:
    return [{"start": m.start.isoformat(), "end": m.end.isoformat()} for m in market]


def build_vectors(table: dict[str, Any]) -> dict[str, Any]:
    """Vectors for every NL supplier in the table and a 'custom' supplier."""
    vectors = []
    suppliers = sorted(k for k, s in table["suppliers"].items() if s["country"] == "NL")
    cases: list[tuple[str, dict[str, float] | None]] = [(s, None) for s in suppliers + ["custom"]]
    cases.append(("custom", SALDO_CASE))
    for supplier, fixed in cases:
        for day in VECTOR_DAYS:
            market = market_day(day)
            user: dict[str, float] = dict(fixed or {})
            try:
                expected = _compute(table, supplier, day, user, market)
            except ValueMissing:
                user = dict(USER_VALUES_FOR_NULL)
                expected = _compute(table, supplier, day, user, market)
            vectors.append(
                {
                    "supplier": supplier,
                    "date": day.isoformat(),
                    "user_values": user,
                    "estimated": _estimated(table, supplier, day, user),
                    "estimated_open": _estimated_open(table, supplier, day, user),
                    "per_customer": _per_customer(table, supplier, day, user),
                    "market": [
                        {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price}
                        for m in market
                    ],
                    "expected": expected,
                }
            )
    for supplier, used in BONUS_CAP_CASES:
        day = VECTOR_DAYS[1]
        market = market_day(day)
        user = dict(USER_VALUES_FOR_NULL)
        vectors.append(
            {
                "supplier": supplier,
                "date": day.isoformat(),
                "user_values": user,
                "bonus_used_kwh": used,
                "market": [
                    {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market
                ],
                "expected": _compute(table, supplier, day, user, market, bonus_used_kwh=used),
            }
        )
    for supplier, args in BONUS_ARG_CASES:
        day = VECTOR_DAYS[1]
        market = market_day(day)
        user = dict(USER_VALUES_FOR_NULL)
        vectors.append(
            {
                "supplier": supplier,
                "date": day.isoformat(),
                "user_values": user,
                "bonus_args": args,
                "market": [
                    {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market
                ],
                "expected": _compute(table, supplier, day, user, market, bonus_args=args),
            }
        )
    for supplier, opts in OPTION_CASES:
        for day in VECTOR_DAYS:
            market = market_day(day)
            user = dict(USER_VALUES_FOR_NULL)
            vectors.append(
                {
                    "supplier": supplier,
                    "date": day.isoformat(),
                    "user_values": user,
                    "options": list(opts),
                    "market": [
                        {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market
                    ],
                    "expected": _compute(table, supplier, day, user, market, options=opts),
                }
            )
    for supplier, day, used in EXPORT_RULE_CASES:
        market = market_low(day)
        user = _minimal_user(table, supplier, day)
        v = {
            "supplier": supplier,
            "date": day.isoformat(),
            "user_values": user,
            "market": [
                {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market
            ],
            "expected": _compute(table, supplier, day, user, market, bonus_used_kwh=used),
        }
        if used is not None:
            v["bonus_used_kwh"] = used
        vectors.append(v)
    for supplier, day, override in BATTERY_TAX_CASES:
        market = market_day(day)
        user = _minimal_user(table, supplier, day)
        if override is not None:
            user = {**user, "battery_tax_relief": override}
        vectors.append(
            {
                "supplier": supplier,
                "date": day.isoformat(),
                "user_values": user,
                "battery_tax_relief": resolve_rates(table, supplier, day, user).battery_tax_relief,
                "market": [
                    {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market
                ],
                "expected": _compute(table, supplier, day, user, market),
            }
        )
    month_vectors = []
    for supplier, first, price, kwh in MONTH_CASES:
        user = _minimal_user(table, supplier, first)
        month_vectors.append(
            {
                "supplier": supplier,
                "month": first.isoformat()[:7],
                "user_values": user,
                "price_per_quarter": price,
                "kwh_per_quarter": kwh,
                "expected": _month_case(table, supplier, first, price, kwh, user),
            }
        )
    fixed_vectors = [
        {
            "date": day.isoformat(),
            "contract": dict(FIXED_CASE),
            "grid": _grid(market_day(day)),
            "expected": _compute_fixed(table, day, FIXED_CASE, market_day(day)),
        }
        for day in VECTOR_DAYS
    ]
    be_vectors = [
        {
            "supplier": supplier,
            "grid_area": area,
            "date": day.isoformat(),
            "user_values": dict(user),
            "market": [
                {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market_day(day)
            ],
            "expected": _compute(table, supplier, day, dict(user), market_day(day), area),
        }
        for supplier, user, area in BE_CASES
        for day in VECTOR_DAYS
    ] + [
        {
            "supplier": supplier,
            "grid_area": area,
            "contract": "variable",
            "date": day.isoformat(),
            "user_values": {},
            "market": [
                {"start": m.start.isoformat(), "end": m.end.isoformat(), "price": m.price} for m in market_day(day)
            ],
            "expected": _compute(table, supplier, day, {}, market_day(day), area, contract="variable"),
        }
        for supplier, area in BE_VARIABLE_CASES
        for day in VECTOR_DAYS
    ]
    return {
        "format": 1,
        "core_version": __version__,
        "tolerance": TOLERANCE,
        "daylight": {
            "rule": "local time from start hour up to end hour; consumers use their own daylight. Suppliers with solar_bonus_window monthly_hours use the fixed hours from the table, not this rule",
            "timezone": "Europe/Amsterdam",
            "local_hours": list(DAYLIGHT_LOCAL_HOURS),
        },
        "offpeak": {
            "rule": "Mon-Fri 23:00-07:00 and Sat-Sun all day, local time (nl_offpeak)",
            "timezone": "Europe/Amsterdam",
        },
        "units": "EUR/kWh",
        "vectors": vectors,
        "fixed_vectors": fixed_vectors,
        "be_vectors": be_vectors,
        "month_vectors": month_vectors,
    }


def check_vectors(document: dict[str, Any], table: dict[str, Any]) -> list[str]:
    """Recompute every vector; return a list of mismatches (empty = all equal)."""
    errors: list[str] = []
    tol = float(document.get("tolerance", TOLERANCE))
    for v in document["vectors"]:
        market = [
            MarketPrice(datetime.fromisoformat(m["start"]), datetime.fromisoformat(m["end"]), m["price"])
            for m in v["market"]
        ]
        day = date.fromisoformat(v["date"])
        used = v.get("bonus_used_kwh")
        args = v.get("bonus_args")
        opts = tuple(v.get("options") or ())
        got = _compute(
            table, v["supplier"], day, v["user_values"], market, bonus_used_kwh=used, bonus_args=args, options=opts
        )
        label = f"{v['supplier']} {v['date']}" + ("" if used is None else f" (bonus_used_kwh={used})")
        label += "" if not args else f" {args}"
        label += "" if not opts else f" options={list(opts)}"
        if "estimated" in v:  # since 0.19.0
            est = _estimated(table, v["supplier"], day, v["user_values"], opts)
            if est != v["estimated"]:
                errors.append(f"{label} estimated: {est} != {v['estimated']}")
        if "estimated_open" in v:  # since 0.20.0
            est = _estimated_open(table, v["supplier"], day, v["user_values"], opts)
            if est != v["estimated_open"]:
                errors.append(f"{label} estimated_open: {est} != {v['estimated_open']}")
        if "per_customer" in v:  # since 0.25.0
            pc = _per_customer(table, v["supplier"], day, v["user_values"], opts)
            if pc != v["per_customer"]:
                errors.append(f"{label} per_customer: {pc} != {v['per_customer']}")
        if "battery_tax_relief" in v:  # since 0.22.0
            rel = resolve_rates(table, v["supplier"], day, v["user_values"], options=opts).battery_tax_relief
            if rel != v["battery_tax_relief"]:
                errors.append(f"{label} battery_tax_relief: {rel} != {v['battery_tax_relief']}")
        if len(got) != len(v["expected"]):
            errors.append(f"{label}: {len(got)} quarters, expected {len(v['expected'])}")
            continue
        for g, e in zip(got, v["expected"]):
            for key in ("buy", "sell", "sell_in_saldo", "sell_battery", "sell_battery_grid"):
                if key not in e:
                    continue  # older vector documents
                a, b = g[key], e[key]
                if (a is None) != (b is None) or (a is not None and abs(a - b) > tol):
                    errors.append(f"{label} {e['start']} {key}: {a} != {b}")
    for v in document.get("be_vectors", []):
        market = [
            MarketPrice(datetime.fromisoformat(m["start"]), datetime.fromisoformat(m["end"]), m["price"])
            for m in v["market"]
        ]
        contract = v.get("contract", "dynamic")
        got = _compute(
            table, v["supplier"], date.fromisoformat(v["date"]), v["user_values"], market, v["grid_area"], contract=contract
        )
        label = f"BE {v['supplier']} {v['grid_area']} {v['date']} {contract}"
        if len(got) != len(v["expected"]):
            errors.append(f"{label}: {len(got)} quarters, expected {len(v['expected'])}")
            continue
        for g, e in zip(got, v["expected"]):
            for key in ("buy", "sell"):
                a, b = g[key], e[key]
                if (a is None) != (b is None) or (a is not None and abs(a - b) > tol):
                    errors.append(f"{label} {e['start']} {key}: {a} != {b}")
    for v in document.get("month_vectors", []):  # since 0.21.0
        first = date.fromisoformat(v["month"] + "-01")
        got = _month_case(table, v["supplier"], first, v["price_per_quarter"], v["kwh_per_quarter"], v["user_values"])
        for key in ("quarters", "correction"):
            a, b = got[key], v["expected"][key]
            if abs(a - b) > tol:
                errors.append(f"month {v['supplier']} {v['month']} {key}: {a} != {b}")
    for v in document.get("fixed_vectors", []):
        grid = [
            MarketPrice(datetime.fromisoformat(g["start"]), datetime.fromisoformat(g["end"]), 0.0)
            for g in v["grid"]
        ]
        got = _compute_fixed(table, date.fromisoformat(v["date"]), v["contract"], grid)
        label = f"fixed {v['date']}"
        if len(got) != len(v["expected"]):
            errors.append(f"{label}: {len(got)} quarters, expected {len(v['expected'])}")
            continue
        for g, e in zip(got, v["expected"]):
            for key in ("buy", "sell", "sell_in_saldo"):
                a, b = g[key], e[key]
                if (a is None) != (b is None) or (a is not None and abs(a - b) > tol):
                    errors.append(f"{label} {e['start']} {key}: {a} != {b}")
    return errors
