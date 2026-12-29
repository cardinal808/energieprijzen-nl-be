"""Bronnencontrole (P6): kijkt of de bronnen van de tabel veranderd zijn.

Gebruik:
    python scripts/check_sources.py [--report RAPPORT.md] [--update] [--today JJJJ-MM-DD]

Wat het doet:
1. Verzamelt alle bron-URL's uit data/tariffs.json (per URL: welke leverancier
   en welke velden).
2. Haalt elke URL op en maakt een vingerafdruk:
   - PDF: hash van de uitgepakte inhoud (zonder metadata, ID's en datums),
     zodat alleen een andere kaart telt als wijziging;
   - HTML: de getallen met decimalen in de zichtbare tekst (prijzen), zodat
     cookiebanners en opmaak geen ruis geven. Het rapport toont welke
     getallen erbij kwamen of verdwenen.
3. Probeert bij URL's met een maand of jaar erin (202612, 12-2026, 1226,
   122026, tarieven-2026) de URL van de volgende maand of het volgende jaar.
   Bestaat die, dan staat er waarschijnlijk een nieuwe kaart klaar.
4. Meldt leveranciers waarvan de nieuwste periode of controle oud is
   (BE: ouder dan deze maand; NL: controle ouder dan 90 dagen).
5. Vergelijkt met data/source_state.json en schrijft een rapport (Markdown).
   Met --update wordt de status bijgewerkt. Aandacht vragen alleen: een
   gewijzigde PDF, een nieuwe kaart, of een tabelbedrag dat eerst wel en nu
   niet meer op een webpagina staat. Andere verschillen op webpagina's
   (actuele prijzen, aantallen) staan als "ter info" in het rapport.

Het script wijzigt NOOIT bedragen in de tabel. Bedragen komen alleen uit de
eigen bron van de leverancier en worden met de hand (in een PR) aangepast.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "data" / "tariffs.json"
STATE = ROOT / "data" / "source_state.json"

USER_AGENT = (
    "energieprijzen-nl-be-bronnencontrole/1.0 "
    "(+https://github.com/cardinal808/energieprijzen-nl-be)"
)
TIMEOUT = 30
PAUSE = 1.0  # seconden tussen verzoeken, om sites niet te belasten
NL_MAX_AGE_DAYS = 90


# ---------------------------------------------------------------- ophalen


@dataclass
class Response:
    status: int  # 0 = niet bereikbaar
    url: str  # uiteindelijke URL na redirects
    content_type: str = ""
    body: bytes = b""
    error: str = ""


Fetcher = Callable[[str, int], Response]


def http_fetch(url: str, limit: int = 20_000_000) -> Response:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return Response(
                status=r.status,
                url=r.geturl(),
                content_type=r.headers.get("Content-Type", ""),
                body=r.read(limit),
            )
    except urllib.error.HTTPError as e:
        return Response(status=e.code, url=url, error=f"HTTP {e.code}")
    except Exception as e:  # netwerk, TLS, timeout
        return Response(status=0, url=url, error=type(e).__name__ + ": " + str(e)[:120])


# ---------------------------------------------------------------- bronnen


@dataclass
class Source:
    url: str
    uses: set[str] = field(default_factory=set)  # "leverancier.veld" of "land.veld"
    suppliers: set[str] = field(default_factory=set)
    values: set[float] = field(default_factory=set)  # bedragen in de tabel met deze bron


def collect_sources(table: dict) -> dict[str, Source]:
    out: dict[str, Source] = {}

    def walk(node, path: list[str], supplier: str | None):
        if isinstance(node, dict):
            if node.get("indicative"):
                return  # 0.19.0/0.20.0: indications and their spread are not watched
            src = node.get("source")
            # Indications (0.19.0) come from comparison sites: not a source, not watched.
            if isinstance(src, str) and src.startswith("http") and not node.get("indicative"):
                s = out.setdefault(src, Source(src))
                s.uses.add(".".join(p for p in path if not p.isdigit()))
                if supplier:
                    s.suppliers.add(supplier)
                v = node.get("value")
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
                    s.values.add(float(v))
            for k, v in node.items():
                walk(v, path + [k], supplier)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path + [str(i)], supplier)

    for sid, sup in table.get("suppliers", {}).items():
        walk(sup, [sid], sid)
    walk(table.get("countries", {}), [], None)
    return out


# ---------------------------------------------------------------- vingerafdruk

_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_TAGS = re.compile(r"<(script|style|noscript)\b.*?</\1>|<[^>]+>", re.S | re.I)
_NUM = re.compile(r"(?<![\d.,])-?\d{1,4}[.,]\d{1,6}(?![\d.,])")


def is_pdf(resp: Response) -> bool:
    return resp.body[:5] == b"%PDF-" or "pdf" in resp.content_type.lower()


def pdf_fingerprint(body: bytes) -> str:
    """Hash van de uitgepakte streams; metadata (XMP) en ID's tellen niet mee."""
    h = hashlib.sha256()
    n = 0
    for m in _STREAM.finditer(body):
        raw = m.group(1)
        try:
            data = zlib.decompress(raw)
        except zlib.error:
            data = raw
        if b"<x:xmpmeta" in data or b"<?xpacket" in data:
            continue
        h.update(hashlib.sha256(data).digest())
        n += 1
    if n == 0:
        cleaned = re.sub(rb"/(ID|CreationDate|ModDate)\s*(\[[^\]]*\]|\([^)]*\))", b"", body)
        h.update(cleaned)
    return h.hexdigest()


