"""Top Clients · "Salud de cuentas": headline, accounts, signals_summary, concentration.

One row per Master Client under Sub-CG = Top Client, with its provisional signals (config/signals.yaml).

TRACE: REQ FR-06; ADR-0026; ADR-0018 amendment; K-013
"""

from __future__ import annotations

from app.agents.consulta import catalog as C
from app.api import lenses as L
from app.api import nodes as N
from app.api.lens_models import (
    AccountRow,
    AccountsData,
    Column,
    ConcentrationData,
    ConcGroup,
    ConcItem,
    Section,
    SignalCount,
)
from app.lenses import signals as SG
from app.lenses.common import Grp, LensCtx, col, grp_of_node, lab, pct_of, table, v, vk, vm
from app.lenses.headline import build_headline

TOP_N = 5
# A "% vs plan" over a tiny plan is arithmetic noise (+1.465 % on a 495 k$ plan): below this plan base the % is n/s.
# Business decision pending (fit audit #8); the k$ gap beside it is always shown.
PCT_MIN_PLAN_K = 500.0
# B2B (= Sales / Revenue) over a tiny Revenue is arithmetic noise too (Grifols 22,21 on 349,09 k$ of Revenue): n/s
# past this ratio or under this Revenue, with the base in the tooltip. Same approach as GILC; business decision pending.
B2B_UNIT = C.display_unit("B2B")  # a multiple: shown as the plain number (22,21), never as a % (ISSUE-181)
B2B_MAX_ABS = 10.0
B2B_MIN_REVENUE_K = 100.0
SORT_RULE = "Urgencia: más señales primero y, a igualdad, peor Revenue frente a plan primero"


def _detail(c: dict[str, str]) -> dict[str, str | bool]:
    return {**c, "detail": True}


# Fixed columns first (what the controller reads at a glance), the rest in each row's expandable detail.
COLUMNS = [
    col("revenue", "Revenue", "k$"),
    col("rev_vs_plan", "Revenue vs plan", "k$"),
    col("rev_vs_plan_pct", "Revenue vs plan %", "%"),
    col("cci_vs_plan_pp", "CCI% vs plan", "pp"),
    col("b2b", "B2B", ""),
    col("total_backlog", "Total Backlog", "k$"),
    col("missing_rev", "Missing Rev", "k$"),
    _detail(col("sales", "Sales", "k$")),
    _detail(col("sales_vs_plan", "Sales vs plan", "k$")),
    _detail(col("sales_vs_plan_pct", "Sales vs plan %", "%")),
    _detail(col("cci_pct", "CCI%", "%")),
    _detail(col("backlog_months", "Meses de backlog", "meses")),
    _detail(col("bd", "BD", "k$")),
    _detail(col("gilc", "Rev GILC%", "%")),
]


def _b2b_significant(g: Grp) -> bool:
    b = g.k("B2B")
    return b is not None and abs(b) <= B2B_MAX_ABS and g.revenue >= B2B_MIN_REVENUE_K


def ns_notes(g: Grp, significant: bool | None, vals: dict[str, dict]) -> dict[str, str]:
    """Why a figure is n/s, with its base (shown as the tooltip of the "n/s" cell). Only keys that ARE n/s."""
    out: dict[str, str] = {}
    if vals["b2b"]["value"] is None and g.k("B2B") is not None:
        out["b2b"] = (
            f"B2B no significativo: {v(g.k('B2B'), B2B_UNIT)['display']} sobre un Revenue de "
            f"{vk(g.revenue)['display']} (base). Se muestra solo con Revenue desde "
            f"{vk(B2B_MIN_REVENUE_K)['display']} y B2B hasta {v(B2B_MAX_ABS, B2B_UNIT)['display']}."
        )
    if vals["rev_vs_plan_pct"]["value"] is None:
        out["rev_vs_plan_pct"] = f"Sin plan de Revenue asignado (base {vk(g.plan)['display']})."
    if vals["cci_vs_plan_pp"]["value"] is None:
        out["cci_vs_plan_pp"] = "Sin plan de Revenue asignado: el CCI% frente a plan no tiene base."
    if vals["sales_vs_plan_pct"]["value"] is None:
        out["sales_vs_plan_pct"] = (
            f"Plan de Sales {vk(g.sales_plan)['display']} (base): bajo el mínimo de "
            f"{vk(PCT_MIN_PLAN_K)['display']} para calcular un %."
        )
    if vals["gilc"]["value"] is None:
        py = float(g.sums.get("Revenue Prior Year", 0.0))
        out["gilc"] = f"Base año anterior: {v(py, 'k€')['display']}; GILC no significativo."
    return out


