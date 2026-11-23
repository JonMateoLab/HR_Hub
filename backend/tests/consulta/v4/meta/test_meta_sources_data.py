"""Meta sources on the REAL Sep FY27 close (`-m data`): every figure of a meta answer is the figure the portal page
shows, because it comes from the same function (design 18 §3, §5.4; ADR-0038). Each is also checked as a `Fact` with
request provenance (VC-01), and through the verifier by the end-to-end tests of `test_meta_e2e.py`."""

from __future__ import annotations

import shutil
from collections import Counter

import pytest

from app.agents.consulta.v4.meta.scope import Scope
from app.agents.consulta.v4.meta.sources import MetaSources, _Request
from app.agents.consulta.v4.outputs.meta import build_meta
from tests.consulta.v4.e2e_support import data_access

pytestmark = pytest.mark.data
WHOLE = Scope("todo el cierre")


@pytest.fixture(scope="module")
def data(real_tools):
    d = data_access(real_tools)
    from app.paths import REPORTS_DIR

    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPORTS_DIR / "reconciliation.json", d.state.reports_dir / "reconciliation.json")
    return d


def doc(data, source, scope=WHOLE, **kw):
    md = MetaSources(data).read(source, scope, **kw)
    return build_meta(md, data.load_id, data.period_label)


def display(od, label):
    f = next(f for f in od.facts if f.label == label)
    return f.display


def test_every_meta_fact_carries_a_request_and_the_load(data):
    for src in ("alerts", "alert_rules", "reconciliation", "data_quality", "load", "missing_rev_tracking"):
        od = doc(data, src)
        assert od.facts, src
        for f in od.facts:
            assert f.provenance.request_hashes and f.provenance.load_id == data.load_id, (src, f.id)


def test_alerts_are_the_portal_alerts_page(data):
    from app.api import lenses as L
    from app.api.routers import views

    d = data.state.current()
    page = views.alerts(_Request(data.state), None, None, {}, d)
    sev = Counter(a.severity for a in page.alerts)
    od = doc(data, "alerts")
    assert display(od, "Alertas") == str(len(page.alerts))
    assert display(od, "Alertas en ALERTA") == str(sev["ALERTA"])
    assert display(od, "Alertas en REVISAR") == str(sev["REVISAR"])
    g = L.grouped_alerts(list(page.alerts)).summary
    assert display(od, "Causas raíz") == str(g.n_groups)
    assert display(od, "Causas raíz en ALERTA") == str(g.alerta)
    for rc in g.by_rule:  # the page's by-rule chips
        assert display(od, rc.rule) in {str(rc.alerts), str(rc.groups)}


def test_alerts_by_severity_rule_lens_and_perimeter(data):
    from app.api import lenses as L

    whole = L.all_alerts(data.state, {})
    red = doc(data, "alerts", severity="ALERTA")
    assert display(red, "Alertas listadas") == str(sum(1 for a in whole if a.severity == "ALERTA"))
    rule = doc(data, "alerts", rule="missing-rev")
    assert display(rule, "Alertas listadas") == str(
        sum(1 for a in whole if a.id.split(":")[1] == "missing-rev")
    )
    lens = doc(data, "alerts", lens="top-clients")
    assert display(lens, "Alertas") == str(len(L.build_lens(data.state, "top-clients", {}).alerts))
    ls, _skipped = data.scoped_alerts({"Sub-CG": "LS"})
    assert display(doc(data, "alerts", Scope("Sub-CG = LS", filters={"Sub-CG": "LS"})), "Alertas") == str(
        len(ls)
    )
    off = doc(data, "alerts", rule="cci-vs-lfy")  # a DISABLED rule: said, no invented alert
    assert display(off, "Alertas listadas") == "0"
    assert any(b.template == "meta.alert_rules.off" for b in off.body)


def test_alert_rules_are_the_rulebook_with_the_disabled_ones(data):
    from app.api.routers import views

    book = views.alert_rules()
    od = doc(data, "alert_rules")
    assert display(od, "Reglas de alerta activas") == str(sum(r["enabled"] for r in book["rules"]))
    assert display(od, "Reglas de alerta desactivadas") == str(sum(not r["enabled"] for r in book["rules"]))
    one = doc(data, "alert_rules", rule="rev-vs-plan")
    thr = next(r for r in book["rules"] if r["id"] == "rev-vs-plan")
    assert display(one, f"Umbral de {thr['name']}") == "−5,00 %" and thr["threshold"] == -0.05


