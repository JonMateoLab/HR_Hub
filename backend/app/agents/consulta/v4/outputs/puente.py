"""`puente`: plan -> small accounts -> the groups that weigh most -> the rest -> actual (design §5.4, E11).

Port of v2 `_puente`. The deviation of a base measure (Revenue, Sales, Contract CI) against plan is a SUM over the
groups of an axis, so the bridge is exact: `Δ = pequeñas cuentas + Σ principales + resto`, built at DISPLAYED precision
(`split_display` / `plug_display`) so the parts add up on screen too (VC-06). The small-accounts bucket (K-074: Sub-CG
«0», plan held without client) is a named step, never blamed as a performer; the top groups are the 3 with the biggest
|Δ| among the rest (ADR-0018). A node that carries >= 50 % of the deviation is flagged (VC-13).
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import Note, OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    IdentityError,
    Labels,
    NotImplementedOutput,
    OutputContext,
    axis_words,
    finding,
    row_fact,
    understood_text,
)
from app.analysis.display_precision import at_display, split_display
from app.engine import decompose as D

TOP_DRIVERS = 3
SMALL_LABEL = "Pequeñas cuentas (sin cliente)"
NOT_ASSIGNED_LABEL = "Sin cliente asignado (Not Assigned)"


def _amount(cell) -> float:
    if cell.value is None:  # an undefined node is not a 0 in the bridge
        raise D.DecomposeError("un nodo del puente no tiene valor definido")
    return cell.value


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    if not cs.shown:
        raise NotImplementedOutput("puente necesita una medida con base de comparación")
    m = next(x for x in cs.measures if x.id == cs.shown[0])
    base = m.spec.key
    if (
        m.spec.vs is None
        or m.spec.vs.base != "plan"
        or m.spec.vs.form != "abs"
        or m.unit != "k$"
        or len(cs.axes) != 1
    ):
        raise NotImplementedOutput(
            "puente: solo importes en k$ frente a plan en abs, con un eje de agrupación"
        )
    if m.spec.variant == "operations":
        # The Operations B/(W) has no plan base in Book1 (there is no «Plan Operations» column, and Ops ≠ real − plan:
        # K-005, 87,6 k$ apart). A bridge from the standard plan would push the gap into «resto» silently.
        raise NotImplementedOutput(
            "puente: la variante Operations de B/(W) no tiene base de plan en Book1; "
            "pídelo con el B/(W) Plan estándar"
        )
    plan_col, act_col, bw_col = f"{base} Plan", base, m.target
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    gap = _amount(res.total[m.id])
    rows = list(res.universe)
    # Sub-CG «0» (small accounts: plan held without client) and the client «Not Assigned» are different things
    # (glossary; DOMAIN-CHECK #7): two separate lines, each with its own label.
    small = [r for r in rows if D.bucket_of(r.key[0]) == "small"]
    unassigned = [r for r in rows if D.bucket_of(r.key[0]) == "not_assigned"]
    perf = [r for r in rows if D.bucket_of(r.key[0]) is None]

    def val(r):
        return _amount(r.cells[m.id])

    if D.identity_gap([val(r) for r in rows], gap) > D.IDENTITY_TOL:
        raise IdentityError(f"{bw_col}: la suma de grupos no cuadra con el total")
    small_sum = sum(val(r) for r in small)
    na_sum = sum(val(r) for r in unassigned)
    drivers = sorted(perf, key=lambda r: (-abs(val(r)), r.label.casefold()))[:TOP_DRIVERS]
    plan_t, act_t = D.need(res.total_sums, plan_col), D.need(res.total_sums, act_col)
    unit = "k$"

    def d(key, label, v, signed=True, n=None):
        return fb.derived(
            key, label, bw_col, v, unit, res, signed=signed, formula=f"puente: {bw_col}", n_rows=n
        )

    f_plan = d("plan", f"{base} · plan", plan_t, signed=False)
    f_real = d("real", f"{base} · real", act_t, signed=False)
    f_gap = fb.cell(res, m, res.total[m.id], who=None)
    f_abs = d("gap_abs", f"|{bw_col}|", abs(at_display(gap)), signed=False)
    _, perf_disp, small_disp = split_display(gap, small_sum)
    headline = Sentence(
        template="puente.headline.below" if gap < 0 else "puente.headline.above",
        slots={"perimetro": labels.add(cs.perimeter_text), "F_delta": f_abs.id, "medida": base},
    )
    body: list[Sentence] = []
    notes: list[Note] = []
    steps = [{"label": "Plan", "fact": f_plan.id, "role": "start"}]
    shown_parts: list[float] = []
    dominant: list[tuple[str, float]] = []

    def share(v: float, key: str, label: str):
        s = D.share_of(v, gap)
        if s is None:
            return None
        return fb.derived(
            key, f"Cuota de {label} en la desviación", bw_col, s, "ratio", res, formula="Δ del nodo / Δ total"
        )

    if small:
        f_small = d("small", f"{bw_col} · pequeñas cuentas", small_disp)
        f_sh = share(small_sum, "share|small", "pequeñas cuentas")
        slots = {"F_valor": f_small.id, "F_pct": f_sh.id if f_sh else "n/s"}
        body.append(Sentence(template="puente.small", slots=slots))
        steps.append({"label": SMALL_LABEL, "fact": f_small.id, "role": "delta"})
        shown_parts.append(small_disp)
        if D.is_dominant(small_sum, gap):
            dominant.append((SMALL_LABEL, small_sum))
    if unassigned:
        f_na = d("not_assigned", f"{bw_col} · sin cliente asignado", at_display(na_sum))
        body.append(
            Sentence(
                template="puente.group", slots={"label": labels.add(NOT_ASSIGNED_LABEL), "F_valor": f_na.id}
            )
        )
        steps.append({"label": NOT_ASSIGNED_LABEL, "fact": f_na.id, "role": "delta"})
        shown_parts.append(at_display(na_sum))
        if D.is_dominant(na_sum, gap):
            dominant.append((NOT_ASSIGNED_LABEL, na_sum))
    for r in drivers:
        fv = row_fact(fb, res, m, r)
        body.append(Sentence(template="puente.group", slots={"label": labels.add(r.label), "F_valor": fv.id}))
        steps.append({"label": r.label, "fact": fv.id, "role": "delta"})
        shown_parts.append(val(r))
        if D.is_dominant(val(r), gap):
            dominant.append((r.label, val(r)))
    # The identity the verifier reads is start + Σ steps = end AT DISPLAY precision. plan, Δ and real are three engine
    # sums rounded separately, so plan + Δ can differ from real by one display cent (MOBILITY by client: 2.600,89 −
    # 179,24 = 2.421,65 vs 2.421,64); the closing «resto» absorbs it, so the steps always walk from the plan shown to
    # the real shown.
    rest = D.bridge_plug(act_t, plan_t, shown_parts)
    if len(perf) > len(drivers) or abs(rest) > D.DISPLAY_TOL:
        if abs(rest) > D.DISPLAY_TOL:
            f_rest = d("rest", f"{bw_col} · resto de grupos", rest)
            body.append(Sentence(template="puente.rest", slots={"F_valor": f_rest.id}))
            steps.append({"label": "Resto", "fact": f_rest.id, "role": "delta"})
            shown_parts.append(rest)
    steps.append({"label": "Real", "fact": f_real.id, "role": "end"})
    body.append(
        Sentence(
            template="puente.identity", slots={"F_plan": f_plan.id, "F_delta": f_gap.id, "F_real": f_real.id}
        )
    )
    if small and (perf or unassigned) and abs(small_disp) > D.DISPLAY_TOL:  # «¿cuánto es rendimiento y cuánto pequeñas cuentas?»: the other half, stated
        f_perf = d("performance", f"{bw_col} · sin pequeñas cuentas (rendimiento)", perf_disp)
        body.append(Sentence(template="puente.performance", slots={"F_valor": f_perf.id}))
    for lab, v in dominant:
        f = fb.derived(
            f"dominant|{lab}", f"Cuota de {lab}", bw_col, D.share_of(v, gap), "ratio", res,
            formula="Δ del nodo / Δ total",
        )  # fmt: skip
        notes.append(Note(template="caveat.dominant_node", slots={"label": lab, "F_share": f.id}))
    facts = fb.facts
    return OutputDoc(
        output="puente",
        headline=headline,
        body=tuple(body),
        notes=tuple(notes),
        facts=tuple(facts),
        findings=(finding("gap_decomposition", [f_plan, f_gap, f_real], "puente", dim=axis_words(res)),),
        data={
            "title": f"Puente de {base} frente a plan",
            "chart": {"unit": "k$", "series": [{"name": f"{base} frente a plan", "points": steps}]},
            # VC-06 reads these: start + Σ steps = end, at displayed precision
            "start": at_display(plan_t),
            "steps": [round(p, 2) for p in shown_parts],
            "end": at_display(act_t),
        },
        labels=labels.map,
        visual=VisualRequest(output="puente", n_points=len(steps), n_groups=len(rows)),
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )
