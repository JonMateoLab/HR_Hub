"""AnswerDoc fixtures as plain dicts shaped like design 18 §7.1 (one per output type). Figures are invented."""

from __future__ import annotations

from typing import Any


def fact(
    fid: str, display: str, value: float | None, unit: str, label: str = "", metric: str = "Revenue"
) -> dict[str, Any]:
    return {
        "id": fid,
        "label": label or fid,
        "metric": metric,
        "value": value,
        "unit": unit,
        "display": display,
    }


def s(template: str, **slots: str) -> dict[str, Any]:
    return {"template": template, "slots": slots}


PERIM = "*Perímetro: Cliente AIRBUS · todos los Sub-CG · Sep FY27 (mes)*"
LABELS = {
    "L_airbus": "Cliente AIRBUS", "L_ns": "NS", "L_jmp": "JMP", "L_rev": "Revenue", "L_small": "Pequeñas cuentas (sin cliente)",
    "L_ls": "LS", "L_mm": "MM", "L_fy": "Cliente BETA", "L_perim": "Cliente AIRBUS · Sep FY27", "L_cci": "CCI%",
}  # fmt: skip


def doc(
    headline,
    body=(),
    facts=(),
    components=(),
    assumptions=(),
    caveats=(),
    footer=PERIM,
    understood="He entendido: x",
):
    return {"understood": understood, "headline": headline, "body": list(body), "assumptions": list(assumptions),
            "caveats": list(caveats), "components": list(components), "footer": footer, "facts": list(facts)}  # fmt: skip


def choice(cid: str, type_: str, kind: str | None, title: str, rule: str = "r") -> dict[str, Any]:
    return {"id": cid, "type": type_, "kind": kind, "title": title, "reason": "porque sí", "rule": rule}


def valor() -> tuple[dict, dict]:
    facts = [
        fact("F1", "68.491,32 k$", 68491.32, "k$"), fact("F2", "+1.204,10 k$", 1204.10, "k$"),
        fact("F3", "+1,79 %", 1.79, "%"), fact("F4", "-310,55 k$", -310.55, "k$"), fact("F5", "n/s: base PY 0,50 k€", None, "%"),
    ]  # fmt: skip
    d = doc(
        s("valor.headline", medida="L_rev", perimetro="L_airbus", F_valor="F1"),
        [s("valor.vs_plan", F_vs="F2", F_pct="F3"), s("valor.vs_lfy", F_lfy_abs="F4", F_gilc="F5")],
        facts,
        [choice("kp_1", "kpi", None, "Revenue")],
        assumptions=["Asumo Revenue."],
        caveats=["Incluye Pequeñas cuentas (sin cliente): -12,00 k$."],
    )
    data = {
        "kp_1": {
            "label": "Revenue",
            "value": "F1",
            "vs_plan": {"abs": "F2", "pct": "F3"},
            "vs_lfy": {"abs": "F4", "pct": "F5"},
        }
    }
    return d, data


def ranking() -> tuple[dict, dict]:
    facts = [fact("F1", "9.100,00 k$", 9100.0, "k$"), fact("F2", "7.250,40 k$", 7250.40, "k$"), fact("F3", "-120,00 k$", -120.0, "k$"),
             fact("F4", "3", 3, "count"), fact("F5", "40", 40, "count")]  # fmt: skip
    d = doc(
        s("ranking.headline.top", N="F4", poblacion="clientes", criterio="más Revenue"),
        [s("ranking.row", label="L_airbus", F_valor="F1"), s("ranking.row.vs", label="L_fy", F_valor="F2", F_vs="F3"),
         s("exclusion.generic", que="x")] if False else [s("ranking.row", label="L_airbus", F_valor="F1"), s("ranking.row.vs", label="L_fy", F_valor="F2", F_vs="F3")],
        facts,
        [choice("ch_1", "chart", "bar", "Revenue por cliente")],
        caveats=["Excluye las pequeñas cuentas (sin cliente)."],
    )  # fmt: skip
    data = {
        "ch_1": {
            "unit": "k$",
            "series": [
                {
                    "name": "Revenue",
                    "points": [
                        {"label": "Cliente AIRBUS", "fact": "F1"},
                        {"label": "Cliente BETA", "fact": "F2"},
                    ],
                }
            ],
        }
    }
    return d, data


def conteo() -> tuple[dict, dict]:
    facts = [
        fact("F1", "2", 2, "count"),
        fact("F2", "40", 40, "count"),
        fact("F3", "1", 1, "count"),
        fact("F4", "9,00 k$", 9.0, "k$"),
    ]
    d = doc(
        s(
            "conteo.headline",
            F_count="F1",
            F_universo="F2",
            poblacion="clientes",
            condicion="CCI% por debajo de plan",
        ),
        [s("conteo.item", label="L_airbus"), s("conteo.item", label="L_fy"), s("conteo.rest", F_rest="F3")],
        facts,
        [choice("tb_1", "table", None, "Clientes que cumplen")],
    )
    data = {
        "tb_1": {
            "columns": [{"key": "v", "label": "Revenue", "unit": "k$"}],
            "rows": [{"label": "Cliente AIRBUS", "values": {"v": "F4"}}],
        }
    }
    return d, data


