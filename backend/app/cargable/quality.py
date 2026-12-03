"""Data-quality alerts of a cut (spec §6): is the SOURCE trustworthy enough to read the business alerts?

Rules and thresholds live in ``config/cargable/quality.yaml``; the logic of each check lives here (``CHECKS``). They are
kept apart from the business alerts (``alerts.py``) on purpose: a business alert says "this unit is below target", a quality
alert says "this number may not mean what you think". Severities are ALERTA / REVISAR / INFO.

Deterministic and read-only: every figure comes from the facts, never from an LLM.

TRACE: spec §2.6, §6
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from app.cargable import views
from app.cargable.alerts import _n, _pct, _signed
from app.cargable.ingest import DETAIL_COLS, HOUR_CATEGORIES
from app.cargable.paths import CONFIG_DIR
from app.cargable.repo import StoredLoad

QUALITY_PATH = CONFIG_DIR / "quality.yaml"
SEVERITY_ORDER = {"ALERTA": 0, "REVISAR": 1, "INFO": 2}
SEP = views.SEP
OVERFLOW_TOL = 1.0001  # a leaf whose categories add up to more than this share of its available hours overflows
MIN_LEAF_HOURS = 40  # leaves with fewer available hours are too small to quote as evidence


class QualityConfigError(ValueError):
    pass


@dataclass(frozen=True)
class QualityConfig:
    rules: dict[str, dict[str, Any]]
    top_n: int


@dataclass
class _Ctx:
    load: StoredLoad
    previous: StoredLoad | None
    period: str
    rule: dict[str, Any]
    top_n: int

    @property
    def leaves(self) -> pd.DataFrame:
        return self.load.fact[self.load.fact["period_type"] == self.period]

    @property
    def prev_leaves(self) -> pd.DataFrame:
        assert self.previous is not None
        return self.previous.fact[self.previous.fact["period_type"] == self.period]


def _share(num: float, den: float) -> float:
    return float(num / den) if den else 0.0


# ---------------------------------------------------------------------------------------------------- single cut
def _no_goal(c: _Ctx) -> list[dict[str, Any]]:
    d = c.leaves
    n = d[d["chg"].notna() & d["dynamic_goal"].isna() & d["official_target"].isna()]
    fte = float(n["fte"].sum())
    value = _share(fte, float(d["fte"].sum()))
    top = n.groupby("node_path")["fte"].sum().sort_values(ascending=False).head(c.top_n)
    return [{"value": value, "unit": "share",
             "evidence": {"fte": fte, "leaves": len(n), "top_nodes": [{"path": p, "fte": float(v)} for p, v in top.items()]},
             "vars": {"fte": _n(fte), "pct": _pct(value), "leaves": len(n)}}]


def _qtd_hours_without_fte(c: _Ctx) -> list[dict[str, Any]]:
    d = c.leaves
    n = d[(d["fte"].fillna(0) == 0) & (d["chg_hrs"].fillna(0) > 0)]
    value = _share(float(n["std_hrs"].sum()), float(d["std_hrs"].sum()))  # the share keeps every unit: it reconciles with the total
    n_shown = n[~n["l3"].isin(views.hidden_units())]  # ...but hidden units are never NAMED
    top = n_shown.groupby("node_path")["std_hrs"].sum().sort_values(ascending=False).head(c.top_n)
    units = sorted(n_shown["l3"].dropna().unique().tolist())
    return [{"value": value, "unit": "share",
             "evidence": {"hours": float(n["std_hrs"].sum()), "leaves": len(n), "units": units,
                          "top_nodes": [{"path": p, "hours": float(v)} for p, v in top.items()]},
             "vars": {"pct": _pct(value), "leaves": len(n), "units": ", ".join(units) or "—"}}]


def _category_overflow(c: _Ctx) -> list[dict[str, Any]]:
    cats = ["chg_hrs", *HOUR_CATEGORIES]
    d = c.leaves[c.leaves["std_hrs"] > 0]
    ratio = _share(float(d[cats].sum().sum()), float(d["std_hrs"].sum()))
    leaf = d[cats].sum(axis=1) / d["std_hrs"]
    worst = d[(leaf > OVERFLOW_TOL) & (d["std_hrs"] >= MIN_LEAF_HOURS)].assign(ratio=leaf).sort_values(
        "ratio", ascending=False).head(c.top_n)
    value = max(ratio - 1.0, 0.0)
    n_over = int((leaf > OVERFLOW_TOL).sum())
    return [{"value": value, "unit": "share",
             "evidence": {"ratio": ratio, "leaves_over": n_over,
                          "worst_leaves": [{"path": r["node_path"], "level": r["level"], "ratio": float(r["ratio"]),
                                            "std_hrs": float(r["std_hrs"])} for _, r in worst.iterrows()]},
             "vars": {"ratio": _pct(ratio), "excess": _pct(value), "leaves": n_over}}]


def _chg_over_capacity(c: _Ctx) -> list[dict[str, Any]]:
    d = c.leaves[c.leaves["std_hrs"] > 0]
    excess = (d["chg_hrs"] - d["std_hrs"]).clip(lower=0)
    value = _share(float(excess.sum()), float(d["std_hrs"].sum()))
    top = d.assign(excess=excess)[excess > 0].sort_values("excess", ascending=False).head(c.top_n)
    n_over = int((excess > 0).sum())
    return [{"value": value, "unit": "share",
             "evidence": {"hours": float(excess.sum()), "leaves": n_over,
                          "top_leaves": [{"path": r["node_path"], "level": r["level"], "chg": float(r["chg"]),
                                          "std_hrs": float(r["std_hrs"]), "excess_hrs": float(r["excess"])}
                                         for _, r in top.iterrows()]},
             "vars": {"pct": _pct(value), "hours": _n(float(excess.sum()), 0), "leaves": n_over}}]


def _negative_values(c: _Ctx) -> list[dict[str, Any]]:
    d = c.leaves
    fields = ("fte", "std_hrs", "chg_hrs")
    neg = d[(d["fte"] < 0) | (d["std_hrs"] < 0) | (d["chg_hrs"] < 0)]
    rows = [{"path": r["node_path"], "level": r["level"], "negative_fields": [f for f in fields if r[f] < 0],
             **{f: float(r[f]) for f in fields}} for _, r in neg.head(c.top_n).iterrows()]
    return [{"value": float(len(neg)), "unit": "count", "evidence": {"leaves": len(neg), "rows": rows},
             "vars": {"leaves": len(neg)}}]


def _not_assigned_share(c: _Ctx) -> list[dict[str, Any]]:
    dim, label = c.rule["dimension"], c.rule["label"]
    d = c.leaves
    seg = d[d[dim] == label]
    fte, std = float(seg["fte"].sum()), float(seg["std_hrs"].sum())
    value = _share(fte, float(d["fte"].sum()))
    chg = float(seg["chg_hrs"].sum() / std) if std > 0 else None
    mon = float(seg["mon_var_kusd"].sum())
    top = seg.groupby("node_path")["fte"].sum().sort_values(ascending=False).head(c.top_n)
    return [{"value": value, "unit": "share",
             "evidence": {"dimension": dim, "label": label, "fte": fte, "chg": chg, "mon_var_kusd": mon,
                          "top_nodes": [{"path": p, "fte": float(v)} for p, v in top.items()]},
             "vars": {"pct": _pct(value), "fte": _n(fte), "chg": _pct(chg) if chg is not None else "n/d",
                      "mon": _signed(mon)}}]


def _detail_coverage(c: _Ctx) -> list[dict[str, Any]]:
    d = c.leaves
    tot = float(d["fte"].sum())
    cov = {col: _share(float(d.loc[d[col].notna(), "fte"].sum()), tot) for col in DETAIL_COLS}
    value = 1.0 - min(cov.values()) if tot else 0.0
    partial = ", ".join(f"{col} {_pct(v)}" for col, v in cov.items() if v < 1.0 - 1e-9) or "—"
    return [{"value": value, "unit": "share", "evidence": {"coverage": cov},
             "vars": {"pct": _pct(value), "fields": partial}}]


# ---------------------------------------------------------------------------------------------- against the previous cut
def _node_fte(df: pd.DataFrame, depths: list[int]) -> dict[str, float]:
    parts = df["node_path"].str.split(SEP)
    out: dict[str, float] = {}
    for depth in depths:
        keep = parts.map(len) >= depth
        if not keep.any():
            continue
        key = parts[keep].map(lambda p, depth=depth: SEP.join(p[:depth]))
        out.update(df.loc[keep].groupby(key)["fte"].sum().to_dict())
    return out


def _fte_total_change(c: _Ctx) -> list[dict[str, Any]]:
    now, prv = float(c.leaves["fte"].sum()), float(c.prev_leaves["fte"].sum())
    delta = now - prv
    by = c.leaves.groupby("l3")["fte"].sum().sub(c.prev_leaves.groupby("l3")["fte"].sum(), fill_value=0.0)
    top = by.reindex(by.abs().sort_values(ascending=False).index).head(3)
    top_txt = ", ".join(f"{k} ({_signed(float(v))} FTE)" for k, v in top.items())
    return [{"value": abs(delta) / prv if prv else 0.0, "unit": "share",
             "evidence": {"fte_now": now, "fte_prev": prv, "delta": delta,
                          "services": [{"l3": k, "delta": float(v)} for k, v in top.items()]},
             "vars": {"delta": _signed(delta), "pct": f"{_signed(delta / prv * 100) if prv else 'n/d'} %",
                      "now": _n(now, 0), "prev": _n(prv, 0), "top": top_txt}}]


def _unit_fte_change(c: _Ctx) -> list[dict[str, Any]]:
    depths = [int(x) for x in c.rule.get("depths", [2, 3])]
    ratio = float(c.rule.get("dedupe_ratio", 0.8))
    floor = float(c.rule["threshold"]["revisar"])
    now, prv = _node_fte(c.leaves, depths), _node_fte(c.prev_leaves, depths)
    cands = []
    for path in set(now) | set(prv):
        a, b = now.get(path, 0.0), prv.get(path, 0.0)
        delta = a - b
        if abs(delta) < floor:
            continue
        event = "appears" if b == 0 else ("disappears" if a == 0 else ("grows" if delta > 0 else "drops"))
        cands.append({"path": path, "now": a, "prev": b, "delta": delta, "event": event})
    # one event, one alert: a parent is dropped when a child already explains most of its change in the same direction
    kept = [p for p in cands if not any(
        q["path"].startswith(p["path"] + SEP) and q["delta"] * p["delta"] > 0 and abs(q["delta"]) >= ratio * abs(p["delta"])
        for q in cands)]
    return [{"value": abs(p["delta"]), "unit": "FTE", "key": p["path"], "evidence": p,
             "vars": {"path": p["path"], "event": p["event"], "delta": _signed(p["delta"]), "now": _n(p["now"]),
                      "prev": _n(p["prev"])}} for p in sorted(kept, key=lambda p: -abs(p["delta"]))]


def _goal_rows(load: StoredLoad, period: str) -> dict[str, pd.Series]:
    g = load.goals[load.goals["period_type"] == period]
    out = {}
    for _, r in g.iterrows():
        out["Total Iberia" if r["scope"] == "total" else str(r["l3"])] = r
    return out


def _prev_source_mismatch(c: _Ctx) -> list[dict[str, Any]]:
    cur, prv = _goal_rows(c.load, c.period), _goal_rows(c.previous, c.period)  # type: ignore[arg-type]
    rows = []
    for label, r in cur.items():
        p = prv.get(label)
        if p is None or pd.isna(r.get("prev_chg")) or not (p["std_hrs"] or 0) > 0 or (r["fte"] or 0) <= 0:
            continue
        actual = float(p["chg_hrs"] / p["std_hrs"])
        rows.append({"node": label, "prev_source": float(r["prev_chg"]), "prev_cut": actual,
                     "diff_pp": abs(float(r["prev_chg"]) - actual) * 100})
    rows.sort(key=lambda x: -x["diff_pp"])
    value = rows[0]["diff_pp"] if rows else 0.0
    floor = float(c.rule["threshold"]["revisar"])
    bad = [r["node"] for r in rows if r["diff_pp"] >= floor][:3]
    return [{"value": value, "unit": "pp", "evidence": {"compared": len(rows), "worst": rows[: c.top_n]},
             "vars": {"pp": _n(value, 4), "nodes": ", ".join(bad) or "—"}}]


def _official_target_change(c: _Ctx) -> list[dict[str, Any]]:
    cur, prv = _goal_rows(c.load, c.period), _goal_rows(c.previous, c.period)  # type: ignore[arg-type]
    rows = []
    for label, r in cur.items():
        p = prv.get(label)
        if p is None or pd.isna(r["official_target"]) or pd.isna(p["official_target"]):
            continue
        rows.append({"node": label, "target": float(r["official_target"]), "target_prev": float(p["official_target"]),
                     "diff_pp": abs(float(r["official_target"]) - float(p["official_target"])) * 100})
    rows.sort(key=lambda x: -x["diff_pp"])
    value = rows[0]["diff_pp"] if rows else 0.0
    floor = float(c.rule["threshold"]["revisar"])
    changed = [r["node"] for r in rows if r["diff_pp"] >= floor][:3]
    return [{"value": value, "unit": "pp", "evidence": {"compared": len(rows), "worst": rows[: c.top_n]},
             "vars": {"pp": _n(value, 2), "nodes": ", ".join(changed) or "—"}}]


def _unit_with_people(c: _Ctx) -> list[dict[str, Any]]:
    """One finding per unit that must have no people (``hidden_units.yaml``), judged on the PTD leaves of the cut.

    It is an ALARM, not a report: the value is 1 (people present) or 0, and nothing about the unit's data is exposed (no FTE,
    no hours, no nodes). Any FTE in the unit is an ALERTA."""
    d = c.leaves
    out = []
    for unit in sorted(views.no_people_units()):
        has_people = bool(((d["l3"] == unit) & (d["fte"].fillna(0) > 0)).any())
        out.append({"value": 1.0 if has_people else 0.0, "unit": "flag", "key": unit,
                    "evidence": {"unit": unit}, "vars": {"unit": unit}})  # fmt: skip
    return out


CHECKS: dict[str, Callable[[_Ctx], list[dict[str, Any]]]] = {
    "unit-with-people": _unit_with_people,
    "no-goal": _no_goal,
    "qtd-hours-without-fte": _qtd_hours_without_fte,
    "category-overflow": _category_overflow,
    "chg-over-capacity": _chg_over_capacity,
    "negative-values": _negative_values,
    "not-assigned-share": _not_assigned_share,
    "detail-coverage": _detail_coverage,
    "fte-total-change": _fte_total_change,
    "unit-fte-change": _unit_fte_change,
    "prev-source-mismatch": _prev_source_mismatch,
    "official-target-change": _official_target_change,
}


# ------------------------------------------------------------------------------------------------------------ engine
def load_quality_config(path: Path | None = None) -> QualityConfig:
    raw = yaml.safe_load((path or QUALITY_PATH).read_text(encoding="utf-8"))
    rules: dict[str, dict[str, Any]] = {}
    for r in raw.get("rules") or []:
        rid = r.get("id")
        if rid not in CHECKS:
            raise QualityConfigError(f"unknown quality rule {rid!r} (known: {sorted(CHECKS)})")
        if rid in rules:
            raise QualityConfigError(f"duplicate quality rule {rid!r}")
        th = r.get("threshold") or {}
        if "alerta" not in th or "revisar" not in th:
            raise QualityConfigError(f"{rid}: threshold needs alerta and revisar")
        bad = set(r.get("periods", ["PTD", "QTD"])) - set(views.PERIODS)
        if bad:
            raise QualityConfigError(f"{rid}: bad periods {sorted(bad)}")
        if not r.get("message"):
            raise QualityConfigError(f"{rid}: message is required")
        rules[rid] = r
    return QualityConfig(rules=rules, top_n=int(raw.get("top_n", 5)))


def severity(value: float | None, th: dict[str, Any]) -> str | None:
    """ALERTA if value >= alerta; REVISAR if >= revisar; INFO if > info (default 0; ``info: null`` switches it off)."""
    if value is None or pd.isna(value):
        return None
    if th.get("alerta") is not None and value >= th["alerta"]:
        return "ALERTA"
    if th.get("revisar") is not None and value >= th["revisar"]:
        return "REVISAR"
    info = th.get("info", 0.0)
    if info is not None and value > info:
        return "INFO"
    return None


def _drop_hidden(obj: Any) -> Any:
    """Evidence without rows that belong to hidden units: a dict naming a node (``path`` / ``node``) under a hidden unit is
    removed from its list, and a hidden unit name is removed from a list of names."""
    if isinstance(obj, dict):
        return {k: _drop_hidden(v) for k, v in obj.items()}
    if isinstance(obj, list):
        hidden = views.hidden_units()
        kept = []
        for x in obj:
            if isinstance(x, str) and x in hidden:
                continue
            if isinstance(x, dict) and any(isinstance(x.get(k), str) and views.is_hidden_path(x[k]) for k in ("path", "node")):
                continue
            kept.append(_drop_hidden(x))
        return kept
    return obj


def evaluate_quality(load: StoredLoad, previous: StoredLoad | None = None,
                     cfg: QualityConfig | None = None) -> dict[str, Any]:
    """Quality findings of one cut. ``previous`` (the cut before) enables the rules that compare cuts; without it they are
    listed in ``summary.rules_not_evaluated`` (e.g. on the first cut)."""
    cfg = cfg or load_quality_config()
    findings: list[dict[str, Any]] = []
    not_evaluated: dict[str, str] = {}
    for rid, rule in cfg.rules.items():
        if rule.get("enabled", True) is False:
            continue
        if rule.get("needs_previous") and previous is None:
            not_evaluated[rid] = "no previous cut"
            continue
        for period in rule.get("periods", list(views.PERIODS)):
            for fd in CHECKS[rid](_Ctx(load, previous, period, rule, cfg.top_n)):
                sev = severity(fd["value"], rule["threshold"])
                if sev is None:
                    continue
                key = fd.get("key")
                if rid != "unit-with-people":  # the one finding that may name a hidden unit
                    if key and views.is_hidden_path(str(key)):
                        continue
                    fd = {**fd, "evidence": _drop_hidden(fd["evidence"])}
                findings.append({
                    "id": f"{rid}:{period}" + (f":{key}" if key else ""), "rule": rid, "rule_name": rule["name"],
                    "kind": "quality", "severity": sev, "period": period, "key": key, "value": fd["value"],
                    "unit": fd["unit"], "message": rule["message"].format(**fd["vars"]), "evidence": fd["evidence"],
                    "provisional": True,
                })
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["rule"], f["period"], f["key"] or ""))
    by_sev = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY_ORDER}
    by_rule = {rid: sum(1 for f in findings if f["rule"] == rid) for rid in cfg.rules}
    return views.clean({
        "load_id": load.load_id, "as_of": load.manifest.get("as_of", [None])[0],
        "previous_as_of": previous.manifest.get("as_of", [None])[0] if previous else None,
        "status": "provisional", "alerts": findings,
        "summary": {"total": len(findings), "by_severity": by_sev, "by_rule": by_rule,
                    "rules_not_evaluated": not_evaluated},
    })