def html_numbers(body: bytes) -> list[str]:
    text = body.decode("utf-8", "replace")
    text = html.unescape(_TAGS.sub(" ", text))
    return sorted({n.replace(",", ".") for n in _NUM.findall(text)})


def found_values(numbers: list[str], values: set[float]) -> list[float]:
    """Tabelbedragen die als getal op de pagina staan (ook als cent of zonder minteken)."""
    nums = {round(float(n), 9) for n in numbers}
    out = []
    for v in values:
        forms = {round(abs(v), 9), round(abs(v) * 100, 9)}
        if forms & nums:
            out.append(v)
    return sorted(out)


def fingerprint(resp: Response) -> dict:
    if is_pdf(resp):
        return {"kind": "pdf", "hash": pdf_fingerprint(resp.body)}
    nums = html_numbers(resp.body)
    return {
        "kind": "html",
        "hash": hashlib.sha256("\n".join(nums).encode()).hexdigest(),
        "numbers": nums,
    }


# ---------------------------------------------------------------- volgende kaart


def _next_month(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def next_urls(url: str, today: date) -> list[str]:
    """Kandidaat-URL's voor de kaart van de volgende maand (of het volgende jaar).

    Alleen datums rond vandaag (vorig tot volgend jaar) tellen, zodat
    willekeurige getallen in een URL niet als datum gelezen worden.
    """
    years = {today.year - 1, today.year, today.year + 1}
    cands: list[str] = []

    def add(u: str):
        if u != url and u not in cands:
            cands.append(u)

    found_month = False
    # JJJJMM, bv. ...-202612.pdf
    for m in re.finditer(r"(?<!\d)(20\d\d)(0[1-9]|1[0-2])(?!\d)", url):
        y, mo = int(m.group(1)), int(m.group(2))
        if y in years:
            ny, nm = _next_month(y, mo)
            add(url[: m.start()] + f"{ny}{nm:02d}" + url[m.end():])
            found_month = True
    # MM-JJJJ of MM_JJJJ, bv. dynamic-12-2026.pdf
    for m in re.finditer(r"(?<!\d)(0[1-9]|1[0-2])([-_])(20\d\d)(?!\d)", url):
        mo, sep, y = int(m.group(1)), m.group(2), int(m.group(3))
        if y in years:
            ny, nm = _next_month(y, mo)
            add(url[: m.start()] + f"{nm:02d}{sep}{ny}" + url[m.end():])
            found_month = True
    # MMJJJJ, bv. -122026-
    for m in re.finditer(r"(?<!\d)(0[1-9]|1[0-2])(20\d\d)(?!\d)", url):
        mo, y = int(m.group(1)), int(m.group(2))
        if y in years:
            ny, nm = _next_month(y, mo)
            add(url[: m.start()] + f"{nm:02d}{ny}" + url[m.end():])
            found_month = True
    # MMJJ tussen streepjes, bv. EV-1226-GSDYN
    for m in re.finditer(r"(?<=-)(0[1-9]|1[0-2])(\d\d)(?=-)", url):
        mo, yy = int(m.group(1)), int(m.group(2))
        if 2000 + yy in years:
            ny, nm = _next_month(2000 + yy, mo)
            add(url[: m.start()] + f"{nm:02d}{ny % 100:02d}" + url[m.end():])
            found_month = True
    if not found_month:
        # Alleen een jaartal in een woord, bv. tarieven-2026 → tarieven-2027.
        # Uploadmappen (/2026-11/) slaan we over: daar staat de nieuwe kaart
        # onder een andere naam.
        pat = re.compile(r"(?<=[-_])(20\d\d)(?=[-_./]|$)")
        hits = [
            m for m in pat.finditer(url)
            if int(m.group(1)) in years and not re.match(r"-(0[1-9]|1[0-2])/", url[m.end():])
        ]
        if hits:
            # Alle jaartallen tegelijk ophogen (map en bestandsnaam samen).
            out, last = [], 0
            for m in hits:
                out += [url[last:m.start()], str(int(m.group(1)) + 1)]
                last = m.end()
            add("".join(out) + url[last:])
    return cands


def probe(url: str, expect_pdf: bool, fetch: Callable[..., Response]) -> bool:
    r = fetch(url, 4096)
    if r.status != 200:
        return False
    if expect_pdf:
        return is_pdf(r)
    # Een HTML-kandidaat telt alleen als de site niet doorstuurt (bv. naar de
    # startpagina).
    return r.url.rstrip("/") == url.rstrip("/")


# ---------------------------------------------------------------- ouderdom


def stale_suppliers(table: dict, today: date) -> list[tuple[str, str]]:
    out = []
    month_start = today.replace(day=1)
    for sid, sup in sorted(table.get("suppliers", {}).items()):
        periods = [
            p
            for c in sup.get("contracts", {}).values()
            for p in c.get("periods", [])
        ]
        if not periods:
            continue
        latest = max(periods, key=lambda p: p.get("from", ""))
        checked = [
            v.get("checked")
            for v in latest.values()
            if isinstance(v, dict) and v.get("checked") and v.get("value") is not None
        ]
        if not checked:
            continue  # nog geen bedragen: een bekend gat, geen verouderde bron
        last_check = max(checked)
        country = sup.get("country", "NL")
        if country == "BE":
            frm = date.fromisoformat(latest["from"])
            if frm < month_start and (not last_check or date.fromisoformat(last_check) < month_start):
                out.append((sid, f"nieuwste periode vanaf {latest['from']}, gecontroleerd {last_check or 'nooit'}"))
        else:
            if not last_check or (today - date.fromisoformat(last_check)).days > NL_MAX_AGE_DAYS:
                out.append((sid, f"laatst gecontroleerd {last_check or 'nooit'}"))
    return out


# ---------------------------------------------------------------- vergelijken


@dataclass
class Result:
    changed: list[tuple[Source, dict, dict]] = field(default_factory=list)  # PDF's
    changed_info: list[tuple[Source, dict, dict]] = field(default_factory=list)  # webpagina's
    lost: list[tuple[Source, list[float]]] = field(default_factory=list)
    new: list[Source] = field(default_factory=list)
    unreachable: list[tuple[Source, str]] = field(default_factory=list)
    next_found: list[tuple[Source, str]] = field(default_factory=list)
    unchanged: int = 0
    stale: list[tuple[str, str]] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)


