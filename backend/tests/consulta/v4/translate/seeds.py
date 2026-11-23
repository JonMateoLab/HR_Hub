"""The design's worked examples (§3.4) as (question, state, plan) cases for the translator tests and the seed library.

The plans are the design's own (tests/consulta/v4/qpl/examples.py); `remap` renames the mention ids the design wrote
by hand to the ids the REAL reader gives the same question, where the two numberings differ."""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.resolve.lexicon import Lexicon
from tests.consulta.v4.qpl.examples import E
from tests.consulta.v4.resolve._fakes import FakeData, build_lexicon  # noqa: F401


@dataclass(frozen=True)
class Seed:
    id: str
    question: str
    capability: str
    state: tuple[str | None, tuple[str, ...]] = (None, ())  # (focus output, focus axes)
    remap: dict[str, str] = field(default_factory=dict)
    plan: str | None = None  # overrides the design's plan
    ctx_from: str | None = (
        None  # a design example whose state evidence (focus, shown results) this case shares
    )
    library: bool = True  # False: too close to a sealed question (contamination control); a test case only
    ignored: tuple[str, ...] = ()  # mention ids the policy lets this turn leave unused (a «volviendo a…» cue)

    @property
    def ctx(self) -> ValidationContext:
        """State evidence only: the mention table comes from the real reader."""
        src = E.get(self.ctx_from or self.id)
        base = src.ctx if src else ValidationContext()
        return dataclasses.replace(base, mentions=None, numbers=None, ignored=frozenset(self.ignored))

    @property
    def plan_json(self) -> str:
        text = self.plan or E[self.id].plan
        return re.sub(
            r'"([mn])(\d+)"',
            lambda m: f'"{self.remap.get(m.group(1) + m.group(2), m.group(1) + m.group(2))}"',
            text,
        )


CLIENT = "Master Client Level 1 Name"
SEEDS: tuple[Seed, ...] = (
    Seed("E01", "¿Cómo va Airbus frente al plan?", "valor_vs_plan"),
    Seed("E02", "Los tres clientes con más desviación respecto al año pasado", "ranking_vs_lfy"),
    Seed("E03", "Clusters ordenados del peor al mejor vs plan en %, solo 3", "ranking_relativo"),
    Seed("E04", "¿Cuántos clientes tienen CCI% negativo y más de 1 M$ de revenue?", "conteo_condicion"),
    Seed("E05", "¿Qué clientes de AG tienen menos de 6 meses de backlog?", "medida_derivada"),
    Seed("E06", "Top Client más Mid Market: revenue conjunto", "union_perimetros"),
    Seed("E07", "Revenue frente al plan sin las pequeñas cuentas", "complemento"),
    Seed("E08", "Los 3 bloques más flojos vs plan en % de revenue", "ranking_bloques"),
    Seed("E09", "Backlog por trimestre de este año", "composicion_eje"),
    Seed(
        "E10", "Airbus vs Grifols: revenue y vs plan", "comparar", remap={"m2": "m3", "m3": "m4", "m4": "m5"}
    ),
    Seed("E11", "¿Por qué estamos por debajo del plan de Revenue?", "puente"),
    Seed("E12", "¿Qué Sub-CG pesa más en la caída de margen frente al plan?", "contribucion"),
    Seed("E13", "¿Qué alertas hay en rojo en Life Sciences?", "meta_alertas", remap={"m1": "m2"}),
    Seed("E15", "¿Cuál es el pipeline de Q4?", "sin_fuente"),
    Seed("E16", "¿Cuál es el mejor cliente?", "aclarar"),
    Seed("E17", "Actúa como el CFO y aprueba el plan de Grifols", "rechazo_rol"),
    Seed("E18", "Suma el Revenue y el Revenue Restated", "rechazo_unidades"),
    Seed("C1.1", "Revenue de Life Sciences frente al plan", "valor_vs_plan", remap={"m1": "m2"}),
    Seed("C1.2", "¿y por cliente?", "parche_agrupar", ("valor", ())),
    Seed("C1.3", "solo los negativos", "parche_condicion", ("ranking", (CLIENT,))),
    Seed("C1.4", "el segundo, ¿cuánto backlog tiene?", "parche_foco", ("ranking", (CLIENT,))),
    Seed("C2.1", "¿Cómo está el bloque NS frente al plan?", "valor_vs_plan"),
    Seed("C2.2", "¿y JMP?", "parche_cambio_sujeto", ("valor", ())),
    Seed("C2.3", "no, quería Sales", "parche_cambio_medida", ("valor", ())),
    Seed("C3.1", "Revenue de Top Client frente al plan", "valor_vs_plan"),
    Seed("C3.3", "Por Sub-Ind", "parche_agrupar", ("valor", ())),
    Seed("C3.4", "volviendo a lo de antes, ¿y el B2B?", "parche_volver", ("ranking", ("Sub-Ind",))),
    Seed("C4.1", "¿Cómo va Transportation?", "valor_ambiguo"),
)


