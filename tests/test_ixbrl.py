"""Analyseur iXBRL (#50) — documents synthétiques minuscules, hors réseau."""

from __future__ import annotations

import io
import zipfile

import pytest

from obole.data import ixbrl

_HEADER = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"
      xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:xbrli="http://www.xbrl.org/2003/instance"
      xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
      xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
      xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12"
      xmlns:ixt4="http://www.xbrl.org/inlineXBRL/transformation/2011-07-31"
      xmlns:ixt5="http://www.xbrl.org/inlineXBRL/transformation/2015-02-26"
      xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
      xmlns:ifrs="http://xbrl.ifrs.org/taxonomy/2023-03-23/ifrs-full"
      xmlns:ifrs-full="http://xbrl.ifrs.org/taxonomy/2023-03-23/ifrs-full"
      xmlns:ext="http://example.com/ext">
<head><title>Test</title></head>
<body>
<ix:header><ix:hidden>
<xbrli:context id="c_inst_2025">
  <xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
</xbrli:context>
<xbrli:context id="c_dur_2025">
  <xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period>
</xbrli:context>
<xbrli:context id="c_dur_2024">
  <xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period>
</xbrli:context>
<xbrli:context id="c_h1_2025">
  <xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-06-30</xbrli:endDate></xbrli:period>
</xbrli:context>
<xbrli:context id="c_dim_segment">
  <xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier>
    <xbrli:segment><xbrldi:explicitMember dimension="ext:Axis">ext:Member</xbrldi:explicitMember></xbrli:segment>
  </xbrli:entity>
  <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
</xbrli:context>
<xbrli:context id="c_dim_scenario">
  <xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
  <xbrli:scenario><xbrldi:typedMember dimension="ext:Axis"><ext:Value>X</ext:Value></xbrldi:typedMember></xbrli:scenario>
</xbrli:context>
<xbrli:unit id="u_eur"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
<xbrli:unit id="u_shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
<xbrli:unit id="u_eps"><xbrli:divide>
  <xbrli:unitNumerator><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unitNumerator>
  <xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator>
</xbrli:divide></xbrli:unit>
</ix:hidden></ix:header>
"""

_FOOTER = "</body></html>"


def _doc(body: str, header: str = _HEADER) -> io.BytesIO:
    return io.BytesIO((header + body + _FOOTER).encode("utf-8"))


def _fact(**attrs: str) -> str:
    parts = []
    for key, value in attrs.items():
        attr = {"context_ref": "contextRef", "unit_ref": "unitRef"}.get(key, key)
        parts.append(f"{attr}='{value}'")
    return "<ix:nonFraction " + " ".join(parts) + ">"


def test_extracts_duration_instant_units_scale_sign_decimals():
    body = """
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="-3" scale="6" format="ixt:num-comma-decimal">57 922</ix:nonFraction>
    <ix:nonFraction name="ifrs:ProfitLoss" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" sign="-" format="ixt:num-dot-decimal">1,234.5</ix:nonFraction>
    <ix:nonFraction name="ifrs:Assets" contextRef="c_inst_2025" unitRef="u_eur"
                    decimals="-3" format="ixt:num-dot-decimal">120000</ix:nonFraction>
    <ix:nonFraction name="ifrs:NumberOfShares" contextRef="c_inst_2025" unitRef="u_shares"
                    decimals="0" format="ixt:numdotdecimal">365000000</ix:nonFraction>
    <ix:nonFraction name="ifrs:EarningsPerShare" contextRef="c_dur_2025" unitRef="u_eps"
                    decimals="2" format="ixt:num-dot-decimal">4.25</ix:nonFraction>
    <ix:nonFraction name="ext:CustomMetric" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">42</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    assert parsed.status == "ok"
    assert parsed.period_end == "2025-12-31"
    assert parsed.fact_count == 6
    facts = {fact.concept: fact for fact in parsed.facts}
    assert facts["ifrs-full:Revenue"].value == 57_922_000_000
    assert facts["ifrs-full:Revenue"].period_start == "2025-01-01"
    assert facts["ifrs-full:Revenue"].period_end == "2025-12-31"
    assert facts["ifrs-full:Revenue"].unit == "iso4217:EUR"
    assert facts["ifrs-full:Revenue"].decimals == -3
    assert facts["ifrs-full:ProfitLoss"].value == -1234.5
    assert facts["ifrs-full:Assets"].period_start is None
    assert facts["ifrs-full:Assets"].period_end == "2025-12-31"
    assert facts["ifrs-full:NumberOfShares"].unit == "xbrli:shares"
    assert facts["ifrs-full:EarningsPerShare"].unit == "iso4217:EUR/xbrli:shares"
    assert "ext:CustomMetric" in facts
    assert parsed.prefixes == frozenset({"ifrs-full", "ext"})


