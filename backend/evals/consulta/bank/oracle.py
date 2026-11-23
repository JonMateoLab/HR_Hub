"""Oracle of the Consulta evaluation bank: computes the GROUND TRUTH of every case spec straight from the engine
(repo.aggregate + app.engine.kpis), never typed by hand. Output: oracle.json (values, rankings, counts).

Run (from backend/):  PYTHONPATH=. uv run python evals/consulta/bank/oracle.py [--only id1,id2]

Spec grammar (see README): metrics, comparison, perimeter, exclude, small_accounts, group_by, order, top_n,
condition, materiality, output (scalar|ranking|members|count|breakdown|bridge|explain|action|none), variants.
Units: k$ (Sales, Revenue, CCI, plans, B/(W), backlog) vs k€ (Restated, Prior Year, GILC); ratios stored as fractions.
"""

from __future__ import annotations

import json
import operator
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # backend/
from evals.consulta.bank.common import BACKEND, BANK_YAML, ORACLE_JSON  # noqa: E402

CLIENT = "Master Client Level 1 Name"
OPS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}
NON_CLIENT_LABELS = ("Not Assigned", "0")  # small-accounts portfolio rows (K-074), not real clients
# g18 plausibility gate (app/analysis/materiality.py): a pp beyond ±100 or a ratio beyond ±1.000 % is an artefact of an
# unstable base, never a ranked result. Only RANKINGS ordered by a ratio / pp metric apply it (counts do not).
MAX_PP, MAX_RATIO = 1.0, 10.0
VIEWS_DIR = BACKEND / "config" / "views"
RANK_MIN_BASE = next(
    (float(p["value"]) for p in yaml.safe_load((BACKEND / "config" / "params.yaml").read_text(encoding="utf-8")).get("params", []) if p.get("id") == "rank_min_base"),
    50.0,
)  # documented materiality floor (k$ / k€), editable in /config


def block_sub_inds(code: str) -> list[str]:
    """Sub-Ind set of a Responsable block, read from the portal lens views (config/views/responsable-<code>.yaml):
    the perimeter Consulta uses for «cartera JMP» (known-issues g16: the lenses rule; D6 is an open business decision)."""
    raw = yaml.safe_load((VIEWS_DIR / f"responsable-{code.lower()}.yaml").read_text(encoding="utf-8"))
    return list((raw.get("filters", {}).get("Sub-Ind") or {}).get("include") or [])


def with_lens_variants(spec: dict) -> dict:
    """g16 / D6: a Portfolio PTF.<block> perimeter has a second, documented reading: the block lens (Sub-Ind set). The
    product answers with the lens; both readings are accepted (the grader keeps the best)."""
    port = (spec.get("perimeter") or {}).get("Portfolio") or []
    if len(port) != 1 or not port[0].startswith("PTF."):
        return spec
    code = port[0].split(".", 1)[1]
    if not (VIEWS_DIR / f"responsable-{code.lower()}.yaml").exists():
        return spec
    per = {k: v for k, v in spec["perimeter"].items() if k != "Portfolio"}
    per["Block"] = [code]
    return {**spec, "variants": [*(spec.get("variants") or []), {"perimeter": per}]}


