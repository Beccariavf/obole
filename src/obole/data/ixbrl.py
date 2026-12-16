"""Analyseur iXBRL ciblé pour les dépôts ESEF (#50).

Aucun accès réseau ni base : le module reçoit un flux binaire (document XHTML
ou paquet ZIP) et rend les faits numériques **non dimensionnels** + quelques
métadonnées (nombre de faits, préfixes de concepts, exercice détecté).

Périmètre volontairement sobre (bibliothèque standard uniquement, lecture en
flux avec `xml.etree.ElementTree.iterparse` et nettoyage des éléments traités) :

- `ix:nonFraction` uniquement ; les balises imbriquées sont concaténées ;
- contextes instant / durée (`xbrli:instant`, `startDate`/`endDate`) ; un
  contexte dimensionnel (`xbrldi:*` dans `segment`/`scenario`) est exclu ;
- unités (`measure`, ratio `divide` -> `numerateur/denominateur`) ;
- `scale`, `sign="-"`, `decimals`, `xsi:nil` ;
- formats usuels : point ou virgule décimale, `zerodash`/`fixed-zero`, quels
  que soient les préfixes/espaces de noms ixt v4/v5 ;
- concepts normalisés : la taxonomie IFRS devient `ifrs-full:Nom` quel que soit
  le préfixe local ; un préfixe d'extension est conservé tel quel ;
- doublons `(concept, période, unité)` : une seule valeur, la plus précise
  (`decimals` le plus grand) ; une contradiction est journalisée en WARNING.

Le document doit être du XHTML **bien formé** : un `.html` mal formé lève
`IXBRLError` (aucun parseur HTML tolérant n'est tenté).
"""

from __future__ import annotations

import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import IO
from xml.etree import ElementTree as ET

from obole import config
from obole.observability import get_logger, safe_label

logger = get_logger(__name__)

# Espaces de noms XBRL/iXBRL rencontrés selon les millésimes de taxonomie.
_XBRLDI_NS = "http://xbrl.org/2006/xbrldi"
_SPECIAL_TAGS = {"nonFraction", "context", "unit"}
_ZERO_FORMATS = {"zerodash", "zero-dash", "fixed-zero", "fixedzero"}
_SPACE_CHARS = {" ", "\t", "\r", "\n", "\u00a0", "\u202f", "\u2009", "\u2007"}


class IXBRLError(ValueError):
    """Document iXBRL illisible (XML mal formé ou paquet ZIP invalide)."""


@dataclass(frozen=True)
class Fact:
    """Un fait numérique non dimensionnel extrait d'un document iXBRL."""

    concept: str
    period_start: str | None
    period_end: str
    unit: str
    value: float
    decimals: int | None


@dataclass
class ParsedDocument:
    """Résultat de l'analyse d'un document (ou d'un paquet) ESEF."""

    facts: list[Fact]
    fact_count: int
    prefixes: frozenset[str]
    period_end: str | None
    status: str


@dataclass(frozen=True)
class _Context:
    period_start: str | None
    period_end: str
    dimensional: bool


@dataclass(frozen=True)
class _RawFact:
    concept: str
    context_ref: str
    unit_ref: str | None
    value: float
    decimals: int | None


