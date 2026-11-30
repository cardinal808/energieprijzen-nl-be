"""HTTP access to the ENTSO-E API (async)."""

from __future__ import annotations

from datetime import datetime

import aiohttp

from .core.entsoe import (
    API_URL,
    EntsoeAuthError,
    EntsoeError,
    MarketPrice,
    parse_day_ahead,
    request_params,
)

TIMEOUT = aiohttp.ClientTimeout(total=30)


async def fetch_day_ahead(
    session: aiohttp.ClientSession,
    token: str,
    country: str,
    start: datetime,
    end: datetime,
) -> list[MarketPrice]:
    """Fetch and parse day-ahead prices; raises EntsoeAuthError/EntsoeError."""
    params = request_params(token, country, start, end)
    try:
        async with session.get(API_URL, params=params, timeout=TIMEOUT) as resp:
            text = await resp.text()
            if resp.status == 401:
                raise EntsoeAuthError("invalid or missing token")
            if resp.status == 429:
                raise EntsoeError("rate limited (429)")
            if resp.status not in (200, 400):
                raise EntsoeError(f"HTTP {resp.status}")
    except aiohttp.ClientError as err:
        raise EntsoeError(str(err)) from err
    # 400 carries an Acknowledgement document; the parser decides.
    return parse_day_ahead(text)
