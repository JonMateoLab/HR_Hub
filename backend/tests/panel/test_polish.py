"""Mi panel polish: human wording (no internal ids), default titles, traceability of a lens card."""

from __future__ import annotations

from app.api import lens_filters as LF
from app.panel import service as SV
from app.panel.models import PinLens
from app.panel.store import StoredCard
from tests.panel.support import answer, executed_plan
from tests.panel.test_service import _card, _consulta_card


class _T:
    """Just the fields default_consulta_title reads."""

    def __init__(self, question: str, understood: str | None) -> None:
        self.question = question
        self.view = {"understood": understood} if understood is not None else None


def _lens_card(lf: dict | None = None, filters: dict | None = None, section_id: str | None = None) -> StoredCard:
    return _card(
        "lens",
        {"lens": "cg-lead", "filters": filters or {}, "lens_filters": lf or {}, "section_id": section_id},
        {"lens_label": "CG Lead"},
    )


# ------------------------------------------------------------------------------------------------ D12 titles
def test_lens_default_title_without_filters_is_total_spp(synthetic_state):
    _, _, title, _ = SV.lens_definition(synthetic_state, PinLens(kind="lens", lens="cg-lead"))
    assert title == "CG Lead · Total SPP"


def test_lens_default_title_names_the_filters_in_words(synthetic_state):
    opts = {f.key: [o.value for o in f.options] for f in LF.options(synthetic_state, "cg-lead", {}, {})}
    value = opts["sub_cg"][0]
    _, _, title, _ = SV.lens_definition(
        synthetic_state, PinLens(kind="lens", lens="cg-lead", lens_filters={"sub_cg": value})
    )
    assert title == f"CG Lead · Sub-CG {value}"
    assert "PRD" not in title


def test_responsable_title_does_not_repeat_the_lens_name(synthetic_state):
    _, _, title, _ = SV.lens_definition(
        synthetic_state, PinLens(kind="lens", lens="responsable", lens_filters={"block": "JC"})
    )
    assert title == "Responsable JC"


def test_consulta_title_of_a_follow_up_uses_what_the_engine_understood():
    t = _T("¿Y por bloque?", "He entendido: Revenue por Responsable, en Spain.")
    assert SV.default_consulta_title(t) == "Revenue por Responsable, en Spain"


def test_consulta_title_of_a_full_question_is_the_question():
    q = "Dame una tabla de Revenue y CCI% por Sub-CG"
    assert SV.default_consulta_title(_T(q, "He entendido: otra cosa.")) == q


def test_consulta_title_falls_back_to_the_question_without_understood_and_is_capped():
    assert SV.default_consulta_title(_T("¿Y por bloque?", None)) == "¿Y por bloque?"
    long = "x" * 200
    assert len(SV.default_consulta_title(_T("¿Y?", f"He entendido: {long}."))) <= 120


# ------------------------------------------------------------------------------------------------ D5 wording
def test_stale_filter_message_names_filter_and_lens_in_words(synthetic_state):
    r = SV.render_card(synthetic_state, None, _lens_card({"sub_cg": "ZZZ"}))
    assert r.status == "stale"
    assert r.error == "Esta tarjeta ya no se puede recalcular: el filtro Sub-CG = ZZZ ya no existe en la lente CG Lead"
    assert "cg-lead" not in r.error and "desconocido" not in r.error


def test_stale_measure_message_is_plain(engine, synthetic_state):
    plan = executed_plan(answer(engine))
    plan["steps"][0]["measures"] = [{"key": "Foo"}]
    r = SV.render_card(synthetic_state, engine, _consulta_card(plan))
    assert r.status == "stale"
    assert "la medida «Foo» ya no existe" in r.error
    assert "catálogo" not in r.error and r.error.startswith(SV.STALE_PREFIX)


def test_how_sources_of_a_lens_card_are_human(synthetic_state):
    r = SV.render_card(synthetic_state, None, _lens_card())
    assert r.how and r.how.sources == ["Lente CG Lead · cabecera"]
    assert all("lens:" not in s and "cg-lead" not in s for s in r.how.sources)


def test_how_sources_of_a_consulta_card_have_no_tool_names(engine, synthetic_state):
    r = SV.render_card(synthetic_state, engine, _consulta_card(executed_plan(answer(engine))))
    assert r.how and all("." not in s and "_" not in s for s in r.how.sources), r.how.sources


# ------------------------------------------------------------------------------------------------ D6 traceability
def test_lens_how_lists_measures_with_units_perimeter_and_close(synthetic_state):
    r = SV.render_card(synthetic_state, None, _lens_card())
    how = r.how
    assert how and how.load_id
    kpis = r.lens["section"]["data"]["kpis"]
    assert kpis and len(how.measures) == len(kpis)
    first = kpis[0]
    assert how.measures[0].startswith(first["label"]) and first["value"]["unit"] in how.measures[0]
    assert any(p.startswith("Perímetro: ") for p in how.perimeter)
    assert any(r.period and r.period in p for p in how.perimeter), "the close must be stated"


def test_lens_how_perimeter_names_the_filters(synthetic_state):
    opts = {f.key: [o.value for o in f.options] for f in LF.options(synthetic_state, "cg-lead", {}, {})}
    v = opts["sub_cg"][0]
    r = SV.render_card(synthetic_state, None, _lens_card({"sub_cg": v}))
    assert any(f"Sub-CG = {v}" in p for p in r.how.perimeter)