def _local(tag: str) -> str:
    """Nom local d'une balise/attribut Clark (`{ns}local` -> `local`)."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _namespace(tag: str) -> str:
    if tag.startswith("{") and "}" in tag:
        return tag[1 : tag.index("}")]
    return ""


def _attr(elem: ET.Element, name: str) -> str | None:
    """Attribut par nom local (les attributs XBRL sont sans espace de noms)."""
    value = elem.get(name)
    if value is not None:
        return value
    for key, val in elem.attrib.items():
        if _local(key) == name:
            return val
    return None


def _find_descendant_text(elem: ET.Element, local: str) -> str | None:
    for child in elem.iter():
        if _local(child.tag) == local:
            text = (child.text or "").strip()
            if text:
                return text
    return None


def _clean_text(text: str) -> str:
    return "".join(ch for ch in text if ch not in _SPACE_CHARS and not ch.isspace())


def _parse_number(text: str, fmt: str) -> float | None:
    """Convertit le texte d'un `ix:nonFraction` selon son format ixt."""
    fmt = fmt.lower()
    if fmt in _ZERO_FORMATS:
        return 0.0
    cleaned = _clean_text(text)
    if not cleaned:
        return None
    comma_decimal = "comma" in fmt
    dot_decimal = "dot" in fmt
    if comma_decimal and not dot_decimal:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif dot_decimal and not comma_decimal:
        cleaned = cleaned.replace(",", "")
    else:
        # Format absent ou inconnu : le dernier séparateur présent est décimal.
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned and "." not in cleaned:
            cleaned = cleaned.replace(",", ".")
    if cleaned.count(".") > 1:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_decimals(raw: str | None) -> int | None:
    if raw is None:
        return None
    value = raw.strip().upper()
    if not value:
        return None
    if value in {"INF", "INFINITY"}:
        return config.ESEF_DECIMALS_INF
    try:
        return int(value)
    except ValueError:
        return None


def _normalize_concept(name: str, namespaces: dict[str, str]) -> str | None:
    """`ifrs-full:...` pour la taxonomie IFRS, préfixe d'extension conservé."""
    if ":" in name:
        prefix, local = name.split(":", 1)
        prefix, local = prefix.strip(), local.strip()
    else:
        prefix, local = "", name.strip()
    if not local:
        return None
    uri = namespaces.get(prefix, "")
    if prefix == "ifrs-full" or "ifrs-full" in uri:
        return f"ifrs-full:{local}"
    return f"{prefix}:{local}" if prefix else local


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _duration_days(start: str, end: str) -> int | None:
    start_date = _parse_date(start)
    end_date = _parse_date(end)
    if start_date is None or end_date is None:
        return None
    return (end_date - start_date).days


def _parse_context(elem: ET.Element) -> _Context | None:
    dimensional = any(
        _namespace(child.tag) == _XBRLDI_NS
        or _local(child.tag) in {"explicitMember", "typedMember"}
        for child in elem.iter()
    )
    instant = _find_descendant_text(elem, "instant")
    if instant:
        return _Context(None, instant, dimensional)
    start = _find_descendant_text(elem, "startDate")
    end = _find_descendant_text(elem, "endDate")
    if start and end:
        return _Context(start, end, dimensional)
    return None


def _parse_unit(elem: ET.Element) -> str:
    divide = next((child for child in elem.iter() if _local(child.tag) == "divide"), None)
    if divide is not None:
        numerator: list[str] = []
        denominator: list[str] = []
        zone = 0  # 0 = hors zone, 1 = numérateur, 2 = dénominateur
        for child in divide.iter():
            local = _local(child.tag)
            if local == "unitNumerator":
                zone = 1
            elif local == "unitDenominator":
                zone = 2
            elif local == "measure" and (child.text or "").strip():
                measure = (child.text or "").strip()
                (numerator if zone == 1 else denominator).append(measure)
        if numerator and denominator:
            return f"{'*'.join(numerator)}/{'*'.join(denominator)}"
        if numerator:
            return "*".join(numerator)
    measures = [
        (child.text or "").strip()
        for child in elem.iter()
        if _local(child.tag) == "measure" and (child.text or "").strip()
    ]
    if not measures:
        return ""
    return "*".join(measures) if len(measures) > 1 else measures[0]