def is_inactive(g: Grp) -> bool:
    """Nothing at all in the month: no Revenue, Sales, plan, backlog or Missing Rev (GRUPO ACS)."""
    keys = ("Revenue", "Sales", "Total Backlog", "Missing Revenues")
    return (
        all(abs(float(g.sums.get(k, 0.0))) < 0.005 for k in keys)
        and abs(g.plan) < 0.005
        and abs(g.sales_plan) < 0.005
    )


def account_values(g: Grp, significant: bool | None) -> dict[str, dict]:
    gil = g.k("Rev GILC%")
    return {
        "revenue": vk(g.revenue),
        "rev_vs_plan": vk(g.gap),
        "rev_vs_plan_pct": v(pct_of(g.gap, g.plan), "ratio"),
        "sales": vk(float(g.sums.get("Sales", 0.0))),
        "sales_vs_plan": vk(g.sales_gap),
        "sales_vs_plan_pct": v(
            pct_of(g.sales_gap, g.sales_plan) if g.sales_plan >= PCT_MIN_PLAN_K else None, "ratio"
        ),
        "cci_pct": v(g.k("CCI%"), "ratio"),
        # without a Revenue plan the "gap" would just be the account's own CCI% (FCC 43,56 pp): n/s
        "cci_vs_plan_pp": v(g.k("CCI% B/(W) Plan") if g.plan else None, "pp"),
        "b2b": v(g.k("B2B") if _b2b_significant(g) else None, B2B_UNIT),
        "total_backlog": vk(float(g.sums.get("Total Backlog", 0.0))),
        "backlog_months": vm(g.backlog_months),
        "bd": vk(float(g.sums.get("Business Development", 0.0))),
        "gilc": v(gil if significant else None, "ratio") if significant is not None else v(gil, "ratio"),
        "missing_rev": vk(float(g.sums.get("Missing Revenues", 0.0))),
    }


def _significant(g: Grp) -> bool:
    return N.gilc_significance(g.k("Rev GILC%"), float(g.sums.get("Revenue Prior Year", 0.0)))


def evaluate_account(g: Grp):
    sig = _significant(g)
    return sig, SG.evaluate("account", SG.metrics_of(g.sums, g.kpis, sig))


def urgency_order(groups: list[Grp], evald: list) -> tuple[list[Grp], list]:
    """Accounts by urgency: number of signals (desc), then Revenue gap vs plan (worst first), then name."""
    pairs = sorted(zip(groups, evald, strict=True), key=lambda p: (-len(p[1][1]), p[0].gap, str(p[0].label)))
    return [p[0] for p in pairs], [p[1] for p in pairs]


def _accounts(ctx: LensCtx, part: L.BuiltPart, groups: list[Grp], evald) -> Section:
    filters = _signal_counts(groups, evald)
    rows, trows = [], []
    for g, (sig, hits) in zip(groups, evald, strict=True):
        vals = account_values(g, sig)
        link = ctx.link(part, g.labels)
        rows.append(
            AccountRow(
                label=lab(g.label),
                path=" › ".join(str(x) for x in g.labels),
                drill_link=link,
                values=vals,
                ns_notes=ns_notes(g, sig, vals),
                inactive_note=f"sin actividad en {ctx.month_name}" if is_inactive(g) else None,
                gilc_significant=sig,
                signals=hits,
            )  # fmt: skip
        )
        trows.append({"label": lab(g.label), "path": rows[-1].path, "values": vals, "drill_link": link})
    root = grp_of_node(part.root)
    total_vals = account_values(root, _significant(root))
    comp = table("Master Clients de Top Client", COLUMNS, trows, total_vals)
    return ctx.section(
        "accounts",
        "accounts",
        "Cuentas Top Client",
        AccountsData(
            columns=[Column(**c) for c in COLUMNS],
            rows=rows,
            rows_total=len(rows),
            total=total_vals,
            sort_rule=SORT_RULE,
            signal_filters=filters,
        ),  # fmt: skip
        subtitle="Revenue y Sales frente a plan, CCI%, B2B, backlog, BD, GILC, Missing Rev y señales (señal, no predicción)",
        components=[comp],
        notes=[
            SG.load_signals().months_basis,
            "Rev GILC% en k€ (Restated vs PY); n/s = base no significativa.",
        ],
        req={"view": "sub-cg", "path": ["Top Client"], "group_by": ["Master Client Level 1 Name"]},
    )


