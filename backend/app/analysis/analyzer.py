"""Analyzer (step 3, deterministic): per intent, turns raw aggregates into Findings with citable facts.

  - puente_desviacion: variance decomposition gap = performance + small accounts (ADR-0018 amendment, K-074):
    the "0" bucket is the small-accounts portfolio plan held without client; the remaining groups are
    "performance". Top drivers by |contribution| with their share of the gap; remainder = performance - drivers.
  - ranking_desviacion / comparacion / composicion / detalle: ranking, spread, shares (Σ shares = 100 %).
  - significance (GILC n/s), reclassification flags (injected lookup), alerts and data-quality summaries.

Shared with Diagnóstico by IMPORT (UNMAPPED_LABELS, SMALL_ACCOUNTS, fmt_num): nothing is duplicated and
Diagnóstico outputs do not change. Every figure written into `text_hint` is a fact display.

TRACE: REQ FR-09, FR-11 (TDS §6, §7); K-013, K-050, K-074; ADR-0018, ADR-0025
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.v2.rules import meets
from app.agents.diagnostico.engine import SMALL_ACCOUNTS
from app.agents.diagnostico.metrics import UNMAPPED_LABELS
from app.analysis.contracts import AggregateResult, AggregateRow, Condition, Fact, Finding, Plan
from app.analysis.display_precision import split_display
from app.analysis.evidence import FactBook
from app.analysis.materiality import aux_for, is_material, min_base
from app.analysis.requester import (
    BD_KEY,
    BLOCK_KEY,
    MARGIN_KEY,
    MAX_COMPARE,
    PAIR_PREFIX,
    Gathered,
    bridge_columns,
    default_group_dim,
    drill_key,
)

TOP_DRIVERS = 3
BACKLOG_LABEL = {
    "Current FY Backlog": "backlog",
    "Total Backlog": "backlog total",
    "Next FY Backlog": "backlog del próximo año",
    "Current FYQ1 Backlog": "backlog Q1",
    "Current FYQ2 Backlog": "backlog Q2",
    "Current FYQ3 Backlog": "backlog Q3",
    "Current FYQ4 Backlog": "backlog Q4",
}  # the backlog metrics a «meses» figure can be derived from (over the Revenue of the month)
COMPOSITION_TOP = (
    15  # groups of a composition cited one by one (all of them up to 15; a «resto» line only above)
)
DEFAULT_RANK_N = 5
DETAIL_METRICS = 6  # figures per row / total in the detail text; the table carries every requested metric
CONDITION_LIST_CAP = (
    25  # a threshold / count question lists up to this many groups (the count is always given)
)
MAX_SHARE = 10.0  # a driver's share of the gap beyond 1.000 % (tiny gap, big offsetting groups) is not quoted (g18 gate)
TOL = 0.5  # k$: identity tolerance of the decomposition (display rounding)
ReclassLookup = Callable[[str, str], dict[str, Any] | None]  # (dimension, raw label) -> {"note": ...} | None


def is_small_accounts(label: str | None) -> bool:
    """The "0" / «Not Assigned» bucket (K-074), case-insensitive: Book1 spells it "Not Assigned" on clients."""
    return label in UNMAPPED_LABELS or (label or "").strip().casefold() in {
        x.casefold() for x in UNMAPPED_LABELS if x
    }


def excluded_note(dim: str, display: str | None) -> str:
    """The footer names EXACTLY what a ranking excluded (review g14): the two buckets differ in rows.

    - client dimension: the rows whose Master Client is "Not Assigned" in every Sub-CG (Revenue B/(W) Plan -5.545,28 k$
      on Sep FY27);
    - Sub-CG (or other plan hierarchy): the small-accounts bucket "0" as a whole, which also holds named clients with
      positive gaps (-5.072,19 k$ on Sep FY27)."""
    tail = f": {display}." if display else "."
    if "client" in dim.casefold():
        return f"Excluye el cliente 'Not Assigned' (filas sin cliente asignado){tail}"
    return f"Excluye la cartera de pequeñas cuentas ({dim} 0){tail}"


def dims_text(dims: list[str]) -> str:
    """Dimension names as a business reader says them: «cliente», not «Master Client Level 1 Name»."""
    return ", ".join("cliente" if d.startswith("Master Client Level 1 Name") else d for d in dims)


def group_label(raw: str | None) -> str:
    """Display label: "0" -> "Pequeñas cuentas (sin cliente)" (K-074; raw "0" stays in paths/provenance)."""
    if raw in (None, ""):
        return "(vacío)"
    return C.fence_label(raw)


def _single_group(res: AggregateResult, shown: list[AggregateRow]) -> dict[str, Any]:
    """When an answer shows ONE group (the worst Sub-CG, the top client) the visualizer draws a KPI card of that group,
    not a 1-point chart (fit audit #4): the raw dimension value to filter by."""
    if len(shown) != 1 or not res.request.group_by:
        return {}
    dim = res.request.group_by[0]
    lab = shown[0].group.get(dim)
    return {"single_group": {dim: lab}} if lab is not None else {}


def _row_label(res: AggregateResult, row: AggregateRow) -> str:
    return " · ".join(group_label(row.group[d]) for d in res.request.group_by)


def chart_points(res: AggregateResult, metric: str) -> list[dict[str, Any]]:
    """Chart points straight from the engine rows (same rounding as v1 `_series`: ratio/pp keep 6 decimals)."""
    nd = 6 if res.units[metric] in ("ratio", "pp") else 2
    return [
        {"label": _row_label(res, r), "value": round(v, nd)}
        for r in res.rows
        if (v := r.values.get(metric)) is not None
    ]


class Analyzer:
    def __init__(self, book: FactBook, reclass: ReclassLookup | None = None):
        self.book = book
        self.reclass = reclass
        self.findings: list[Finding] = []

    # ------------------------------------------------------------ plumbing
    def _add(self, kind: str, facts: list[Fact], text: str, **data: Any) -> Finding:
        f = Finding(
            id=f"H{len(self.findings) + 1}", kind=kind, facts=[x.id for x in facts], text_hint=text, data=data
        )  # type: ignore[arg-type]
        self.findings.append(f)
        return f

    def run(self, g: Gathered) -> list[Finding]:
        intent = g.plan.intent
        fn = {
            "valor": self._valor,
            "comparacion": self._comparacion,
            "ranking_desviacion": self._ranking,
            "puente_desviacion": self._puente,
            "composicion": self._composicion,
            "detalle": self._detalle,
            "alertas": self._alertas,
            "calidad": self._calidad,
            "definicion": self._definicion,
            "causas": self._causas,
            "acciones": self._acciones,
        }.get(intent)
        if fn is not None:
            fn(g)
        return self.findings

    # ------------------------------------------------------------ valor
    def _valor(self, g: Gathered) -> None:
        res = g.results["main"]
        scope = _scope_text(res, g.plan)
        self._valor_summary(res, scope)
        self._lfy_summary(res, scope)
        self._backlog_months(g, res, scope)
        for m in res.request.metrics:
            fact = self._total_fact(res, m)
            if m == "Missing CCI":
                same = abs((res.total.get(m) or 0.0) - (res.total.get("Missing Revenues") or 0.0)) < 0.005
                self._add(
                    "value", [fact],
                    f"Missing CCI{scope}: {fact.display}. Es el CCI de las filas de Missing Rev"
                    + (
                        ": el extracto les asigna un margen del 100 %, así que coincide con el Missing Rev (no es un margen medido)."
                        if same else "."
                    ),
                    metric=m, group_count=0, missing_cci=True,
                )  # fmt: skip
                continue
            self._add("value", [fact], f"{m}{scope}: {fact.display}.", metric=m, group_count=0)
            self._significance(res, m, fact, scope)
        self._bw_variants(res)
        bd = g.results.get(BD_KEY)
        if bd is not None and not (bd.total.get("BD Plan") or 0.0) and "BD B/(W) Plan" in res.request.metrics:
            f_plan, f_bw = self.book.of_total(bd, "BD Plan"), self.book.of_total(res, "BD B/(W) Plan")
            self._add(
                "significance", [f_plan, f_bw],
                f"Sin plan de BD: BD Plan vale {f_plan.display} en este perímetro, así que BD B/(W) Plan ({f_bw.display}) "
                "no mide una desviación frente al plan: no hay plan de BD con el que comparar (no es «sin desviación»).",
                no_bd_plan=True,
            )  # fmt: skip
        blk = g.results.get(BLOCK_KEY)
        if blk is not None:
            self._block_clients(g, blk)

    def _bw_variants(self, res: AggregateResult) -> None:
        """B/(W) Plan (estándar) next to B/(W) Plan Operations (Summary / SG): both figures, the difference and why (K-015)."""
        have = set(res.request.metrics)
        for base in ("Revenue", "Sales"):
            std, ops = f"{base} B/(W) Plan", f"{base} B/(W) Plan Operations"
            if not {std, ops} <= have or res.total.get(std) is None or res.total.get(ops) is None:
                continue
            f_std, f_ops = self.book.of_total(res, std), self.book.of_total(res, ops)
            diff = self.book.derived(
                f"bw_diff|{base}",
                f"Diferencia entre variantes de {base} B/(W)",
                std,
                res.total[std] - res.total[ops],
                "k$",
                res.request_hash,
            )
            self._add(
                "comparison", [f_std, f_ops, diff],
                f"{base} B/(W) Plan estándar (la de la mayoría de hojas): {f_std.display}. {base} B/(W) Plan Operations "
                f"(la que usan Summary y SG): {f_ops.display}. La diferencia entre ambas es de {diff.display}: Summary y SG "
                "heredan Operations (K-015) y Negocio aún no ha fijado cuál es la oficial (D2), así que el portal muestra las dos.",
                metric=std, role="spread", bw_variants=True,
            )  # fmt: skip

    def _valor_summary(self, res: AggregateResult, scope: str) -> None:
        """Real + plan + deviation (+ deviation as % of plan) in ONE sentence, for every base that has the three."""
        have = set(res.request.metrics)
        for base in ("Revenue", "Sales", "Contract CI"):
            bw, plan_col = f"{base} B/(W) Plan", f"{base} Plan"
            if not {base, plan_col, bw} <= have:
                continue
            f_act, f_plan, f_gap = (self.book.of_total(res, x) for x in (base, plan_col, bw))
            facts, text = (
                [f_act, f_plan, f_gap],
                (
                    f"{base}{scope}: real {f_act.display} frente a plan {f_plan.display}, desviación {f_gap.display}"
                ),
            )
            plan_v = res.total.get(plan_col)
            if plan_v and res.total.get(bw) is not None:
                f_pct = self.book.derived(
                    f"dev_pct|{bw}",
                    f"{bw} · % sobre plan",
                    bw,
                    res.total[bw] / plan_v,
                    "ratio",
                    res.request_hash,
                )
                facts.append(f_pct)
                text += f" ({f_pct.display} del plan)"
            self._add("comparison", facts, text + ".", metric=bw, role="spread")

    def _lfy_summary(self, res: AggregateResult, scope: str) -> None:
        """Restated vs Prior Year (k€) + the move in k€ + GILC %, in one sentence (the vs-LFY comparison, g18)."""
        from app.api.nodes import GILC_PY_COLUMN, gilc_significance

        have = set(res.request.metrics)
        for base, gilc in (("Revenue", "Rev GILC%"), ("Sales", "Sales GILC%")):
            cols = (f"{base} Restated", f"{base} Prior Year", f"{base} B/(W) LFY")
            if not set(cols) <= have:
                continue
            f_re, f_py, f_d = (self.book.of_total(res, c) for c in cols)
            facts, text = (
                [f_re, f_py, f_d],
                f"{base} frente al año pasado{scope}: {f_re.display} (actual restated) frente a {f_py.display} (año anterior), movimiento {f_d.display}",
            )
            if gilc in have:
                f_g = self.book.of_total(res, gilc)
                py = float(res.total.get(GILC_PY_COLUMN[gilc]) or 0.0)
                if gilc_significance(res.total.get(gilc), py):
                    facts.append(f_g)
                    text += f" ({gilc} {f_g.display})"
                else:
                    text += f" ({gilc} no significativo)"
            self._add("comparison", facts, text + ".", metric=cols[2], role="spread")

    def _backlog_months(self, g: Gathered, res: AggregateResult, scope: str) -> None:
        """Meses de backlog = backlog / Revenue del mes (16-LENS-DESIGNS); one month only: approximate. The backlog the
        question was about (Current FY by default; Total, Next FY or a quarter when the plan carries it) over the Revenue
        of the month: «¿cuántos meses son?» after a Total Backlog answer is the months of THAT backlog (qset M09.T3)."""
        if g.plan.derive != "backlog_meses":
            return
        rev = res.total.get("Revenue")
        f_rev = self.book.of_total(res, "Revenue")
        bks = [m for m in res.request.metrics if m in BACKLOG_LABEL] or ["Current FY Backlog"]
        for m in bks:
            bk = res.total.get(m)
            f_bk = self.book.of_total(res, m)
            label = BACKLOG_LABEL.get(m, "backlog")
            if not rev or bk is None or rev <= 0:
                self._add(
                    "value",
                    [f_bk, f_rev],
                    f"Meses de {label}{scope}: sin Revenue en el mes, no se puede calcular.",
                    metric=m,
                    group_count=0,
                )
                continue
            f_m = self.book.derived(
                "backlog_meses" if m == "Current FY Backlog" else f"backlog_meses|{m}",
                f"Meses de {label} (aprox., con el Revenue de Sep)",
                "Backlog meses",
                bk / rev,
                "meses",
                res.request_hash,
            )
            self._add(
                "value", [f_m, f_bk, f_rev],
                f"Meses de {label}{scope}: {f_m.display} (aprox., con el Revenue de Sep): {m} {f_bk.display} entre Revenue del mes {f_rev.display}.",
                metric=m, group_count=0,
            )  # fmt: skip

    def _block_clients(self, g: Gathered, sub: AggregateResult) -> None:
        label = g.plan.perimeter.block or "el perímetro"
        label = label if label.startswith("Fuera") else f"Responsable {label}"
        self._clients_from(sub, label, sub.request.metrics[0], max_n=3)

    def _total_fact(self, res: AggregateResult, metric: str) -> Fact:
        """The total of a metric; a GILC % on a negligible prior-year base (|GILC| > gilc_max_abs or PY < gilc_min_py) is
        «no significativo», never «7.697,80 %» (qset S048; the lenses and the KPI card already read it so)."""
        from app.api.nodes import GILC_PY_COLUMN, gilc_significance

        if metric in GILC_PY_COLUMN:
            py = float(res.total.get(GILC_PY_COLUMN[metric]) or 0.0)
            if res.total.get(metric) is not None and not gilc_significance(res.total.get(metric), py):
                return self.book.text(
                    f"ns|{metric}|total", f"{metric} · total", metric, "no significativo", res.request_hash
                )
        return self.book.of_total(res, metric)

    def _significance(self, res: AggregateResult, metric: str, fact: Fact, what: str) -> None:
        if fact.value is None and "GILC" in metric:
            self._add(
                "significance",
                [fact],
                f"{metric}{what}: {fact.display} (la base es insignificante, el GILC% no se calcula).",
            )

    # ------------------------------------------------------------ comparacion / ranking / detalle
    def _pair(self, g: Gathered) -> None:
        """Two NAMED perimeters side by side: both values, the difference and who is ahead (higher = better; «peor» asks
        for the lower one). The sentence is the engine's: no writer, no invented winner (qset P3)."""
        from app.agents.consulta.v2.pairs import side_label

        plan = g.plan
        sides = [(side_label(per), g.results[f"{PAIR_PREFIX}{i}"]) for i, per in enumerate(plan.versus or [])]
        if plan.derive == "backlog_meses":
            self._pair_months(plan, sides)
            return
        if len(sides) > 2 or plan.condition is not None:
            self._pair_ranking(plan, sides)
            return
        ms = sides[0][1].request.metrics
        worse = plan.order == "asc"
        lines: list[str] = []
        all_facts: list[Fact] = []
        for mi, m in enumerate(ms):
            facts = [self.book.of_total(res, m, f"{m} · {lab}") for lab, res in sides]
            all_facts += facts
            shown = "; ".join(f"**{lab}** {f.display}" for (lab, _), f in zip(sides, facts, strict=True))
            for (lab, res), f in zip(sides, facts, strict=True):
                self._significance(res, m, f, f" · {lab}")
            vals = [res.total.get(m) for _, res in sides]
            unit = "pp" if sides[0][1].units[m] in ("ratio", "pp") else sides[0][1].units[m]
            line = f"{m}: {shown}."
            if mi == 0 and None not in vals and unit in ("k$", "k€", "pp"):
                a, b = vals  # type: ignore[misc]
                if abs(a - b) < 0.005:
                    line += " Empatan."
                else:
                    ahead = 0 if (a > b) != worse else 1
                    d = self.book.derived(
                        f"pair|{m}",
                        f"Diferencia de {m} entre {sides[0][0]} y {sides[1][0]}",
                        m,
                        abs(a - b),
                        unit,
                        sides[0][1].request_hash,
                    )
                    all_facts.append(d)
                    word = "peor" if worse else "mejor"
                    line += f" {'Va ' + word}: **{sides[ahead][0]}**, con {d.display} de diferencia."
            elif mi == 0 and None in vals:
                line += " No se puede decidir cuál va mejor: una de las cifras no es significativa."
            lines.append(line)
        self._add("comparison", all_facts, " ".join(lines), metric=ms[0], role="pair", group_count=len(sides))

    def _pair_ranking(self, plan: Plan, sides: list[tuple[str, AggregateResult]]) -> None:
        """Three or more NAMED perimeters (the Responsable blocks: «ordena los siete bloques…») ranked on the first metric,
        every side with its own figure; the sentence is the engine's (no writer)."""
        ms = sides[0][1].request.metrics
        m = ms[0]
        ranked = [(lab, res, res.total.get(m)) for lab, res in sides]
        ranked.sort(key=lambda t: (t[2] is None, -(t[2] or 0.0) if plan.order != "asc" else (t[2] or 0.0)))
        if plan.n and plan.condition is None:  # «los 3 mayores por bloque»: the top-N cut of the previous ranking
            ranked = ranked[: plan.n]
        total_n = len(ranked)
        cond = plan.condition
        if cond is not None:  # «¿cuántos están en positivo?»: only the perimeters that meet it, counted against all of them
            ranked = [t for t in ranked if meets(cond.op, t[1].total.get(cond.metric), cond.value)]
        parts: list[str] = []
        facts: list[Fact] = []
        for i, (lab, res, _) in enumerate(ranked, 1):
            f = self.book.of_total(res, m, f"{m} · {lab}")
            facts.append(f)
            line = f"{i}. {lab} {f.display}"
            for extra in ms[1:3]:
                if extra in res.total and res.total.get(extra) is not None:
                    fx = self.book.of_total(res, extra, f"{extra} · {lab}")
                    facts.append(fx)
                    line += f" ({extra} {fx.display})"
            parts.append(line)
        order_txt = "de menor a mayor" if plan.order == "asc" else "de mayor a menor"
        noun = "bloques" if plan.versus and all(v.block for v in plan.versus) else "perímetros"
        head = f"{len(ranked)} {noun}"
        if plan.condition is not None and plan.condition.count:  # «¿cuántos están en positivo?»: k of the N ranked before (Plan.n)
            side = "por encima" if cond.op in (">", ">=") else "por debajo"
            head = f"{len(ranked)} de {total_n} {noun} están {side} del plan en la métrica de desviación; ordenados"
        self._add(
            "comparison", facts, f"{head} por {m} ({order_txt}): " + "; ".join(parts) + ".",
            metric=m, role="pair-ranking", group_count=len(ranked), shown=len(ranked), points=[],
        )  # fmt: skip

    def _pair_months(self, plan: Plan, sides: list[tuple[str, AggregateResult]]) -> None:
        """«compáralo con MedTech» after a months-of-backlog answer: the months of each side, backlog / Revenue of the
        month, and who has more (qset M36.T4)."""
        bks = [m for m in sides[0][1].request.metrics if m in BACKLOG_LABEL] or ["Current FY Backlog"]
        lines: list[str] = []
        all_facts: list[Fact] = []
        for m in bks:
            label = BACKLOG_LABEL.get(m, "backlog")
            raw: list[float | None] = []
            facts: list[Fact] = []
            for lab, res in sides:
                bk, rev = res.total.get(m), res.total.get("Revenue")
                if bk is None or not rev or rev <= 0:
                    raw.append(None)
                    continue
                raw.append(bk / rev)
                facts.append(
                    self.book.derived(
                        f"backlog_meses|{m}|{lab}",
                        f"Meses de {label} · {lab}",
                        "Backlog meses",
                        bk / rev,
                        "meses",
                        res.request_hash,
                    )
                )
            all_facts += facts
            if None in raw:
                lines.append(
                    f"Meses de {label}: sin Revenue en el mes en uno de los perímetros, no se puede calcular."
                )
                continue
            shown = "; ".join(f"**{lab}** {f.display}" for (lab, _), f in zip(sides, facts, strict=True))
            line = f"Meses de {label} (aprox., con el Revenue de Sep): {shown}."
            a, b = raw  # type: ignore[misc]
            if abs(a - b) >= 0.005:
                line += f" Más cobertura: **{sides[0 if a > b else 1][0]}**."
            lines.append(line)
        self._add(
            "comparison", all_facts, " ".join(lines), metric=bks[0], role="pair", group_count=len(sides)
        )

    def _comparacion(self, g: Gathered) -> None:
        if g.plan.versus:
            self._pair(g)
            return
        res = g.results["main"]
        ms = res.request.metrics
        m = ms[0]
        sel = [r for r in res.rows if is_material(r, ms)]
        dropped = len(res.rows) - len(sel)
        sel = sel[: g.plan.n or MAX_COMPARE]
        rows = [r for r in sel if r.values.get(m) is not None]
        facts = [self.book.of_row(res, r, m, _row_label(res, r)) for r in sel]
        labels = [_row_label(res, r) for r in sel]
        tot = self.book.of_total(res, m)
        listing = "; ".join(f"{lab} {f.display}" for lab, f in zip(labels, facts, strict=True))
        order_txt = "de menor a mayor" if res.request.order == "asc" else "de mayor a menor"
        nf: list[Fact] = []
        note = self._materiality_note(res, ms, dropped, nf) if dropped else ""
        if not g.plan.n and res.rows_total - dropped > len(
            sel
        ):  # the cap cut groups: say how many, never silently
            n_all = self.book.derived(
                "cmp|all",
                "Grupos del perímetro",
                m,
                float(res.rows_total - dropped),
                "count",
                res.request_hash,
            )
            n_shown = self.book.derived(
                "cmp|shown", "Grupos listados", m, float(len(sel)), "count", res.request_hash
            )
            nf += [n_all, n_shown]
            note = (f"Se listan {n_shown.display} de {n_all.display} grupos. " + note).strip()
        shown_labels = set(labels)
        self._add(
            "comparison", [*facts, tot, *nf],
            f"{m} por {dims_text(res.request.group_by)} ({order_txt}): {listing}. Total del perímetro: {tot.display}." + (f" {note}" if note else ""),
            metric=m, group_count=len(sel), shown=len(sel), order=res.request.order, material_total=res.rows_total - dropped,
            points=[p for p in chart_points(res, m) if p["label"] in shown_labels], excluded_note=note,
            **_single_group(res, sel),
        )  # fmt: skip
        spread_ok = (
            res.units[m] not in ("ratio", "pp")
            or max((r.values[m] or 0.0 for r in rows), default=0.0)
            - min((r.values[m] or 0.0 for r in rows), default=0.0)
            <= 1.0
        )  # a 309 pp spread of B2B ratios says nothing
        if len(rows) >= 2 and spread_ok:
            hi, lo = max(rows, key=lambda r: r.values[m] or 0.0), min(rows, key=lambda r: r.values[m] or 0.0)
            hi_v, lo_v = hi.values[m], lo.values[m]
            assert hi_v is not None and lo_v is not None
            unit = "pp" if res.units[m] in ("ratio", "pp") else res.units[m]
            spread = self.book.derived(
                f"spread|{m}", f"Diferencia máximo-mínimo de {m}", m, hi_v - lo_v, unit, res.request_hash
            )
            fh = self.book.of_row(res, hi, m, _row_label(res, hi))
            fl = self.book.of_row(res, lo, m, _row_label(res, lo))
            self._add(
                "comparison", [fh, fl, spread],
                f"Mayor: {_row_label(res, hi)} ({fh.display}); menor: {_row_label(res, lo)} ({fl.display}); diferencia {spread.display}.",
                metric=m, role="spread",
            )  # fmt: skip
        for r, f in zip(sel, facts, strict=True):
            self._significance(res, m, f, f" · {_row_label(res, r)}")

    def _ranking(self, g: Gathered) -> None:
        res = g.results["main"]
        plan = g.plan
        ms = res.request.metrics
        m = ms[0]
        dim = res.request.group_by[0]
        tot = self.book.of_total(res, m)
        rows = [r for r in res.rows if r.values.get(m) is not None]
        if plan.order == "abs":  # biggest moves in either direction
            rows.sort(key=lambda r: (-abs(r.values.get(m) or 0.0), str(r.group)))
        # performance perimeter (ADR-0018, K-074): the small-accounts / unassigned bucket is never ranked as a performer
        kept = [r for r in rows if not is_small_accounts(r.group[dim])]
        excl = [r for r in rows if is_small_accounts(r.group[dim])]
        material = [
            r for r in kept if is_material(r, [m], plausible=plan.condition is None)
        ]  # only the ranked metric gates; companions do not
        dropped = len(kept) - len(material)
        pool = material
        cond = plan.condition
        matched: list[AggregateRow] = []
        if cond is not None:
            # a «below X» account at 0,00 k$ has no activity (the long tail has activity); «positive» is just > 0
            money = (
                res.units.get(cond.metric) in ("k$", "k€")
                and "B/(W)" not in cond.metric
                and cond.op in ("<", "<=")
            )
            matched = [
                r for r in pool
                if meets(cond.op, r.values.get(cond.metric), cond.value)
                and (not money or abs(r.values.get(cond.metric) or 0.0) >= 0.005)
            ]  # fmt: skip
            pool = matched
        cap = plan.n or (CONDITION_LIST_CAP if cond is not None else DEFAULT_RANK_N)
        shown = pool[:cap]
        facts, parts = [], []
        for i, r in enumerate(shown, 1):
            lab = _row_label(res, r)
            f = self.book.of_row(res, r, m, lab)
            facts.append(f)
            line = f"{i}. {lab} {f.display}"
            if plan.order == "abs" and (r.values.get(m) or 0.0) != 0.0:
                line += " (sube)" if (r.values.get(m) or 0.0) > 0 else " (baja)"
            line += self._companions(res, r, ms[1:], lab, facts)
            parts.append(line)
            if self.reclass and (rc := self.reclass(dim, r.group[dim] or "")):
                self._add(
                    "reclassification", [f], f"{lab}: {rc.get('note', 'reclasificado respecto al PRD')}."
                )
        word = (
            "mayores movimientos (en valor absoluto, suben y bajan)"
            if plan.order == "abs"
            else "peores"
            if res.request.order == "asc"
            else "mayores"
        )
        notes: list[str] = []
        ex_sum = sum(r.values.get(m) or 0.0 for r in excl)
        if excl and C.is_derived(
            m
        ):  # a per-group ratio has no meaningful sum: say what was left out, no figure
            notes.append(excluded_note(dim, None))
        elif excl and ex_sum != 0.0:
            f_ex = self.book.derived(
                f"excl|{m}", f"{m} · cartera sin cliente excluida", m, ex_sum, res.units[m], res.request_hash
            )
            facts.append(f_ex)
            notes.append(excluded_note(dim, f_ex.display))
        elif excl and cond is not None:  # a count leaves the bucket out even when it sums to 0: say so
            notes.append(excluded_note(dim, None))
        if dropped:
            notes.append(self._materiality_note(res, [m], dropped, facts))
        if cond is not None:
            head = self._condition_head(res, cond, len(pool), len(material), dim, facts)
            text = head + (" " + "; ".join(parts) + "." if parts else "")
            if len(pool) > len(shown):
                text += f" Se listan los {cap} primeros."
        else:
            if len(shown) == 1:  # «El peor Sub-CG…», not «1 peores…»
                one = {"peores": "El peor", "mayores": "El mayor"}.get(word, "El mayor movimiento")
                text = f"{one} por {m} y {dims_text(res.request.group_by)}: " + "; ".join(parts)
            else:
                text = f"{len(shown)} {word} por {m} y {dims_text(res.request.group_by)}: " + "; ".join(parts)
            text += "."
        text += f" Total del perímetro: {tot.display}."
        if (
            len(ms) > 1 and "GILC" in ms[1] and "B/(W) LFY" in m and ms[1] in res.total
        ):  # the rate of the whole perimeter: the answer to «por qué cae X»
            f_gilc = self._total_fact(res, ms[1])
            facts.append(f_gilc)
            text += f" {ms[1]} del perímetro: {f_gilc.display}."
        text += "".join(f" {n}" for n in notes)
        data: dict[str, Any] = dict(
            metric=m, group_count=res.rows_total, shown=len(shown), order=res.request.order,
            points=[]
            if res.units[m] == "meses"  # «meses» has no chart unit: the list in the text is the answer
            else [p for p in chart_points(res, m) if p["label"] in {_row_label(res, r) for r in shown}],
            excluded_note=" ".join(notes), **_single_group(res, shown),
        )  # fmt: skip
        if cond is not None:
            data.update(
                matched=[_row_label(res, r) for r in matched],
                matched_count=len(matched),
                pool_count=len(material),
                cap=cap,
            )  # the verifier compares the written list against this set
        self._add("ranking", [*facts, tot], text, **data)
        for r in shown:
            if f"drill:{r.group[dim]}" in g.results:
                self._clients(g, r.group[dim], _row_label(res, r), m)

    def _companions(
        self, res: AggregateResult, r: AggregateRow, extra: list[str], lab: str, facts: list[Fact]
    ) -> str:
        """Companion figures of a ranked row (e.g. the GILC % next to the k€ move); a GILC on an insignificant base
        reads «no significativo» exactly like the lenses (gilc_max_abs, gilc_min_py)."""
        from app.api.nodes import GILC_PY_COLUMN, gilc_significance

        out = ""
        for em in extra:
            if em in GILC_PY_COLUMN:
                py = float(r.values.get(GILC_PY_COLUMN[em]) or 0.0)
                if not gilc_significance(r.values.get(em), py):
                    ft = self.book.text(
                        f"ns|{em}|{lab}", f"{em} · {lab}", em, "no significativo", res.request_hash
                    )
                    facts.append(ft)
                    out += f"; {em} {ft.display}"
                    continue
            fe = self.book.of_row(res, r, em, lab)
            facts.append(fe)
            out += f"; {em} {fe.display}"
        return f" ({out[2:]})" if out else ""

    def _materiality_note(self, res: AggregateResult, ms: list[str], dropped: int, facts: list[Fact]) -> str:
        cols = aux_for(ms)
        unit = "k€" if any(c.endswith(("Prior Year", "Restated")) for c in cols) else "k$"
        thr = self.book.derived(
            "mat|thr", "Base mínima de materialidad", ms[0], min_base(), unit, res.request_hash
        )
        n = self.book.derived(
            "mat|n", "Grupos excluidos por materialidad", ms[0], float(dropped), "count", res.request_hash
        )
        facts += [thr, n]
        return (
            f"Excluidos por materialidad: {n.display} {'grupo' if dropped == 1 else 'grupos'} con una base (denominador) inferior a {thr.display} "
            "o con un valor fuera de ±100 pp / ±1.000 %; un ratio, % o pp sobre una base diminuta no es comparable."
        )

    def _condition_head(
        self, res: AggregateResult, cond: Condition, n_match: int, n_pool: int, dim: str, facts: list[Fact]
    ) -> str:
        unit = res.units[cond.metric]
        thr = self.book.derived(
            f"cond|{cond.metric}|{cond.op}",
            f"Umbral de {cond.metric}",
            cond.metric,
            cond.value,
            unit,
            res.request_hash,
        )
        n1 = self.book.derived(
            "cond|match",
            "Grupos que cumplen la condición",
            cond.metric,
            float(n_match),
            "count",
            res.request_hash,
        )
        n2 = self.book.derived(
            "cond|pool", "Grupos evaluados", cond.metric, float(n_pool), "count", res.request_hash
        )
        vs_plan = cond.metric.endswith("B/(W) Plan") and cond.value == 0.0
        zero = cond.op == "=="
        facts += [n1, n2] if (vs_plan or zero) else [thr, n1, n2]
        what = "clientes" if dim.startswith("Master Client") else f"grupos de {dim}"
        if zero:
            return f"{n1.display} de {n2.display} {what} están a cero en {cond.metric} (|valor| inferior a 0,005):"
        opw = {"<": "por debajo de", ">": "por encima de", "<=": "como máximo", ">=": "como mínimo"}[cond.op]
        extra = ""
        if cond.metric == "B2B":
            extra = " (B2B = Sales / Revenue, un número; solo cuentas con Revenue material)"
        if res.units[cond.metric] in ("k$", "k€") and not cond.metric.endswith("B/(W) Plan"):
            extra += " (solo cuentas con un valor distinto de 0,00)" if cond.op != ">" or cond.value else ""
        if cond.metric == C.BACKLOG_MONTHS:
            extra = " (meses de backlog = Current FY Backlog / Revenue del mes, aprox.; solo cuentas con Revenue material)"
        if cond.metric.endswith("B/(W) Plan") and cond.value == 0.0:
            return f"{n1.display} de {n2.display} {what} están {'por debajo del' if cond.op in ('<', '<=') else 'por encima del'} plan ({cond.metric}){extra}:"
        return f"{n1.display} de {n2.display} {what} están {opw} {thr.display} en {cond.metric}{extra}:"

    def _detalle(self, g: Gathered) -> None:
        res = g.results["main"]
        ms = res.request.metrics
        m = ms[0]
        shown_ms = ms[:DETAIL_METRICS]
        facts = [self.book.of_total(res, x) for x in shown_ms]
        top_rows = res.rows[:3]
        top: list[Fact] = []
        parts = []
        for r in top_rows:
            lab = _row_label(res, r)
            row_facts = [self.book.of_row(res, r, x, lab) for x in shown_ms]
            top += row_facts
            parts.append(
                f"{lab} " + ", ".join(f"{x} {f.display}" for x, f in zip(shown_ms, row_facts, strict=True))
            )
        cut = (
            f" Se listan {len(res.rows)} de {res.rows_total} grupos."
            if res.rows_total > len(res.rows)
            else ""
        )
        self._add(
            "ranking", [*facts, *top],
            f"Detalle por {dims_text(res.request.group_by)} ({res.rows_total} grupos; {', '.join(ms)} en la tabla): "
            + "; ".join(parts) + ". Total: " + ", ".join(f"{f.metric} {f.display}" for f in facts) + "." + cut,
            metric=m, group_count=res.rows_total, shown=len(res.rows), metrics=list(ms),
        )  # fmt: skip

    # ------------------------------------------------------------ composicion
    def _backlog_quarters(self, g: Gathered) -> None:
        """Backlog by quarter: Q1..Q4 of the Current FY (their sum is Current FY Backlog), each with its share."""
        res = g.results["main"]
        total_m = "Current FY Backlog"
        tot = self.book.of_total(res, total_m)
        total = res.total.get(total_m) or 0.0
        facts, parts, groups = [tot], [], []
        for m in g.plan.metrics:
            v = res.total.get(m)
            if v is None:
                continue
            q = m.removeprefix("Current FY").removesuffix(" Backlog")
            fv = self.book.of_total(res, m, f"Backlog {q}")
            facts.append(fv)
            groups.append({"label": q, "value": round(v, 2)})
            if total > 0:
                fs = self.book.derived(
                    f"share|{m}", f"Cuota de {q} en {total_m}", total_m, v / total, "ratio", res.request_hash
                )
                facts.append(fs)
                parts.append(f"{q} {fv.display} ({fs.display})")
            else:
                parts.append(f"{q} {fv.display}")
        self._add(
            "composition", facts,
            f"{total_m} por trimestre: " + "; ".join(parts) + f". Total {total_m}: {tot.display}.",
            metric=total_m, groups=groups, shares=total > 0, unit=res.units[total_m], group_count=len(groups),
        )  # fmt: skip

    def _composicion(self, g: Gathered) -> None:
        if g.plan.derive == "backlog_trimestres":
            self._backlog_quarters(g)
            return
        res = g.results["main"]
        m = res.request.metrics[0]
        total = res.total.get(m) or 0.0
        unit = res.units[m]
        # exact-zero groups (blank buckets) carry no composition: «Missing Rev por Service Group» lists the 6 real ones
        vals = [
            (r, v) for r in res.rows if abs(v := r.values.get(m) or 0.0) >= 0.005
        ]  # 0,00 k$ = a blank bucket
        tot_f = self.book.of_total(res, m)
        groups = [{"label": _row_label(res, r), "value": round(v, 2)} for r, v in vals]
        if total <= 0 or any(v < 0 for _, v in vals):
            # mixed signs: a share of the total is meaningless, but every group still has its value (CT-23 listed none)
            facts, parts = [tot_f], []
            for r, _v in vals[:COMPOSITION_TOP]:
                fv = self.book.of_row(res, r, m, _row_label(res, r))
                facts.append(fv)
                parts.append(f"{_row_label(res, r)} {fv.display}")
            rest = len(vals) - COMPOSITION_TOP
            lead = ""
            same = [(r, v) for r, v in vals if total and (v < 0) == (total < 0)]
            if same and total != 0:  # the biggest contributor to the total, on the total's own side: its weight is meaningful
                r0, v0 = max(same, key=lambda t: abs(t[1]))
                lab0 = _row_label(res, r0)
                f0 = self.book.derived(
                    f"share|{m}|{lab0}", f"Peso de {lab0} sobre el total de {m}", m, v0 / total, "ratio", res.request_hash
                )
                facts += [self.book.of_row(res, r0, m, lab0), f0]
                lead = f" El mayor peso sobre el total es {lab0}, con {f0.display} del total."
            self._add(
                "composition", facts,
                f"{m}: {tot_f.display}. Por {dims_text(res.request.group_by)}: " + "; ".join(parts)
                + (f"; otros {rest} grupos más" if rest > 0 else "")
                + ". La composición tiene signos mixtos o total no positivo: no se calculan cuotas por grupo." + lead,
                metric=m, groups=groups, shares=False, unit=unit, group_count=len(vals),
            )  # fmt: skip
            return
        facts, parts = [tot_f], []
        for r, v in vals[:COMPOSITION_TOP]:
            lab = _row_label(res, r)
            fv = self.book.of_row(res, r, m, lab)
            fs = self.book.derived(
                f"share|{m}|{lab}", f"Cuota de {lab} en {m}", m, v / total, "ratio", res.request_hash
            )
            facts += [fv, fs]
            parts.append(f"{lab} {fv.display} ({fs.display})")
        rest_v = total - sum(v for _, v in vals[:COMPOSITION_TOP])
        if len(vals) > COMPOSITION_TOP and abs(rest_v) > 0.005:
            fr = self.book.derived(
                f"share|{m}|resto", f"Cuota del resto en {m}", m, rest_v / total, "ratio", res.request_hash
            )
            facts.append(fr)
            parts.append(f"resto ({len(vals) - COMPOSITION_TOP} grupos) {fr.display}")
        self._add(
            "composition", facts,
            f"{m} {tot_f.display} por {dims_text(res.request.group_by)}: " + "; ".join(parts) + ".",
            metric=m, groups=groups, shares=True, unit=unit, group_count=len(vals),
        )  # fmt: skip

    def _clients(self, g: Gathered, raw: str | None, label: str, metric: str) -> None:
        """Client-level drill of one contributor (requester `drill:`): names the clients behind a group."""
        self._clients_from(g.results.get(drill_key(raw or "")), label, metric)

    def _clients_from(
        self, sub: AggregateResult | None, label: str, metric: str, max_n: int | None = None
    ) -> None:
        if sub is None or not sub.rows:
            return
        facts, parts = [], []
        for r in sub.rows:
            if r.values.get(metric) is None or is_small_accounts(r.group.get(sub.request.group_by[0])):
                continue
            lab = _row_label(sub, r)
            f = self.book.of_row(sub, r, metric, lab)
            facts.append(f)
            parts.append(f"{lab} {f.display}")
            if max_n and len(facts) >= max_n:
                break
        if facts:
            self._add(
                "client_driver", facts,
                f"Dentro de {label}, los clientes que más pesan en {metric}: ".replace("Dentro de el ", "Dentro del ") + "; ".join(parts) + ".",
                label=label, level="client", metric=metric,
            )  # fmt: skip

    # ------------------------------------------------------------ puente (variance decomposition)
    def _puente(self, g: Gathered) -> None:
        res = g.results["main"]
        cols = bridge_columns(g.plan.metrics[0] if g.plan.metrics else "Revenue")
        assert cols is not None
        base, actual, plan_col, bw = cols
        dim = res.request.group_by[0]
        gap = res.total.get(bw)
        if gap is None:
            raise ValueError(f"{bw} sin valor")
        rows = [(r, r.values.get(bw) or 0.0) for r in res.rows]
        small = [(r, v) for r, v in rows if is_small_accounts(r.group[dim])]
        perf = [(r, v) for r, v in rows if not is_small_accounts(r.group[dim])]
        small_sum = sum(v for _, v in small)
        perf_sum = sum(v for _, v in perf)
        if abs(small_sum + perf_sum - gap) > TOL:  # identity gap = performance + small accounts
            f = self.book.of_total(res, bw)
            self._add("inconsistency", [f], f"{bw}: la suma de grupos no cuadra con el total ({f.display}).")
            return
        rh = res.request_hash
        f_act, f_plan, f_gap = (self.book.of_total(res, x) for x in (actual, plan_col, bw))
        facts = [f_plan, f_act, f_gap]
        small_plan = sum(r.values.get(plan_col) or 0.0 for r, _ in small)
        mapped_plan = (res.total.get(plan_col) or 0.0) - small_plan
        # performance at displayed precision: total − small accounts, so the parts add up on screen
        _, perf_disp, _ = split_display(gap, small_sum)
        f_perf = self.book.derived(f"perf|{bw}", f"{bw} · rendimiento", bw, perf_disp, "k$", rh)
        facts.append(f_perf)
        text = f"{base} real {f_act.display} frente a plan {f_plan.display}: desviación {f_gap.display}."
        steps: list[dict[str, Any]] = [{"label": "Plan", "fact": f_plan.id, "role": "start"}]
        f_small = None
        if small:
            f_small = self.book.derived(f"small|{bw}", f"{bw} · pequeñas cuentas", bw, small_sum, "k$", rh)
            facts.append(f_small)
            text += f" Rendimiento (perímetro asignado): {f_perf.display}; pequeñas cuentas ({dim} 0, plan de cartera sin realizar): {f_small.display}."
            steps.append({"label": SMALL_ACCOUNTS, "fact": f_small.id, "role": "delta"})
            if gap and (small_sum / gap) == (small_sum / gap):
                f_sh = (
                    self.book.derived(
                        f"small_share|{bw}",
                        "Cuota de pequeñas cuentas en la desviación",
                        bw,
                        small_sum / gap,
                        "ratio",
                        rh,
                    )
                    if gap
                    else None
                )
                if f_sh is not None:
                    facts.append(f_sh)
                    text += f" Las pequeñas cuentas explican el {f_sh.display} de la desviación."
        else:
            text += f" Sin bucket de pequeñas cuentas en este perímetro: toda la desviación es rendimiento ({f_perf.display})."
        if mapped_plan > 0:
            f_pp = self.book.derived(
                f"perf_pct|{bw}", "Rendimiento sobre plan asignado", bw, perf_sum / mapped_plan, "ratio", rh
            )
            facts.append(f_pp)
            text += f" El rendimiento es {f_pp.display} del plan asignado."
        gap_f = self._add("gap_decomposition", facts, text, metric=bw, base=base, dim=dim, steps=steps)
        # top drivers (performance perimeter only: small accounts never blamed as a performer, ADR-0018)
        drivers = sorted(perf, key=lambda rv: (-abs(rv[1]), str(rv[0].group)))[:TOP_DRIVERS]
        for i, (r, v) in enumerate(drivers, 1):
            lab = _row_label(res, r)
            fv = self.book.of_row(res, r, bw, lab)
            dfacts = [fv]
            line = f"{lab}: {fv.display}"
            if (
                gap and 0 < (v / gap) <= MAX_SHARE
            ):  # a share beyond ±1.000 % of a tiny gap is an artefact, never quoted
                fs = self.book.derived(
                    f"share|{bw}|{lab}", f"Cuota de {lab} en la desviación", bw, v / gap, "ratio", rh
                )
                dfacts.append(fs)
                line += f" ({fs.display} de la desviación)"
            elif v * gap < 0:
                line += " (a favor, compensa parte de la desviación)"
            self._add("driver", dfacts, line + ".", rank=i, label=lab, fact=fv.id)
            self._clients(g, r.group[dim], lab, bw)
            steps.append({"label": lab, "fact": fv.id, "role": "delta"})
            if self.reclass and (rc := self.reclass(dim, r.group[dim] or "")):
                self._add(
                    "reclassification", [fv], f"{lab}: {rc.get('note', 'reclasificado respecto al PRD')}."
                )
        drv_sum = sum(v for _, v in drivers)
        rest = perf_sum - drv_sum
        if len(perf) > len(drivers) and abs(rest) > 0.005:
            f_rest = self.book.derived(f"rest|{bw}", f"{bw} · resto de grupos", bw, rest, "k$", rh)
            steps.append({"label": "Resto", "fact": f_rest.id, "role": "delta"})
            gap_f.facts.append(f_rest.id)
            # the parts add up to the gap on screen: small accounts + main groups + the rest (reconciliation, P5)
            f_drv = self.book.derived(f"drivers|{bw}", f"{bw} · principales grupos", bw, drv_sum, "k$", rh)
            gap_f.facts.append(f_drv.id)
            gap_f.text_hint += (
                f" Los {len(drivers)} grupos que más pesan suman {f_drv.display} y el resto de grupos {f_rest.display}"
                + (
                    f"; con las pequeñas cuentas ({f_small.display}) cuadra con la desviación {f_gap.display}."
                    if f_small
                    else f"; cuadra con la desviación {f_gap.display}."
                )
            )
        steps.append({"label": "Real", "fact": f_act.id, "role": "end"})
        gap_f.data["steps"] = steps

    # ------------------------------------------------------------ causas («¿por qué?»: drivers of the gap)
    def _causas(self, g: Gathered) -> None:
        """Deterministic driver decomposition of a perimeter vs plan: volume (Revenue gap), margin (CCI% vs plan, with
        the exact volume / rate split of the Contract CI gap), Sales / B2B and Missing Rev, whichever apply, then the
        clients that weigh most. Every figure is an engine figure or an exact identity of them."""
        res = g.results["main"]
        rh = res.request_hash
        scope = _scope_text(res, g.plan)
        t = res.total

        def fa(k: str) -> Fact:
            return self.book.of_total(res, k)

        def fv(key: str, label: str, metric: str, raw: float, unit: str) -> Fact:
            return self.book.derived(key, label, metric, raw, unit, rh)

        rev, rev_plan, gap = (t.get(k) or 0.0 for k in ("Revenue", "Revenue Plan", "Revenue B/(W) Plan"))
        cci, cci_plan, cci_bw = (t.get(k) or 0.0 for k in ("CCI%", "CCI% Plan", "CCI% B/(W) Plan"))
        f_rev, f_rp, f_gap = fa("Revenue"), fa("Revenue Plan"), fa("Revenue B/(W) Plan")
        rows: list[dict[str, Any]] = []
        lines: list[tuple[str, list[Fact], str]] = []

        def verdict(x: float) -> str:
            return "tira a la baja" if x < 0 else "a favor"

        vol_txt = f"Volumen (Revenue){scope}: real {f_rev.display} frente a plan {f_rp.display}, desviación {f_gap.display} ({verdict(gap)})"
        facts = [f_rev, f_rp, f_gap]
        if rev_plan:
            f_pct = fv(
                "causa|vol_pct",
                "Revenue desviación sobre plan",
                "Revenue B/(W) Plan",
                gap / rev_plan,
                "ratio",
            )
            facts.append(f_pct)
            vol_txt += f", {f_pct.display} del plan"
        lines.append(("volumen", facts, vol_txt + "."))
        rows.append({"label": "Volumen · Revenue (k$)", "real": f_rev, "plan": f_rp, "gap": f_gap})
        f_c, f_cp, f_cbw = fa("CCI%"), fa("CCI% Plan"), fa("CCI% B/(W) Plan")
        vol_eff = (rev - rev_plan) * cci_plan
        rate_eff = rev * (cci - cci_plan)
        f_ve = fv("causa|ci_vol", "Contract CI · efecto volumen", "Contract CI", vol_eff, "k$")
        f_re = fv("causa|ci_rate", "Contract CI · efecto margen", "Contract CI", rate_eff, "k$")
        lines.append((
            "margen", [f_c, f_cp, f_cbw, f_ve, f_re],
            f"Margen (CCI%): real {f_c.display} frente a plan {f_cp.display}, {f_cbw.display} ({verdict(cci_bw)}). "
            f"Sobre el Contract CI, el efecto volumen es {f_ve.display} y el efecto margen {f_re.display}.",
        ))  # fmt: skip
        rows.append({"label": "Margen · CCI%", "real": f_c, "plan": f_cp, "gap": f_cbw})
        sg = t.get("Sales B/(W) Plan") or 0.0
        f_s, f_sp, f_sg, f_b = fa("Sales"), fa("Sales Plan"), fa("Sales B/(W) Plan"), fa("B2B")
        lines.append((
            "sales", [f_s, f_sp, f_sg, f_b],
            f"Sales / B2B: Sales {f_s.display} frente a plan {f_sp.display}, desviación {f_sg.display} ({verdict(sg)}); B2B {f_b.display}.",
        ))  # fmt: skip
        rows.append({"label": "Sales (k$)", "real": f_s, "plan": f_sp, "gap": f_sg})
        miss = t.get("Missing Revenues") or 0.0
        if miss > 0:
            f_m = fa("Missing Revenues")
            lines.append(
                (
                    "missing",
                    [f_m],
                    f"Missing Rev: {f_m.display} de ingreso pendiente de reconocer que no está en el Revenue.",
                )
            )
        first = None
        for kind, fcs, txt in lines:
            f = self._add("causes", fcs, txt, driver=kind)
            first = first or f
        if first is not None:
            first.data["rows"] = [
                {
                    "label": r["label"],
                    **{
                        k: {"display": r[k].display, "value": r[k].value, "unit": r[k].unit}
                        for k in ("real", "plan", "gap")
                    },
                }
                for r in rows
            ]
        mc = g.results.get(MARGIN_KEY)
        if mc is not None:
            self._margin_clients(g, mc)
        blk = g.results.get(BLOCK_KEY)
        if blk is not None:
            label = g.plan.perimeter.block or "el perímetro"
            self._clients_from(
                blk,
                "el perímetro"
                if not g.plan.perimeter.block
                else (label if label.startswith("Fuera") else f"Responsable {label}"),
                blk.request.metrics[0],
                max_n=3,
            )

    def _margin_clients(self, g: Gathered, sub: AggregateResult) -> None:
        """The clients that pull the CCI% of the perimeter below plan (pp, worst first), on a material base: the
        per-client answer of «¿qué depende de qué en la caída de margen?» (CL-19: the writer had said the package could
        not break the margin drop down by client)."""
        m = sub.request.metrics[0]
        dim = sub.request.group_by[0]
        scope = (
            g.plan.perimeter.block
            or ", ".join(f"{k} {v}" for k, v in g.plan.perimeter.filters.items())
            or "el perímetro"
        )
        rows = [
            r for r in sub.rows
            if r.values.get(m) is not None and not is_small_accounts(r.group.get(dim)) and is_material(r, [m])
        ]  # fmt: skip
        worst = [r for r in rows if (r.values[m] or 0.0) < 0][:3]
        if not worst:
            return
        facts, parts = [], []
        for r in worst:
            lab = _row_label(sub, r)
            f = self.book.of_row(sub, r, m, lab)
            facts.append(f)
            parts.append(f"{lab} {f.display}")
        self._add(
            "client_driver", facts,
            f"Por cliente, los que más tiran del CCI% de {scope} por debajo del plan (CCI% B/(W) Plan, base de Revenue material): "
            + "; ".join(parts) + ".",
            label=scope, level="client", metric=m,
        )  # fmt: skip

    # ------------------------------------------------------------ acciones (what to do this week)
    def _agenda(self, g: Gathered) -> None:
        """«Los 3 temas para el comité»: the lens agenda, every figure a fact of the lens (same displays)."""
        ag = g.side["agenda"]
        rh = "agenda"
        metric = "Revenue B/(W) Plan"

        def fk(key: str, label: str, v: dict[str, Any]) -> Fact:
            return self.book.derived(key, label, metric, v["value"], v["unit"], rh)

        lines, facts = [], []
        for it in ag["items"]:
            f_gap = fk(f"agenda|{it['rank']}|gap", f"Revenue vs plan · {it['scope']}", it["gap"])
            facts.append(f_gap)
            line = f"{it['rank']}. {it['scope']}: Revenue {f_gap.display} frente a plan"
            if it.get("contributor") and it.get("contributor_gap"):
                f_c = fk(
                    f"agenda|{it['rank']}|contrib",
                    f"Revenue vs plan · {it['contributor']}",
                    it["contributor_gap"],
                )
                facts.append(f_c)
                line += f"; mayor aportación: {it['contributor']} {f_c.display}"
            if it.get("owner"):
                line += f"; responsable: {it['owner']}"
            lines.append(line + ".")
        text = (
            "Los temas para el comité (agenda de la lente CG Lead, mayores desviaciones adversas de Revenue vs plan por Sub-CG): "
            + " ".join(lines)
        )
        if ag.get("clients"):
            parts = []
            for i, c in enumerate(ag["clients"], 1):
                f_c = fk(f"agenda|client|{i}", f"Revenue vs plan · {c['label']}", c["gap"])
                facts.append(f_c)
                parts.append(f"{c['label']} {f_c.display}")
            text += (
                " Clientes con mayor desviación de Revenue vs plan en todos los Sub-CG: "
                + "; ".join(parts)
                + "."
            )
        if ag.get("aside"):
            f_a = fk("agenda|aside", "Plan de pequeñas cuentas sin realizar", ag["aside"]["gap"])
            facts.append(f_a)
            text += (
                f" Aparte, {ag['aside']['label'].lower()}: {f_a.display} ({ag['aside']['text'].rstrip('.')})."
            )
        if ag.get("total_gap") and ag.get("rest"):
            f_t, f_r = (
                fk("agenda|total", "Desviación total de Revenue", ag["total_gap"]),
                fk("agenda|rest", "Resto de Sub-CG", ag["rest"]),
            )
            facts += [f_t, f_r]
            text += f" Desviación total {f_t.display}; el resto de Sub-CG, neto, suma {f_r.display}."
        self._add("actions", facts, text, section="agenda")

    def _owners(self, g: Gathered) -> None:
        """«¿A quién llamo?»: the block code (and the manager's name only if the users store has one) per client / perimeter."""
        o = g.side["owners"]
        rh = "owners"
        facts: list[Fact] = []
        parts: list[str] = []
        for i, r in enumerate(o["rows"]):
            if r["amount"]:
                f = self.book.text(
                    f"own|{i}|{r['subject']}",
                    f"Missing Rev · {r['subject']}",
                    "Missing Revenues",
                    r["amount"],
                    rh,
                )
                facts.append(f)
                parts.append(f"{r['subject']} {f.display}: {r['owner']}")
            else:
                parts.append(f"{r['subject']}: {r['owner']}")
        note = (
            ""
            if o.get("has_names")
            else " Solo se conoce el código del bloque: los nombres de las personas no constan en los datos del cierre "
            "(se asignan en Usuarios y bloques), así que no los doy."
        )
        head = (
            "Missing Rev por perseguir y a quién corresponde (bloque de Responsable): "
            if o["missing"]
            else "Responsable: "
        )
        if o["missing"] and not parts:
            self._add(
                "actions",
                [],
                "No hay Missing Rev pendiente en este perímetro: nadie a quien llamar por ese concepto.",
                section="responsables",
            )
            return
        self._add("actions", facts, head + "; ".join(parts) + "." + note, section="responsables", owners=True)

    def _acciones(self, g: Gathered) -> None:
        if "owners" in g.side:
            self._owners(g)
            return
        if "agenda" in g.side:
            self._agenda(g)
            return
        a = g.side.get("actions") or {}
        rh = "actions"
        who = a.get("label") or "el cierre"
        facts: list[Fact] = []
        n_alerts = int(a.get("alerts_total", 0))
        f_n = self.book.derived("act|alerts", "Alertas activas", "alertas", float(n_alerts), "count", rh)
        sev = ", ".join(
            f"{self.book.derived(f'act|sev|{k}', f'Alertas {k}', 'alertas', float(v), 'count', rh).display} {k}"
            for k, v in (a.get("by_severity") or {}).items()
        )
        self._add(
            "actions",
            [f_n],
            f"{who}: {f_n.display} alertas activas" + (f" ({sev})" if sev else "") + ".",
            section="alertas",
            skipped_lenses=a.get("alerts_skipped_lenses") or [],
        )
        if a.get("alerts_skipped_lenses"):
            self._add(
                "actions",
                [f_n],
                "Las alertas de "
                + ", ".join(a["alerts_skipped_lenses"])
                + f" no se pueden acotar a {who}: no se incluyen.",
                section="alertas_nota",
            )
        for al in (a.get("alerts") or [])[:3]:
            f = self.book.text(
                f"act|al|{al['rule']}|{al['path']}",
                f"{al['rule']} · {al['path']}",
                al["rule"],
                al["value"],
                rh,
            )
            self._add(
                "actions", [f],
                f"Alerta {al['severity']} · {al['rule']} en {al['path']}: {f.display}. Acción sugerida: {al['action']}",
                section="alerta",
            )  # fmt: skip
        tasks = a.get("tasks") or []
        if tasks:
            f_t = self.book.derived(
                "act|tasks",
                "Missing Rev por perseguir",
                "tareas",
                float(a.get("tasks_total", len(tasks))),
                "count",
                rh,
            )
            parts = []
            for tk in tasks[:5]:
                f = self.book.text(f"act|task|{tk['id']}", tk["title"], "Missing Revenues", tk["amount"], rh)
                facts.append(f)
                parts.append(f"{tk['client']} {f.display} ({tk['status']})")
            self._add(
                "actions",
                [f_t, *facts],
                f"Missing Rev por perseguir: {f_t.display} contratos; los mayores: " + "; ".join(parts) + ".",
                section="missing_rev",
            )
        cl = a.get("clients") or []
        if cl:
            cf, parts = [], []
            for c in cl[:5]:
                f = self.book.text(
                    f"act|cl|{c['label']}",
                    f"Revenue vs plan · {c['label']}",
                    "Revenue B/(W) Plan",
                    c["gap"],
                    rh,
                )
                cf.append(f)
                parts.append(f"{c['label']} {f.display}")
            self._add(
                "actions",
                cf,
                f"Clientes con mayor desviación de Revenue vs plan en {who}: " + "; ".join(parts) + ".",
                section="clientes",
                clients=cl[:5],
            )
        if not (n_alerts or tasks or cl):
            f = self.book.text("act|none", "Sin acciones", "acciones", "sin acciones pendientes", rh)
            self._add(
                "actions",
                [f],
                f"{who}: sin alertas ni Missing Rev pendiente en el perímetro.",
                section="vacio",
            )

    # ------------------------------------------------------------ alertas / calidad / definicion
    def _alertas_pair(self, g: Gathered) -> None:
        """The most serious alert of each of two perimeters and which is graver: severity first (ALERTA before REVISAR),
        then the larger absolute amount when both are in k$; the criterion is said in the sentence."""
        rh = "alerts"
        rank = {"ALERTA": 0, "REVISAR": 1}
        picked: list[tuple[str, dict[str, Any] | None, int]] = []
        for label, payload in g.side["alerts_pair"]:
            al = [a for a in payload.get("alerts", []) if a.get("level") != "control"]
            al.sort(
                key=lambda a: (
                    rank.get(a["severity"], 2),
                    -abs(a["value"].get("value") or 0.0) if a["value"].get("unit") == "k$" else 0.0,
                )
            )
            picked.append((label, al[0] if al else None, int(payload.get("count_total") or 0)))
        facts: list[Fact] = []
        parts: list[str] = []
        for label, a, n in picked:
            if a is None:
                parts.append(f"**{label}**: sin alertas activas")
                continue
            fv = self.book.text(
                f"alert|{label}|{a['rule']}|{a['path']}",
                f"{a['rule']} · {a['path']}",
                a["rule"],
                a["value"]["display"],
                rh,
            )
            facts.append(fv)
            parts.append(
                f"**{label}**: {a['severity']} · {a['rule']} en {a['path']}: {fv.display} ({n} activas)"
            )
        keyed = [
            (
                rank.get(a["severity"], 2),
                -abs(a["value"].get("value") or 0.0) if a["value"].get("unit") == "k$" else 0.0,
                lab,
            )
            for lab, a, _ in picked
            if a
        ]
        verdict = ""
        if len(keyed) == 2:
            if keyed[0][:2] == keyed[1][:2]:
                verdict = " Empatan en severidad y no son comparables en importe."
            else:
                worst = min(keyed)[2]
                verdict = f" La más grave es la de **{worst}** (criterio: severidad y, a igual severidad, mayor importe en k$)."
        elif len(keyed) == 1:
            verdict = f" Solo hay alertas en **{keyed[0][2]}**."
        self._add(
            "alert_summary",
            facts,
            "Alerta más grave de cada perímetro: " + "; ".join(parts) + "." + verdict,
            count=sum(n for _, _, n in picked),
            scope=None,
            controls=0,
        )

    def _alertas(self, g: Gathered) -> None:
        if "alerts_pair" in g.side:
            self._alertas_pair(g)
            return
        p = g.side["alerts"]
        if "error" in p:
            return
        rh = "alerts"
        scope = p.get("scope_label")  # a block / perimeter: the count is the entity's own, never the close's
        only = p.get("severity_only")
        n = self.book.derived("alerts|n", "Alertas (total)", "alertas", float(p["count_total"]), "count", rh)
        facts, lines = [n], []
        for a in p["alerts"][:3]:
            fv = self.book.text(
                f"alert|{a['rule']}|{a['path']}",
                f"{a['rule']} · {a['path']}",
                a["rule"],
                a["value"]["display"],
                rh,
            )
            facts.append(fv)
            lines.append(f"{a['severity']} · {a['rule']} en {a['path']}: {fv.display}")
        controls = [a for a in p["alerts"] if a.get("level") == "control" and a not in p["alerts"][:3]]
        for a in controls[
            :2
        ]:  # the coherence / reconciliation controls are alerts too: never hidden behind the top 3
            fc = self.book.text(
                f"alert|{a['rule']}|{a['path']}|control",
                f"{a['rule']} · {a['path']}",
                a["rule"],
                a["action"],
                rh,
            )
            facts.append(fc)
            lines.append(f"{a['severity']} · control «{a['rule']}»: {fc.display}")
        skipped = p.get("skipped_lenses") or []
        note = (
            " Las alertas de "
            + ", ".join(skipped)
            + " no se pueden acotar a este perímetro y no se incluyen."
            if skipped
            else ""
        )
        if scope and not p["count_total"]:
            text = f"{scope}: sin alertas activas en su perímetro.{note}"
        elif scope:
            text = (
                f"{scope}: {n.display} {_alertas_word(p['count_total'])}"
                + (": " + "; ".join(lines) if lines else "")
                + "."
                + note
            )
        else:
            text = (
                f"{n.display} {_alertas_word(p['count_total'])}"
                + (": " + "; ".join(lines) if lines else "")
                + "."
            )
        if only:
            text = f"Solo las de severidad {only}: {text}"
        if fam := p.get("family_only"):
            label = {"missing": "Missing Rev", "revenue": "Revenue", "sales": "Sales", "margin": "CCI%"}[fam]
            text = (
                f"Alertas de {label} (las reglas de esa medida): {text}"
                if p["count_total"]
                else f"Ninguna alerta activa de {label} (las reglas de esa medida no se disparan en este perímetro)."
            )
        self._add("alert_summary", facts, text, count=p["count_total"], scope=scope, controls=len(controls))  # fmt: skip

    def _reconciliacion(self, g: Gathered) -> None:
        """«¿Cuadra el portal con el PRD?»: the engine's reconciliation per sheet (R6 P6), below-target sheets first."""
        p = g.side["reconciliation"]
        sheets = p.get("sheets") or []
        rh = "reconciliation"
        if not sheets:
            self._add("reconciliation", [], "No hay informe de reconciliación contra el PRD para esta carga.")
            return
        facts, lines = [], []
        full = [s for s in sheets if s["pct"] is not None and s["pct"] >= 0.99995]
        partial = sorted(
            (s for s in sheets if s not in full), key=lambda s: s["pct"] if s["pct"] is not None else 2.0
        )
        n_full = self.book.count("rec|full", "Hojas al 100 %", "hojas", len(full), rh)
        n_all = self.book.count("rec|all", "Hojas comparadas", "hojas", len(sheets), rh)
        facts += [n_full, n_all]
        for s in partial:
            o = C.value_obj(s["pct"], "ratio")
            f = self.book.text(
                f"rec|{s['sheet']}", f"Reconciliación {s['sheet']}", s["sheet"], o["display"], rh
            )
            facts.append(f)
            cause = ", ".join(s["causes"]) or "sin causa registrada"
            lines.append(
                f"{s['sheet']} {f.display} ({s['cells']} celdas comparadas; {'explicada' if s['verdict'] == 'explicado' else 'SIN explicar'}: {cause})"
            )
        root = f" {p['root_cause']}" if p.get("root_cause") else ""
        head = f"{n_full.display.replace(' filas', '')} de {n_all.display.replace(' filas', '')} hojas cuadran al 100 % con el PRD"
        self._add(
            "reconciliation",
            facts,
            head + ("; las que no llegan: " + "; ".join(lines) + "." if lines else ".") + root,
        )

    def _calidad(self, g: Gathered) -> None:
        if "reconciliation" in g.side:
            return self._reconciliacion(g)
        p = g.side["data_quality"]
        wanted = {d for d in (g.plan.group_by or [])}
        items = [u for u in p.get("unmapped", []) if not wanted or u["dimension"] in wanted]
        if not wanted:  # no dimension asked: the biggest plan impacts first
            items.sort(key=lambda u: -abs(u["sales_plan"].get("value") or 0.0))
        facts, lines = [], []
        for u in items[:6]:
            dim = u["dimension"]
            fr = self.book.count(f"dq|{dim}|rows", f"Filas sin {dim}", "filas", int(u["rows_with_0"]), "dq")
            fp = self.book.text(
                f"dq|{dim}|plan", f"Plan Sales sin {dim}", "Sales Plan", u["sales_plan"]["display"], "dq"
            )
            facts += [fr, fp]
            lines.append(f"{dim}: {fr.display} con valor 0, plan de Sales {fp.display}")
        miss = "" if items else (f" (no hay filas sin {', '.join(sorted(wanted))})" if wanted else "")
        self._add(
            "data_quality", facts,
            "Calidad de datos de la carga: " + ("; ".join(lines) if lines else "sin filas sin asignar") + miss + ".",
        )  # fmt: skip

    def _definicion(self, g: Gathered) -> None:
        for d in g.side.get("definitions", []):
            if "error" in d:
                continue
            f = self.book.text(
                f"def|{d['name']}", f"Definición de {d['name']}", d["name"], d["formula"], "def"
            )
            self._add("definition", [f], f"{d['name']} [{d.get('unit', '')}]: {d['formula']}")


def _alertas_word(n: int) -> str:
    return "alerta activa" if n == 1 else "alertas activas"


def _scope_text(res: AggregateResult, plan: Any = None) -> str:
    f = res.request.filters
    block = getattr(getattr(plan, "perimeter", None), "block", None)
    if getattr(getattr(plan, "perimeter", None), "excludes_small", False):
        rest = {k: v for k, v in f.items() if C.resolve_dimension(k) != "Sub-CG"}
        parts = [f"{k}={'|'.join(v) if isinstance(v, list) else v}" for k, v in rest.items()]
        return " (" + ", ".join([*parts, "sin pequeñas cuentas"]) + ")"
    if block:
        return f" ({block if block.startswith('Fuera') else 'Responsable ' + block})"
    return " (" + ", ".join(_filter_part(k, v) for k, v in f.items()) + ")" if f else ""


def _filter_part(k: str, v: Any) -> str:
    """«Sub-CG=LS», «Segment=MM-PRD (Mid Market)», «Master Client Level 1 Name=26 clientes» (a long list is counted, not recited)."""
    if isinstance(v, list) and len(v) > 6:
        return f"{k}={len(v)} valores"
    text = "|".join(v) if isinstance(v, list) else str(v)
    return f"{k}={text} (Mid Market)" if C.resolve_dimension(k) == "Segment" and text == "MM-PRD" else f"{k}={text}"


def analyze(g: Gathered, reclass: ReclassLookup | None = None) -> list[Finding]:
    """Findings for a gathered plan. Facts are added to `g.book` as they are cited."""
    return Analyzer(g.book, reclass).run(g)


__all__ = ["Analyzer", "analyze", "default_group_dim", "is_small_accounts"]
