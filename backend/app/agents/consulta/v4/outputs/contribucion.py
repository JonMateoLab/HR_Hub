"""`contribucion`: how much each group adds to a deviation, exact and deterministic (design §5.4, E12).

* An AMOUNT (k$ / k€): `cᵢ = Δᵢ`, `share = Δᵢ / Δ`.
* An amount as a PERCENTAGE of its base (Revenue vs plan %, Rev GILC%): `cᵢ = Δᵢ / base_total` in pp of the base, so
  `Σ cᵢ = Δ / base_total` is exactly the % the user asked about (a share of the base, not a sum of ratios).
* A RATIO `R = N/D` (CCI% = Contract CI / Revenue) against a base `Rᵖ = Nᵖ/Dᵖ`: `cᵢ = Nᵢ/D − Nᵖᵢ/Dᵖ`, so `Σ cᵢ = ΔR`
  exactly, computed from the sums of each group (K-013). Where both weights exist it splits into
  `tasaᵢ = wᵢ(Rᵢ − Rᵖᵢ)` and `mezclaᵢ = (wᵢ − wᵖᵢ)Rᵖᵢ` with `wᵢ = Dᵢ/D`, and `tasa + mezcla = c`. A node with no
  revenue (Dᵢ = 0) or no plan revenue enters or leaves the mix: its whole contribution is `mezcla`.
* Warning (VC-13): any node with |cᵢ| >= 50 % of |Δ|, whatever its sign (an offsetting node is named too: the
  verifier checks magnitude). `realized=False` marks a node with no revenue (Dᵢ = 0).

The executor hands over EVERY node (post-ops do not order or cut analytic outputs): the order and the limit are by
contribution, not by the group's own figure.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.agents.consulta.v4.answer.doc import Note, OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.compile.measures import ResolvedMeasure
from app.agents.consulta.v4.execute.model import ResultRow, StepResult
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    IdentityError,
    Labels,
    NotImplementedOutput,
    OutputContext,
    axis_words,
    finding,
    understood_text,
)
from app.agents.consulta.v4.qpl.schema import Order
from app.engine import decompose as D

TOL_REL = 1e-9
# amount shown as a %: (signed columns of the deviation, base column) by executable target
PCT_PARTS: dict[str, tuple[tuple[tuple[int, str], ...], str]] = {
    "Revenue vs Plan %": (((1, "Revenue B/(W) Plan"),), "Revenue Plan"),
    "Sales vs Plan %": (((1, "Sales B/(W) Plan"),), "Sales Plan"),
    "Rev GILC%": (((1, "Revenue Restated"), (-1, "Revenue Prior Year")), "Revenue Prior Year"),
    "Sales GILC%": (((1, "Sales Restated"), (-1, "Sales Prior Year")), "Sales Prior Year"),
}
RATIO_SOURCES = {
    "plan": ("Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"),
    "lfy": ("Contract CI", "Revenue", "Contract CI Prior Year", "Revenue Prior Year"),
}


@dataclass(frozen=True)
class Contrib:
    """Per-node contribution to a deviation, exact: `Σ c = total` over EVERY node of `rows` (design §5.4)."""

    rows: list[ResultRow]
    c: list[float]
    total: float
    unit: str  # engine unit of c and total: k$ | k€ | pp
    ratio: bool  # tasa / mezcla exist
    tasa: list[float] = field(default_factory=list)
    mezcla: list[float] = field(default_factory=list)
    realized: list[bool] = field(default_factory=list)


def _amount(cell) -> float:
    """The value of an amount cell; an undefined one cannot be decomposed (never a 0 that hides the node)."""
    if cell.value is None:
        raise D.DecomposeError("un nodo no tiene valor definido")
    return cell.value


def contributions(res: StepResult, m: ResolvedMeasure, rows: list[ResultRow]) -> Contrib:
    """Contribution of each of `rows` to the deviation `m` of the step. Raises `NotImplementedOutput` for a measure
    with no exact decomposition (levels, multiples, GILC% of other bases)."""
    vs = m.spec.vs
    if vs is None:
        raise NotImplementedOutput("contribucion necesita `vs`")
    ratio = m.kind == "pct_ratio" and m.spec.key == "CCI%"
    amount = m.kind == "amount" or m.unit in ("k$", "k€")
    if ratio:
        parts, total = D.ratio_contributions(res.total_sums, [r.sums for r in rows], RATIO_SOURCES[vs.base])
        return Contrib(rows, [p.c for p in parts], total, "pp", True, [p.tasa for p in parts],
                       [p.mezcla for p in parts], [p.realized for p in parts])  # fmt: skip
    if amount and vs.form == "abs":
        c = [_amount(r.cells[m.id]) for r in rows]
        return Contrib(rows, c, _amount(res.total[m.id]), m.unit, False, realized=[True] * len(rows))
    if amount and vs.form == "pct" and m.target in PCT_PARTS:
        num, den = PCT_PARTS[m.target]
        delta, base = D.pct_of_base(res.total_sums, num, den)
        if base == 0:
            raise NotImplementedOutput(f"contribucion: {m.label} no tiene base (plan / año pasado = 0)")
        c = [D.pp_of_base(D.pct_of_base(r.sums, num, den)[0], base) for r in rows]
        return Contrib(rows, c, D.pp_of_base(delta, base), "pp", False, realized=[True] * len(rows))
    raise NotImplementedOutput(f"contribucion no soporta {m.label}")


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    if not cs.shown or len(cs.axes) != 1:
        raise NotImplementedOutput("contribucion necesita una medida con base de comparación y un eje")
    m = next(x for x in cs.measures if x.id == cs.shown[0])
    vs = m.spec.vs
    if vs is None:
        raise NotImplementedOutput("contribucion necesita `vs`")
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    rows = list(res.universe)
    k = contributions(res, m, rows)
    ratio, unit, cs_, tasas, mezclas, realized, total = (
        k.ratio,
        k.unit,
        k.c,
        k.tasa,
        k.mezcla,
        k.realized,
        k.total,
    )
    if abs(sum(cs_) - total) > TOL_REL * max(1.0, abs(total)) + 1e-9:
        raise IdentityError(f"Σ contribuciones ({sum(cs_)}) ≠ desviación total ({total})")

    order = cs.step.order if isinstance(cs.step.order, Order) else None
    direction = order.dir if order else "abs"
    idx = list(range(len(rows)))
    key = {"asc": lambda i: cs_[i], "desc": lambda i: -cs_[i], "abs": lambda i: -abs(cs_[i])}[direction]
    idx.sort(key=lambda i: (key(i), rows[i].label.casefold()))
    limit = cs.step.limit or 5
    listed, unlisted = idx[:limit], idx[limit:]

    def f(k: str, label: str, v: float | None, signed=True, share=False):
        u = "ratio" if share else unit
        return fb.derived(
            k,
            label,
            m.label,
            v,
            u,
            res,
            signed=signed and not share,
            formula="contribución exacta de los nodos",
        )

    base_word = "plan" if vs.base == "plan" else "el año pasado"
    f_total = fb.cell(res, m, res.total[m.id], who=None)
    first = rows[listed[0]] if listed else None
    headline = Sentence(
        template="contribucion.headline",
        slots={
            "F_dR": f_total.id, "medida": m.spec.key, "base": base_word,
            "grupo1": labels.add(first.label) if first else "-",
            "F_c1": f(f"c|{listed[0]}", f"Contribución de {first.label}", cs_[listed[0]]).id if first else "n/s",
        },
    )  # fmt: skip
    body: list[Sentence] = []
    for i in listed:
        r = rows[i]
        fc = f(f"c|{i}", f"Contribución de {r.label}", cs_[i])
        if ratio:
            body.append(Sentence(template="contribucion.row", slots={
                "label": labels.add(r.label), "F_c": fc.id,
                "F_tasa": f(f"tasa|{i}", f"Tasa de {r.label}", tasas[i]).id,
                "F_mezcla": f(f"mezcla|{i}", f"Mezcla de {r.label}", mezclas[i]).id}))  # fmt: skip
        else:
            sh = f(f"sh|{i}", f"Cuota de {r.label}", D.share_of(cs_[i], total), share=True)
            body.append(Sentence(template="contribucion.row.simple", slots={
                "label": labels.add(r.label), "F_c": fc.id, "F_share": sh.id}))  # fmt: skip
    if unlisted:
        rest_c = sum(cs_[i] for i in unlisted)
        fc = f("c|rest", "Contribución del resto de grupos", rest_c)
        if ratio:
            body.append(Sentence(template="contribucion.row", slots={
                "label": "Resto de grupos", "F_c": fc.id,
                "F_tasa": f("tasa|rest", "Tasa del resto", sum(tasas[i] for i in unlisted)).id,
                "F_mezcla": f("mezcla|rest", "Mezcla del resto", sum(mezclas[i] for i in unlisted)).id}))  # fmt: skip
        else:
            body.append(Sentence(template="contribucion.row.simple", slots={
                "label": "Resto de grupos", "F_c": fc.id,
                "F_share": f("sh|rest", "Cuota del resto", D.share_of(rest_c, total), share=True).id}))  # fmt: skip
    notes: list[Note] = []
    for i in idx:
        if D.is_dominant(
            cs_[i], total
        ):  # VC-13 reads |c| >= 50 % |Δ|, whatever the sign: an offsetting node too
            fs = f(
                f"dom|{i}",
                f"Cuota de {rows[i].label} en la desviación",
                D.share_of(cs_[i], total),
                share=True,
            )
            notes.append(
                Note(template="caveat.dominant_node", slots={"label": rows[i].label, "F_share": fs.id})
            )
    table_cols = [{"key": "c", "label": "Contribución", "unit": "pp" if ratio else m.display_unit}]
    table_rows = []
    for i in listed:
        r = rows[i]
        vals = {
            "c": fb.derived(f"c|{i}", "", m.label, cs_[i], unit, res, signed=True, formula="contribución").id
        }
        if ratio:
            vals["tasa"] = f(f"tasa|{i}", "", tasas[i]).id
            vals["mezcla"] = f(f"mezcla|{i}", "", mezclas[i]).id
        table_rows.append({"label": r.label, "values": vals})
    if ratio:
        table_cols += [
            {"key": "tasa", "label": "Tasa", "unit": "pp"},
            {"key": "mezcla", "label": "Mezcla", "unit": "pp"},
        ]
    facts = fb.facts
    return OutputDoc(
        output="contribucion",
        headline=headline,
        body=tuple(body),
        notes=tuple(notes),
        facts=tuple(facts),
        findings=(finding("driver", [f_total], "contribucion", dim=axis_words(res), nodes=len(rows)),),
        data={
            "title": f"Contribución a {m.label}",
            "table": {"columns": table_cols, "rows": table_rows, "rows_total": len(rows)},
            # VC-06 / VC-13 read these: Σ c = Δ over ALL nodes (not only the listed ones)
            "contributions": [
                {"label": rows[i].label, "c": cs_[i], "realized": realized[i]} for i in range(len(rows))
            ],
            "delta": total,
        },
        labels=labels.map,
        visual=VisualRequest(output="contribucion", n_points=len(listed), n_groups=len(rows)),
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )
