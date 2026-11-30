"""Constants for energieprijzen_nl_be."""

DOMAIN = "energieprijzen_nl_be"

CONF_COUNTRY = "country"
CONF_SUPPLIER = "supplier"
CONF_CONTRACT = "contract"
CONF_MARKUP_IMPORT = "markup_import"
CONF_MARKUP_EXPORT = "markup_export"

COUNTRIES = ["NL", "BE"]
CONTRACT_DYNAMIC = "dynamic"

# Supplier key for "not in the table": the user enters all amounts.
SUPPLIER_CUSTOM = "custom"

# Fields the user may always set (overrides) and must set when the table
# has no value (null). Amounts in EUR/kWh incl. VAT, as on supplier sites.
USER_FIELDS = (CONF_MARKUP_IMPORT, CONF_MARKUP_EXPORT)