# ---------------------------------------------------------------- metric registry
def _registry():
    from app.engine import kpis as K

    def _s(sums, col):
        return K._s(sums, col)

    def ratio(num: str, den: str):
        return lambda s: None if _s(s, den) == 0 else _s(s, num) / _s(s, den)

    derived: dict[str, tuple[tuple[str, ...], Callable, str]] = {
        "Revenue vs Plan %": (("Revenue B/(W) Plan", "Revenue Plan"), ratio("Revenue B/(W) Plan", "Revenue Plan"), "pct"),
        "Sales vs Plan %": (("Sales B/(W) Plan", "Sales Plan"), ratio("Sales B/(W) Plan", "Sales Plan"), "pct"),
        "Backlog Months": (("Current FY Backlog", "Revenue"), ratio("Current FY Backlog", "Revenue"), "months"),
        "Revenue vs LFY %": (("Revenue Restated", "Revenue Prior Year"), lambda s: None if _s(s, "Revenue Prior Year") == 0 else _s(s, "Revenue Restated") / _s(s, "Revenue Prior Year") - 1, "pct"),
        "Contract CI vs Plan": (("Contract CI", "Contract CI Plan"), lambda s: _s(s, "Contract CI") - _s(s, "Contract CI Plan"), "k$"),
        "Revenue Plan Attainment %": (("Revenue", "Revenue Plan"), ratio("Revenue", "Revenue Plan"), "pct"),
        "B2B B/(W) Plan": (("Sales", "Revenue", "Sales Plan", "Revenue Plan"), lambda s: None if _s(s, "Revenue") == 0 or _s(s, "Revenue Plan") == 0 else _s(s, "Sales") / _s(s, "Revenue") - _s(s, "Sales Plan") / _s(s, "Revenue Plan"), "ratio"),  # B2B minus its plan (a multiple, in x)
        "Share of Revenue": (("Revenue",), lambda s: _s(s, "Revenue"), "k$"),  # share is computed at group level
    }
    ratio_kpis_undefined_if_den0 = {
        "CCI%": "Revenue",
        "B2B": "Revenue",
        "Rev GILC%": "Revenue Prior Year",
        "Sales GILC%": "Sales Prior Year",
        "CCI% Plan": "Revenue Plan",
        "CCI% LFY": "Revenue Prior Year",
    }

    def lookup(name: str) -> tuple[tuple[str, ...], Callable, str]:
        if name in derived:
            return derived[name]
        if name in K.KPI_BY_KEY:
            spec = K.KPI_BY_KEY[name]
            den = ratio_kpis_undefined_if_den0.get(name)
            if den:
                return (
                    spec.inputs,
                    lambda s, f=spec.fn, d=den: None if _s(s, d) == 0 else f(s),
                    spec.unit,
                )
            if name in ("CCI% B/(W) Plan",):
                return spec.inputs, lambda s, f=spec.fn: None if _s(s, "Revenue") == 0 or _s(s, "Revenue Plan") == 0 else f(s), spec.unit
            if name in ("CCI% B/(W) LFY",):
                return spec.inputs, lambda s, f=spec.fn: None if _s(s, "Revenue") == 0 or _s(s, "Revenue Prior Year") == 0 else f(s), spec.unit
            return spec.inputs, spec.fn, spec.unit
        raw = {**K.COLUMN_CURRENCY, "Sales Plan": "k$"}
        if name in raw:  # raw Book1 column
            return (name,), (lambda s, c=name: _s(s, c)), raw[name]
        raise KeyError(f"unknown metric {name!r}")

    return lookup