def _signal_counts(groups: list[Grp], evald) -> list[SignalCount]:
    """One filter chip per signal type with the number of accounts that carry it (the table's rows are the proof)."""
    book = SG.load_signals()
    tallies = SG.tally([(lab(g.label), hits) for g, (_, hits) in zip(groups, evald, strict=True)], book)
    by_id = {s.id: s for s in book.signals}
    return [
        SignalCount(
            id=t.id, label=t.label, rule=_rule_text(by_id[t.id]), count=t.count, accounts=t.subjects[:8]
        )  # fmt: skip
        for t in tallies
        if "account" in by_id[t.id].applies_to
    ]


def _rule_text(sig: SG.SignalDef) -> str:
    parts = [f"{c.metric} {c.op} {SG.display(c.metric, c.value)}" for c in [*sig.all, *sig.any]]
    return (" y " if sig.all else " o ").join(parts)


def top_groups(groups: list[Grp], n: int) -> list[Grp]:
    return sorted(groups, key=lambda g: (-g.revenue, str(g.label)))[:n]


def concentration_group(
    label: str, groups: list[Grp], total: float, n: int, signal=None, n_accounts: int | None = None
) -> ConcGroup:
    top = top_groups(groups, n)
    items = [
        ConcItem(label=lab(g.label), value=vk(g.revenue), share=v(pct_of(g.revenue, total) or 0.0, "ratio"))
        for g in top
    ]
    share = sum(g.revenue for g in top) / total if total > 0 else None
    return ConcGroup(
        label=label,
        total=vk(total),
        top_share=v(share, "ratio"),
        top=items,
        signal=signal,
        n_accounts=len(groups) if n_accounts is None else n_accounts,
    )


def _concentration(ctx: LensCtx, part: L.BuiltPart, groups: list[Grp]) -> Section:
    total = float(part.root.sums["Revenue"])
    grp = concentration_group("Top Clients", groups, total, TOP_N)
    # The five shares add up to the headline share exactly at displayed precision (the smallest absorbs the cent).
    top_pct = round(grp.top_share.value or 0.0, 2)
    shares = [round(i.share.value or 0.0, 2) for i in grp.top]
    if shares:
        shares[-1] = round(shares[-1] + top_pct - sum(shares), 2)
        grp.top = [
            ConcItem(label=i.label, value=i.value, share=v(s_ / 100, "ratio"))
            for i, s_ in zip(grp.top, shares, strict=True)
        ]
    rest = round(100.0 - top_pct, 2) if grp.top_share.value is not None else None
    return ctx.section(
        "concentration",
        "concentration",
        f"Concentración: {TOP_N} primeras cuentas",
        ConcentrationData(
            top_n=TOP_N,
            groups=[grp],
            style="stack",
            rest_share=v(rest / 100, "ratio") if rest is not None else None,
            rest_accounts=max(len(groups) - len(grp.top), 0),
        ),
        req={"view": "sub-cg", "path": ["Top Client"], "top_n": TOP_N},
    )


def build(ctx: LensCtx) -> list[Section]:
    part = ctx.built.parts[0]
    groups = [grp_of_node(c) for c in part.root.children]
    groups, evald = urgency_order(groups, [evaluate_account(g) for g in groups])
    return [
        build_headline(ctx, ctx.built, "Total Top Clients"),
        _accounts(ctx, part, groups, evald),
        _concentration(ctx, part, groups),
    ]
