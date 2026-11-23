"""WP-H: a headline-style template in the BODY starts a new paragraph; the paragraph before it is not lost."""

from __future__ import annotations

from app.agents.consulta.v4.answer.render import Resolver, prose


def _doc(*body):
    return {
        "headline": {"template": "caveat.no_rows", "slots": {"perimetro": "Alfa", "periodo": "Sep"}},
        "body": [{"template": t, "slots": sl} for t, sl in body],
    }


def test_a_body_headline_does_not_drop_the_previous_paragraph():
    doc = _doc(("caveat.no_rows", {"perimetro": "Beta", "periodo": "Sep"}))
    out = prose(doc, Resolver([], {}))
    assert "Alfa no tiene filas en Sep." in out and "Beta no tiene filas en Sep." in out, out
    assert out.count("\n\n") == 1


def test_a_body_headline_after_bullets_keeps_them():
    doc = _doc(
        ("caveat.no_rows", {"perimetro": "Beta", "periodo": "Sep"}),
    )
    doc["body"].insert(0, {"template": "valor.measure", "slots": {"label": "x", "F_valor": "1"}})
    out = prose(doc, Resolver([], {}))
    assert "- x: 1" in out and "Beta no tiene filas" in out and "Alfa no tiene filas" in out, out


def test_per_side_alerts_say_each_side_and_the_overlap_note():
    from app.agents.consulta.v4.answer.doc import build_answer_doc
    from app.agents.consulta.v4.answer.render import render_answer
    from app.agents.consulta.v4.meta.model import Column, Fig, Line, MetaData, Row
    from app.agents.consulta.v4.outputs.meta import build_meta_sides

    def md(scope, n, amounts):
        f = lambda k, v: Fig(k, f"Alertas {k}", float(v), "count", str(v), f"meta.alerts?{scope}")  # noqa: E731
        head = Line(
            "meta.alerts.top",
            {
                "F_total": f("total", n),
                "F_alerta": f("alerta", 1),
                "F_revisar": f("revisar", n - 1),
                "perimetro": scope,
            },
        )
        rows = tuple(
            Row(
                f"ALERTA · Missing Rev · C{i}",
                {
                    "value": Fig(
                        f"a{scope}{i}",
                        "Valor",
                        a,
                        "k$",
                        f"{a:.2f} k$".replace(".", ","),
                        f"meta.alerts?{scope}",
                        formula="Missing Rev",
                    )
                },
            )
            for i, a in enumerate(amounts)
        )
        return MetaData(
            "alerts",
            scope,
            head,
            columns=(Column("value", "Valor", "text"),),
            rows=rows,
            rows_total=len(rows),
            title="Alertas",
            request={"source": "alerts", "scope": scope},
        )

    doc = build_meta_sides([md("Lado A", 4, [385.0, 120.0]), md("Lado B", 7, [50.0])], "load1")
    built = build_answer_doc(doc, understood="x", period_label="Sep")
    out = render_answer(built.doc, labels=built.labels, component_data=built.component_data).answer_md
    assert (
        "Alertas en Lado A: 4 (1 ALERTA y 3 REVISAR)" in out
        and "Alertas en Lado B: 7 (1 ALERTA y 6 REVISAR)" in out
    ), out
    assert "385,00 k$" in out and "120,00 k$" in out and "50,00 k$" in out, out
    assert "Una alerta que cae en los dos lados se cuenta en cada uno." in out, out


import pytest  # noqa: E402


@pytest.mark.data
def test_data_per_side_alerts_carry_the_figures_in_the_text(real_tools):
    from tests.consulta.v4.e2e_support import ask, data_access, make_engine
    from tests.consulta.v4.test_wpf_sides import _compare

    eng = make_engine(data_access(real_tools))
    r = ask(eng, "y alertas de cada uno", None, state=_compare(eng).meta["state_json"])
    assert r.meta["outcome"] == "verified", r.answer_md
    assert r.answer_md.count("Alertas en ") == 2 and "Una alerta que cae en los dos lados" in r.answer_md
    assert "Missing Rev" in r.answer_md and "k$" in r.answer_md.split("```")[0], r.answer_md