def test_formats_separators_thousands_and_zero_dash():
    body = """
    <ix:nonFraction name="ifrs-full:ConceptA" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="1" format="ixt:num-dot-decimal">1,234.5</ix:nonFraction>
    <ix:nonFraction name="ifrs-full:ConceptB" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="1" format="ixt:num-comma-decimal">1.234,5</ix:nonFraction>
    <ix:nonFraction name="ifrs-full:ConceptC" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="1" format="ixt4:numdotdecimal">1\u202f234.5</ix:nonFraction>
    <ix:nonFraction name="ifrs-full:ConceptD" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="1" format="ixt5:numcommadecimal">1\xa0234,5</ix:nonFraction>
    <ix:nonFraction name="ifrs-full:ConceptE" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">1 234.5</ix:nonFraction>
    <ix:nonFraction name="ifrs-full:ConceptF" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:zerodash">\u2014</ix:nonFraction>
    <ix:nonFraction name="ifrs-full:ConceptG" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:fixed-zero">-</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    facts = {fact.concept: fact.value for fact in parsed.facts}
    for concept in ("ConceptA", "ConceptB", "ConceptC", "ConceptD", "ConceptE"):
        assert facts[f"ifrs-full:{concept}"] == 1234.5
    assert facts["ifrs-full:ConceptF"] == 0.0
    assert facts["ifrs-full:ConceptG"] == 0.0


def test_nested_tags_single_quotes_nil_and_dimensional_exclusion():
    body = """
    <ix:nonFraction name='ifrs:Revenue' contextRef='c_dur_2025' unitRef='u_eur'
                    decimals='2' format='ixt:num-comma-decimal'>1<span>234</span><ix:exclude>999</ix:exclude>,56</ix:nonFraction>
    <ix:nonFraction name="ifrs:ProfitLoss" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">99</ix:nonFraction>
    <ix:nonFraction name="ifrs:Assets" contextRef="c_dim_segment" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">500</ix:nonFraction>
    <ix:nonFraction name="ifrs:Liabilities" contextRef="c_dim_scenario" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">600</ix:nonFraction>
    <ix:nonFraction name="ifrs:Equity" contextRef="c_inst_2025" unitRef="u_eur"
                    xsi:nil="true" decimals="0" format="ixt:num-dot-decimal">0</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    facts = {fact.concept: fact for fact in parsed.facts}
    assert set(facts) == {"ifrs-full:Revenue", "ifrs-full:ProfitLoss"}
    assert facts["ifrs-full:Revenue"].value == 1234.56
    assert facts["ifrs-full:ProfitLoss"].value == 99.0


def test_duplicate_contradictory_keeps_most_precise_and_warns(monkeypatch):
    warnings: list[tuple] = []
    monkeypatch.setattr(ixbrl.logger, "warning", lambda *args, **kwargs: warnings.append(args))
    body = """
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="-3" format="ixt:num-dot-decimal">100</ix:nonFraction>
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">120</ix:nonFraction>
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">120</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    assert parsed.fact_count == 1
    assert parsed.facts[0].value == 120
    assert parsed.facts[0].decimals == 0
    assert len(warnings) == 1
    assert "contradictoire" in warnings[0][0]


def test_semiannual_duration_is_not_annual():
    body = """
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_h1_2025" unitRef="u_eur"
                    decimals="-3" format="ixt:num-dot-decimal">30000</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    assert parsed.status == "not_annual"
    assert parsed.period_end is None
    assert parsed.fact_count == 1