def _visible_text(node: ET.Element, *, excluded: bool = False) -> str:
    """Texte d'un fait, en ignorant les sous-arbres `ix:exclude`."""
    if _local(node.tag) == "exclude":
        excluded = True
    parts: list[str] = []
    if not excluded and node.text:
        parts.append(node.text)
    for child in node:
        parts.append(_visible_text(child, excluded=excluded))
        if not excluded and child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _process_fact(elem: ET.Element, namespaces: dict[str, str]) -> _RawFact | None:
    if (_attr(elem, "nil") or "").strip().lower() in {"true", "1"}:
        return None
    name = _attr(elem, "name")
    if not name:
        return None
    concept = _normalize_concept(name, namespaces)
    if concept is None:
        return None
    context_ref = _attr(elem, "contextRef")
    if not context_ref:
        return None
    fmt = _attr(elem, "format") or ""
    fmt_local = _local(fmt.split(":", 1)[-1]) if ":" in fmt else fmt
    text = _visible_text(elem)
    value = _parse_number(text, fmt_local)
    if value is None:
        return None
    if (_attr(elem, "sign") or "").strip() == "-":
        value = -value
    scale_raw = _attr(elem, "scale")
    if scale_raw is not None:
        try:
            value *= 10 ** int(scale_raw.strip())
        except ValueError:
            return None
    decimals = _parse_decimals(_attr(elem, "decimals"))
    return _RawFact(
        concept=concept,
        context_ref=context_ref.strip(),
        unit_ref=(_attr(elem, "unitRef") or "").strip() or None,
        value=value,
        decimals=decimals,
    )


def _precision(decimals: int | None) -> float:
    """Comparaison de précision : `decimals` plus grand = plus précis."""
    return float("-inf") if decimals is None else float(decimals)


def _dedupe(raw_facts: list[_RawFact], contexts: dict[str, _Context], units: dict[str, str]):
    kept: dict[tuple[str, str | None, str, str], Fact] = {}
    for raw in raw_facts:
        context = contexts.get(raw.context_ref)
        if context is None or context.dimensional:
            continue
        unit = units.get(raw.unit_ref, "") if raw.unit_ref else ""
        fact = Fact(
            concept=raw.concept,
            period_start=context.period_start,
            period_end=context.period_end,
            unit=unit,
            value=raw.value,
            decimals=raw.decimals,
        )
        key = (fact.concept, fact.period_start, fact.period_end, fact.unit)
        previous = kept.get(key)
        if previous is None:
            kept[key] = fact
            continue
        if previous.value != fact.value:
            logger.warning(
                "Fait iXBRL contradictoire %s (%s -> %s, unité %s) : %s vs %s, "
                "garde la plus précise (decimals %s / %s)",
                safe_label(fact.concept),
                safe_label(fact.period_start),
                safe_label(fact.period_end),
                safe_label(fact.unit),
                previous.value,
                fact.value,
                previous.decimals,
                fact.decimals,
            )
        if _precision(fact.decimals) > _precision(previous.decimals):
            kept[key] = fact
    return list(kept.values())


def _detect_exercise(facts: list[Fact]) -> tuple[str | None, str]:
    """Statut et exercice : fin la plus fréquente des durées ~12 mois IFRS."""
    ifrs_facts = [fact for fact in facts if fact.concept.startswith("ifrs-full:")]
    if not ifrs_facts:
        return None, "not_esef"
    annual_ends: Counter[str] = Counter()
    non_annual = 0
    for fact in ifrs_facts:
        if fact.period_start is None:
            continue
        days = _duration_days(fact.period_start, fact.period_end)
        if (
            days is not None
            and config.ESEF_ANNUAL_DURATION_MIN_DAYS <= days <= config.ESEF_ANNUAL_DURATION_MAX_DAYS
        ):
            annual_ends[fact.period_end] += 1
        else:
            non_annual += 1
    annual_total = sum(annual_ends.values())
    if annual_total and annual_total >= non_annual:
        return annual_ends.most_common(1)[0][0], "ok"
    return None, "not_annual"


def _empty(status: str) -> ParsedDocument:
    return ParsedDocument(
        facts=[],
        fact_count=0,
        prefixes=frozenset(),
        period_end=None,
        status=status,
    )


