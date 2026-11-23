"""Answer layer: golden es-ES text per output, figure token check, component shapes, 1-point degrade."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from app.agents.consulta.v4.answer import templates as T
from app.agents.consulta.v4.answer.render import render_answer, render_fallback, unbacked_figures
from tests.consulta.v4.answer import fixtures as fx
from tests.consulta.v4.answer.schema import validate_component

GOLDEN = Path(__file__).parent / "golden"


def _render(name: str):
    d, data = fx.ALL[name]()
    return d, data, render_answer(d, labels=fx.LABELS, component_data=data)


@pytest.mark.parametrize("name", sorted(fx.ALL))
def test_golden_text(name):
    r = _render(name)[2]
    path = GOLDEN / f"{name}.md"
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_text(r.answer_md + "\n", encoding="utf-8")
    assert r.answer_md + "\n" == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(fx.ALL))
def test_same_doc_same_bytes(name):
    d, data = fx.ALL[name]()
    a = render_answer(d, labels=fx.LABELS, component_data=data)
    b = render_answer(d, labels=fx.LABELS, component_data=data)
    assert a.answer_md == b.answer_md and a.components == b.components


@pytest.mark.parametrize("name", sorted(fx.ALL))
def test_no_figure_outside_the_doc(name):
    assert _render(name)[2].unbacked == []


def test_token_check_catches_a_hand_typed_figure():
    d, data = fx.valor()
    d["headline"]["slots"]["F_valor"] = "99.999,99 k$"  # literal, not a fact id
    r = render_answer(d, labels=fx.LABELS, component_data=data)
    assert "99.999,99" in r.unbacked
    assert unbacked_figures(
        "hola 1.234,56 k$", {"facts": [], "understood": "", "footer": "", "assumptions": [], "caveats": []}
    ) == ["1.234,56"]


@pytest.mark.parametrize("name", sorted(fx.ALL))
def test_components_valid_and_fenced(name):
    r = _render(name)[2]
    for c in r.components:
        validate_component(c)
        assert f'```ui\n{{"id": "{c["id"]}"}}\n```' in r.answer_md
    assert len(r.components) <= 2


def test_order_is_fixed_headline_body_ui_assumptions_caveats_footer():
    md = _render("valor")[2].answer_md
    idx = [md.index(x) for x in ("68.491,32", "```ui", "Asumo Revenue", "Incluye Pequeñas", "*Perímetro")]
    assert idx == sorted(idx)


def test_valor_headline_and_inline_pieces():
    md = _render("valor")[2].answer_md
    assert md.startswith(
        "Revenue de Cliente AIRBUS: 68.491,32 k$, +1.204,10 k$ frente a plan (+1,79 %); frente al año pasado -310,55 k$ (n/s: base PY 0,50 k€)."
    )


def test_one_point_chart_degrades_to_kpi_card():
    d, data = fx.ranking()
    data["ch_1"]["series"][0]["points"] = data["ch_1"]["series"][0]["points"][:1]
    r = render_answer(d, labels=fx.LABELS, component_data=data)
    assert [c["type"] for c in r.components] == ["kpi"]
    assert r.components[0]["value"]["display"] == "9.100,00 k$"
    assert r.choices[0]["type"] == "kpi" and r.choices[0]["rule"] == "v3-floor-kpi"
    assert f'{{"id": "{r.components[0]["id"]}"}}' in r.answer_md
    validate_component(r.components[0])


def test_stacked_bar_with_one_series_degrades():
    d, data = fx.composicion()
    data["ch_1"]["series"] = data["ch_1"]["series"][:1]
    assert [c["type"] for c in render_answer(d, labels=fx.LABELS, component_data=data).components] == ["kpi"]


def test_empty_table_and_missing_data_are_dropped():
    d, data = fx.conteo()
    data["tb_1"]["rows"] = []
    assert render_answer(d, labels=fx.LABELS, component_data=data).components == []
    assert render_answer(d, labels=fx.LABELS, component_data={}).components == []


def test_max_two_components():
    r = _render("acciones")[2]
    assert [c["id"] for c in r.components] == ["al_1", "tb_1"]


def test_subtitle_stamped_from_footer():
    for c in _render("valor")[2].components:
        assert c["subtitle"] == "Cliente AIRBUS · todos los Sub-CG · Sep FY27 (mes)"


def test_missing_slot_is_an_error_not_a_half_sentence():
    d, data = fx.valor()
    del d["headline"]["slots"]["F_valor"]
    with pytest.raises(T.TemplateError):
        render_answer(d, labels=fx.LABELS, component_data=data)


def test_pydantic_like_object_is_accepted():
    class Obj:
        def __init__(self, d):
            self.d = d

        def model_dump(self):
            return self.d

    d, data = fx.valor()
    assert (
        render_answer(Obj(d), labels=fx.LABELS, component_data=data).answer_md
        == render_answer(d, labels=fx.LABELS, component_data=data).answer_md
    )


def test_fallback_screen():
    md = render_fallback(
        "Revenue de Cliente AIRBUS · Sep FY27",
        "el cliente no se pudo ligar",
        ["Cliente AIRBUS", "Cliente BETA"],
    )
    assert md == (
        "He entendido: Revenue de Cliente AIRBUS · Sep FY27.\n\n"
        "No puedo confirmar que esto responda a tu pregunta: el cliente no se pudo ligar.\n\n"
        "¿Querías decir…?\n\n- Cliente AIRBUS\n- Cliente BETA\n- Reformular"
    )


# ---------------------------------------------------------------- templates and policy
def test_every_template_text_is_clean():
    cat = T.load_catalog()
    for t in cat.templates.values():
        assert not re.search(r"\d", re.sub(r"\{[^}]*\}", "", t.text)), t.id  # no figure is ever fixed text
        assert "no está en Book1" not in t.text
        assert t.style in T.STYLES


def test_no_slot_can_render_a_figure_without_f_prefix_convention():
    # figures enter only through F_* holes (or the N/M/n_mostrados counters, which the constructors pass as facts)
    for t in T.load_catalog().templates.values():
        for slot in t.slots:
            assert slot[:2] == "F_" or slot[0].islower() or slot in {"N", "M"} or slot == "F_dR", (t.id, slot)


def test_line_helpers():
    assert T.line("assumption.measure", medida="Revenue") == "Asumo Revenue."
    assert T.line("exclusion.small_accounts") == "Excluye las pequeñas cuentas (sin cliente)."
    assert T.line("caveat.missing_data", dato="el pipeline") == "Este extracto no incluye el pipeline."
    f = T.perimeter_footer("Sub-CG = LS · Sep FY27 (mes)")
    assert (
        f == "*Perímetro: Sub-CG = LS · Sep FY27 (mes)*"
        and T.perimeter_from_footer(f) == "Sub-CG = LS · Sep FY27 (mes)"
    )


@pytest.mark.parametrize(
    "kw,expected",
    [
        (dict(output="valor"), ["kpi"]),
        (dict(output="ranking", n_points=5), ["chart/bar"]),
        (dict(output="ranking", n_points=1), ["kpi"]),
        (dict(output="ranking", n_points=0), []),
        (dict(output="composicion", n_points=3, n_groups=3), ["chart/stacked_bar"]),
        (dict(output="composicion", n_points=3, n_groups=13), ["table"]),
        (dict(output="composicion", n_points=3, n_groups=3, shares=False), ["table"]),
        (dict(output="puente", n_points=5), ["chart/waterfall"]),
        (dict(output="puente", n_points=1), []),
        (dict(output="comparar", n_points=2, n_groups=2), ["table"]),
        (dict(output="comparar", n_points=4, n_groups=4), ["chart/bar"]),
        (dict(output="comparar", n_points=8, n_groups=8), ["table"]),
        (dict(output="conteo"), ["table"]),
        (dict(output="drivers"), ["table"]),
        (dict(output="acciones"), ["table"]),
        (dict(output="meta", meta_source="alerts"), ["table"]),
        (dict(output="meta", meta_source="reconciliation"), ["table"]),
    ],
)
def test_visual_policy_mapping(kw, expected):
    got = [c["type"] + (f"/{c['kind']}" if c["kind"] else "") for c in T.choose_components(**kw)]
    assert got == expected


# ---- H1 E1-E4: no silent defaults, no silent drops
def test_dropped_components_are_returned_by_id():
    d, data = fx.conteo()
    data["tb_1"]["rows"] = []
    r = render_answer(d, labels=fx.LABELS, component_data=data)
    assert "tb_1" in r.dropped
    assert render_answer(d, labels=fx.LABELS, component_data={}).dropped  # missing data: named too


def test_unknown_fact_in_a_component_is_a_render_error_naming_it():
    from app.agents.consulta.v4.answer.render import RenderError

    d, data = fx.valor()
    kpi = next(v for v in data.values() if "value" in v)
    kpi["value"] = "F999"
    with pytest.raises(RenderError, match="F999"):
        render_answer(d, labels=fx.LABELS, component_data=data)


def test_chart_without_unit_raises_instead_of_defaulting_to_k_dollar():
    from app.agents.consulta.v4.answer.render import RenderError, build_components

    with pytest.raises(RenderError, match="unidad"):
        build_components(
            [{"id": "c", "type": "chart", "kind": "bar", "title": "t"}],
            {
                "c": {
                    "series": [
                        {"name": "a", "points": [{"label": "x", "fact": "F1"}, {"label": "y", "fact": "F1"}]},
                    ]
                }
            },
            {"F1": {"value": 1.0, "unit": None}},
        )


def test_table_without_rows_total_does_not_invent_one():
    from app.agents.consulta.v4.answer.render import build_components

    facts = {"F1": {"value": 1.0, "unit": "k$", "display": "1,00 k$"}}
    comps, _, _ = build_components(
        [{"id": "t", "type": "table", "title": "t"}],
        {"t": {"columns": [], "rows": [{"label": "a", "values": {"c": "F1"}}]}},
        facts,
    )
    assert "rows_total" not in comps[0]
    comps, _, _ = build_components(
        [{"id": "t", "type": "table", "title": "t"}],
        {"t": {"columns": [], "rows_total": 7, "rows": [{"label": "a", "values": {"c": "F1"}}]}},
        facts,
    )
    assert comps[0]["rows_total"] == 7