def test_exercise_is_latest_annual_end_even_when_comparatives_dominate():
    # Crédit Agricole 2025 : plus de faits comparatifs 2024 que de faits 2025.
    body = """
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="-6" format="ixt:num-dot-decimal">28079</ix:nonFraction>
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2024" unitRef="u_eur"
                    decimals="-6" format="ixt:num-dot-decimal">27181</ix:nonFraction>
    <ix:nonFraction name="ifrs:ProfitLoss" contextRef="c_dur_2024" unitRef="u_eur"
                    decimals="-6" format="ixt:num-dot-decimal">8154</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    assert parsed.status == "ok"
    assert parsed.period_end == "2025-12-31"


def test_no_ifrs_full_fact_is_not_esef():
    body = """
    <ix:nonFraction name="ext:CustomMetric" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="0" format="ixt:num-dot-decimal">42</ix:nonFraction>
    """
    parsed = ixbrl.parse_document(_doc(body))
    assert parsed.status == "not_esef"
    assert parsed.period_end is None


def test_html_named_entities_are_translated(monkeypatch):
    # AXA 2020 : `&nbsp;` et consorts, inconnus du XML. Petits blocs pour couper
    # une entité entre deux lectures.
    body = """
    <p>Chiffre&nbsp;d&rsquo;affaires &amp; r&eacute;sultat</p>
    <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                    decimals="-6" format="ixt:num-dot-decimal">91&nbsp;139</ix:nonFraction>
    """
    raw = _doc(body)
    original_read = raw.read
    monkeypatch.setattr(raw, "read", lambda size=-1: original_read(7))
    parsed = ixbrl.parse_document(raw)
    assert parsed.status == "ok"
    assert parsed.facts[0].value == 91_139


def test_malformed_html_raises_explicit_error():
    stream = io.BytesIO(b"<html><body><p>non ferm\xc3\xa9</body></html>")
    with pytest.raises(ixbrl.IXBRLError, match="mal formé"):
        ixbrl.parse_document(stream)


def _zip(files: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    buffer.seek(0)
    return buffer


def test_package_reads_report_member_in_stream_and_html_single_quotes():
    doc = _doc(
        """
        <ix:nonFraction name='ifrs:Revenue' contextRef='c_dur_2025' unitRef='u_eur'
                        decimals='-3' format='ixt:num-dot-decimal'>57922</ix:nonFraction>
        """
    ).getvalue()
    package = _zip({"pkg/reports/report.html": doc, "pkg/reports/notes.txt": b"x"})
    parsed = ixbrl.parse_source(package)
    assert parsed.status == "ok"
    assert parsed.period_end == "2025-12-31"
    assert parsed.facts[0].concept == "ifrs-full:Revenue"


def test_package_without_reports_folder_falls_back_to_any_report():
    # Paquets ESEF 2020 (avant la norme des report packages) : pas de `reports/`.
    doc = _doc(
        """
        <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                        decimals="-3" format="ixt:num-dot-decimal">1</ix:nonFraction>
        """
    ).getvalue()
    package = _zip({"axa-2020/META-INF/x.html": b"<p/>", "axa-2020/axa-2020.html": doc})
    parsed = ixbrl.parse_package(package)
    assert parsed.status == "ok"


def test_nested_package_wins_over_loose_viewer_html():
    # AXA 2020 : visionneuse HTML (non XML) + vrai paquet ESEF imbriqué.
    doc = _doc(
        """
        <ix:nonFraction name="ifrs:Revenue" contextRef="c_dur_2025" unitRef="u_eur"
                        decimals="-3" format="ixt:num-dot-decimal">96</ix:nonFraction>
        """
    ).getvalue()
    inner = _zip({"axa-2020/reports/axa.xhtml": doc}).getvalue()
    outer = _zip(
        {
            "DEPOT/viewer.html": b"<html><script>if (a < b) {}</script></html>",
            "DEPOT/axa-2020-12-31AR.zip": inner,
            "__MACOSX/DEPOT/._axa-2020-12-31AR.zip": b"junk",
        }
    )
    parsed = ixbrl.parse_package(outer)
    assert parsed.status == "ok"
    assert parsed.facts[0].value == 96


def test_package_without_report_is_not_esef():
    package = _zip({"pkg/reports/readme.txt": b"aucun rapport"})
    parsed = ixbrl.parse_package(package)
    assert parsed.status == "not_esef"
    assert parsed.fact_count == 0


def test_invalid_zip_raises_ixbrl_error():
    with pytest.raises(ixbrl.IXBRLError, match="ZIP invalide"):
        ixbrl.parse_package(io.BytesIO(b"PK\x03\x04pas un zip complet"))