def run(
    table: dict,
    state: dict,
    today: date,
    fetch: Callable[..., Response] = http_fetch,
    pause: float = PAUSE,
) -> tuple[Result, dict]:
    sources = collect_sources(table)
    res = Result()
    new_state: dict = {}
    for url in sorted(sources):
        src = sources[url]
        prev = state.get(url)
        r = fetch(url)
        if r.status != 200:
            res.unreachable.append((src, r.error or f"HTTP {r.status}"))
            if prev:
                new_state[url] = prev  # oude afdruk bewaren
        else:
            fp = fingerprint(r)
            fp["seen"] = today.isoformat()
            if fp["kind"] == "html":
                fp["found"] = found_values(fp["numbers"], src.values)
            new_state[url] = fp
            if prev is None:
                res.new.append(src)
            elif prev.get("hash") != fp["hash"]:
                if fp["kind"] == "pdf":
                    res.changed.append((src, prev, fp))
                else:
                    res.changed_info.append((src, prev, fp))
                    # Alleen een bedrag dat eerst wel en nu niet meer op de
                    # pagina staat, vraagt aandacht; de rest is vaak ruis
                    # (actuele prijzen, aantallen reviews).
                    lost = sorted(set(prev.get("found", [])) & src.values - set(fp["found"]))
                    if lost:
                        res.lost.append((src, lost))
            else:
                res.unchanged += 1
                fp["seen"] = prev.get("seen", fp["seen"])
            for cand in next_urls(url, today):
                if cand in sources:
                    continue  # al als bron in de tabel
                if probe(cand, fp["kind"] == "pdf", fetch):
                    res.next_found.append((src, cand))
                if pause:
                    time.sleep(pause)
        if pause:
            time.sleep(pause)
    res.gone = sorted(set(state) - set(sources))
    res.stale = stale_suppliers(table, today)
    return res, new_state