class Oracle:
    def __init__(self) -> None:
        import app.api.main  # noqa: F401  (registers the app, like the real runner)
        from app.api.state import AppState

        self.state = AppState()
        self.repo = self.state.repo
        self.lookup = _registry()
        self._cache: dict[str, list[dict]] = {}

    # ------------------------------------------------------------ plumbing
    def _filters(self, spec: dict) -> dict:
        f: dict[str, dict] = {}
        for d, vals in (spec.get("perimeter") or {}).items():
            if d == "Block":  # pseudo-dimension: Responsable block = its Sub-Ind lens set
                f.setdefault("Sub-Ind", {})["include"] = [x for c in vals for x in block_sub_inds(c)]
                continue
            f.setdefault(d, {})["include"] = list(vals)
        for d, vals in (spec.get("exclude") or {}).items():
            f.setdefault(d, {})["exclude"] = list(vals)
        sa = spec.get("small_accounts")
        if sa == "exclude":
            f.setdefault("Sub-CG", {}).setdefault("exclude", []).append("0")
        elif sa == "only":
            f.setdefault("Sub-CG", {})["include"] = ["0"]
        if spec.get("group_by") == CLIENT and spec.get("real_clients_only", True):
            ex = f.setdefault(CLIENT, {}).setdefault("exclude", [])
            ex.extend(x for x in NON_CLIENT_LABELS if x not in ex)
        return f

    def _cols(self, metrics: list[str]) -> list[str]:
        cols: list[str] = []
        for m in metrics:
            cols += [c for c in self.lookup(m)[0] if c != "Portfolio count"]
            cols += self._base_cols(m)
        return list(dict.fromkeys(cols))

    @staticmethod
    def _base_cols(metric: str) -> list[str]:
        """Denominator columns that make a ratio / pp metric material (see `_material`); [] for additive metrics."""
        from app.engine import kpis as K

        spec = K.KPI_BY_KEY.get(metric)
        if spec is None or spec.unit not in ("ratio", "pp"):
            return []
        cols: list[str] = []
        for num, den in spec.ratio_pairs:
            cols += den
            if any(c.endswith("Prior Year") for c in den):
                cols += [c for c in num if c.endswith("Restated")]
        return cols

    def _agg(self, cols: list[str], group_by: list[str], filters: dict) -> list[dict]:
        from app.semantic.request import coerce_request

        req = {"measures": cols, "group_by": group_by, "filters": filters}
        return self.repo.aggregate(coerce_request(req))

    def _groups(self, spec: dict, metrics: list[str]) -> tuple[list[dict], dict]:
        """[{label, sums, values{metric: v|None}}] + total values; scoped by perimeter/exclude."""
        filters = self._filters(spec)
        gb = spec.get("group_by")
        cols = self._cols(metrics)
        if gb == "Block":  # «cartera» = the Responsable block (D-CARTERA): the Sub-Ind sets of the portal lenses, one group per block
            return self._block_groups(cols, metrics, filters)
        rows = self._agg(cols, [gb] if gb else [], filters)
        total_rows = self._agg(cols, [], filters)[0]
        out = []
        for r in rows if gb else []:
            sums = {c: float(r.get(c) or 0.0) for c in cols}
            out.append(
                {
                    "label": "(vacío)" if r.get(gb) is None else str(r.get(gb)),
                    "sums": sums,
                    "values": {m: self.lookup(m)[1](sums) for m in metrics},
                    "n_rows": r.get("_n_rows"),
                }
            )
        tsums = {c: float(total_rows.get(c) or 0.0) for c in cols}
        total = {m: self.lookup(m)[1](tsums) for m in metrics}
        return out, {"sums": tsums, "values": total, "n_rows": total_rows.get("_n_rows")}

    def _block_groups(self, cols: list[str], metrics: list[str], filters: dict) -> tuple[list[dict], dict]:
        by_ind = self._agg(cols, ["Sub-Ind"], filters)
        out = []
        for code in sorted(p.stem.split("-", 1)[1].upper() for p in VIEWS_DIR.glob("responsable-*.yaml")):
            members = set(block_sub_inds(code))
            part = [r for r in by_ind if r.get("Sub-Ind") in members]
            if not part:
                continue
            sums = {c: sum(float(r.get(c) or 0.0) for r in part) for c in cols}
            out.append({"label": code, "sums": sums, "values": {m: self.lookup(m)[1](sums) for m in metrics}, "n_rows": sum(int(r.get("_n_rows") or 0) for r in part)})
        total_rows = self._agg(cols, [], filters)[0]
        tsums = {c: float(total_rows.get(c) or 0.0) for c in cols}
        return out, {"sums": tsums, "values": {m: self.lookup(m)[1](tsums) for m in metrics}, "n_rows": total_rows.get("_n_rows")}

    def _material(self, sums: dict, metric: str) -> bool:
        """g18 materiality of a ratio / pp ranking: every denominator of the KPI (and the Restated numerator of a vs-LFY
        pair) is at least `rank_min_base` (config/params.yaml, 50) in absolute value; additive metrics are never filtered."""
        return all(abs(sums.get(c, 0.0)) >= RANK_MIN_BASE for c in self._base_cols(metric))

    def _units(self, metrics: list[str]) -> dict[str, str]:
        return {m: self.lookup(m)[2] for m in metrics}

    # ------------------------------------------------------------ evaluation
    def evaluate(self, spec: dict) -> dict[str, Any]:
        spec = with_lens_variants(spec)
        base = self._evaluate_one(spec)
        variants = []
        for v in spec.get("variants") or []:
            merged = {**{k: val for k, val in spec.items() if k != "variants"}, **v}
            variants.append(self._evaluate_one(merged))
        base["variants"] = variants
        return base

    def _evaluate_one(self, spec: dict) -> dict[str, Any]:
        kind = spec.get("output", "scalar")
        if kind == "none":
            return {"kind": "none", "ok": True}
        metrics = list(spec.get("metrics") or [])
        also = list(spec.get("also") or [])
        res: dict[str, Any] = {"kind": kind, "ok": True, "metrics": metrics, "also": also, "units": self._units(metrics + also)}
        allm = list(dict.fromkeys(metrics + also + self._extra_metrics(spec)))
        if kind == "scalar":
            _, tot = self._groups({**spec, "group_by": None}, allm)
            res["scalar"] = {m: tot["values"][m] for m in metrics}
            res["scalar_also"] = {m: tot["values"][m] for m in also}
            res["n_rows"] = tot["n_rows"]
            if any(v is None for v in res["scalar"].values()):
                res["ok"], res["why"] = False, "undefined metric in perimeter"
            if (tot["n_rows"] or 0) == 0:
                res["ok"], res["why"] = False, "empty perimeter"
            return res
        if kind == "bridge":
            return self._bridge(spec, res)
        if kind == "explain":
            return self._explain(spec, res)
        if kind == "action":
            return self._action(spec, res)
        # group-based kinds
        gb = spec.get("group_by")
        if not gb:
            return {**res, "ok": False, "why": "group_by required"}
        order = spec.get("order") or {"by": metrics[0], "dir": "desc"}
        allm = list(dict.fromkeys(allm + [order["by"]] + ([spec["condition"]["metric"]] if spec.get("condition") else []) + ([spec["materiality"]["metric"]] if spec.get("materiality") else [])))
        groups, tot = self._groups(spec, allm)
        res["total"] = {m: tot["values"].get(m) for m in metrics}
        res["units"] = self._units(list(dict.fromkeys(metrics + also + [order["by"]])))
        res["n_groups_raw"] = len(groups)
        mat = spec.get("materiality")
        if mat:
            lo = float(mat.get("min", 0))
            groups = [g for g in groups if abs(g["values"][mat["metric"]] or 0.0) >= lo]
            res["materiality"] = mat
        cond = spec.get("condition")
        alt_count = None
        if cond:
            op = OPS[cond["op"]]
            met = cond["metric"]
            thr = float(cond["value"])
            defined = [g for g in groups if g["values"][met] is not None]
            hit = [g for g in defined if op(g["values"][met], thr)]
            # alt basis: undefined ratios (denominator 0) read as 0 by the Excel guard
            alt_hit = hit + [g for g in groups if g["values"][met] is None and op(0.0, thr)]
            alt_count = len(alt_hit)
            groups = hit
            res["condition"] = cond
            res["n_defined"] = len(defined)
        key = order["by"]
        direction = order.get("dir", "desc")
        groups = [g for g in groups if g["values"][key] is not None]
        if kind == "ranking" and spec.get("plausible", True) and self.lookup(key)[2] in ("pp", "ratio"):
            res["immaterial_excluded"] = sum(1 for g in groups if not self._material(g["sums"], key))
            groups = [g for g in groups if self._material(g["sums"], key)]
            lim = MAX_PP if self.lookup(key)[2] == "pp" else MAX_RATIO
            res["implausible_excluded"] = sum(1 for g in groups if abs(g["values"][key]) > lim)
            if spec.get("implausible", True):  # `implausible: false`: the engine SHOWS an outlier it flags («valor atípico»), it does not drop it
                groups = [g for g in groups if abs(g["values"][key]) <= lim]
        if direction == "abs":  # the biggest moves in either direction (rules.lfy_order: the meeting's «más desviación»)
            groups.sort(key=lambda g: (-abs(g["values"][key]), g["label"]))
        else:
            groups.sort(key=lambda g: (g["values"][key], g["label"]), reverse=direction == "desc")
        res["count"] = len(groups)
        if alt_count is not None:
            res["alt_count"] = alt_count
        top = spec.get("top_n")
        shown = groups[: int(top)] if top else groups
        if kind in ("members", "breakdown") and not top:
            shown = groups[:15]
        if kind == "count":
            shown = groups[:10]
        res["order"] = order
        res["rows"] = [{"label": g["label"], "values": {m: g["values"].get(m) for m in dict.fromkeys(metrics + also + [key])}} for g in shown]
        if any(g["label"] == "0" for g in shown):  # small-accounts bucket may be omitted (with a notice) by the engine
            no0 = [g for g in groups if g["label"] != "0"][: len(shown) if top else 15]
            res["rows_no0"] = [{"label": g["label"], "values": {m: g["values"].get(m) for m in dict.fromkeys(metrics + also + [key])}} for g in no0]
        if kind == "breakdown":
            denom = sum(g["values"][metrics[0]] or 0.0 for g in groups) if metrics else 0
            res["sum_first_metric"] = denom
        if kind == "ranking" and not groups:
            res["ok"], res["why"] = False, "empty ranking"
        if kind in ("count",) and res["count"] == 0 and spec.get("allow_zero") is not True:
            res["ok"], res["why"] = False, "zero count (use allow_zero or fix the threshold)"
        if kind == "members" and res["count"] == 0:
            res["ok"], res["why"] = False, "no members"
        return res

    def _extra_metrics(self, spec: dict) -> list[str]:
        out = []
        for k in ("gap_metric",):
            if spec.get(k):
                out.append(spec[k])
        for lst in spec.get("lists") or []:
            out.append(lst["metric"])
        return out

    # ------------------------------------------------------------ composite kinds
    def _bridge(self, spec: dict, res: dict) -> dict:
        """Revenue Plan -> small accounts (Sub-CG 0) -> contribution per Sub-CG -> Revenue (real)."""
        m = spec.get("bridge_metric", "Revenue")
        plan_m, gap_m = {"Revenue": ("Revenue Plan", "Revenue B/(W) Plan"), "Sales": ("Sales Plan", "Sales B/(W) Plan")}[m]
        by = spec.get("group_by", "Sub-CG")
        groups, tot = self._groups({**spec, "group_by": by}, [m, plan_m, gap_m])
        small = next((g for g in groups if g["label"] == "0"), None)
        rest = sorted((g for g in groups if g["label"] != "0"), key=lambda g: g["values"][gap_m])
        res["scalar"] = {plan_m: tot["values"][plan_m], m: tot["values"][m], gap_m: tot["values"][gap_m]}
        res["small_accounts"] = None if small is None else small["values"][gap_m]
        res["rows"] = [{"label": g["label"], "values": {gap_m: g["values"][gap_m]}} for g in rest]
        res["order"] = {"by": gap_m, "dir": "asc"}
        res["units"] = {plan_m: "k$", m: "k$", gap_m: "k$"}
        res["metrics"] = [plan_m, m]
        res["top_k"] = int(spec.get("top_n", 3))
        return res

    def _explain(self, spec: dict, res: dict) -> dict:
        """Why is <gap_metric> what it is: total + worst contributors by <group_by> + margin driver."""
        gm = spec["gap_metric"]
        drivers = [d for d in ("CCI% B/(W) Plan", "B2B") if gm.startswith(("Revenue", "Sales", "Contract"))]
        if gm.startswith("CCI%"):
            drivers = ["Revenue B/(W) Plan"]
        pp_gap = gm.startswith("CCI%")
        groups, tot = self._groups(spec, list(dict.fromkeys([gm, *drivers])))
        groups = [g for g in groups if g["values"][gm] is not None]
        order = spec.get("order", {"by": gm, "dir": "asc"})
        k = int(spec.get("top_n", 3))
        rev = order.get("dir") == "desc"
        ranked = groups
        if pp_gap:
            # a pp / ratio gap is only ranked on a material base and inside ±100 pp (g18, app/analysis/materiality.py)
            ranked = [g for g in groups if self._material(g["sums"], gm) and abs(g["values"][gm]) <= MAX_PP]
        ranked = sorted(ranked, key=lambda g: (g["values"][gm], g["label"]), reverse=rev)
        res["scalar"] = {gm: tot["values"][gm]}
        res["scalar_also"] = {d: tot["values"].get(d) for d in drivers}
        res["rows"] = [{"label": g["label"], "values": {gm: g["values"][gm]}} for g in ranked[:k]]
        res["order"] = order
        if any(g["label"] == "0" for g in ranked[:k]):
            res["rows_no0"] = [{"label": g["label"], "values": {gm: g["values"][gm]}} for g in ranked if g["label"] != "0"][:k]
        res["metrics"] = [gm]
        res["units"] = self._units([gm, *drivers])
        if tot["n_rows"] == 0 or not res["rows"]:
            res["ok"], res["why"] = False, "empty explain"
        return res

    def _action(self, spec: dict, res: dict) -> dict:
        items = []
        for lst in spec["lists"]:
            sub = {**spec, "group_by": lst["by"], "perimeter": {**(spec.get("perimeter") or {}), **(lst.get("perimeter") or {})}}
            where = lst.get("where")  # «cola larga»: a list of the groups whose own measure is under a threshold (config long_tail_k)
            groups, _ = self._groups(sub, [lst["metric"], *([where["metric"]] if where else [])])
            groups = [g for g in groups if g["values"][lst["metric"]] is not None and (g["values"][lst["metric"]] != 0)]
            if where:
                groups = [g for g in groups if g["values"][where["metric"]] is not None and OPS[where["op"]](g["values"][where["metric"]], float(where["value"]))]
            groups.sort(key=lambda g: (g["values"][lst["metric"]], g["label"]), reverse=lst.get("dir", "desc") == "desc")
            for g in groups[: int(lst.get("top_n", 3))]:
                items.append({"label": g["label"], "metric": lst["metric"], "value": g["values"][lst["metric"]], "list": lst.get("name", lst["metric"])})
        res["items"] = items
        res["units"] = self._units([lst_["metric"] for lst_ in spec["lists"]])
        if not items:
            res["ok"], res["why"] = False, "no action items"
        return res


def main() -> None:
    only = None
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
    bank = yaml.safe_load(BANK_YAML.read_text(encoding="utf-8"))
    cases = bank["cases"]
    orc = Oracle()
    out: dict[str, Any] = {}
    bad: list[str] = []
    for c in cases:
        if only and c["id"] not in only:
            continue
        spec = c.get("spec") or {}
        try:
            r = orc.evaluate(spec)
        except Exception as e:  # noqa: BLE001
            r = {"kind": spec.get("output"), "ok": False, "why": f"{type(e).__name__}: {e}"}
        out[c["id"]] = r
        needs = (spec.get("output", "scalar") != "none")
        if needs and not r.get("ok"):
            bad.append(f"{c['id']}: {r.get('why')}")
    ORACLE_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    computed = sum(1 for c in cases if (c.get("spec") or {}).get("output", "scalar") != "none" and out.get(c["id"], {}).get("ok"))
    behav = sum(1 for c in cases if (c.get("spec") or {}).get("output") == "none")
    print(f"cases={len(cases)} oracle_computed={computed} behaviour_only={behav} failed={len(bad)}")
    for b in bad:
        print("  FAIL", b)


if __name__ == "__main__":
    main()
