"""`ranking`: ordered groups, with their condition when the user states one (design §5.4, §7.2).

Port of v2 `_ranking`, `_condition_head` and `_materiality_note`, on the new result: the executor already ordered,
filtered and cut (post-ops), so this constructor only names what was kept and what was left out, each exclusion with
its figure. With a condition the headline says «N de M cumplen …» and the list holds ALL that meet it (up to 50):
nothing is truncated without a count.
"""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import Note, OutputDoc, Sentence, VisualRequest
from app.agents.consulta.v4.execute.model import StepResult
from app.agents.consulta.v4.outputs.base import (
    FactBook,
    Labels,
    OutputContext,
    actual_fact,
    condition_text,
    finding,
    kpi_body,
    population_word,
    reference_fact,
    references_of,
    row_fact,
    shown_perimeter_text,
    table_body,
    understood_text,
)
from app.agents.consulta.v4.state.patches import sum_measure

DIR_WORDS = {"asc": "menor", "desc": "mayor", "abs": "mayor variación, por valor absoluto (por encima o por debajo), en"}


def criterion(res: StepResult) -> str:
    cs = res.compiled
    mid = res.order_id
    if mid in (None, "first_appearance"):
        return "orden de aparición en Book1"
    if mid == "label":
        return "orden alfabético"
    m = next(x for x in cs.measures if x.id == mid)
    return f"{DIR_WORDS.get(res.order_dir or 'desc', 'mayor')} {m.label}"


def _ranked_measure(res: StepResult, cat):
    """The compiled measure a list is ranked / totalled in: the one it is ordered by when it adds up, else the abs deviation of
    the same rows (the house rule of `sum_measure`, ISSUE-055); None when it is not one of the step's measures or not additive."""
    cs = res.compiled
    spec = sum_measure(cs.step, cat)
    by = cs.step.order.by if cs.step.order is not None else None
    if spec is not None and spec.vs is None and by is not None and not isinstance(by, str) and spec != by:
        return None  # ordered by a % with no abs deviation to add: sum_measure fell back to the base amount, which is NOT the ranked one
    m = next((x for x in cs.measures if x.spec == spec), None) if spec is not None else None
    return m if m is not None and _additive(m) else None


_VS_WORDS = {"plan": " frente a plan", "lfy": " frente al año pasado"}


def exclusion_notes(res: StepResult, fb: FactBook, cat=None) -> list[Note]:
    cs = res.compiled
    first = next((m for m in cs.measures if m.id in cs.shown), cs.measures[0])
    ranked = _ranked_measure(res, cat) if cat is not None else None
    notes: list[Note] = []
    for ex in res.exclusions:
        n = fb.count(f"excl|{ex.kind}", "Grupos excluidos", ex.count, res)  # VC-12: the count is in the note
        noun = "grupo" if ex.count == 1 else "grupos"
        if ex.kind == "base" and ex.floor is not None:
            thr = fb.derived("mat|thr", "Base mínima de materialidad", "base mínima", ex.floor, ex.floor_unit, res,
                             formula="params.rank_min_base" + ("_eur" if ex.floor_unit == "k€" else ""))  # fmt: skip
            que = (f"{n.display} {noun} con una base (denominador) inferior a {thr.display}; "
                   "un ratio, % o pp sobre una base diminuta no es comparable")  # fmt: skip
        elif ex.kind in ("base", "ns"):
            que = f"{n.display} {noun} con valor no significativo (n/s)"
        else:
            # ISSUE-060: the bucket's value in the measure that is RANKED (its share of the gap), not only its base amount
            m = ranked if ranked is not None and ranked.id in ex.cells and ex.kind != "population" else first
            f = fb.cell(res, m, ex.cells[m.id], who=f"excluido · {ex.kind}")
            vs_word = _VS_WORDS.get(m.spec.vs.base, "") if m.spec.vs is not None else ""
            que = f"{ex.reason} ({n.display} {noun}): {f.display}{vs_word}"
        notes.append(Note(template="exclusion.generic", slots={"que": que}))
    if res.zero_display:  # ISSUE-064: the sign count agrees with the screen; the rows that show «0,00» are named, not hidden
        n = fb.count("zero_display", "Grupos en 0,00 que no cuentan", res.zero_display, res)
        word = population_word(res)
        one = word[:-1] if word.endswith("s") and not word.endswith("ss") else word
        que = f"{one} en 0,00 no cuenta" if res.zero_display == 1 else f"{word} en 0,00 no cuentan"
        notes.append(Note(template="caveat.zero_display", slots={"F_n": n.id, "que": que}))
    return notes


