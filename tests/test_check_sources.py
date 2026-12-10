"""Tests voor de bronnencontrole (scripts/check_sources.py), zonder netwerk."""

import sys
import zlib
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_sources as cs  # noqa: E402

TODAY = date(2026, 12, 6)


def _pdf(text: bytes, meta: bytes = b"2026-12-01") -> bytes:
    content = zlib.compress(b"BT (" + text + b") Tj ET")
    xmp = b"<?xpacket begin?><x:xmpmeta>" + meta + b"</x:xmpmeta>"
    return (
        b"%PDF-1.7\n1 0 obj<</Length 9>>stream\n" + content + b"\nendstream\n"
        b"2 0 obj<</Type/Metadata>>stream\n" + xmp + b"\nendstream\n"
        b"trailer<</ID [<" + meta + b">]>>"
    )


def _table(url_a: str, url_b: str) -> dict:
    tv = lambda url: {"value": 1.0, "unit": "ratio", "source": url, "checked": "2026-12-06", "verified": False}
    return {
        "countries": {"BE": {"vat": [{"from": "2023-04-01", "value": tv("https://gov.example/btw")}]}},
        "suppliers": {
            "a": {"country": "BE", "contracts": {"dynamic": {"periods": [{"from": "2026-12-01", "factor": tv(url_a)}]}}},
            "b": {"country": "NL", "contracts": {"dynamic": {"periods": [{"from": "2026-01-01", "factor": tv(url_b)}]}}},
        },
    }


def test_pdf_fingerprint_ignores_metadata():
    assert cs.pdf_fingerprint(_pdf(b"1,07 x Belpex", b"A")) == cs.pdf_fingerprint(_pdf(b"1,07 x Belpex", b"B"))
    assert cs.pdf_fingerprint(_pdf(b"1,07 x Belpex")) != cs.pdf_fingerprint(_pdf(b"1,08 x Belpex"))


def test_html_numbers_ignore_scripts_and_markup():
    body = b"<html><script>var x=3.14159;</script><p class='a1.5'>Opslag 1,50 c&euro;</p><b>0.0152</b> 2026</html>"
    assert cs.html_numbers(body) == ["0.0152", "1.50"]


def test_collect_sources():
    src = cs.collect_sources(_table("https://x.example/kaart-202612.pdf", "https://y.example/tarieven"))
    assert set(src) == {"https://x.example/kaart-202612.pdf", "https://y.example/tarieven", "https://gov.example/btw"}
    assert src["https://x.example/kaart-202612.pdf"].suppliers == {"a"}
    assert "a.contracts.dynamic.periods.factor" in src["https://x.example/kaart-202612.pdf"].uses


def test_next_urls_patterns():
    n = lambda u: cs.next_urls(u, TODAY)
    assert n("https://t.example/Particulier-202612.pdf") == ["https://t.example/Particulier-202701.pdf"]
    assert n("https://e.example/dynamic-12-2026.pdf") == ["https://e.example/dynamic-01-2027.pdf"]
    assert n("https://m.example/VL-122026-Dynamic.pdf") == ["https://m.example/VL-012027-Dynamic.pdf"]
    assert n("https://v.example/files/2026-11/EV-1226-GSDYN-nl.pdf") == ["https://v.example/files/2026-11/EV-0127-GSDYN-nl.pdf"]
    assert n("https://w.example/tarieven-2026-gezin/vol-2026-gezin") == ["https://w.example/tarieven-2027-gezin/vol-2027-gezin"]
    # Geen datum, uploadmap of een getal ver van vandaag: geen kandidaat.
    assert n("https://o.example/tariffs/E_OCTA_DYNAMIC.pdf") == []
    assert n("https://f.example/files/2026-07/kaart.pdf") == []
    assert n("https://b.example/pricelists/bolt_res_el_nl_14.pdf") == []
    assert n("https://c.example/doc-199912.pdf") == []


def _fetcher(pages: dict):
    calls = []

    def fetch(url, limit=0):
        calls.append(url)
        if url not in pages:
            return cs.Response(status=404, url=url, error="HTTP 404")
        body = pages[url]
        if isinstance(body, int):
            return cs.Response(status=body, url=url, error=f"HTTP {body}")
        ctype = "application/pdf" if body.startswith(b"%PDF") else "text/html"
        return cs.Response(status=200, url=url, content_type=ctype, body=body)

    fetch.calls = calls
    return fetch


