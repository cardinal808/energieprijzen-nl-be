"""Tariff table format 2: schema check, fallback and user values."""

import copy
import json
from datetime import date

import pytest

from conftest import DATA, FIXTURES, ROOT
from energieprijzen_core.tariff_table import (
    TableInvalid,
    ValueMissing,
    active_period,
    choose_table,
    load_table,
    missing_fields,
    resolve,
    validate,
    validation_errors,
)


@pytest.fixture
def example():
    return json.loads((FIXTURES / "tariffs_example.json").read_text(encoding="utf-8"))


def test_repo_table_is_valid():
    table = load_table(DATA)
    assert table["format"] == 2


def test_example_table_is_valid(example):
    assert validation_errors(example) == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t.update(format=1),
        lambda t: t.pop("suppliers"),
        lambda t: t["suppliers"]["voorbeeld"]["contracts"]["dynamic"]["periods"][1]["markup_import"].pop("source_incl_vat"),
        lambda t: t["suppliers"]["voorbeeld"]["contracts"]["dynamic"]["periods"][1]["markup_import"].update(value="0,02"),
        lambda t: t["suppliers"].update({"Met Hoofdletter": t["suppliers"]["voorbeeld"]}),
        lambda t: t["countries"].update(DE={}),
    ],
)
def test_invalid_tables_rejected(example, mutate):
    bad = copy.deepcopy(example)
    mutate(bad)
    with pytest.raises(TableInvalid):
        validate(bad)


def test_choose_downloaded_when_valid(example):
    choice = choose_table(example, None, bundled=load_table(DATA))
    assert choice.origin == "downloaded"


def test_broken_download_falls_back_to_last_good(example):
    broken = copy.deepcopy(example)
    broken["format"] = 1
    choice = choose_table(broken, example, bundled=load_table(DATA))
    assert choice.origin == "last_good"
    assert choice.rejected and choice.rejected[0].startswith("downloaded")


def test_everything_broken_falls_back_to_bundled():
    choice = choose_table({"format": 9}, {"nope": True}, bundled=load_table(DATA))
    assert choice.origin == "bundled"
    assert len(choice.rejected) == 2


def test_active_period(example):
    periods = example["suppliers"]["voorbeeld"]["contracts"]["dynamic"]["periods"]
    assert active_period(periods, date(2025, 6, 1))["from"] == "2025-01-01"
    assert active_period(periods, date(2026, 6, 1))["from"] == "2026-01-01"
    assert active_period(periods, date(2024, 6, 1)) is None


def test_null_value_must_be_filled_in_by_user(example):
    period = example["suppliers"]["voorbeeld"]["contracts"]["dynamic"]["periods"][1]
    assert missing_fields(period, ["markup_import", "markup_export"]) == ["markup_export"]
    with pytest.raises(ValueMissing) as err:
        resolve("markup_export", period["markup_export"])
    assert err.value.field == "markup_export"
    assert resolve("markup_export", period["markup_export"], user_value=-0.01) == -0.01


def test_user_value_overrides_table(example):
    period = example["suppliers"]["voorbeeld"]["contracts"]["dynamic"]["periods"][1]
    assert resolve("markup_import", period["markup_import"]) == 0.0242
    assert resolve("markup_import", period["markup_import"], user_value=0.015) == 0.015


def test_absent_field_counts_as_missing(example):
    period = example["suppliers"]["voorbeeld"]["contracts"]["dynamic"]["periods"][0]
    assert missing_fields(period, ["markup_export"]) == ["markup_export"]


def test_works_without_jsonschema(tmp_path):
    """The core must import and run without jsonschema (Home Assistant)."""
    import subprocess
    import sys

    code = """
import sys
sys.modules['jsonschema'] = None  # import jsonschema -> ImportError
import json
from datetime import date
from energieprijzen_core import tariff_table, pricing, contract, vectors
assert not tariff_table.schema_available()
table = json.load(open(sys.argv[1]))
choice = tariff_table.choose_table(table, None, table)
assert choice.origin == 'downloaded'
assert tariff_table.validation_errors({'format': 1}) != []
rates = pricing.resolve_rates(choice.table, 'tibber', date(2026, 12, 1))
assert vectors.check_vectors(vectors.build_vectors(choice.table), choice.table) == []
print('ok')
"""
    out = subprocess.run(
        [sys.executable, "-c", code, str(DATA)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_basic_checks_without_schema():
    table = load_table(DATA)
    assert validation_errors(table, schema=False) == []
    broken = json.loads(json.dumps(table))
    broken["suppliers"]["tibber"]["contracts"]["dynamic"]["periods"] = []
    assert any("tibber" in e for e in validation_errors(broken, schema=False))
    del broken["countries"]["NL"]
    assert any("countries/NL" in e for e in validation_errors(broken, schema=False))