def _additive(m) -> bool:
    """Sums of rows are a figure only for amounts (k$ / k€, level or absolute variation): never ratios, %, pp, months."""
    return m.kind == "amount" and m.unit in ("k$", "k€") and m.form in (None, "abs") and not m.is_ratio


def _total_of_shown(res: StepResult, fb: FactBook, m, rows):
    """«Total de los N»: the sum of the measure the list is ORDERED BY (ISSUE-059; for a % order, the abs deviation of the same
    rows: `sum_measure`) over EXACTLY the rows listed (a cut list says its N), as a fact whose formula is that sum. No line
    when fewer than 2 rows, a row is n/s, or the measure is not additive."""
    if m is None or len(rows) < 2 or not _additive(m) or any(not r.cells[m.id].usable for r in rows):
        return None
    value = sum(r.cells[m.id].value for r in rows)  # type: ignore[misc]
    return fb.derived(
        "total|shown", f"Total de las filas mostradas ({m.label})", m.label, value, m.unit, res,
        signed=m.form == "abs", formula="suma de las filas mostradas", n_rows=sum(r.n_rows for r in rows),
    )  # fmt: skip


def _total_of_perimeter(res: StepResult, fb: FactBook, ranked, rows):
    """«Total del perímetro»: the whole perimeter's figure of the measure the list is ranked by (a level or a deviation in k$/k€),
    when a list cut by its limit leaves rows out (no exclusion: the total would include groups the answer names as left out). A
    cut top-N never reads as the whole (qset2 C04#2; hold-out TOPN). The engine already computed it (`res.total`, excluded groups included)."""
    m = ranked
    if m is None or not _additive(m) or len(rows) >= res.matched_total or res.exclusions or m.id not in res.total:
        return None
    cell = res.total[m.id]
    if not cell.usable:
        return None
    return fb.cell(res, m, cell, who=None)


def _rest_of_perimeter(res: StepResult, fb: FactBook, m, rows):
    """«El resto»: the sum of the listed measure over the groups the cut left out (`res.matched` past the shown rows; groups a note
    already names as excluded are not in it), as a derived fact (hold-out TOPN)."""
    left = list(res.matched[len(rows):])
    if m is None or not _additive(m) or not left or any(not r.cells[m.id].usable for r in left):
        return None
    return fb.derived(
        "rest|shown", f"Resto de los grupos no mostrados ({m.label})", m.label, sum(r.cells[m.id].value for r in left), m.unit,  # type: ignore[misc]
        res, signed=m.form == "abs", formula="suma de los grupos no mostrados", n_rows=sum(r.n_rows for r in left),
    )  # fmt: skip


def _ref_lines(fb: FactBook, res: StepResult, refs, r, lab: str):
    """One line per plan / last-year comparison of a row: «<name>: <actual> frente a plan <plan> (<abs>, <%>)». The plan (or last-year)
    value is the engine's column summed over the row (decision of the controller 2026-11-05); the row keeps whichever deviations were asked, a
    list ordered by a % keeps the % visible. Empty when the engine did not sum the reference for this row (the old line is said)."""
    out = []
    for ref in refs:
        base = reference_fact(fb, res, ref.key, ref.base, r.sums, who=r.label, n_rows=r.n_rows)
        act = row_fact(fb, res, ref.level, r) if ref.level is not None else actual_fact(fb, res, ref.key, r.sums, who=r.label, n_rows=r.n_rows)
        if base is None or act is None:
            return []
        slots = {"label": lab, "F_valor": act.id, "F_base": base.id}
        used = [m for m in (ref.level, ref.abs, ref.pct) if m is not None]
        if ref.abs is not None:
            slots["F_vs"] = row_fact(fb, res, ref.abs, r).id
        if ref.pct is not None:
            slots["F_pct"] = row_fact(fb, res, ref.pct, r).id
        kind = "abs_pct" if ref.abs is not None and ref.pct is not None else "abs" if ref.abs is not None else "pct"
        out.append((Sentence(template=f"ranking.row.{ref.base}_{kind}", slots=slots), used))
    return out