def test_run_first_then_changes():
    a = "https://x.example/kaart-202612.pdf"
    b = "https://y.example/tarieven"
    table = _table(a, b)
    table["suppliers"]["b"]["contracts"]["dynamic"]["periods"][0]["factor"]["value"] = 0.015
    pages = {a: _pdf(b"1,07"), b: b"<p>opslag 1,50 ct en 2,00</p>", "https://gov.example/btw": b"<p>6,00</p>"}

    res, state = cs.run(table, {}, TODAY, _fetcher(pages), pause=0)
    assert len(res.new) == 3 and not cs.needs_attention(res)
    assert state[b]["found"] == [0.015]  # als cent op de pagina

    # Alleen ruis: ander getal, het bedrag staat er nog. Ter info, geen aandacht.
    pages[b] = b"<p>opslag 1,50 ct, vandaag 33,07</p>"
    res1, state1 = cs.run(table, state, TODAY, _fetcher(pages), pause=0)
    assert not cs.needs_attention(res1)
    assert [s.url for s, _, _ in res1.changed_info] == [b]
    assert "ter info" in cs.report(res1, TODAY)

    pages[a] = _pdf(b"1,08")
    pages[b] = b"<p>opslag 1,75 ct</p>"
    pages["https://x.example/kaart-202701.pdf"] = _pdf(b"januari")
    res2, state2 = cs.run(table, state1, TODAY, _fetcher(pages), pause=0)
    assert cs.needs_attention(res2)
    assert [s.url for s, _, _ in res2.changed] == [a]
    assert [(s.url, lost) for s, lost in res2.lost] == [(b, [0.015])]
    assert [c for _, c in res2.next_found] == ["https://x.example/kaart-202701.pdf"]
    text = cs.report(res2, TODAY)
    assert "Bedrag niet meer op de pagina" in text and "0.015" in text
    assert "kaart-202701.pdf" in text

    # Ongewijzigd: geen aandacht nodig, oude 'seen' blijft staan.
    res3, state3 = cs.run(table, state2, date(2026, 12, 13), _fetcher(pages), pause=0)
    assert res3.unchanged == 3 and not res3.changed and not res3.lost
    assert state3[b]["seen"] == TODAY.isoformat()


def test_next_card_already_in_table_is_not_reported():
    a = "https://x.example/kaart-202612.pdf"
    b = "https://x.example/kaart-202701.pdf"
    table = _table(a, b)
    pages = {a: _pdf(b"dec"), b: _pdf(b"jan"), "https://gov.example/btw": b"<p>6,0</p>"}
    res, _ = cs.run(table, {}, TODAY, _fetcher(pages), pause=0)
    assert res.next_found == []


def test_found_values_forms():
    assert cs.found_values(["0.0180", "33.07"], {0.018, -0.018}) == [-0.018, 0.018]
    assert cs.found_values(["2.089"], {-0.02089}) == [-0.02089]  # als cent, zonder minteken
    assert cs.found_values(["0.015"], {0.0151}) == []


def test_unreachable_keeps_previous_fingerprint():
    a = "https://x.example/kaart.pdf"
    b = "https://y.example/tarieven"
    table = _table(a, b)
    pages = {a: _pdf(b"1"), b: b"<p>1,5</p>", "https://gov.example/btw": b"<p>6,0</p>"}
    _, state = cs.run(table, {}, TODAY, _fetcher(pages), pause=0)
    pages[a] = 403
    res, state2 = cs.run(table, state, TODAY, _fetcher(pages), pause=0)
    assert [s.url for s, _ in res.unreachable] == [a]
    assert state2[a] == state[a]
    assert "Niet bereikbaar" in cs.report(res, TODAY)


def test_html_candidate_must_not_redirect():
    def fetch(url, limit=0):
        return cs.Response(status=200, url="https://w.example/", content_type="text/html", body=b"")

    assert not cs.probe("https://w.example/tarieven-2027", False, fetch)


def test_stale_suppliers():
    table = _table("https://x.example/a", "https://y.example/b")
    assert cs.stale_suppliers(table, TODAY) == []
    stale = dict(cs.stale_suppliers(table, date(2027, 3, 10)))
    assert set(stale) == {"a", "b"}