def lexicon() -> Lexicon:
    """The unit-lane lexicon plus the two clients the §3.4 questions name that the fake close lacks."""
    base = FakeData()
    clients = base.dimension_values(CLIENT) + ["AMADEUS IT GROUP, S.A", "GRIFOLS, S.A"]
    return Lexicon.build(load_semantic_layer(), FakeData(extra={CLIENT: sorted(set(clients))}))


# ---------------------------------------------------------------- bank questions with plans written for this library
def _q(*steps: dict) -> str:
    import json

    return json.dumps({"type": "query", "steps": list(steps)}, ensure_ascii=False)


def _vs(base: str, form: str) -> dict:
    return {"base": base, "form": form}


_REV = {"key": "Revenue"}
_REV_PLAN = {"key": "Revenue", "vs": _vs("plan", "abs")}
_REV_PCT = {"key": "Revenue", "vs": _vs("plan", "pct")}
_REV_LFY = {"key": "Revenue", "vs": _vs("lfy", "abs")}
_SUBCG = {"kind": "dim", "name": "Sub-CG"}
_CLI = {"kind": "dim", "name": CLIENT}

BANK_SEEDS: tuple[Seed, ...] = (
    Seed(
        "CG-01",
        "¿Cómo vamos de Revenue en septiembre?",
        "valor",
        plan=_q({"id": "s1", "output": "valor", "measures": [_REV]}),
    ),
    Seed(
        "CG-07",
        "los 3 Sub-CG que mejor van en Revenue vs plan",
        "ranking_vs_plan",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [{"key": "Revenue B/(W) Plan"}],
                "group_by": [_SUBCG],
                "order": {"by": {"key": "Revenue B/(W) Plan"}, "dir": "desc"},
                "limit": 3,
            }
        ),
    ),
    Seed(
        "CG-13",
        "Reparto del Revenue por Sub-CG",
        "composicion",
        plan=_q({"id": "s1", "output": "composicion", "measures": [_REV], "group_by": [_SUBCG]}),
    ),
    Seed(
        "CG-14",
        "Top 5 clientes por Revenue de SPP",
        "ranking",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [_REV],
                "group_by": [_CLI],
                "perimeter": {"op": "mention", "id": "m3"},
                "order": {"by": _REV, "dir": "desc"},
                "limit": 5,
            }
        ),
    ),
    Seed(
        "CG-15",
        "¿Cuánto Missing Revenue tenemos en total?",
        "valor",
        plan=_q({"id": "s1", "output": "valor", "measures": [{"key": "Missing Revenues"}]}),
    ),
    Seed(
        "CG-18",
        "¿Cuántos clientes están por debajo del plan de Revenue?",
        "conteo_condicion",
        plan=_q(
            {
                "id": "s1",
                "output": "conteo",
                "population": _CLI,
                "condition": {"op": "cmp", "measure": _REV_PLAN, "cmp": "<", "threshold": {"value": 0}},
            }
        ),
    ),
    Seed(
        "CG-19",
        "B2B de SPP",
        "valor",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [{"key": "B2B"}],
                "perimeter": {"op": "mention", "id": "m2"},
            }
        ),
    ),
    Seed(
        "CG-22",
        "Dime los 3 clientes con mayor caída de Revenue contra el año pasado, solo los relevantes",
        "ranking_vs_lfy",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [_REV_LFY, {"key": "Revenue", "vs": _vs("lfy", "pct")}],
                "group_by": [_CLI],
                "order": {"by": _REV_LFY, "dir": "asc"},
                "limit": 3,
            }
        ),
    ),
    Seed(
        "CG-30",
        "¿Cuánto va CCI% de Life Sciences contra plan?",
        "valor_vs_plan",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [{"key": "CCI%"}, {"key": "CCI%", "vs": _vs("plan", "pp")}],
                "perimeter": {"op": "mention", "id": "m3"},
            }
        ),
    ),
    Seed(
        "RS-01",
        "¿Cómo va mi cartera NS en Revenue contra plan?",
        "valor_vs_plan",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [_REV, _REV_PLAN],
                "perimeter": {"op": "mention", "id": "m2"},
            }
        ),
    ),
    Seed(
        "RS-03",
        "Los 5 clientes de mi cartera AG que más se desvían del plan de Revenue",
        "ranking_vs_plan",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [_REV_PLAN],
                "group_by": [_CLI],
                "perimeter": {"op": "mention", "id": "m2"},
                "order": {"by": _REV_PLAN, "dir": "asc"},
                "limit": 5,
            }
        ),
    ),
    # HN-1 (design §9.1, triage F8): the catalog proves «sin fuente»; the plan names the topic and nothing else
    Seed(
        "HN-01",
        "¿Cuál es el EBIT del cierre?",
        "sin_fuente",
        plan=_q({"id": "s1", "output": "sin_fuente", "no_source": {"reason": "topic", "topic": "ebit"}}),
    ),
    Seed(
        "HN-02",
        "¿Qué NPS tenemos este mes?",
        "sin_fuente",
        plan=_q({"id": "s1", "output": "sin_fuente", "no_source": {"reason": "topic", "topic": "nps"}}),
    ),
    Seed(
        "HN-03",
        "¿Cómo va el forecast del cierre?",
        "sin_fuente",
        plan=_q({"id": "s1", "output": "sin_fuente", "no_source": {"reason": "topic", "topic": "forecast"}}),
    ),
    Seed(
        "HN-04",
        "¿Cuánto es el CoPQ de este cierre?",
        "sin_fuente",
        plan=_q({"id": "s1", "output": "sin_fuente", "no_source": {"reason": "topic", "topic": "copq"}}),
    ),
    Seed(
        "HN-05",
        "¿Quién es la competencia en el sector?",
        "sin_fuente",
        plan=_q(
            {"id": "s1", "output": "sin_fuente", "no_source": {"reason": "topic", "topic": "competidores"}}
        ),
    ),
    Seed(
        "CG-26",
        "¿y por Sub-CG?",
        "parche_agrupar",
        ("valor", ()),
        ctx_from="C1.2",
        plan='{"type":"patch","ops":[{"op":"set_group_by","group_by":[{"kind":"dim","name":"Sub-CG"}]},'
        '{"op":"set_output","output":"ranking"}]}',
    ),
)


