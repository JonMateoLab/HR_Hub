"""Close draft on a SYNTHETIC load: structure, placeholders, units, roles, downloads, verified prose polish.

TRACE: REQ FR-15; K-075; non-negotiables 2, 4, 6; ADR-0032
"""

from __future__ import annotations

import json
import re
from email import policy
from email.parser import BytesParser

import pytest

from app.close_draft import build_draft, render_eml, render_html, render_md
from app.close_draft import polish as P
from app.close_draft.render import PLACEHOLDER_RE

IDS = ["sales", "revenues", "cci", "missing_revenues", "additional", "summary"]


def test_sections_in_the_controllers_order(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    assert [s.id for s in d.sections] == IDS
    assert [s.title for s in d.sections][0] == "SALES"
    assert all(s.paragraphs for s in d.sections)


def test_everything_not_in_book1_is_a_visible_placeholder(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    text = "\n".join(p for s in d.sections for p in s.paragraphs)
    inline = PLACEHOLDER_RE.findall(text)
    assert len(inline) == len(d.placeholders) and len(inline) >= 10
    assert {p.kind for p in d.placeholders} == {"external", "cause"}
    for word in ("CoPQ", "Forecast", "LCI%", "TOW Mix", "S&C Mix", "QTD", "YTD"):
        assert any(word in p.text for p in d.placeholders), word
    for invented in ("RENFE", "Ferrovial", "25,3"):  # figures/causes of the email that Book1 cannot hold
        assert invented not in text


def test_every_figure_of_the_prose_is_a_fact(synth_state):
    from app.agents.consulta import verify as V

    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    calls = [{"result": [f.model_dump() for f in d.facts], "args": {}}]
    for s in d.sections:
        prose = PLACEHOLDER_RE.sub(" ", "\n\n".join(s.paragraphs))
        v = V.verify(prose, calls, {}, "")
        assert v.ok, (s.id, v.reasons)


def test_units_never_mixed_and_tables_are_consulta_shapes(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    assert {f.unit for f in d.facts} <= {"k$", "%", "bps", "ratio"}
    assert not any("k€" in f.display or "k€" in f.short for f in d.facts)
    tables = [c for s in d.sections for c in s.components if c["type"] == "table"]
    assert tables and all({"id", "columns", "rows", "total", "source"} <= set(t) for t in tables)
    summary = next(s for s in d.sections if s.id == "summary")
    assert [c["type"] for c in summary.components].count("kpi") == 3
    assert d.model_dump_json() == build_draft(synth_state).model_dump_json()  # deterministic


def test_small_accounts_bucket_is_labelled(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    labels = [r["label"] for s in d.sections for c in s.components if c["type"] == "table" for r in c["rows"]]
    assert "Pequeñas cuentas (sin cliente)" in labels and "0" not in labels


def test_api_roles_and_downloads(admin_client, monkeypatch):
    r = admin_client.get("/api/close-draft")
    assert r.status_code == 200, r.text
    body = r.json()
    assert [s["id"] for s in body["sections"]] == IDS
    assert body["placeholders"] and body["facts"] and body["prose"]["status"] == "off"
    md = admin_client.get("/api/close-draft.md")
    assert md.status_code == 200 and "## SALES" in md.text and "[causa: completar]" in md.text
    eml = admin_client.get("/api/close-draft.eml")
    assert eml.headers["content-type"].startswith("message/rfc822")
    msg = BytesParser(policy=policy.default).parsebytes(eml.content)
    assert msg["X-Unsent"] == "1" and msg["To"] is None and msg["Cc"] is None
    html = msg.get_body(preferencelist=("html",)).get_content()
    assert "<mark" in html and "SALES" in html


def test_renders_highlight_placeholders(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    assert render_html(d).count("<mark") == len(d.placeholders)
    assert "| Concepto |" in render_md(d)
    assert render_eml(d).startswith(b"Content-Type") or b"X-Unsent: 1" in render_eml(d)


class _Proc:
    def __init__(self, text: str):
        self.stdout = json.dumps({"result": text, "total_cost_usd": 0.0})
        self.stderr, self.returncode = "", 0


def _identity_runner(draft):
    """Fake `claude -p`: echoes the section's draft paragraphs (a legitimate rewrite)."""

    def run(cmd, input, **kw):  # noqa: A002
        body = re.search(r"<borrador[^>]*>\n(.*?)\n</borrador>", input, re.S).group(1)
        return _Proc(body)

    return run


def test_prose_polish_accepts_a_faithful_rewrite(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    out = P.polish(d, run=_identity_runner(d), claude_bin="claude")
    assert out.prose.status == "verified" and out.prose.applied
    assert all(v == "prosa" for v in out.prose.sections.values())


def test_prose_polish_rejects_invented_figures_and_lost_placeholders(synth_state):
    synth_state.ensure_loaded()
    d = build_draft(synth_state)

    def bad(cmd, input, **kw):  # noqa: A002
        return _Proc("Sales cerró en 99,9 M$ y todo va bien.")

    out = P.polish(d, run=bad, claude_bin="claude")
    assert out.prose.status == "rejected" and not out.prose.applied
    assert [s.paragraphs for s in out.sections] == [s.paragraphs for s in d.sections]  # deterministic kept
    assert all(v.startswith("determinista") for v in out.prose.sections.values())


def test_prose_polish_without_cli_is_unavailable(synth_state, monkeypatch):
    synth_state.ensure_loaded()
    monkeypatch.delenv("SPP_CLAUDE_BIN", raising=False)
    monkeypatch.setattr(P.shutil, "which", lambda _: None)
    out = P.polish(build_draft(synth_state))
    assert out.prose.status == "unavailable" and not out.prose.applied


def test_api_prose_toggle_never_spawns_the_cli_when_off(admin_client, monkeypatch):
    called = []
    monkeypatch.setattr("app.api.routers.close_draft.polish", lambda d: called.append(1) or d)
    admin_client.get("/api/close-draft")
    assert not called
    admin_client.get("/api/close-draft?prose=true")
    assert called


def test_viewers_get_403(admin_client, monkeypatch):
    monkeypatch.setenv("SPP_ADMINS", "someone-else")  # identity is read per request: tester is now a viewer
    for path in ("/api/close-draft", "/api/close-draft.md", "/api/close-draft.eml"):
        assert admin_client.get(path).status_code == 403


def test_bd_pct_rev_and_mixes_come_from_the_engine_not_from_placeholders(synth_state):
    """ADR-0032: BD% Rev is an engine KPI; TOW / S&C Mix are shares of the loaded Sep month (first month of the FY)."""
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    metrics = {(f.metric, f.unit) for f in d.facts}
    for m in ("BD% Rev", "TOW Mix Sales", "TOW Mix Revenue", "S&C Mix Sales", "S&C Mix Revenue"):
        assert (m, "%") in metrics, m
    assert not any("BD% Revenue MTD" in p.text or "BD% Revenue MTD" in p.hint for p in d.placeholders)
    bd = next(f for f in d.facts if f.metric == "BD% Rev")
    assert bd.value == pytest.approx(100 * d_total_bd_over_rev(synth_state), abs=0.01)
    # only the references that Book1 does not hold stay as placeholders
    assert any("plan de TOW Mix" in p.text for p in d.placeholders)
    assert any("objetivo de S&C Mix" in p.text for p in d.placeholders)


def test_mix_falls_back_to_a_placeholder_when_the_load_is_not_the_first_month(synth_state, monkeypatch):
    from app.close_draft import data as D

    monkeypatch.setattr(D, "FY_FIRST_MONTH", "Oct")
    synth_state.ensure_loaded()
    d = build_draft(synth_state)
    assert not any(f.metric.startswith(("TOW Mix", "S&C Mix")) for f in d.facts)
    assert any("TOW Mix YTD" in p.text for p in d.placeholders)


def d_total_bd_over_rev(state) -> float:
    cur = state.current()
    rec = state.repo.aggregate(
        {
            "measures": ["Business Development", "Revenue"],
            "group_by": [],
            "load_id": cur.load_id,
            "match": "raw",
        }
    )[0]
    return rec["Business Development"] / rec["Revenue"]
