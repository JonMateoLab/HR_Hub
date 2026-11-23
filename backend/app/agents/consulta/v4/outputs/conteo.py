"""`conteo`: «N de M» and the members that meet the condition (design §5.4, §7.2; new in v3).

`matched_total` of `universe_total`: the universe is the population the catalog declares (clients with P&L rows, not
Not Assigned: «92 de 196», not «de 210»), the list is the whole matched set up to 50, and what does not fit is counted
(«y N más»), never dropped silently. The condition was evaluated per group on its own sums by the executor.
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.compile.compiler import PRIMARY_ROW_TYPE
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    Labels,
    OutputContext,
    condition_text,
    finding,
    population_word,
    shown_perimeter_text,
    table_body,
    understood_text,
)
from app.agents.consulta.v4.outputs.ranking import exclusion_notes


def display_measures(res: StepResult):
    cs = res.compiled
    ms = [m for m in cs.measures if m.id in cs.shown]
    if ms:
        return ms
    from app.agents.consulta.v4.compile.compiler import _cond_measures

    specs = _cond_measures(cs.step.condition)
    return [m for m in cs.measures if m.spec in specs]


def build_rows(res: StepResult, ctx: OutputContext) -> OutputDoc:
    """`population: rows`: «N filas con importe de M filas de tipo X». Two counts of Book1 rows of the perimeter, each a
    fact with the request behind it; nothing to list, so no table. Wording: `conteo.rows.headline`."""
    cs = res.compiled
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    row_type = cs.primary_family
    m = next(x for x in cs.measures if x.id in cs.shown)
    n = fb.derived(  # `formula` names the measure asked (VC-05 finds it), the metric stays a count (VC-02 units)
        "rows_amount", f"Filas con importe de {m.label}", "filas con importe", float(res.matched_total), "count", res,
        formula=m.spec.key,
    )  # fmt: skip
    u = fb.count("rows_all", f"Filas de tipo {row_type}", res.universe_total, res, "recuento de filas")
    headline = Sentence(template="conteo.rows.headline", slots={
        "F_count": n.id, "F_universo": u.id, "tipo": labels.add(row_type)})  # fmt: skip
    # «¿en cuántas filas se compone X?» asks for what X is made of: the amount those rows add up to follows the counts
    amount = fb.cell(res, m, res.total[m.id], who=None)
    body = (Sentence(template="valor.measure", slots={"label": labels.add(m.label), "F_valor": amount.id}),)
    return OutputDoc(
        output="conteo",
        headline=headline,
        body=body,
        notes=(),
        facts=tuple(fb.facts),
        findings=(
            finding(
                "condition",
                [n, u],
                "conteo",
                matched_total=res.matched_total,
                universe_total=res.universe_total,
            ),
        ),
        data={"title": "filas", "listed": 0, "recount": res.matched_total},
        labels=labels.map,
        visual=None,
        perimeter_text=cs.perimeter_text,
        understood=understood_text(res, ctx.period_label),
    )


def population_phrase(res: StepResult) -> str:
    """The population the «N de M» counts, stated: when the groups are those that HAVE rows of another family than the P&L
    («clientes con Missing Revenues»), the family is named, so «4 de 14» can be put next to the list it comes from."""
    word, family = population_word(res), res.compiled.primary_family
    return word if family == PRIMARY_ROW_TYPE else f"{word} con {family}"


def build(res: StepResult, ctx: OutputContext) -> OutputDoc:
    cs = res.compiled
    if cs.step.population == "rows":
        return build_rows(res, ctx)
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    n = fb.count("matched", "Grupos que cumplen la condición", res.matched_total, res)
    u = fb.count("universe", "Grupos evaluados (universo)", res.universe_total, res)
    headline = Sentence(template="conteo.headline", slots={
        "F_count": n.id, "F_universo": u.id, "poblacion": population_phrase(res),
        "condicion": labels.add(condition_text(res, fb))})  # fmt: skip
    body = [Sentence(template="conteo.item", slots={"label": labels.add(r.label)}) for r in res.rows]
    rest = res.matched_total - len(res.rows)
    if rest > 0:
        body.append(
            Sentence(
                template="conteo.rest",
                slots={"F_rest": fb.count("rest", "Miembros sin listar", rest, res).id},
            )
        )
    ms = display_measures(res)
    data: dict = {
        "title": population_word(res),
        "listed": len(res.rows),
        "recount": len(res.matched),
    }  # VC-06
    data["table"] = table_body(res, fb, ms, list(res.rows), total=False) if ms else {"columns": [], "rows": [
        {"label": r.label, "values": {}} for r in res.rows], "rows_total": res.matched_total}  # fmt: skip
    facts = fb.facts
    return OutputDoc(
        output="conteo",
        headline=headline,
        body=tuple(body),
        notes=tuple(exclusion_notes(res, fb)),
        facts=tuple(facts),
        findings=(
            finding(
                "condition",
                [n, u],
                "conteo",
                matched_total=res.matched_total,
                universe_total=res.universe_total,
            ),
        ),  # fmt: skip
        data=data,
        labels=labels.map,
        visual=VisualRequest(output="conteo", n_points=len(res.rows), n_groups=len(res.rows)),
        perimeter_text=shown_perimeter_text(res, ctx.catalog),
        understood=understood_text(res, ctx.period_label),
    )
