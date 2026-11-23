"""`drivers`: why a perimeter is off plan, as an exact decomposition (design §5.4, §6.3, «¿por qué?»).

Port of v2 `_causas`, with every figure an engine cell or an exact identity of engine cells:

* **Volumen**: Revenue against plan (the cells of the step).
* **Margen**: CCI% against plan, with the exact split of the Contract CI gap into *volume* and *rate*
  (`ΔCI = (Rev − Rev_plan)·CCI%_plan + Rev·(CCI% − CCI%_plan)`: both terms from the sums, they add to ΔCI), and the
  split of the CCI% gap in pp into *rate* and *mix* across the groups of the axis (`Σ tasaᵢ + Σ mezclaᵢ = ΔCCI%`,
  the same decomposition as `contribucion`).
* **Sales / B2B** and **Missing Rev** when there is any.
* **The groups that weigh most** (3, the clients when the axis is the client): ranked by their contribution to the
  deviation asked (`contribucion.contributions`), with the small-accounts bucket and a «resto» so that
  `Σ listed + small + resto = deviation`, built at DISPLAYED precision (VC-06 reconciles on screen).

Only the plan base is built: the last-year base mixes k€ (Restated / Prior Year) with k$ and has no volume / rate
reading in Book1, so it raises `NotImplementedOutput` (an honest «no construido», never an approximation).
"""

from __future__ import annotations

import re

from app.agents.consulta.v4.answer.doc import Note, OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.compile.compiler import DRIVER_SPECS
from app.agents.consulta.v4.compile.measures import ResolvedMeasure
from app.agents.consulta.v4.execute.model import Cell, ResultRow, StepResult
from app.agents.consulta.v4.ingress.normalize import fold_text
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    IdentityError,
    Labels,
    NotImplementedOutput,
    OutputContext,
    finding,
    population_word,
    understood_text,
)
from app.agents.consulta.v4.outputs.contribucion import Contrib, contributions
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Vs
from app.engine import decompose as D

TOP = 3
SMALL_LABEL = "Pequeñas cuentas (sin cliente)"
NOT_ASSIGNED_LABEL = "Sin cliente asignado (Not Assigned)"
AMOUNTS = ("Revenue", "Sales", "Contract CI")


# «¿por qué todos los bloques están por debajo de plan?»: a universal claim about the groups the answer covers (S214)
_RX_CLAIM = re.compile(r"\b(?P<q>todos|todas|ninguno|ninguna|ningun)\b.*?\b(?P<d>por\s+debajo|por\s+encima)\s+(?:de|del)\s+(?:el\s+)?plan\b")
_RX_NOT_ALL = re.compile(r"\bno\s+(?:todos|todas)\b")


def premise_claim(question: str) -> tuple[str, str] | None:
    """(`all` | `none`, `below` | `above`) when the question claims that all / none of its groups are below / above plan."""
    t = fold_text(question)
    if _RX_NOT_ALL.search(t) or not (m := _RX_CLAIM.search(t)):
        return None
    return ("all" if m.group("q").startswith("tod") else "none", "below" if "debajo" in m.group("d") else "above")


