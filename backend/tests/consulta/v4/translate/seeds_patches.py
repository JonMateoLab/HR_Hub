"""Follow-up (patch) examples for the translator library (design 20 §5.1 WP-C, taxonomy T1-T16 of §1).

A separate generator from `seeds.py` on purpose (additive, easy to merge): it writes ONE file,
`config/consulta_v3/examples/patches.yaml`. Regenerate with `python -m tests.consulta.v4.translate.seeds_patches`.

Each case is a question written for this library (not taken from any evaluation set), the conversation state it is asked
in (a bound focus plus the rows shown, built with the real `ConversationState` transitions), and the plan a reviewer
validated. `library_documents()` binds every plan against the real catalog and the real mention reader WITH that state
(focus, shown rows, QV-27 patch application), so an example that would not validate cannot be generated.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan
from app.agents.consulta.v4.qpl.bind import bind
from app.agents.consulta.v4.qpl.patch import BoundAtom, atom_family, focus_atom_types, patch_hook
from app.agents.consulta.v4.qpl.schema import PFilter, PSet, Query
from app.agents.consulta.v4.resolve.mentions import MentionTable, resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.state.model import ConversationState, Focus, ShownResult, shown_step
from tests.consulta.v4.translate.seeds import lexicon

CLIENT = "Master Client Level 1 Name"
ADDED = "2026-11-03"
LOAD = "L1"


def _vs(base: str, form: str) -> dict:
    return {"base": base, "form": form}


REV = {"key": "Revenue"}
REV_PLAN = {"key": "Revenue", "vs": _vs("plan", "abs")}
REV_PCT = {"key": "Revenue", "vs": _vs("plan", "pct")}
REV_LFY = {"key": "Revenue", "vs": _vs("lfy", "abs")}
SALES = {"key": "Sales"}
_CLI = {"kind": "dim", "name": CLIENT}
_SUBCG = {"kind": "dim", "name": "Sub-CG"}
_SUBIND = {"kind": "dim", "name": "Sub-Ind"}


def _filter(dim: str, *values: str) -> dict:
    return {"op": "filter", "dim": dim, "values": list(values)}


def _q(step: dict, show: list[str] | None = None) -> dict:
    return {"type": "query", "steps": [{"id": "s1", **step}], **({"show": show} if show else {})}


def _ref(**kw) -> dict:
    return {"turn": -1, "step": "last", **kw}


# ---------------------------------------------------------------- the conversation states the cases are asked in
@dataclass(frozen=True)
class Scene:
    """What the previous turn left: the bound focus (a Query) and the keys of the rows the user saw."""

    focus: dict
    rows: tuple[tuple[str, ...], ...] = ()
    order_dir: str | None = None
    meta: dict | None = None  # a last non-numeric answer (meta_focus) beside the data focus

    def query(self) -> Query:
        return parse_turn_plan(self.focus)  # type: ignore[return-value]

    def state(self) -> ConversationState:
        q = self.query()
        st = shown_step(q)
        shown = ShownResult(
            turn_seq=1,
            step=st.id,
            output=st.output,
            group_dims=tuple(a.name for a in st.group_by),
            rows=self.rows,
            perimeter=st.perimeter,
            measures=st.measures,
            load_id=LOAD,
            order_dir=self.order_dir,  # type: ignore[arg-type]
        )
        s = ConversationState(load_id=LOAD, turn_seq=1, focus=Focus.of(1, q), results=(shown,))
        if self.meta is not None:
            s = s.model_copy(update={"meta_focus": Focus.of(1, parse_turn_plan(self.meta), "meta")})
        return s

    def shape(self) -> str:
        st = shown_step(self.query())
        return state_shape(st.output, [a.name for a in st.group_by])


SCENES: dict[str, Scene] = {
    # a single group against plan (a cluster)
    "valor_cluster": Scene(
        _q({"output": "valor", "measures": [REV, REV_PLAN], "perimeter": _filter("Cluster", "Pharma")})
    ),
    # a single client against plan
    "valor_cliente": Scene(
        _q({"output": "valor", "measures": [REV, REV_PLAN], "perimeter": _filter(CLIENT, "SONAE GROUP")})
    ),
    # a single figure with no comparison
    "valor_simple": Scene(
        _q({"output": "valor", "measures": [REV], "perimeter": _filter("Cluster", "Consumer")})
    ),
    # the whole close
    "valor_total": Scene(_q({"output": "valor", "measures": [REV, REV_PLAN]})),
    # clients of a Sub-CG, worst first (rows shown)
    "ranking_clientes": Scene(
        _q(
            {
                "output": "ranking",
                "measures": [REV_PLAN],
                "group_by": [_CLI],
                "perimeter": _filter("Sub-CG", "PORTUGAL"),
                "order": {"by": REV_PLAN, "dir": "asc"},
                "limit": 5,
            }
        ),
        rows=(
            ("SONAE GROUP",),
            ("AIRBUS GROUP",),
            ("ZZ INDUSTRIES HOLDING",),
            ("AMADEUS IT GROUP, S.A",),
            ("GRIFOLS, S.A",),
        ),
        order_dir="asc",
    ),
    # the Sub-CG level of the whole close
    "ranking_subcg": Scene(
        _q(
            {
                "output": "ranking",
                "measures": [REV_PCT],
                "group_by": [_SUBCG],
                "order": {"by": REV_PCT, "dir": "asc"},
            }
        ),
        rows=(("PORTUGAL",), ("LS",), ("CGS",)),
        order_dir="asc",
    ),
    # backlog by client
    "ranking_backlog": Scene(
        _q(
            {
                "output": "ranking",
                "measures": [{"key": "Total Backlog"}],
                "group_by": [_CLI],
                "order": {"by": {"key": "Total Backlog"}, "dir": "desc"},
                "limit": 5,
            }
        ),
        rows=(("SONAE GROUP",), ("AIRBUS GROUP",), ("GRIFOLS, S.A",)),
        order_dir="desc",
    ),
    # a comparison of two clusters, no winner fixed yet
    "comparar": Scene(
        _q(
            {
                "output": "comparar",
                "measures": [REV_PLAN],
                "sides": {
                    "perimeters": [_filter("Cluster", "Pharma"), _filter("Cluster", "Consumer")],
                    "winner": "none",
                },
            }
        ),
        rows=(("Pharma",), ("Consumer",)),
    ),
    # a reconciliation answer on top of a data focus
    "meta_conciliacion": Scene(
        _q({"output": "valor", "measures": [REV]}),
        meta=_q({"output": "meta", "meta": {"source": "reconciliation"}}),
    ),
    "meta_alertas": Scene(
        _q({"output": "valor", "measures": [REV, REV_PLAN]}),
        meta=_q({"output": "meta", "meta": {"source": "alerts"}}),
    ),
}


# ---------------------------------------------------------------- the cases
@dataclass(frozen=True)
class PSeed:
    id: str
    capability: str  # seg_<taxonomy type>: what test_examples_coverage counts
    question: str
    scene: str
    plan: dict
    ignored: tuple[str, ...] = ()  # mention ids QV-05 cannot see consumed (see the note in context_for)


def P(*ops: dict, pop: int = 0) -> dict:
    return {"type": "patch", **({"pop": pop} if pop else {}), "ops": list(ops)}


def _mention(i: str, reading: str | None = None) -> dict:
    return {"op": "mention", "id": i, **({"reading": reading} if reading else {})}


CASES: tuple[PSeed, ...] = (
    # ---- T1 sibling swap: «¿y X?» changes ONE atom of the perimeter and keeps the rest
    PSeed(
        "hermano-01",
        "seg_hermano",
        "lo mismo pero para Consumer",
        "valor_cluster",
        P({"op": "swap", "new": "m1"}),
    ),
    PSeed(
        "hermano-02", "seg_hermano", "¿y cómo está Airbus?", "valor_cliente", P({"op": "swap", "new": "m1"})
    ),
    PSeed(
        "hermano-03",
        "seg_hermano",
        "¿y por cliente en Consumer?",
        "valor_cluster",
        P(
            {"op": "swap", "new": "m2"},
            {"op": "set_group_by", "group_by": [_CLI]},
            {"op": "set_output", "output": "ranking"},
            {"op": "set_order", "order": {"by": REV_PLAN, "dir": "asc"}, "limit": 5},
        ),
    ),
    # ---- T2 metric swap: «¿y el B2B?» replaces the main measure; `vs` stays when the measure admits it
    PSeed(
        "metrica-01",
        "seg_metrica",
        "cámbialo a Sales por favor",
        "valor_cluster",
        P({"op": "replace_measure", "old": "Revenue", "new": SALES}),
    ),
    PSeed(
        "metrica-02",
        "seg_metrica",
        "ahora muéstramelo en margen",
        "ranking_clientes",
        P({"op": "replace_measure", "new": {"key": "CCI%"}}),
    ),
    PSeed(
        "metrica-03",
        "seg_metrica",
        "pásame ahora el ratio B2B",
        "valor_total",
        P({"op": "replace_measure", "new": {"key": "B2B"}}),
    ),
    # ---- T2b variant swap: the Operations / estándar reading of B/(W) Plan
    PSeed(
        "variante-01",
        "seg_variante",
        "¿y el B/(W) Plan en variante Operations?",
        "valor_total",
        P(
            {
                "op": "set_measures",
                "measures": [REV, {"key": "Revenue", "variant": "operations", "vs": _vs("plan", "abs")}],
            }
        ),
    ),
    PSeed(
        "variante-02",
        "seg_variante",
        "pásalo al B/(W) Plan estándar",
        "valor_total",
        P(
            {
                "op": "set_measures",
                "measures": [REV, {"key": "Revenue", "variant": "estandar", "vs": _vs("plan", "abs")}],
            }
        ),
    ),
    # ---- T3 base / form: only the comparison changes
    PSeed(
        "base-01",
        "seg_base_forma",
        "dame lo mismo comparado con el año anterior",
        "valor_cluster",
        P({"op": "set_measures", "measures": [REV, REV_LFY]}),
    ),
    PSeed(
        "base-02",
        "seg_base_forma",
        "¿y frente al plan?",
        "valor_simple",
        P({"op": "set_measures", "measures": [REV, REV_PLAN]}),
    ),
    # ---- T4 drill down: a finer axis; the answer becomes a ranking and never takes a row as perimeter
    PSeed(
        "bajar-01",
        "seg_bajar_nivel",
        "¿qué clientes lo explican?",
        "valor_cluster",
        P(
            {"op": "set_group_by", "group_by": [_CLI]},
            {"op": "set_output", "output": "ranking"},
            {"op": "set_order", "order": {"by": REV_PLAN, "dir": "asc"}, "limit": 5},
        ),
    ),
    PSeed(
        "bajar-02",
        "seg_bajar_nivel",
        "desglósalo por Sub-Ind",
        "ranking_subcg",
        P({"op": "set_group_by", "group_by": [_SUBIND]}),
    ),
    PSeed(
        "bajar-03",
        "seg_bajar_nivel",
        "¿y el detalle por cliente?",
        "ranking_subcg",
        P({"op": "set_group_by", "group_by": [_CLI]}),
    ),
    # ---- T5 roll up: back to a wider perimeter
    PSeed(
        "subir-01",
        "seg_subir_nivel",
        "¿y en total?",
        "valor_cluster",
        P({"op": "set_perimeter", "perimeter": {"op": "all"}}),
    ),
    PSeed(
        "subir-02",
        "seg_subir_nivel",
        "¿y en todo SPP?",
        "ranking_clientes",
        P(
            {"op": "set_perimeter", "perimeter": {"op": "all"}},
            {"op": "set_group_by", "group_by": [_SUBCG]},
        ),
        ("m1",),
    ),
    # ---- T6 operations on the list shown
    PSeed(
        "lista-01",
        "seg_lista",
        "quédate con los 3 primeros",
        "ranking_clientes",
        P({"op": "set_order", "order": {"by": REV_PLAN, "dir": "asc"}, "limit": 3}),
    ),
    PSeed(
        "lista-02",
        "seg_lista",
        "solo los positivos",
        "ranking_clientes",
        P(
            {
                "op": "add_condition",
                "condition": {"op": "cmp", "measure": REV_PLAN, "cmp": ">", "threshold": {"value": 0}},
            },
            {"op": "set_order", "order": {"by": REV_PLAN, "dir": "desc"}, "limit": None},
        ),
    ),
    PSeed(
        "lista-03",
        "seg_lista",
        "el tercero, ¿cuánto Sales tiene?",
        "ranking_clientes",
        P(
            {"op": "focus", "ref": _ref(select="nth", n=3)},
            {"op": "set_measures", "measures": [SALES]},
            {"op": "set_output", "output": "valor"},
            {"op": "set_group_by", "group_by": []},
            {"op": "set_condition", "condition": None},
        ),
    ),
    PSeed(
        "lista-04",
        "seg_lista",
        "¿cuánto suman esos?",
        "ranking_backlog",
        P(
            {"op": "set_perimeter", "perimeter": {"op": "ref", "ref": _ref(select="all")}},
            {"op": "set_group_by", "group_by": []},
            {"op": "set_output", "output": "valor"},
        ),
    ),
    # ---- T7 pronoun / ellipsis: the pronoun is context, not a mention to bind
    PSeed(
        "pronombre-01",
        "seg_pronombre",
        "¿y el Sales de esos?",
        "ranking_clientes",
        P(
            {"op": "set_perimeter", "perimeter": {"op": "ref", "ref": _ref(select="all")}},
            {"op": "set_measures", "measures": [SALES]},
            {"op": "set_group_by", "group_by": []},
            {"op": "set_output", "output": "valor"},
        ),
    ),
    PSeed(
        "pronombre-02",
        "seg_pronombre",
        "¿qué alertas tienen esos?",
        "ranking_clientes",
        _q(
            {
                "output": "meta",
                "meta": {"source": "alerts"},
                "perimeter": {"op": "ref", "ref": _ref(select="all")},
            }
        ),
    ),
    # ---- T8 the answer that was just shown: «¿cuál de los dos?» works on the comparison in force
    PSeed(
        "comparar-01",
        "seg_comparar_previo",
        "¿cuál de los dos va peor?",
        "comparar",
        P({"op": "set_order", "order": {"by": REV_PLAN, "dir": "asc"}, "limit": None}),
    ),
    PSeed(
        "comparar-02",
        "seg_comparar_previo",
        "¿y cuál de los dos va mejor?",
        "comparar",
        P({"op": "set_order", "order": {"by": REV_PLAN, "dir": "desc"}, "limit": None}),
    ),
    PSeed(
        "comparar-03",
        "seg_comparar_previo",
        "de los dos, ¿cuál tiene más Sales?",
        "comparar",
        P(
            {"op": "replace_measure", "new": SALES},
            {"op": "set_order", "order": {"by": SALES, "dir": "desc"}, "limit": None},
        ),
    ),
    # ---- T9 exclusion
    PSeed(
        "exclusion-01",
        "seg_exclusion",
        "quítame de ahí las pequeñas cuentas",
        "ranking_subcg",
        P({"op": "exclude", "perimeter": _mention("m1")}),
    ),
    PSeed(
        "exclusion-02",
        "seg_exclusion",
        "¿y sin Consumer?",
        "valor_total",
        P({"op": "exclude", "perimeter": _mention("m1")}),
    ),
    # ---- T10 format: a form or a unit, never new data
    PSeed(
        "formato-01",
        "seg_formato",
        "en porcentaje",
        "valor_cluster",
        P({"op": "set_measures", "measures": [REV, REV_PCT]}),
    ),
    PSeed(
        "formato-02",
        "seg_formato",
        "dime el cumplimiento",
        "valor_cluster",
        P({"op": "set_measures", "measures": [REV, {"key": "Revenue", "vs": _vs("plan", "attainment")}]}),
    ),
    PSeed(
        "formato-03",
        "seg_formato",
        "ahora en meses de backlog",
        "ranking_backlog",
        P({"op": "replace_measure", "new": {"key": "Backlog Months"}}),
    ),
    # ---- T11 why: bridge on a variation, drivers on one group, drivers with an assumed plan when there is no variation
    PSeed(
        "por-que-01",
        "seg_por_que",
        "¿por qué va por debajo del plan?",
        "valor_cluster",
        P({"op": "set_measures", "measures": [REV, REV_PLAN]}, {"op": "set_output", "output": "puente"}),
    ),
    PSeed(
        "por-que-02",
        "seg_por_que",
        "¿a qué se debe la diferencia?",
        "valor_cliente",
        P({"op": "set_output", "output": "drivers"}),
    ),
    PSeed(
        "por-que-03",
        "seg_por_que",
        "cuéntame las causas",
        "valor_simple",
        P({"op": "set_measures", "measures": [REV, REV_PLAN]}, {"op": "set_output", "output": "drivers"}),
    ),
    # ---- T12 correction: replaces the focus, it is not a new topic
    PSeed(
        "correccion-01",
        "seg_correccion",
        "me he explicado mal: lo que busco es el Sales",
        "valor_cluster",
        P({"op": "replace_measure", "old": "Revenue", "new": SALES}),
    ),
    PSeed(
        "correccion-02",
        "seg_correccion",
        "no, me refería a Transportation como cluster",
        "valor_cluster",
        P({"op": "swap", "new": "m1", "reading": "r1"}),
    ),
    # ---- T13 topic reset: a complete question with its own perimeter and measure inherits nothing from the focus
    PSeed(
        "tema-01",
        "seg_tema_nuevo",
        "cambiando de tema: ¿cuántos clientes tienen el CCI% negativo?",
        "valor_cluster",
        _q(
            {
                "output": "conteo",
                "population": _CLI,
                "condition": {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0}},
            }
        ),
    ),
    PSeed(
        "tema-02",
        "seg_tema_nuevo",
        "otra cosa: Revenue de Airbus frente al plan",
        "ranking_clientes",
        _q({"output": "valor", "measures": [REV, REV_PLAN, REV_PCT], "perimeter": _mention("m2")}),
    ),
    # ---- T16 follow-up OF a non-numeric answer: a new meta query with the new hole, not a patch
    PSeed(
        "meta-01",
        "seg_meta",
        "y el cuadre de la hoja Cluster",
        "meta_conciliacion",
        _q({"output": "meta", "meta": {"source": "reconciliation", "sheet": "cluster"}}),
        ("m2",),
    ),
    PSeed(
        "meta-02",
        "seg_meta",
        "enséñame únicamente las de ALERTA",
        "meta_alertas",
        _q({"output": "meta", "meta": {"source": "alerts", "severity": "ALERTA"}}),
    ),
)


# ---------------------------------------------------------------- binding every case against the real reader + state
def _bound_atoms(table: MentionTable, plan: dict) -> dict[str, BoundAtom]:
    """mention id -> bound perimeter atom (default reading; a `swap` with an explicit reading uses that one)."""
    want = {o["new"]: o.get("reading") for o in plan.get("ops", ()) if o.get("op") == "swap"}
    out: dict[str, BoundAtom] = {}
    for m in table.mentions:
        r = (
            m.reading(want.get(m.id) or m.default_reading) if (want.get(m.id) or m.default_reading) else None
        ) or m.first
        b = r.binding
        per = (
            PFilter(dim=b.dim, values=tuple(b.values))
            if b.kind == "filter" and b.dim
            else PSet(name=b.name, member=b.member)
            if b.kind == "set" and b.name
            else None
        )
        if per is not None:
            out[m.id] = BoundAtom(perimeter=per, family=atom_family(per) or "")
    return out


def context_for(
    scene: Scene, table: MentionTable, plan: dict, cat, ignored: tuple[str, ...] = ()
) -> ValidationContext:
    st = scene.state()
    pop = plan.get("pop", 0)
    base = st.focus_for(pop)
    return ValidationContext(
        focus=base.query,
        focus_atom_types=focus_atom_types(base.query),
        results=st.result_infos(),
        load_id=LOAD,
        ignored=frozenset(ignored),
        apply_patch=patch_hook(state=st, atoms=_bound_atoms(table, plan), catalog=cat),
    )


def bind_case(c: PSeed, lex=None, cat=None):
    """(table, delexicalised question, bound turn) of one case, in its own state."""
    lex, cat = lex or lexicon(), cat or load_catalog()
    scene = SCENES[c.scene]
    table = resolve(normalize(c.question, lex), lex)
    bound = bind(json.dumps(c.plan), table, cat, context_for(scene, table, c.plan, cat, c.ignored))
    return table, delexicalise(table, scene.shape()), bound


def library_documents() -> dict[str, dict]:
    lex, cat = lexicon(), load_catalog()
    docs: list[dict] = []
    for c in CASES:
        _, d, _ = bind_case(c, lex, cat)
        docs.append(
            {
                "id": f"conv-{c.id}",
                "source": "seed",
                "capability": c.capability,
                "question": c.question,
                "delex": d.delex,
                "signature": d.signature,
                "turnplan": c.plan,
                "added": ADDED,
            }
        )
    return {"patches.yaml": {"examples": docs}}


def write_library(directory) -> None:
    import yaml

    for name, doc in library_documents().items():
        (directory / name).write_text(
            "# Generated by tests/consulta/v4/translate/seeds_patches.py: edit the cases there, not here.\n"
            + yaml.safe_dump(doc, sort_keys=True, allow_unicode=True, width=120),
            encoding="utf-8",
        )


if __name__ == "__main__":  # pragma: no cover
    from app.paths import CONFIG_DIR

    out = CONFIG_DIR / "consulta_v3" / "examples"
    write_library(out)
    print("wrote", out / "patches.yaml")
