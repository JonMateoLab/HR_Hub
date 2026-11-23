"""REAL-data gate (-m data): the generated draft vs the figures of the controller's real Sep FY27 close email.

The email figures are extracted from the .eml text programmatically (python `email`, no hand-typed numbers); each is
compared with the draft's fact at the displayed precision of the email (1 decimal in M$ / %, whole bps, 2 decimals
B2B). Known mismatches are LISTED WITH THEIR CAUSE and asserted exactly: a new mismatch fails, and so does a known
one that stops mismatching (the list must be kept honest).

TRACE: REQ FR-15; K-072; non-negotiable 3; ADR-0032
"""

from __future__ import annotations

import re
from email import policy
from email.parser import BytesParser

import pytest

from app.api.main import create_app
from app.api.state import AppState
from app.close_draft import build_draft
from app.paths import REPORTS_DIR, SOURCES_DIR

pytestmark = pytest.mark.data
EML = SOURCES_DIR / "email" / "FW_ PRD SPP Sep FY27 Close.eml"

# email key -> cause of the known mismatch with the engine (displayed precision)
KNOWN = {
    "sales": "El texto del email dice 31,2 M$ pero su propia tarjeta y tabla muestran $31,117K = 31,1 M$ "
    "(motor 31.116,94 k$, K-005): redondeo/errata del texto del controller.",
    "mobility_bps": "El email escribe -102 bps; su tabla Sub CG muestra -10,2 pp = -1.020 bps (falta un dígito en el texto).",
    "auto_supp_bps": "El email escribe -105 bps; su tabla muestra -10,1 pp (-1.005 bps con motor): falta un dígito en el texto.",
    "mr_bps": "El email dice 120 bps de impacto de Missing Revenues; el motor da 31,82 % - 30,57 % = +125 bps "
    "(el controller restó los % ya redondeados 31,8 - 30,6).",
}


def _num(s: str) -> float:
    s = s.replace("−", "-").replace("−", "-")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    return float(s)


@pytest.fixture(scope="module")
def email_text() -> str:
    if not EML.exists():
        pytest.skip(f"SKIPPED (not passed): email not found: {EML}")
    msg = BytesParser(policy=policy.default).parsebytes(EML.read_bytes())
    return msg.get_body(preferencelist=("plain",)).get_content()


@pytest.fixture(scope="module")
def draft(real_repo, tmp_path_factory):
    state = AppState(
        repo=real_repo,
        auto_book1=None,
        reports_dir=REPORTS_DIR,
        tracking_db=tmp_path_factory.mktemp("trk") / "t.sqlite",
        conversations_db=tmp_path_factory.mktemp("cv") / "c.sqlite",
    )
    create_app(state, autoload=False)
    state.ensure_loaded()
    return build_draft(state)


def _fact(d, metric: str, scope: str = "Total", unit: str | None = None):
    hits = [
        f for f in d.facts if f.metric == metric and f.scope == scope and (unit is None or f.unit == unit)
    ]
    assert hits, f"fact not in the draft: {metric} / {scope}"
    return hits[0]


def _m(d, metric, scope="Total") -> float:
    return round(_fact(d, metric, scope, "k$").value / 1000, 1)


def _email_figures(t: str) -> dict[str, float]:
    def g(pattern: str) -> float:
        m = re.search(pattern, t)
        assert m, pattern
        return _num(m.group(1))

    return {
        "sales": g(r"Sales:\s*\$([\d.,]+)m\s*\|"),
        "sales_bw": -g(r"Sales:[^\n]*B/\(W\) Plan:\s*\(-\$([\d.,]+)m\)"),
        "revenue_bw": -g(r"Revenue:[^\n]*B/\(W\) Plan:\s*\(-\$([\d.,]+)m\)"),
        "revenue": g(r"Revenue:\s*\$([\d.,]+)m\s*\|"),
        "cci_pct": g(r"CCI%:\s*([\d.,]+)%\s*\|"),
        "cci_bps_plan": -g(r"CCI%:[^\n]*B/\(W\) Plan:\s*\(-(\d+)bps\)"),
        "cci_bps_lfy": -g(r"B/\(W\) LFY:\s*\(-(\d+)bps\)"),
        "gilc_rev": g(r"GILC Revenue:\s*\+?([\d.,]+)%"),
        "b2b": g(r"B2B ratio stands at ([\d.,]+) MTD"),
        "mr": g(r"Missing Revenues of \$([\d.,]+)m remain open"),
        "rev_incl_mr": g(r"total Revenue reaches \$([\d.,]+)m"),
        "cci_incl_mr": g(r"CCI% improves to ([\d.,]+)%"),
        "mr_bps": g(r"impacting (\d+)bps MTD"),
        "ls_rev_bw": -g(r"LS \(-\$([\d.,]+)m adverse\)"),
        "top_client_rev_bw": -g(r"Top Client \(-\$([\d.,]+)m adverse\)"),
        "cgs_rev_bw": g(r"CGS was the standout performer, closing \$([\d.,]+)m above plan"),
        "ad_sales": g(r"A&D delivered strong Sales at \$([\d.,]+)m"),
        "portugal_sales": g(r"Portugal closed above expectations at \$([\d.,]+)m"),
        "trv_cci": g(r"Travel \(([\d.,]+)%,"),
        "trv_cci_bps": -g(r"Travel \([\d.,]+%, -(\d+)bps"),
        "mobility_cci": g(r"Mobility \(([\d.,]+)%,"),
        "mobility_bps": -g(r"Mobility \([\d.,]+%, -(\d+)bps"),
        "auto_supp_bps": -g(r"AUTO SUPP \([\d.,]+%, -(\d+)bps"),
        "ad_cci": g(r"A&D delivered a strong ([\d.,]+)% CCI%"),
        "ad_cci_bps": g(r"\(\+(\d+)bps vs plan\)"),
        "cgs_cci": g(r"CGS held well at ([\d.,]+)%"),
    }