# ---------------------------------------------------------------- rapport


def _who(src: Source) -> str:
    if src.suppliers:
        return ", ".join(sorted(src.suppliers))
    return ", ".join(sorted(src.uses))[:80]


def report(res: Result, today: date) -> str:
    L = [f"# Bronnencontrole {today.isoformat()}", ""]
    attention = len(res.changed) + len(res.next_found) + len(res.lost)
    L.append(
        f"{attention} bron(nen) vragen aandacht: {len(res.changed)} PDF gewijzigd, "
        f"{len(res.lost)} bedrag niet meer op de pagina, {len(res.next_found)} nieuwe kaart gevonden. "
        f"{len(res.changed_info)} webpagina's anders (ter info), {res.unchanged} ongewijzigd, "
        f"{len(res.new)} nieuw in de status, {len(res.unreachable)} niet bereikbaar."
    )
    L.append("")
    L.append("Het script past geen bedragen aan. Werk de tabel met de hand bij vanuit de eigen bron.")
    if res.next_found:
        L += ["", "## Nieuwe kaart gevonden", "", "| Leverancier | Nieuwe URL |", "|---|---|"]
        for src, cand in res.next_found:
            L.append(f"| {_who(src)} | {cand} |")
    if res.changed:
        L += ["", "## PDF gewijzigd", ""]
        for src, _prev, _fp in res.changed:
            L.append(f"- **{_who(src)}**: {src.url}")
    if res.lost:
        L += ["", "## Bedrag niet meer op de pagina", "", "Deze tabelbedragen stonden eerst op de pagina en nu niet meer.", ""]
        for src, lost in res.lost:
            L.append(f"- **{_who(src)}**: {src.url} ({', '.join(_fmt(v) for v in lost)})")
    if res.stale:
        L += ["", "## Mogelijk verouderd", ""]
        for sid, why in res.stale:
            L.append(f"- {sid}: {why}")
    if res.changed_info:
        L += ["", "## Webpagina's anders (ter info)", "",
              "Getallen op de pagina veranderd, maar de tabelbedragen staan er nog (of stonden er nooit letterlijk). Vaak actuele prijzen of voorbeelden.", ""]
        for src, prev, fp in res.changed_info:
            old, new = set(prev.get("numbers") or []), set(fp["numbers"])
            plus, minus = sorted(new - old), sorted(old - new)
            bits = []
            if plus:
                bits.append("erbij: " + ", ".join(plus[:10]) + (" …" if len(plus) > 10 else ""))
            if minus:
                bits.append("weg: " + ", ".join(minus[:10]) + (" …" if len(minus) > 10 else ""))
            L.append(f"- {_who(src)}: {src.url}" + (f" ({'; '.join(bits)})" if bits else ""))
    if res.unreachable:
        L += ["", "## Niet bereikbaar", "", "Kan tijdelijk zijn of een blokkade van de site voor GitHub; controleer met de hand.", ""]
        for src, err in res.unreachable:
            L.append(f"- {_who(src)}: {src.url} ({err})")
    if res.new:
        L += ["", "## Nieuw in de status (eerste meting)", ""]
        for src in res.new:
            L.append(f"- {_who(src)}: {src.url}")
    if res.gone:
        L += ["", "## Niet meer in de tabel (uit de status gehaald)", ""]
        L += [f"- {u}" for u in res.gone]
    return "\n".join(L) + "\n"


def _fmt(v: float) -> str:
    return f"{v:g}"


def needs_attention(res: Result) -> bool:
    return bool(res.changed or res.next_found or res.lost)


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", help="schrijf het rapport naar dit bestand")
    ap.add_argument("--update", action="store_true", help="werk data/source_state.json bij")
    ap.add_argument("--today", help="datum (JJJJ-MM-DD), voor tests")
    ap.add_argument("--attention-file", help="schrijf 'ja' of 'nee' naar dit bestand")
    a = ap.parse_args(argv)

    today = date.fromisoformat(a.today) if a.today else date.today()
    table = json.loads(TABLE.read_text(encoding="utf-8"))
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    res, new_state = run(table, state.get("sources", {}), today)
    text = report(res, today)
    if a.report:
        Path(a.report).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    if a.attention_file:
        Path(a.attention_file).write_text("ja" if needs_attention(res) else "nee")
    if a.update:
        STATE.write_text(
            json.dumps({"sources": new_state}, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