def composicion(mixed: bool = False) -> tuple[dict, dict]:
    facts = [
        fact("F1", "600,00 k$", 600.0, "k$"),
        fact("F2", "60,00 %", 60.0, "%"),
        fact("F3", "400,00 k$", 400.0, "k$"),
        fact("F4", "40,00 %", 40.0, "%"),
    ]
    if mixed:
        body = [
            s("composicion.mixed"),
            s("composicion.row.nocuota", label="L_ls", F_valor="F1"),
            s("composicion.row.nocuota", label="L_mm", F_valor="F3"),
        ]
    else:
        body = [
            s("composicion.row", label="L_ls", F_valor="F1", F_cuota="F2"),
            s("composicion.row", label="L_mm", F_valor="F3", F_cuota="F4"),
        ]
    d = doc(s("composicion.headline", medida="L_rev", perimetro="L_airbus", eje="Sub-CG"), body, facts,
            [choice("ch_1", "chart", "stacked_bar", "Composición de Revenue")])  # fmt: skip
    data = {
        "ch_1": {
            "unit": "k$",
            "series": [
                {"name": "LS", "points": [{"label": "Revenue", "fact": "F1"}]},
                {"name": "MM", "points": [{"label": "Revenue", "fact": "F3"}]},
            ],
        }
    }
    return d, data


def puente() -> tuple[dict, dict]:
    facts = [fact("F1", "-40.353,54 k$", -40353.54, "k$"), fact("F2", "-29.007,56 k$", -29007.56, "k$"), fact("F3", "71,88 %", 71.88, "%"),
             fact("F4", "-11.345,98 k$", -11345.98, "k$"), fact("F5", "100.000,00 k$", 100000.0, "k$"), fact("F6", "59.646,46 k$", 59646.46, "k$"),
             fact("F7", "-8.000,00 k$", -8000.0, "k$"), fact("F8", "-3.345,98 k$", -3345.98, "k$"), fact("F9", "40.353,54 k$", 40353.54, "k$")]  # fmt: skip
    d = doc(
        s("puente.headline.below", perimetro="L_perim", F_delta="F9", medida="L_rev"),
        [s("puente.small", F_valor="F2", F_pct="F3"), s("puente.group", label="L_ls", F_valor="F7"), s("puente.rest", F_valor="F8"),
         s("puente.identity", F_plan="F5", F_delta="F1", F_real="F6")],
        facts, [choice("ch_1", "chart", "waterfall", "Revenue: puente Plan → Real")],
    )  # fmt: skip
    pts = [
        ("Plan", "F5", "start"),
        ("Pequeñas cuentas (sin cliente)", "F2", "delta"),
        ("LS", "F7", "delta"),
        ("Resto", "F8", "delta"),
        ("Real", "F6", "end"),
    ]
    data = {
        "ch_1": {
            "unit": "k$",
            "series": [
                {"name": "Revenue", "points": [{"label": a, "fact": b, "role": c} for a, b, c in pts]}
            ],
        }
    }
    return d, data


def drivers() -> tuple[dict, dict]:
    facts = [fact("F1", "900,00 k$", 900.0, "k$"), fact("F2", "1.000,00 k$", 1000.0, "k$"), fact("F3", "-100,00 k$", -100.0, "k$"),
             fact("F4", "12,50 %", 12.5, "%"), fact("F5", "14,00 %", 14.0, "%"), fact("F6", "-1,50 pp", -1.5, "pp"), fact("F7", "-30,00 k$", -30.0, "k$")]  # fmt: skip
    d = doc(
        s("drivers.headline", perimetro="L_airbus"),
        [s("drivers.volumen", F_real="F1", F_plan="F2", F_gap="F3"), s("drivers.margen", F_real="F4", F_plan="F5", F_gap="F6"),
         s("drivers.missing_rev", F_valor="F7"), s("drivers.clients_intro"), s("drivers.client", label="L_fy", F_valor="F3")],
        facts, [choice("tb_1", "table", None, "Drivers")],
    )  # fmt: skip
    data = {"tb_1": {"columns": [{"key": "real", "label": "Real"}, {"key": "plan", "label": "Plan"}, {"key": "gap", "label": "Desviación"}],
                     "rows": [{"label": "Volumen", "values": {"real": "F1", "plan": "F2", "gap": "F3"}}]}}  # fmt: skip
    return d, data


def contribucion() -> tuple[dict, dict]:
    facts = [fact("F1", "-1,50 pp", -1.5, "pp"), fact("F2", "-1,20 pp", -1.2, "pp"), fact("F3", "-0,80 pp", -0.8, "pp"), fact("F4", "-0,40 pp", -0.4, "pp"),
             fact("F5", "80,00 %", 80.0, "%")]  # fmt: skip
    d = doc(
        s("contribucion.headline", F_dR="F1", medida="L_cci", base="plan", grupo1="L_small", F_c1="F2"),
        [s("contribucion.row", label="L_small", F_c="F2", F_tasa="F3", F_mezcla="F4"), s("contribucion.dominant", label="L_small", F_share="F5")],
        facts, [choice("tb_1", "table", None, "Contribución")],
    )  # fmt: skip
    data = {
        "tb_1": {
            "columns": [{"key": "c", "label": "Aporta"}],
            "rows": [{"label": "Pequeñas cuentas (sin cliente)", "values": {"c": "F2"}}],
        }
    }
    return d, data


def comparar() -> tuple[dict, dict]:
    facts = [
        fact("F1", "500,00 k$", 500.0, "k$"),
        fact("F2", "400,00 k$", 400.0, "k$"),
        fact("F3", "+100,00 k$", 100.0, "k$"),
    ]
    d = doc(
        s("comparar.headline", lado1="L_ns", lado2="L_jmp", medida1="Revenue", F_1="F1", F_2="F2", F_delta="F3"),
        [s("comparar.measure", medida="Revenue", lado1="L_ns", lado2="L_jmp", F_1="F1", F_2="F2", F_delta="F3"), s("comparar.better", ganador="L_ns")],
        facts, [choice("tb_1", "table", None, "NS frente a JMP")],
    )  # fmt: skip
    data = {
        "tb_1": {
            "columns": [{"key": "a", "label": "NS"}, {"key": "b", "label": "JMP"}],
            "rows": [{"label": "Revenue", "values": {"a": "F1", "b": "F2"}}],
        }
    }
    return d, data


def acciones() -> tuple[dict, dict]:
    facts = [fact("F1", "2", 2, "count"), fact("F2", "5", 5, "count"), fact("F3", "-200,00 k$", -200.0, "k$")]
    alert = {"id": "a1", "rule": "R1", "level": "Sub-CG", "path": "LS", "severity": "alerta",
             "value": {"value": 1.0, "unit": "k$", "display": "1,00 k$"}, "gap": {"value": -2.0, "unit": "k$", "display": "-2,00 k$"},
             "contributors": [], "action": "Revisar", "drill_link": None}  # fmt: skip
    d = doc(
        s("acciones.headline", perimetro="L_airbus"),
        [s("acciones.alerts", F_alerta="F1", F_revisar="F2"), s("acciones.gap_intro"), s("acciones.item", label="L_fy", F_valor="F3")],
        facts, [choice("al_1", "alert_list", None, "Alertas"), choice("tb_1", "table", None, "Clientes con más gap"), choice("tb_2", "table", None, "extra")],
    )  # fmt: skip
    data = {"al_1": {"alerts": [alert]},
            "tb_1": {"columns": [{"key": "gap", "label": "B/(W) Plan", "unit": "k$"}], "rows": [{"label": "Cliente BETA", "values": {"gap": "F3"}}]},
            "tb_2": {"columns": [{"key": "gap", "label": "x"}], "rows": [{"label": "z", "values": {"gap": "F3"}}]}}  # fmt: skip
    return d, data


def meta() -> tuple[dict, dict]:
    facts = [fact("F1", "100,00 %", 100.0, "%"), fact("F2", "12", 12, "count")]
    d = doc(s("meta.reconciliation.headline", F_pct="F1", F_hojas="F2"), [s("meta.row", label="L_ls", F_valor="F1")], facts,
            [choice("tb_1", "table", None, "Cuadre por hoja")])  # fmt: skip
    data = {
        "tb_1": {
            "columns": [{"key": "v", "label": "Cuadre"}],
            "rows": [{"label": "LS", "values": {"v": "F1"}}],
        }
    }
    return d, data


def definicion() -> tuple[dict, dict]:
    return doc(
        s(
            "definicion.headline",
            texto="El GILC es la variación de Revenue frente al año pasado en moneda local",
        ),
        footer="",
    ), {}


def aclarar() -> tuple[dict, dict]:
    return doc(
        s("aclarar.headline", pregunta="Quieres decir Revenue o Sales"),
        [s("aclarar.option", label="Revenue"), s("aclarar.option", label="Sales")],
        footer="",
    ), {}


def sin_fuente() -> tuple[dict, dict]:
    return doc(
        s("sin_fuente.headline", texto="Sin dato para octubre: solo está cargado Sep FY27"),
        [s("sin_fuente.alt", alternativa="el cierre de Sep FY27")],
        footer="",
    ), {}


ALL = {
    "valor": valor, "ranking": ranking, "conteo": conteo, "composicion": composicion,
    "composicion_mixta": lambda: composicion(mixed=True), "puente": puente, "drivers": drivers,
    "contribucion": contribucion, "comparar": comparar, "acciones": acciones, "meta": meta,
    "definicion": definicion, "aclarar": aclarar, "sin_fuente": sin_fuente,
}  # fmt: skip