def test_reconciliation_is_the_page_per_sheet(data):
    from app.api.routers import tracking

    rep = tracking.reconciliation(_Request(data.state), data.state.current())
    od = doc(data, "reconciliation")
    for s in rep.sheets:
        assert display(od, f"Cuadre de {s.sheet}") == f"{s.match_pct * 100:.2f}".replace(".", ",") + " %"
    assert display(od, "Hojas comparadas") == str(len(rep.sheets))
    cl = doc(data, "reconciliation", sheet="cluster")
    assert [f.label for f in cl.facts if f.label.startswith("Cuadre de")] == ["Cuadre de Cluster"]


def test_reconciliation_not_measured_is_said_never_a_hundred(data, tmp_path):
    (data.state.reports_dir / "reconciliation.json").rename(tmp_path / "r.json")
    try:
        md = MetaSources(data).read("reconciliation", WHOLE)
        assert (
            md.state == "not_measured"
            and not md.rows
            and md.headline.template == "meta.reconciliation.not_measured"
        )
    finally:
        (tmp_path / "r.json").rename(data.state.reports_dir / "reconciliation.json")
        data.state._lens.clear()  # lenses built while the report was absent must not leak into the next test
        data.state._views.clear()


def test_data_quality_is_the_quality_page(data):
    from app.api.routers import loads

    rep = loads.quality(_Request(data.state), data.state.current())
    od = doc(data, "data_quality")
    assert display(od, "Bloqueos de calidad") == str(rep.verdict.blockers)
    assert display(od, "Avisos de calidad") == str(rep.verdict.warnings)
    for i in rep.issues:
        if i.count is not None:
            assert display(od, i.title) == f"{i.count:,}".replace(",", ".")


def test_load_is_the_manifest(data):
    m = data.state.current().manifest
    od = doc(data, "load")
    assert display(od, "Filas de Book1") == f"{m['rows']:,}".replace(",", ".")
    for t, n in m["rows_by_source"].items():
        assert display(od, f"Filas {t}") == f"{n:,}".replace(",", ".")
    texts = " ".join(b.template for b in od.body)
    assert "meta.load.file" in texts and od.labels  # the file and its sha are labels, never figures


def test_missing_rev_tracking_is_the_missing_rev_page(data):
    rows = data.missing_rows()
    od = doc(data, "missing_rev_tracking")
    assert display(od, "Partidas de Missing Rev") == str(len(rows))
    assert display(od, "Partidas sin revisar") == str(sum(1 for r in rows if r.recoverability is None))
    assert display(od, "Missing Rev").startswith(
        f"{sum(r.missing_revenue or 0 for r in rows):,.2f}".replace(",", "_")
        .replace(".", ",")
        .replace("_", ".")
    )
    one = doc(data, "missing_rev_tracking", Scope("Sub-CG = CGS", filters={"Sub-CG": "CGS"}))
    assert display(one, "Partidas de Missing Rev") == str(sum(1 for r in rows if r.sub_cg == "CGS"))


def test_owners_gives_the_code_and_says_the_names_are_not_in_the_data(data):
    md = MetaSources(data).read("owners", Scope("Responsable JMP", block="JMP"))
    assert md.headline.slots["codigo"] == "JMP" and md.body[0].template == "meta.owners.no_names"


def test_provenance_is_the_step_provenance_of_the_answer_in_force(data):
    from app.agents.consulta.v4.compile import compile_query
    from app.agents.consulta.v4.execute.executor import Executor
    from app.agents.consulta.v4.qpl import load_catalog
    from app.agents.consulta.v4.qpl.schema import Query

    cat = load_catalog()
    q = Query.model_validate({"steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}]}]})
    res = Executor(data.state.repo, cat, load_id=data.load_id).run(compile_query(q, cat))
    n = res.result("s1").provenance.n_rows
    od = build_meta(MetaSources(data).read("provenance", WHOLE, focus=q, cat=cat), data.load_id)
    assert display(od, "Filas de Book1 detrás de la cifra") == f"{n:,}".replace(",", ".")
    assert any("Revenue" in str(v) for v in od.labels.values())  # the measure and its Book1 columns