def _engine(d) -> dict[str, float]:
    bps = lambda scope: _fact(d, "CCI% B/(W) Plan", scope, "bps").value  # noqa: E731
    pct = lambda scope: _num(_fact(d, "CCI%", scope, "%").short.removesuffix(" %"))  # noqa: E731
    return {
        "sales": _m(d, "Sales"),
        "sales_bw": _m(d, "Sales B/(W) Plan"),
        "revenue": _m(d, "Revenue"),
        "revenue_bw": _m(d, "Revenue B/(W) Plan"),
        "cci_pct": pct("Total"),
        "cci_bps_plan": bps("Total"),
        "cci_bps_lfy": _fact(d, "CCI% B/(W) LFY", "Total", "bps").value,
        "gilc_rev": _num(_fact(d, "Rev GILC%", "Total", "%").short.removeprefix("+").removesuffix(" %")),
        "b2b": _fact(d, "B2B", "Total").value,
        "mr": _m(d, "Missing Revenues"),
        "rev_incl_mr": _m(d, "Rev Total (Incl. Missing Rev)"),
        "cci_incl_mr": _num(_fact(d, "CCI% (incl. Missing Rev)", "Total", "%").short.removesuffix(" %")),
        "mr_bps": _fact(d, "Impacto de Missing Revenues en CCI%", "Total", "bps").value,
        "ls_rev_bw": _m(d, "Revenue B/(W) Plan", "Sub-CG=LS"),
        "top_client_rev_bw": _m(d, "Revenue B/(W) Plan", "Sub-CG=Top Client"),
        "cgs_rev_bw": _m(d, "Revenue B/(W) Plan", "Sub-CG=CGS"),
        "ad_sales": _m(d, "Sales", "Sub-CG=A&D"),
        "portugal_sales": _m(d, "Sales", "Sub-CG=PORTUGAL"),
        "trv_cci": pct("Sub-CG=TRV"),
        "trv_cci_bps": bps("Sub-CG=TRV"),
        "mobility_cci": pct("Sub-CG=MOBILITY"),
        "mobility_bps": bps("Sub-CG=MOBILITY"),
        "auto_supp_bps": bps("Sub-CG=AUTO SUPP"),
        "ad_cci": pct("Sub-CG=A&D"),
        "ad_cci_bps": bps("Sub-CG=A&D"),
        "cgs_cci": pct("Sub-CG=CGS"),
    }


def test_headline_figures_match_the_real_email(email_text, draft):
    email, engine = _email_figures(email_text), _engine(draft)
    assert (
        email["sales"] == 31.2 and email["b2b"] == 0.45
    )  # the figures named by the gate, read from the .eml
    assert email["revenue"] == 68.5 and email["cci_pct"] == 30.6
    engine["b2b"] = round(engine["b2b"], 2)
    mismatches = {k: (email[k], engine[k]) for k in email if abs(email[k] - engine[k]) > 1e-9}
    assert set(mismatches) == set(KNOWN), {
        "unexpected_or_resolved": sorted(set(mismatches) ^ set(KNOWN)),
        "values (email, engine)": mismatches,
    }
    assert mismatches["sales"] == (31.2, 31.1)  # the cause is in KNOWN["sales"]


def test_the_prose_states_the_headline_figures(draft):
    text = "\n".join(p for s in draft.sections for p in s.paragraphs)
    for needle in ("31,1 M$", "68,5 M$", "30,6 %", "0,45", "69,7 M$", "31,8 %", "−203 bps", "−251 bps"):
        assert needle in text, needle


def test_bd_pct_rev_and_mixes_match_the_real_email(email_text, draft):
    """ADR-0032: BD% Rev (engine KPI, ratio of sums, k$/k$) and the TOW / S&C Mix YTD of the email, at its precision.

    The email states them as YTD; Sep is the first month of the FY (Book1 holds only Sep / Q1), so YTD = MTD.
    TOW Mix = share of the Type of Work "Consulting"; S&C Mix = share of Service Dimension STRATEGY & CONSULTING.
    """
    t = email_text
    g = lambda pat: [_num(x) for x in re.search(pat, t).groups()]  # noqa: E731
    (bd,) = g(r"BD% Revenue:\s*([\d.,]+)%\s*MTD")
    tow_s, tow_r, tow_plan = g(r"TOW Mix YTD:\s*([\d.,]+)%\s*Sales\s*/\s*([\d.,]+)%\s*Rev[^(]*\(([\d.,]+)%\)")
    sc_s, sc_r, sc_target = g(r"S&C Mix YTD:\s*([\d.,]+)%\s*Sales\s*/\s*([\d.,]+)%\s*Rev[^(]*\(([\d.,]+)%\)")
    pct = lambda m: _fact(draft, m, "Total", "%").value  # noqa: E731
    assert round(pct("BD% Rev"), 1) == bd == 5.0
    assert round(pct("BD% Rev"), 2) == 5.05  # the value of the ledger / ADR-0032 (3.457,42 / 68.491,32)
    assert round(pct("TOW Mix Revenue"), 1) == tow_r == 49.3
    assert round(pct("TOW Mix Sales")) == tow_s == 38
    assert round(pct("S&C Mix Sales")) == sc_s == 18
    assert round(pct("S&C Mix Revenue")) == sc_r == 17
    # the references stay external: the plan / target of the email are not in Book1
    assert (tow_plan, sc_target) == (50.8, 20.0)
    refs = " ".join(p.text for p in draft.placeholders)
    assert "plan de TOW Mix" in refs and "objetivo de S&C Mix" in refs and "BD% Revenue" in refs