def _spec(key: str, form: str | None = None) -> MeasureSpec:
    return MeasureSpec(key=key, vs=None if form is None else Vs(base="plan", form=form))  # type: ignore[arg-type]


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    if not cs.shown or len(cs.axes) != 1:
        raise NotImplementedOutput("drivers necesita una medida con base de comparación y un eje")
    by_id = {x.id: x for x in cs.measures}
    shown = [by_id[i] for i in cs.shown]
    # the state keeps «Revenue, Revenue vs plan abs, vs plan pct» after a comparison: the drivers explain the variation
    # in force (abs before pct), not the bare measure that comes first
    m = next((x for x in shown if x.spec.vs is not None and x.spec.vs.form != "pct"), None) or next(
        (x for x in shown if x.spec.vs is not None), shown[0]
    )
    vs = m.spec.vs
    if vs is None:
        raise NotImplementedOutput("drivers necesita `vs`")
    if m.spec.variant == "operations":
        # no plan base for the Operations variant in Book1; the standard plan columns would break the identity
        raise NotImplementedOutput(
            "drivers: la variante Operations de B/(W) no tiene base de plan en Book1; usa el B/(W) Plan estándar"
        )
    if vs.base != "plan":
        raise NotImplementedOutput(
            "drivers: solo la desviación frente a plan (la del año pasado mezcla k€ y k$)"
        )
    if not (m.spec.key in AMOUNTS or m.spec.key == "CCI%"):
        raise NotImplementedOutput(f"drivers no descompone {m.label}")
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    present = {x.spec: x for x in cs.measures}
    if any(s not in present for s in DRIVER_SPECS):
        raise NotImplementedOutput("drivers: el paso no trae las medidas de apoyo")

    def mm(key: str, form: str | None = None) -> ResolvedMeasure:
        return present[_spec(key, form)]

    def fact(key: str, form: str | None = None, label_suffix: str = ""):
        x = mm(key, form)
        return fb.cell(res, x, res.total[x.id], who=None)

    def usable(key: str, form: str | None = None) -> bool:
        return res.total[mm(key, form).id].usable

    sums = res.total_sums
    rev, rev_p = D.need(sums, "Revenue"), D.need(sums, "Revenue Plan")
    ci, ci_p = D.need(sums, "Contract CI"), D.need(sums, "Contract CI Plan")

    body: list[Sentence] = []
    table_rows: list[dict] = []

    def row(label: str, real, plan, gap) -> None:
        table_rows.append({"label": label, "values": {"real": real.id, "plan": plan.id, "gap": gap.id}})

    # ---- volumen
    f_rev, f_rp, f_rg = fact("Revenue"), fact("Revenue Plan"), fact("Revenue", "abs")
    rev_bw = res.total[mm("Revenue", "abs").id].value
    if rev_bw is None:
        raise D.DecomposeError("Revenue B/(W) Plan no tiene valor definido")
    if abs((rev - rev_p) - rev_bw) > D.IDENTITY_TOL:
        raise IdentityError("Revenue − Revenue Plan no coincide con Revenue B/(W) Plan")
    slots = {"F_real": f_rev.id, "F_plan": f_rp.id, "F_gap": f_rg.id}
    if usable("Revenue", "pct"):
        body.append(
            Sentence(template="drivers.volumen.pct", slots={**slots, "F_pct": fact("Revenue", "pct").id})
        )
    else:
        body.append(Sentence(template="drivers.volumen", slots=slots))
    row("Volumen · Revenue", f_rev, f_rp, f_rg)

    # ---- margen: CCI% against plan, the Contract CI gap in volume and rate, the CCI% gap in rate and mix
    f_c, f_cp, f_cg = fact("CCI%"), fact("CCI% Plan"), fact("CCI%", "pp")
    body.append(
        Sentence(template="drivers.margen", slots={"F_real": f_c.id, "F_plan": f_cp.id, "F_gap": f_cg.id})
    )
    row("Margen · CCI%", f_c, f_cp, f_cg)
    vol_eff, rate_eff = D.volume_rate_split(rev, rev_p, ci, ci_p)
    f_cig = fb.derived("ci_gap", "Contract CI frente a plan", "Contract CI", ci - ci_p, "k$", res, signed=True,
                       formula="Contract CI − Contract CI Plan")  # fmt: skip
    f_ve = fb.derived("ci_vol", "Contract CI · efecto volumen", "Contract CI", vol_eff, "k$", res, signed=True,
                      formula="(Revenue − Revenue Plan) · CCI% Plan")  # fmt: skip
    f_re = fb.derived("ci_rate", "Contract CI · efecto margen", "Contract CI", rate_eff, "k$", res, signed=True,
                      formula="Contract CI B/(W) Plan − efecto volumen")  # fmt: skip
    body.append(Sentence(template="drivers.margen.split",
                         slots={"F_ci_gap": f_cig.id, "F_vol": f_ve.id, "F_rate": f_re.id}))  # fmt: skip

    # ---- the groups of the axis: contribution to the CCI% gap (rate / mix) and to the deviation asked
    universe = list(res.universe)
    ratio_k = contributions(res, mm("CCI%", "pp"), universe)
    f_rate = fb.derived("pp_tasa", "CCI% · efecto tasa", "CCI% B/(W) Plan", sum(ratio_k.tasa), "pp", res, signed=True,
                        formula="Σ wᵢ(Rᵢ − Rᵢᵖ)")  # fmt: skip
    f_mix = fb.derived("pp_mezcla", "CCI% · efecto mezcla", "CCI% B/(W) Plan", sum(ratio_k.mezcla), "pp", res,
                       signed=True, formula="Σ (wᵢ − wᵢᵖ)Rᵢᵖ")  # fmt: skip
    if D.identity_gap([*ratio_k.tasa, *ratio_k.mezcla], ratio_k.total) > 1e-9:
        raise IdentityError("tasa + mezcla ≠ desviación de CCI%")
    body.append(Sentence(template="drivers.margen.mix", slots={
        "F_dR": f_cg.id, "F_tasa": f_rate.id, "F_mezcla": f_mix.id, "grupos": population_word(res)}))  # fmt: skip

    # ---- Sales / B2B / Missing Rev
    f_s, f_sp, f_sg = fact("Sales"), fact("Sales Plan"), fact("Sales", "abs")
    body.append(
        Sentence(template="drivers.sales", slots={"F_real": f_s.id, "F_plan": f_sp.id, "F_gap": f_sg.id})
    )
    row("Sales", f_s, f_sp, f_sg)
    if usable("B2B") and usable("B2B Plan"):
        body.append(
            Sentence(
                template="drivers.b2b",
                slots={"medida": "B2B", "F_real": fact("B2B").id, "F_plan": fact("B2B Plan").id},
            )
        )
    missing = sums.get("Missing Revenues")  # optional line: an undefined figure is left out, never read as 0
    if missing is not None and missing > 0:
        body.append(Sentence(template="drivers.missing_rev", slots={"F_valor": fact("Missing Revenues").id}))

    # ---- the groups that weigh most, reconciled to the deviation asked
    k = ratio_k if m.spec.key == "CCI%" else contributions(res, m, universe)
    unit, scale = k.unit, (100.0 if k.unit == "pp" else 1.0)
    f_focus = fb.cell(res, m, res.total[m.id], who=None)
    small = [i for i, r in enumerate(k.rows) if D.bucket_of(_label(r)) == "small"]
    unassigned = [i for i, r in enumerate(k.rows) if D.bucket_of(_label(r)) == "not_assigned"]
    perf = [i for i in range(len(k.rows)) if i not in small and i not in unassigned]
    top = sorted(perf, key=lambda i: (-abs(k.c[i]), k.rows[i].label.casefold()))[:TOP]
    word = population_word(res)
    body.append(
        Sentence(
            template="drivers.groups_intro", slots={"grupos": word, "medida": m.label, "F_gap": f_focus.id}
        )
    )

    def cfact(key: str, label: str, v: float):
        return fb.derived(
            key, label, m.label, v, unit, res, signed=True, formula="contribución exacta de los nodos"
        )

    parts_disp: list[float] = []
    nodes: list[dict] = []
    for i in top:
        r = k.rows[i]
        fc = cfact(f"c|{i}", f"Contribución de {r.label}", k.c[i])
        parts_disp.append(D.display_part(k.c[i], scale))
        nodes.append({"label": r.label, "c": k.c[i]})
        if k.ratio:
            body.append(Sentence(template="drivers.client.ratio", slots={
                "label": labels.add(r.label), "F_c": fc.id,
                "F_tasa": cfact(f"tasa|{i}", f"Tasa de {r.label}", k.tasa[i]).id,
                "F_mezcla": cfact(f"mezcla|{i}", f"Mezcla de {r.label}", k.mezcla[i]).id}))  # fmt: skip
        else:
            body.append(
                Sentence(template="drivers.client", slots={"label": labels.add(r.label), "F_valor": fc.id})
            )
    for idxs, key, label, txt in (
        (small, "small", SMALL_LABEL, "Contribución de las pequeñas cuentas"),
        (unassigned, "not_assigned", NOT_ASSIGNED_LABEL, "Contribución de los clientes sin asignar"),
    ):
        if not idxs:
            continue
        b_sum = sum(k.c[i] for i in idxs)
        f_b = cfact(f"c|{key}", txt, b_sum)
        parts_disp.append(D.display_part(b_sum, scale))
        nodes.append({"label": label, "c": b_sum})
        body.append(
            Sentence(template="drivers.client", slots={"label": labels.add(label), "F_valor": f_b.id})
        )
    shown = set(top) | set(small) | set(unassigned)
    rest_idx = [i for i in range(len(k.rows)) if i not in shown]
    plug = D.display_plug(k.total, parts_disp, scale)  # closes the identity AT DISPLAY precision
    if rest_idx or abs(plug) > D.DISPLAY_TOL:
        f_rest = cfact("c|rest", "Contribución del resto de grupos", plug / scale)
        body.append(Sentence(template="drivers.rest", slots={"grupos": word, "F_valor": f_rest.id}))
        nodes.append({"label": "resto", "c": plug / scale})
    if D.identity_gap(k.c, k.total) > 1e-9 * max(1.0, abs(k.total)) + 1e-9:
        raise IdentityError("Σ contribuciones ≠ desviación")

    headline = Sentence(template="drivers.headline", slots={"perimetro": labels.add(cs.perimeter_text)})
    claim = premise_claim(ctx.question)
    if claim is not None:  # the claim is checked on the engine's own figures of the groups listed (never the LLM's reading)
        want_pos = (claim == ("all", "below")) or (claim == ("none", "above"))  # the groups that CONTRADICT the claim
        counter = sorted(
            (i for i in perf if abs(k.c[i] * scale) >= 0.005 and (k.c[i] > 0) == want_pos),
            key=lambda i: (-abs(k.c[i]), k.rows[i].label.casefold()),
        )
        if counter:
            top_i = counter[0]
            slots = {
                "label": labels.add(k.rows[top_i].label),
                "direccion": "por encima" if k.c[top_i] > 0 else "por debajo",
                "F_valor": cfact(f"prem|{top_i}", f"Desviación de {k.rows[top_i].label}", k.c[top_i]).id,
                "perimetro": labels.add(cs.perimeter_text),
            }
            if len(counter) > 1:
                slots["F_n"] = fb.count("prem|n", "Otros grupos que lo contradicen", len(counter) - 1, res).id
            headline = Sentence(
                template=f"drivers.headline.{claim[0]}{'_n' if len(counter) > 1 else ''}", slots=slots
            )
    notes: list[Note] = []
    for i in sorted(range(len(k.rows)), key=lambda i: (-abs(k.c[i]), k.rows[i].label.casefold())):
        if D.is_dominant(k.c[i], k.total):  # an offsetting node is named too: the verifier checks magnitude
            fs = fb.derived(f"dom|{i}", f"Cuota de {k.rows[i].label} en la desviación", m.label,
                            D.share_of(k.c[i], k.total), "ratio", res,
                            formula="contribución del nodo / desviación")  # fmt: skip
            notes.append(
                Note(template="caveat.dominant_node", slots={"label": k.rows[i].label, "F_share": fs.id})
            )

    facts = fb.facts
    return OutputDoc(
        output="drivers",
        headline=headline,
        body=tuple(body),
        notes=tuple(notes),
        facts=tuple(facts),
        findings=(finding("driver", [f_rg, f_cg, f_focus], "drivers", nodes=len(k.rows), focus=m.spec.key),),
        data={
            "title": f"Drivers de {m.label}",
            "table": {
                "columns": [
                    {"key": "real", "label": "Real", "unit": ""},
                    {"key": "plan", "label": "Plan", "unit": ""},
                    {"key": "gap", "label": "Desviación", "unit": ""},
                ],
                "rows": table_rows,
                "rows_total": res.rows_total,  # the groups behind the lines (VC-01: a count the step owns)
            },  # fmt: skip
            # identities (engine values): Σ listed + small + resto = delta; vol + rate = ΔCI; tasa + mezcla = ΔCCI%
            "delta": k.total,
            "unit": unit,
            "contributions": [
                {"label": r.label, "c": k.c[i], "realized": k.realized[i]} for i, r in enumerate(k.rows)
            ],
            "parts": nodes,
            "parts_display": [*parts_disp, plug] if (rest_idx or abs(plug) > D.DISPLAY_TOL) else parts_disp,
            "ci": {"gap": ci - ci_p, "volume": vol_eff, "rate": rate_eff},
            "mix": {"delta": ratio_k.total, "rate": sum(ratio_k.tasa), "mix": sum(ratio_k.mezcla)},
        },
        labels=labels.map,
        visual=VisualRequest(output="drivers", n_points=len(table_rows), n_groups=len(k.rows)),
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )


def _label(r: ResultRow) -> object:
    return r.key[0] if r.key else None


__all__ = ["build", "Cell", "Contrib"]