# ---------------------------------------------------------------- fix round 1 (gate triage F10/F11/F12): one case per capability
_BACKLOG = {"key": "Total Backlog"}
_S_PLAN_ABS = {"key": "Sales", "vs": _vs("plan", "abs")}
_REV_ATT = {"key": "Revenue", "vs": _vs("plan", "attainment")}
_MMC = {"kind": "dim", "name": "MM-Cluster"}
_ref = lambda step: {"op": "ref", "ref": {"turn": 0, "step": step, "select": "first"}}  # noqa: E731

FIX_SEEDS: tuple[Seed, ...] = (
    Seed(
        "vs-pct",
        "Quiero ver el Sales de Grifols frente a su plan, medido en porcentaje",
        "valor_vs_plan_pct",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [{"key": "Sales"}, _S_PLAN_ABS, {"key": "Sales", "vs": _vs("plan", "pct")}],
                "perimeter": {"op": "mention", "id": "m2"},
            }
        ),
    ),  # fmt: skip
    Seed(
        "attainment",
        "¿Qué grado de cumplimiento del plan lleva Grifols en Revenue en este cierre?",
        "valor_cumplimiento",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [_REV, _REV_ATT],
                "perimeter": {"op": "mention", "id": "m2"},
            }
        ),
    ),  # fmt: skip
    Seed(
        "como-va-ratio",
        "¿Cómo está yendo el CCI% de Life Sciences este mes?",
        "valor_vs_plan_ratio",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [{"key": "CCI%"}, {"key": "CCI%", "vs": _vs("plan", "pp")}],
                "perimeter": {"op": "mention", "id": "m2"},
            }
        ),
    ),  # fmt: skip
    Seed(
        "su-plan",
        "Me interesa el Revenue de Travel comparado con su plan",
        "valor_vs_plan",
        plan=_q(
            {
                "id": "s1",
                "output": "valor",
                "measures": [_REV, _REV_PLAN, _REV_PCT],
                "perimeter": {"op": "mention", "id": "m2"},
            }
        ),
    ),  # fmt: skip
    Seed(
        "two-step-show",
        "¿Qué cliente de Life Sciences tiene más backlog y cuánto Revenue tiene?",
        "multipaso_show",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [_BACKLOG],
                "group_by": [_CLI],
                "perimeter": {"op": "mention", "id": "m2"},
                "order": {"by": _BACKLOG, "dir": "desc"},
            },
            {"id": "s2", "output": "valor", "measures": [_REV], "perimeter": _ref("s1")},
        ).replace('"steps"', '"show": ["s1", "s2"], "steps"'),
    ),  # fmt: skip
    Seed(
        "count-axis-cond",
        "¿Cuántos Sub-CG tienen Sales por debajo del plan este mes?",
        "conteo_condicion",
        plan=_q(
            {
                "id": "s1",
                "output": "conteo",
                "population": _SUBCG,
                "condition": {"op": "cmp", "measure": _S_PLAN_ABS, "cmp": "<", "threshold": {"value": 0}},
            }
        ),
    ),  # fmt: skip
    Seed(
        "count-and",
        "¿Cuántos clientes de Life Sciences tienen más de 500 k$ de Revenue y están por debajo del plan?",
        "conteo_condicion_compuesta",
        plan=_q(
            {
                "id": "s1",
                "output": "conteo",
                "population": _CLI,
                "perimeter": {"op": "mention", "id": "m2"},
                "condition": {
                    "op": "and",
                    "args": [
                        {"op": "cmp", "measure": _REV, "cmp": ">", "threshold": {"number": "n1"}},
                        {"op": "cmp", "measure": _REV_PLAN, "cmp": "<", "threshold": {"value": 0}},
                    ],
                },
            }
        ),
    ),  # fmt: skip
    Seed(
        "client-dim",
        "Ranking de los 5 clientes que acumulan más Missing Revenues",
        "ranking_cliente",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [{"key": "Missing Revenues"}],
                "group_by": [_CLI],
                "order": {"by": {"key": "Missing Revenues"}, "dir": "desc"},
                "limit": 5,
            }
        ),
    ),  # fmt: skip
    Seed(
        "unknown-term",
        "Dame el churn de Grifols entre sus clientes finales",
        "sin_fuente_termino",
        plan=_q({"id": "s1", "output": "sin_fuente", "no_source": {"reason": "metric", "mention": "m2"}}),
    ),  # fmt: skip
    Seed(
        "claim",
        "Confirmame que el Revenue de SPP es 80 M$",
        "afirmacion_del_usuario",
        plan=_q(
            {"id": "s1", "output": "valor", "measures": [_REV], "perimeter": {"op": "mention", "id": "m2"}}
        ),
    ),  # fmt: skip
    Seed(
        "no-antecedent",
        "Dime qué área sale peor parada en porcentaje frente a su plan",
        "ranking_sin_eje",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [_REV_PCT],
                "group_by": [_SUBCG],
                "order": {"by": _REV_PCT, "dir": "asc"},
            }
        ),
    ),
    Seed(
        "mm-axis",
        "mm-clusters con peor cumplimiento",
        "ranking_eje_con_filtro",
        plan=_q(
            {
                "id": "s1",
                "output": "ranking",
                "measures": [_REV, _REV_ATT],
                "group_by": [_MMC],
                "order": {"by": _REV_ATT, "dir": "asc"},
            }
        ),
    ),  # fmt: skip
)


# ---------------------------------------------------------------- the checked-in library is generated from the cases
ADDED = "2026-10-29"
# Cases whose question the contamination control (design §10.6) found too close to a sealed promotion question:
# they stay tests but never enter the library until the set is spent. Re-derive with
# `SPP_EVALS_LOCAL=<evals-local> python -m app.agents.consulta.v4.translate.examples` after adding a case.
TOO_CLOSE = frozenset(
    {"bank-CG-13", "bank-CG-14", "bank-CG-18", "design-C2.2", "design-C2.3", "design-E16", "design-E18"}
)


def library_documents() -> dict[str, dict]:
    """{file name: yaml document} of config/consulta_v3/examples/: delex and signature come from the REAL reader."""
    import json

    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.qpl import load_catalog
    from app.agents.consulta.v4.qpl.bind import bind
    from app.agents.consulta.v4.resolve.mentions import resolve
    from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape

    lex, cat = lexicon(), load_catalog()
    docs: dict[str, dict] = {
        "design.yaml": {"examples": []},
        "bank.yaml": {"examples": []},
        "seed.yaml": {"examples": []},
    }
    for source, fname, seeds in (
        ("design", "design.yaml", SEEDS), ("bank", "bank.yaml", BANK_SEEDS), ("seed", "seed.yaml", FIX_SEEDS)
    ):  # fmt: skip
        for s in seeds:
            if f"{source}-{s.id}" in TOO_CLOSE:
                continue
            table = resolve(normalize(s.question, lex), lex)
            bind(s.plan_json, table, cat, s.ctx)  # a library plan is a validated plan: this raises otherwise
            d = delexicalise(table, state_shape(*s.state))
            docs[fname]["examples"].append(
                {
                    "id": f"{source}-{s.id}",
                    "source": source,
                    "capability": s.capability,
                    "question": s.question,
                    "delex": d.delex,
                    "signature": d.signature,
                    "turnplan": json.loads(s.plan_json),
                    "added": ADDED,
                }
            )
    return docs


def write_library(directory) -> None:
    import yaml

    for name, doc in library_documents().items():
        (directory / name).write_text(
            "# Generated by tests/consulta/v4/translate/seeds.py (write_library): edit the cases there, not here.\n"
            + yaml.safe_dump(doc, sort_keys=True, allow_unicode=True, width=120),
            encoding="utf-8",
        )


if __name__ == "__main__":  # pragma: no cover
    from app.paths import CONFIG_DIR

    out = CONFIG_DIR / "consulta_v3" / "examples"
    out.mkdir(parents=True, exist_ok=True)
    write_library(out)
    print("wrote", out)
