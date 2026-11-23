"""Alert metrics. Every value is READ from the engine's ViewNode (kpis/sums); nothing is recomputed
here beyond the plan-relative ratios that give the rules their comparable measure.

A metric answers, for one node: the measure compared with the rule threshold (`cmp`), the value shown
in the alert (in the alert unit), the equivalent in k$ (for `min_abs`), and how much each child /
group contributes to the gap (k$).

TRACE: REQ FR-09 (TDS §6); K-012, K-013
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from app.agents.diagnostico.models import GapSplit
from app.analysis.display_precision import split_display
from app.engine.views import ViewNode

AlertUnit = Literal["k$", "pp", "ratio"]
UNMAPPED_LABELS = {None, "", "0", "Not assigned"}


@dataclass(frozen=True)
class Measurement:
    cmp: float  # compared with the rule threshold (threshold units)
    value: float  # shown in the alert, in `unit`
    unit: AlertUnit
    k_equiv: float  # k$ equivalent of the gap (min_abs is in k$)
    threshold_in_unit: float | None  # rule threshold expressed in `unit` for THIS node
    plan: float | None = None  # plan base (k$) for % metrics
    split: GapSplit | None = None  # performance vs small-accounts split of the B/(W) Plan gap


@dataclass(frozen=True)
class Metric:
    id: str
    cmp_unit: AlertUnit  # unit of the rule's threshold
    measure_fn: Any
    contrib_fn: Any  # (child_sums, parent_node) -> k$ contribution
    note: str = ""
    perf: bool = False  # performance metric: small-accounts ("0") buckets are excluded (F-01)

    def measure(self, node: ViewNode, bound: float | None) -> Measurement | None:
        return self.measure_fn(node, bound)

    def contribution(self, sums: Mapping[str, float], parent: ViewNode) -> float | None:
        return self.contrib_fn(sums, parent)


def _k(node: ViewNode, key: str) -> float | None:
    v = node.kpis.get(key)
    return None if v is None else float(v)


def _s(sums: Mapping[str, float], col: str) -> float:
    v = sums.get(col, 0.0)
    return 0.0 if v is None or v != v else float(v)


def small_accounts_nodes(node: ViewNode) -> list[ViewNode]:
    """Topmost descendants labelled "0" / blank (small-accounts portfolio plan without client, K-007).
    On real data they are always non-leaf nodes (Sub-CG / cluster / MM-cluster "0")."""
    out: list[ViewNode] = []
    for c in node.children:
        if is_unmapped(c):
            out.append(c)
        else:
            out += small_accounts_nodes(c)
    return out


def mapped_sums(node: ViewNode) -> dict[str, float]:
    """Sums of the node WITHOUT its small-accounts descendants (performance perimeter)."""
    out = {k: _s(node.sums, k) for k in node.sums}
    for u in small_accounts_nodes(node):
        for k in out:
            out[k] -= _s(u.sums, k)
    return out


def _split_terms(node: ViewNode, value_key: str, bw_key: str) -> tuple[float, float, float] | None:
    """(total B/W, small-accounts B/W, mapped plan) of one node; None when the node has no B/W sum."""
    if bw_key not in node.sums:
        return None
    m = mapped_sums(node)
    small = sum(_s(u.sums, bw_key) for u in small_accounts_nodes(node))
    return _s(node.sums, bw_key), small, m.get(value_key, 0.0) - m.get(bw_key, 0.0)


def plan_split_many(nodes: list[ViewNode], value_key: str, bw_key: str) -> GapSplit | None:
    """total = performance + small_accounts, additive on the sums (identity by construction)."""
    terms = [t for n in nodes if (t := _split_terms(n, value_key, bw_key)) is not None]
    if not terms:
        return None
    total, small, plan_m = (sum(t[i] for t in terms) for i in range(3))
    total, perf, small = split_display(total, small)  # identity exact at displayed precision
    return GapSplit(total=total, performance=perf, small_accounts=small,
                    performance_pct=(perf / plan_m if plan_m > 0 else None))  # fmt: skip


def plan_split(node: ViewNode, value_key: str, bw_key: str) -> GapSplit | None:
    return plan_split_many([node], value_key, bw_key)


def _plan_relative(value_key: str, bw_key: str):
    def fn(node: ViewNode, bound: float | None) -> Measurement | None:
        if _k(node, value_key) is None or _k(node, bw_key) is None:
            return None
        m = mapped_sums(node)
        bw = m.get(bw_key, 0.0)
        plan = m.get(value_key, 0.0) - bw  # B/(W) = actual - plan (standard variant)
        if plan <= 0:
            return None
        split = plan_split(node, value_key, bw_key)
        # the alert figure IS the split's performance part (displayed precision): card, action text, lenses and the
        # close draft show the same cent (g14: -11.345,98 everywhere, never -11.345,97 beside -11.345,98)
        shown = split.performance if split is not None else bw
        return Measurement(
            cmp=bw / plan,
            value=shown,
            unit="k$",
            k_equiv=shown,
            threshold_in_unit=None if bound is None else bound * plan,
            plan=plan,
            split=split,
        )

    return fn


def _cci_pp(plan_key: str, label: str):
    """CCI% B/(W) <plan|LFY> in pp; k$ equivalent = pp x Revenue."""

    def fn(node: ViewNode, bound: float | None) -> Measurement | None:
        pp, rev = _k(node, plan_key), _k(node, "Revenue")
        if pp is None or rev is None or rev == 0:
            return None
        return Measurement(cmp=pp, value=pp, unit="pp", k_equiv=pp * rev, threshold_in_unit=bound)

    return fn


def _cci_contrib(base_key: str, bw_key: str):
    """TDS §6: (CCI_child - baseline CCI% of the parent x Rev_child); the children add up to the parent gap."""

    def fn(sums: Mapping[str, float], parent: ViewNode) -> float | None:
        cci_pct, bw = _k(parent, "CCI%"), _k(parent, bw_key)
        if cci_pct is None or bw is None:
            return None
        baseline = cci_pct - bw
        return _s(sums, "Contract CI") - baseline * _s(sums, "Revenue")

    return fn


def _missing(node: ViewNode, bound: float | None) -> Measurement | None:
    mr = _k(node, "Missing Revenues")
    if mr is None:
        return None
    return Measurement(cmp=mr, value=mr, unit="k$", k_equiv=mr, threshold_in_unit=bound)


def _unmapped(node: ViewNode, bound: float | None) -> Measurement | None:
    if not is_unmapped(node):
        return None
    sales, bw = _k(node, "Sales"), _k(node, "Sales B/(W) Plan")
    if sales is None or bw is None:
        return None
    plan = sales - bw
    return Measurement(cmp=plan, value=plan, unit="k$", k_equiv=plan, threshold_in_unit=bound)


METRICS: dict[str, Metric] = {
    m.id: m
    for m in (
        Metric(
            "rev_bw_plan_pct",
            "ratio",
            _plan_relative("Revenue", "Revenue B/(W) Plan"),
            lambda s, p: _s(s, "Revenue B/(W) Plan"),
            "Revenue B/(W) Plan / plan; plan = Revenue - B/(W); performance perimeter (without the 0 bucket)",
            True,
        ),
        Metric(
            "sales_bw_plan_pct",
            "ratio",
            _plan_relative("Sales", "Sales B/(W) Plan"),
            lambda s, p: _s(s, "Sales B/(W) Plan"),
            "Sales B/(W) Plan / plan; plan = Sales - B/(W); performance perimeter (without the 0 bucket)",
            True,
        ),
        Metric(
            "cci_bw_plan_pp",
            "pp",
            _cci_pp("CCI% B/(W) Plan", "plan"),
            _cci_contrib("CCI%", "CCI% B/(W) Plan"),
            "CCI% - CCI% Plan, in pp",
            True,
        ),
        Metric(
            "cci_bw_lfy_pp",
            "pp",
            _cci_pp("CCI% B/(W) LFY", "lfy"),
            _cci_contrib("CCI%", "CCI% B/(W) LFY"),
            "CCI% - CCI% LFY, in pp",
            True,
        ),
        Metric(
            "missing_rev_abs", "k$", _missing, lambda s, p: _s(s, "Missing Revenues"), "Missing Revenues, k$"
        ),
        Metric(
            "unmapped_plan",
            "k$",
            _unmapped,
            lambda s, p: _s(s, "Sales") - _s(s, "Sales B/(W) Plan"),
            "Sales Plan sitting in an unmapped (0) node",
        ),
    )
}


def is_unmapped(node: ViewNode) -> bool:
    """A non-root node whose label is the unassigned category (the root's label is None by construction)."""
    return bool(node.path) and node.label in UNMAPPED_LABELS