def parse_document(stream: IO[bytes]) -> ParsedDocument:
    """Analyse un document iXBRL (XHTML bien formé) lu en flux.

    Lève `IXBRLError` si le XML est mal formé.
    """
    namespaces: dict[str, str] = {}
    raw_facts: list[_RawFact] = []
    contexts: dict[str, _Context] = {}
    units: dict[str, str] = {}
    stack: list[ET.Element] = []
    special_depth = 0

    try:
        for event, elem in ET.iterparse(stream, events=("start", "end", "start-ns")):
            if event == "start-ns":
                prefix, uri = elem
                namespaces[prefix or ""] = uri
                continue
            if event == "start":
                stack.append(elem)
                if _local(elem.tag) in _SPECIAL_TAGS:
                    special_depth += 1
                continue
            if event != "end":
                continue
            element = elem
            local = _local(element.tag)
            stack.pop()
            if local in _SPECIAL_TAGS:
                if local == "context":
                    ident = _attr(element, "id")
                    context = _parse_context(element)
                    if ident and context is not None:
                        contexts[ident.strip()] = context
                elif local == "unit":
                    ident = _attr(element, "id")
                    if ident:
                        units[ident.strip()] = _parse_unit(element)
                else:
                    fact = _process_fact(element, namespaces)
                    if fact is not None:
                        raw_facts.append(fact)
                special_depth -= 1
                element.clear()
            elif special_depth == 0:
                element.clear()
            if special_depth == 0 and stack:
                try:
                    stack[-1].remove(element)
                except ValueError:
                    pass
    except ET.ParseError as exc:
        raise IXBRLError(f"XML iXBRL mal formé : {exc}") from exc

    facts = _dedupe(raw_facts, contexts, units)
    period_end, status = _detect_exercise(facts)
    prefixes = frozenset(fact.concept.split(":", 1)[0] for fact in facts if ":" in fact.concept)
    return ParsedDocument(
        facts=facts,
        fact_count=len(facts),
        prefixes=prefixes,
        period_end=period_end,
        status=status,
    )


def _select_document_member(names: list[str]) -> str | None:
    """Membre `*/reports/*.xhtml|*.html` du paquet (priorité `.xhtml`)."""
    candidates: list[tuple[int, str]] = []
    for name in names:
        lower = name.lower()
        if not (lower.endswith(".xhtml") or lower.endswith(".html")):
            continue
        parts = [part.lower() for part in name.split("/")]
        if len(parts) < 2 or "reports" not in parts[:-1]:
            continue
        priority = 0 if lower.endswith(".xhtml") else 1
        candidates.append((priority, name))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][1]


def parse_package(stream: IO[bytes]) -> ParsedDocument:
    """Ouvre un paquet `.zip`/`.xbri` en flux et analyse son document iXBRL.

    Aucune extraction disque : seul le membre du rapport est lu depuis le ZIP.
    Un paquet sans document `reports/*.xhtml|*.html` rend `not_esef`.
    Lève `IXBRLError` si le ZIP ou le document est illisible.
    """
    try:
        with zipfile.ZipFile(stream) as archive:
            member = _select_document_member(archive.namelist())
            if member is None:
                return _empty("not_esef")
            with archive.open(member) as document:
                return parse_document(document)
    except zipfile.BadZipFile as exc:
        raise IXBRLError(f"paquet ESEF illisible (ZIP invalide) : {exc}") from exc


def parse_source(stream: IO[bytes]) -> ParsedDocument:
    """Analyse un flux : paquet ZIP (signature `PK`) ou document XHTML direct."""
    head = stream.read(4)
    try:
        stream.seek(0)
    except (AttributeError, OSError) as exc:
        raise IXBRLError(f"flux non repositionnable : {exc}") from exc
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return parse_package(stream)
    return parse_document(stream)
