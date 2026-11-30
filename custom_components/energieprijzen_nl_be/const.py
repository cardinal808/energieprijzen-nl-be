"""Constants for energieprijzen_nl_be."""

from datetime import timedelta

DOMAIN = "energieprijzen_nl_be"

CONF_COUNTRY = "country"
CONF_SUPPLIER = "supplier"
CONF_CONTRACT = "contract"
CONF_API_KEY = "api_key"
CONF_MARKUP_IMPORT = "markup_import"
CONF_MARKUP_EXPORT = "markup_export"

COUNTRIES = ["NL", "BE"]
CONTRACT_DYNAMIC = "dynamic"
TIMEZONE = "Europe/Amsterdam"

MARKET_SOURCE_ENTSOE = "entsoe"

# Supplier key for "not in the table": the user enters all amounts.
SUPPLIER_CUSTOM = "custom"

# Fields the user may always set (overrides) and must set when the table
# has no value (null). Import markup in EUR/kWh incl. VAT; export markup as
# received from the supplier (negative = costs).
USER_FIELDS = (CONF_MARKUP_IMPORT, CONF_MARKUP_EXPORT)

UPDATE_INTERVAL = timedelta(minutes=15)
# Re-fetch market prices at most this often, unless tomorrow is missing.
MARKET_REFRESH = timedelta(hours=6)
# Day-ahead results are normally published around 13:00 CET.
TOMORROW_AFTER_HOUR = 13

SERVICE_GET_PRICES = "get_prices"