def _with_reference_columns(res: StepResult, fb: FactBook, table: dict, refs, rows) -> dict:
    """A plan (or last-year) column in the detail table, one per comparison, with its total: the same facts the rows say."""
    for ref in refs:
        cells = {r.label: reference_fact(fb, res, ref.key, ref.base, r.sums, who=r.label, n_rows=r.n_rows) for r in rows}
        if any(f is None for f in cells.values()):
            continue
        ck = f"ref|{ref.key}|{ref.base}"
        word = "plan" if ref.base == "plan" else "año pasado"
        table["columns"].append({"key": ck, "label": f"{ref.key} · {word}", "unit": "k$" if ref.base == "plan" else "k€"})
        for tr in table["rows"]:
            tr["values"][ck] = cells[tr["label"]].id  # type: ignore[union-attr]
        whole = reference_fact(fb, res, ref.key, ref.base, res.total_sums)
        if "total" in table and whole is not None:
            table["total"][ck] = whole.id
    return table


def build(res: StepResult, ctx: OutputContext, output: str = "ranking") -> OutputDoc:
    cs = res.compiled
    fb, labels = FactBook(res.provenance.load_id), Labels()  # type: ignore[union-attr]
    ms = [m for m in cs.measures if m.id in cs.shown] or list(cs.measures[:1])
    pop = population_word(res)
    rows = list(res.rows)
    crit = criterion(res)
    if cs.step.condition is not None:
        n = fb.count("matched", "Grupos que cumplen la condición", res.matched_total, res)
        mtot = fb.count("universe", "Grupos evaluados", res.universe_total, res)
        headline = Sentence(template="ranking.headline.cond", slots={
            "N": n.id, "M": mtot.id, "poblacion": pop, "condicion": labels.add(condition_text(res, fb))})  # fmt: skip
    elif cs.step.limit is not None and output == "ranking":
        n = fb.count("shown", "Grupos mostrados", len(rows), res)
        headline = Sentence(
            template="ranking.headline.top", slots={"N": n.id, "poblacion": pop, "criterio": crit}
        )
    else:
        n = fb.count("shown", "Grupos mostrados", len(rows), res)
        headline = Sentence(template="ranking.headline.shown", slots={
            "n_mostrados": n.id, "poblacion": pop, "criterio": crit})  # fmt: skip
    first = ms[0]
    pair = None
    if len(ms) >= 2 and ms[1].spec.key == first.spec.key and ms[1].spec.vs is not None:
        if ms[1].spec.vs.base == "plan" and ms[1].spec.vs.form == "abs" and first.spec.vs is None:
            pair = ms[1]
    pct = None  # the same deviation in %: one row says it next to the amount, not on a second line (qset2 C04#2)
    if pair is not None:
        pct = next((m for m in ms[2:] if m.spec.key == first.spec.key and m.spec.vs is not None
                    and m.spec.vs.base == "plan" and m.spec.vs.form == "pct" and m.spec.variant == first.spec.variant), None)  # fmt: skip
    body: list[Sentence] = []
    refs = references_of(ms)
    for r in rows:
        lab = labels.add(r.label)
        lines = _ref_lines(fb, res, refs, r, lab)
        if lines:
            body.extend(s for s, _ in lines)
            done = {m.id for _, used in lines for m in used}
            rest_ms = [m for m in ms if m.id not in done]
            if rest_ms and rest_ms[0] is first:
                body.append(Sentence(template="ranking.row", slots={"label": lab, "F_valor": row_fact(fb, res, first, r).id}))
                rest_ms = rest_ms[1:]
            for m in rest_ms:
                body.append(Sentence(template="ranking.row.also", slots={
                    "label": lab, "medida": m.label, "F_valor": row_fact(fb, res, m, r).id}))  # fmt: skip
            continue
        fv = row_fact(fb, res, first, r)
        if pair is not None:
            slots = {"label": lab, "F_valor": fv.id, "F_vs": row_fact(fb, res, pair, r).id}
            if pct is not None:  # an n/s % goes inside the row with its reason, not on a second line of the same row (ISSUE-064)
                body.append(Sentence(template="ranking.row.vs_pct", slots={**slots, "F_pct": row_fact(fb, res, pct, r).id}))
            else:
                body.append(Sentence(template="ranking.row.vs", slots=slots))
            rest = [m for m in ms[2:] if m is not pct]
        else:
            body.append(Sentence(template="ranking.row", slots={"label": lab, "F_valor": fv.id}))
            rest = ms[1:]
        for m in rest:
            body.append(Sentence(template="ranking.row.also", slots={
                "label": lab, "medida": m.label, "F_valor": row_fact(fb, res, m, r).id}))  # fmt: skip
    tm = _ranked_measure(res, ctx.catalog)
    total = _total_of_shown(res, fb, tm, rows)
    if total is not None:
        n_id = fb.count("shown", "Grupos mostrados", len(rows), res).id
        if tm is first:
            body.append(Sentence(template="ranking.total", slots={"N": n_id, "F_valor": total.id}))
        else:  # the list is ordered by something other than the first measure: the total says which one it adds up
            body.append(Sentence(template="ranking.total.of", slots={"N": n_id, "medida": tm.label, "F_valor": total.id}))
    whole = _total_of_perimeter(res, fb, tm, rows)
    if whole is not None:
        body.append(Sentence(template="ranking.total_perimeter", slots={"F_valor": whole.id}))
    if len(rows) < res.matched_total and output == "ranking" and cs.step.condition is None:
        n_cut = fb.count("shown", "Grupos mostrados", len(rows), res)
        m_all = fb.count("matched_all", "Grupos del perímetro", res.matched_total, res)
        rest = _rest_of_perimeter(res, fb, tm, rows)
        if rest is not None:
            body.append(Sentence(template="ranking.rest", slots={"N": n_cut.id, "M": m_all.id, "poblacion": pop, "F_valor": rest.id}))
        else:  # not additive, or groups left out by a note: the cut is still declared
            body.append(Sentence(template="ranking.cut", slots={"N": n_cut.id, "M": m_all.id, "poblacion": pop}))
    notes = exclusion_notes(res, fb, ctx.catalog)
    data: dict = {"title": first.label}
    points = [r for r in rows if r.cells[first.id].usable]
    if len(rows) == 1:
        data["kpi"] = kpi_body(res, fb, ms, rows[0].cells, who=rows[0].label)
    if len(points) >= 2:
        data["chart"] = {
            "unit": first.display_unit,
            "series": [{"name": first.label, "points": [{"label": r.label, "fact": row_fact(fb, res, first, r).id} for r in points]}],
        }  # fmt: skip
    if len(ms) > 1 or cs.step.condition is not None:
        data["table"] = _with_reference_columns(res, fb, table_body(res, fb, ms, rows), refs, rows)
    facts = fb.facts
    return OutputDoc(
        output=output,
        headline=headline,
        body=tuple(body),
        notes=tuple(notes),
        facts=tuple(facts),
        findings=(
            finding(
                "ranking",
                facts[:1],
                "ranking",
                order=res.order_id,
                dir=res.order_dir,
                matched_total=res.matched_total,
                universe_total=res.universe_total,
            ),
        ),  # fmt: skip
        data=data,
        labels=labels.map,
        visual=VisualRequest(output="ranking", n_points=len(points), n_groups=len(rows)),
        perimeter_text=shown_perimeter_text(res, ctx.catalog),
        understood=understood_text(res, ctx.period_label),
    )
