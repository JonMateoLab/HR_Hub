"""`composicion`: how a measure splits across the groups of an axis (design §5.4, §7.2, QV-16, CL-7).

Port of v2 `_composicion` without its 6-group cap: every row up to 15, then «resto» with its figure, so the parts
add up to the total at DISPLAYED precision (`plug_display`: the identity VC-06 checks holds on screen too). Shares
are shown only when every row has the same sign and the total is positive (mixed signs: «sin cuotas», CL-7).
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    Labels,
    OutputContext,
    axis_words,
    finding,
    row_fact,
    understood_text,
)
from app.agents.consulta.v4.policy.rules import cl7_mixed_signs
from app.analysis.display_precision import at_display
from app.engine import decompose as D

MAX_ROWS = 15


def _amount(cell, what: str) -> float:
    if cell.value is None:  # an undefined group is not a 0 in a composition
        raise D.DecomposeError(f"{what} no tiene valor definido")
    return cell.value


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    m = next(x for x in cs.measures if x.id in cs.shown) if cs.shown else cs.measures[0]
    if m.unit not in ("k$", "k€"):
        from app.agents.consulta.v4.outputs.base import NotImplementedOutput

        raise NotImplementedOutput(f"composicion solo admite importes en k$/k€; {m.label} es {m.unit}")
    rows = list(res.universe)
    vals = [_amount(r.cells[m.id], "un grupo") for r in rows]
    total = _amount(res.total[m.id], "el total")
    nonzero = [v for v in vals if abs(v) > D.DISPLAY_TOL]
    # design §5.4: shares only when every sign is the same and the total is > 0 (a mixed-sign split has no «%»)
    # CL-7: policy/rules.py decides whether the signs are mixed
    shares = bool(nonzero) and cl7_mixed_signs(nonzero) is None and total > D.DISPLAY_TOL
    if not shares and not any(a.kind == "member" for a in cs.axes):
        # the 15 listed must be the ones that weigh most whatever the sign (the engine order is signed: desc)
        rows.sort(key=lambda r: (-abs(_amount(r.cells[m.id], "un grupo")), r.label.casefold()))
    listed, unlisted = rows[:MAX_ROWS], rows[MAX_ROWS:]
    pinned: list = []
    if ctx.focus:  # «cuánto pesa X»: X is listed (first) whatever its size; the top rows follow
        pinned = [r for r in rows if any(str(k) in ctx.focus or r.label in ctx.focus for k in r.key)]
        rest = [r for r in rows if r not in pinned]
        listed = [*pinned, *rest[: max(0, MAX_ROWS - len(pinned))]]
        unlisted = [r for r in rows if r not in listed]
    headline = Sentence(template="composicion.headline", slots={
        "medida": m.label, "perimetro": labels.add(cs.perimeter_text), "eje": axis_words(res)})  # fmt: skip
    body: list[Sentence] = []
    focus_share = bool(pinned) and not shares and total > D.DISPLAY_TOL  # mixed signs: the entity asked about still gets its weight
    for r in listed:
        fv = row_fact(fb, res, m, r)
        if shares or (focus_share and r in pinned):
            fs = fb.derived(f"cuota|{r.key}", f"Cuota de {r.label}", m.label, D.share_of(_amount(r.cells[m.id], "un grupo"), total),
                            "ratio", res, formula="valor de la fila / total", n_rows=r.n_rows)  # fmt: skip
            body.append(
                Sentence(
                    template="composicion.row",
                    slots={"label": labels.add(r.label), "F_valor": fv.id, "F_cuota": fs.id},
                )
            )
        else:
            body.append(
                Sentence(
                    template="composicion.row.nocuota", slots={"label": labels.add(r.label), "F_valor": fv.id}
                )
            )
    plug = D.bridge_plug(total, 0.0, [_amount(r.cells[m.id], "un grupo") for r in listed])
    f_total = fb.cell(res, m, res.total[m.id], who=None)
    # a rest of one display cent with every row listed is rounding noise: kept in `data["rest"]` (identity), not said
    if unlisted or abs(plug) > 2 * D.DISPLAY_TOL + 1e-9:
        resto = fb.derived("resto", "Resto de la composición", m.label, plug, m.unit, res, signed=m.signed,
                           formula="total − Σ filas listadas")  # fmt: skip
        body.append(Sentence(template="composicion.rest", slots={"F_valor": resto.id}))
    if shares and len(listed) > 1:  # the base the shares are taken from (golden G13): a split with no total is unanchored
        body.append(Sentence(template="composicion.total", slots={"F_valor": f_total.id}))
    if not shares and len(nonzero) > 1:
        body.append(Sentence(template="composicion.mixed", slots={}))
    # a stacked bar: ONE series per group, one point each (the renderer counts series, not points)
    series = [
        {"name": r.label, "points": [{"label": m.label, "fact": row_fact(fb, res, m, r).id}]} for r in listed
    ]
    data = {
        "title": m.label,
        "chart": {"unit": m.display_unit, "series": series},
        "rows": [
            at_display(_amount(r.cells[m.id], "un grupo")) for r in listed
        ],  # VC-06: Σ rows + rest = total
        "rest": plug,
        "total": at_display(total),
        "table": {
            "columns": [{"key": m.id, "label": m.label, "unit": m.display_unit}],
            "rows": [{"label": r.label, "values": {m.id: row_fact(fb, res, m, r).id}} for r in listed],
            "total": {m.id: f_total.id},
            "rows_total": len(rows),
        },
    }
    facts = fb.facts
    return OutputDoc(
        output="composicion",
        headline=headline,
        body=tuple(body),
        facts=tuple(facts),
        findings=(finding("composition", [f_total], "composicion", shares=shares, rows=len(rows)),),
        data=data,
        labels=labels.map,
        visual=VisualRequest(output="composicion", n_points=len(listed), n_groups=len(rows), shares=shares),
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )
