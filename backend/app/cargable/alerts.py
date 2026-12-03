"""Alerts by exception with their cause (spec §6). Rules live in ``config/cargable/alerts.yaml`` (one rule = one entry).

Deterministic: every figure comes from ``views`` (hence from ``kpis``); the LLM never computes or phrases a number here.
Alerts are evaluated on the EXACT variance (ADR A7); the text shows the report's convention.

TRACE: spec §6, ADR A5/A7
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from app.cargable import analysis, views
from app.cargable.ingest import HOUR_CATEGORIES
from app.cargable.kpis import CATEGORY_LABELS
from app.cargable.paths import CONFIG_DIR
from app.cargable.repo import StoredLoad

ALERTS_PATH = CONFIG_DIR / "alerts.yaml"
SEVERITY_ORDER = {"ALERTA": 0, "REVISAR": 1}
# var_prev_cut_pp: change of a node's chargeability against ITS OWN exact value in the previous cut (needs that cut)
KNOWN_METRICS = {"var_pp_exact", "mon_var_kusd", "var_prev_cut_pp"}
KNOWN_SCOPES = {"service", "unit", "level"}


class AlertConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    rules: list[dict[str, Any]]
    min_diff_pp: float
    top_children: int


def load_config(path: Path | None = None) -> Config:
    raw = yaml.safe_load((path or ALERTS_PATH).read_text(encoding="utf-8"))
    rules = raw.get("rules") or []
    ids = [r.get("id") for r in rules]
    if len(ids) != len(set(ids)):
        raise AlertConfigError(f"duplicate rule ids: {ids}")
    for r in rules:
        if r.get("metric") not in KNOWN_METRICS:
            raise AlertConfigError(f"{r.get('id')}: unknown metric {r.get('metric')!r}")
        bad = set(r.get("scopes", [])) - KNOWN_SCOPES
        if bad or not r.get("scopes"):
            raise AlertConfigError(f"{r.get('id')}: bad scopes {sorted(bad) or 'none given'}")
        th = r.get("threshold", {})
        if "alerta" not in th or "revisar" not in th:
            raise AlertConfigError(f"{r.get('id')}: threshold needs alerta and revisar")
    return Config(
        rules=rules,
        min_diff_pp=float(raw.get("category_cause", {}).get("min_diff_pp", 0.5)),
        top_children=int(raw.get("top_children", 3)),
    )


def _per_period(v: Any, period: str) -> float:
    return float(v[period]) if isinstance(v, dict) else float(v)


def _n(x: float, d: int = 1) -> str:
    """Spanish number format: 1.234,5"""
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(x: float) -> str:
    return f"{_n(x * 100)} %"


def _signed(x: float) -> str:
    return ("+" if x > 0 else "") + _n(x)


def _cause(
    row: dict[str, Any], children: list[dict[str, Any]], ref: dict[str, float], cfg: Config
) -> dict[str, Any]:
    mon = row.get("mon_var_kusd") or 0.0
    neg = sorted((c for c in children if (c.get("mon_var_kusd") or 0.0) < 0), key=lambda c: c["mon_var_kusd"])
    top = [
        {
            "label": c["label"],
            "mon_var_kusd": c["mon_var_kusd"],
            "fte": c["fte"],
            "chg": c["chg"],
            "share_of_node": (c["mon_var_kusd"] / mon) if mon < 0 else None,
        }
        for c in neg[: cfg.top_children]
    ]
    cat = None
    best = max(row["categories"].items(), key=lambda kv: (kv[1] or 0.0) - ref.get(kv[0], 0.0), default=None)
    if best and best[1] is not None:
        diff = (best[1] - ref.get(best[0], 0.0)) * 100
        if diff >= cfg.min_diff_pp:
            cat = {"category": best[0], "pct": best[1], "ref_pct": ref.get(best[0]), "diff_pp": diff}
    return {"top_children": top, "category": cat}


class _PrevIndex:
    """Exact hours of every organisation node, management level and (service, level) in the PREVIOUS cut, same period type.

    Compared with the source's 'Prev Chg %' (exact only on service totals and the root, hours-weighted estimate below
    that: 0.43 pp off on the root) this gives an exact previous value for ANY node.
    """

    COLS = ["std_hrs", "chg_hrs", *HOUR_CATEGORIES]

    def __init__(self, previous: StoredLoad, period: str):
        f = previous.fact[previous.fact["period_type"] == period]
        parts = f["node_path"].str.split(views.SEP)
        frames = []
        for d in range(1, 6):
            keep = parts.map(len) >= d
            if not keep.any():
                break
            key = parts[keep].map(lambda p, d=d: views.SEP.join(p[:d]))
            frames.append(f.loc[keep, self.COLS].groupby(key).sum(min_count=1))
        self.nodes = pd.concat(frames) if frames else pd.DataFrame(columns=self.COLS)
        self.levels = f.groupby("level")[self.COLS].sum(min_count=1)
        self.svc_level = f.groupby(["l3", "level"])[self.COLS].sum(min_count=1)
        self.as_of = previous.manifest["as_of"][0]

    @staticmethod
    def _stat(r: pd.Series) -> dict[str, Any] | None:
        std = r["std_hrs"]
        if pd.isna(std) or std <= 0 or pd.isna(r["chg_hrs"]):
            return None
        return {
            "chg": float(r["chg_hrs"] / std),
            "categories": {
                lab: (float(r[c] / std) if pd.notna(r[c]) else None) for c, lab in CATEGORY_LABELS.items()
            },
        }

    def node(self, path: str) -> dict[str, Any] | None:
        return self._stat(self.nodes.loc[path]) if path in self.nodes.index else None

    def level(self, level: str) -> dict[str, Any] | None:
        return self._stat(self.levels.loc[level]) if level in self.levels.index else None

    def service_level(self, l3: str, level: str) -> dict[str, Any] | None:
        return self._stat(self.svc_level.loc[(l3, level)]) if (l3, level) in self.svc_level.index else None


def _cause_prev(
    kind: str, row: dict[str, Any], path: str, children: list[dict[str, Any]], idx: _PrevIndex, cfg: Config
) -> dict[str, Any] | None:
    """Why a node dropped against the previous cut: the children that lost the most chargeable hours at their own previous
    rate (``available hours now x change in chargeability``) and the non-chargeable category that grew the most."""
    own = idx.level(row["label"]) if kind == "level" else idx.node(path)
    if own is None:
        return None
    drops = []
    for c in children:
        if c.get("direct"):
            continue
        p = idx.service_level(c["label"], row["label"]) if kind == "level" else idx.node(c["path"])
        if p is None or c.get("chg") is None or not c.get("std_hrs"):
            continue
        delta = c["chg"] - p["chg"]
        drops.append(
            {
                "label": c["label"],
                "var_prev_pp": delta * 100,
                "hours_delta": c["std_hrs"] * delta,
                "chg": c["chg"],
                "prev_chg": p["chg"],
            }
        )
    top = sorted((d for d in drops if d["hours_delta"] < 0), key=lambda d: d["hours_delta"])[
        : cfg.top_children
    ]
    cat = None
    best = max(
        ((lab, (now or 0.0) - (own["categories"].get(lab) or 0.0)) for lab, now in row["categories"].items()),
        key=lambda kv: kv[1],
        default=None,
    )
    if best and best[1] * 100 >= cfg.min_diff_pp:
        cat = {
            "category": best[0],
            "pct": row["categories"][best[0]],
            "prev_pct": own["categories"].get(best[0]),
            "diff_pp": best[1] * 100,
        }
    return {"prev_as_of": idx.as_of, "prev_chg": own["chg"], "top_children": top, "category": cat}


def _nodes(load: StoredLoad, period: str, max_depth: int) -> list[dict[str, Any]]:
    """Candidate nodes: services (depth 1), deeper units down to ``max_depth``, and management levels."""
    out: list[dict[str, Any]] = []
    root = views.tree(load, period)
    frontier = [(c, 1) for c in root["children"] if not c["direct"]]
    while frontier:
        row, depth = frontier.pop()
        t = views.tree(load, period, row["path"])
        out.append(
            {
                "kind": "service" if depth == 1 else "unit",
                "depth": depth,
                "path": row["path"],
                "row": row,
                "children": t["children"],
            }
        )
        if depth < max_depth:
            # every non-direct child is a unit to evaluate, also those without deeper units (their cause is "(directos)")
            frontier.extend((c, depth + 1) for c in t["children"] if not c["direct"])
    by_lvl = views.by_level(load, period)["rows"]
    matrix = views.service_by_level(load, period)["rows"]
    for r in by_lvl:
        kids = [{**m, "label": m["l3"]} for m in matrix if m["level"] == r["label"]]
        out.append({"kind": "level", "depth": 1, "path": f"level:{r['label']}", "row": r, "children": kids})
    return out


_CACHE: dict[tuple, dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


def evaluate_for(repo: Any, load: StoredLoad, period: str) -> dict[str, Any]:
    """``evaluate`` of one stored cut against its previous cut, with the default rules, computed once and then served from memory.

    The result is a pure function of the cut, the previous cut, the period and the rules file, so it is keyed by those (a new
    cut or an edited ``alerts.yaml`` gets a new key). The first call costs seconds (hundreds of aggregations); the rest are free.
    The returned dict is SHARED: callers must not mutate it.
    """
    prev_id = repo.previous_load_id(load.load_id)
    hidden_stamp = views.HIDDEN_UNITS_PATH.stat().st_mtime_ns if views.HIDDEN_UNITS_PATH.exists() else 0
    all_loads = repo.get_all()  # el ruido propio de cada nodo se mide sobre TODOS los cortes, no solo sobre dos
    key = (
        str(repo.root),
        load.load_id,
        prev_id,
        period,
        tuple(x.load_id for x in all_loads),
        ALERTS_PATH.stat().st_mtime_ns,
        hidden_stamp,
    )
    hit = _CACHE.get(key)
    if hit is not None:  # a hit never waits, even while another entry is being computed
        return hit
    with _CACHE_LOCK:  # one computation at a time: a second request for the SAME entry waits and then finds it
        hit = _CACHE.get(key)
        if hit is None:
            hit = _CACHE[key] = evaluate(
                load,
                period,
                previous=repo.get(prev_id) if prev_id else None,
                noise=analysis.volatility(all_loads, period),
            )
        return hit


def evaluate(
    load: StoredLoad,
    period: str,
    cfg: Config | None = None,
    previous: StoredLoad | None = None,
    noise: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Alerts of one cut. ``previous`` is the cut before it (needed by the ``var_prev_cut_pp`` rules, which are reported in
    ``summary.rules_not_evaluated`` when it is missing, e.g. on the first cut).

    ``noise`` (``analysis.volatility``) adds to every alert how much THAT node moves from cut to cut, so a drop can be
    read against the node's own history instead of against a single threshold for everybody: a unit of 40 people that
    swings +-8 pp every fortnight and one that never moves produce the same alert today. It does NOT change which alerts
    fire —the thresholds are still the provisional ones of ``alerts.yaml``, duda abierta 4— and a node with fewer than
    three cuts simply has no noise to report (``None``). Levels (``level:<name>``) are not in the map: it is keyed by
    organisation node.
    """
    cfg = cfg or load_config()
    views._check_period(period)
    ref = {lab: v["pct"] for lab, v in views.summary(load, period)["categories"].items()}
    max_depth = max((int(r.get("max_depth", 1)) for r in cfg.rules), default=1)
    nodes = _nodes(load, period, max_depth)
    idx = _PrevIndex(previous, period) if previous is not None else None
    merged: dict[
        tuple[str, str], dict[str, Any]
    ] = {}  # ONE alert per node: several rules on the same node are merged
    skipped = {"no_goal": 0, "small": 0, "below_min_abs": 0, "no_previous_value": 0}
    not_evaluated: dict[str, str] = {}
    evaluated = 0
    for rule in cfg.rules:
        vs_prev = rule["metric"] == "var_prev_cut_pp"
        if vs_prev and idx is None:
            not_evaluated[rule["id"]] = "no previous cut"
            continue
        th_a, th_r = (
            _per_period(rule["threshold"]["alerta"], period),
            _per_period(rule["threshold"]["revisar"], period),
        )
        for n in nodes:
            kind, row = n["kind"], n["row"]
            if kind not in rule["scopes"] or n["depth"] > int(rule.get("max_depth", 1)):
                continue
            if vs_prev:
                own = idx.level(row["label"]) if kind == "level" else idx.node(n["path"])
                if own is None or row["chg"] is None:
                    skipped["no_previous_value"] += 1
                    continue
                value = (row["chg"] - own["chg"]) * 100.0
            else:
                value = row.get(rule["metric"])
            if rule.get("requires_goal") and row["goal_source"] == "none":
                skipped["no_goal"] += 1
                continue
            if value is None:
                continue
            if (row["fte"] or 0) < float(rule.get("min_fte", 0)):
                skipped["small"] += 1
                continue
            evaluated += 1
            sev = "ALERTA" if value <= th_a else ("REVISAR" if value <= th_r else None)
            if sev is None:
                continue
            if abs(row.get("mon_var_kusd") or 0.0) < _per_period(rule.get("min_abs", 0), period):
                skipped["below_min_abs"] += 1
                continue
            cause = _cause(row, n["children"], ref, cfg)
            cause_prev = _cause_prev(kind, row, n["path"], n["children"], idx, cfg) if vs_prev else None
            top1 = cause["top_children"][0] if cause["top_children"] else None
            top1_txt = (
                f"{top1['label']} ({_signed(top1['mon_var_kusd'])} $K)"
                if top1
                else "sin aportación negativa destacada"
            )
            cat_txt = "sin categoría no cargable que destaque"
            if cause_prev:
                d1 = cause_prev["top_children"][0] if cause_prev["top_children"] else None
                top1_txt = (
                    f"{d1['label']} ({_signed(d1['var_prev_pp'])} pp, {_signed(d1['hours_delta'])} h)"
                    if d1
                    else "ninguna unidad destaca"
                )
                if cause_prev["category"]:
                    c = cause_prev["category"]
                    cat_txt = f"el tiempo de {c['category']} sube {_n(c['diff_pp'])} pp"
            text = rule["action_template"].format(
                scope={"unit": n["path"], "level": f"Nivel {row['label']}"}.get(kind, row["label"]),
                chg=_pct(row["chg"]) if row["chg"] is not None else "n/d",
                goal=_pct(row["goal"]) if row["goal"] is not None else "n/d",
                source={"official": "oficial", "dynamic": "dinámico", "none": "—"}[row["goal_source"]],
                var=_signed(row["var_pp"]) if row["var_pp"] is not None else "n/d",
                var_prev=_signed(value) if vs_prev else "n/d",
                prev_chg=_pct(cause_prev["prev_chg"]) if cause_prev else "n/d",
                cat=cat_txt,
                mon=_signed(row["mon_var_kusd"] or 0.0),
                top1=top1_txt,
            )
            unit = "$K" if rule["metric"] == "mon_var_kusd" else "pp"
            # each rule keeps its own text: in a merged alert the headline follows the most severe rule, the rest stay here
            hit = {
                "rule": rule["id"],
                "rule_name": rule["name"],
                "severity": sev,
                "value": value,
                "unit": unit,
                "reason": f"{_n(value)} {unit} <= {_n(th_a if sev == 'ALERTA' else th_r)} {unit}",
                "action": text,
            }
            key = (kind, n["path"])
            if key not in merged:
                merged[key] = {
                    "id": f"{period}:{kind}:{n['path']}",
                    "severity": sev,
                    "kind": kind,
                    "depth": n["depth"],
                    "path": n["path"],
                    # the same unit name exists under several services ("AI and Data"): units show their full path
                    "label": n["path"] if kind == "unit" else row["label"],
                    "period": period,
                    "goal_source": row["goal_source"],
                    # source only reports goals on service totals and the root: elsewhere it is an hours-weighted estimate
                    "goal_is_estimate": row["goal_source"] == "dynamic",
                    "chg": row["chg"],
                    "goal": row["goal"],
                    "var_pp": row["var_pp"],
                    "var_pp_exact": row["var_pp_exact"],
                    "mon_var_kusd": row["mon_var_kusd"],
                    "fte": row["fte"],
                    "cause": cause,
                    "cause_prev": cause_prev,
                    # cuanto se mueve ESTE nodo por corte: no cambia el umbral, dice si el salto es excepcional para el
                    "noise": (noise or {}).get(n["path"]),
                    "action": text,
                    "hits": [hit],
                    "provisional": True,
                }
            else:
                m = merged[key]
                m["hits"].append(hit)
                if cause_prev:
                    m["cause_prev"] = cause_prev
                if SEVERITY_ORDER[sev] < SEVERITY_ORDER[m["severity"]]:
                    m["severity"], m["action"] = sev, text  # the text follows the most severe rule
    alerts = sorted(
        merged.values(),
        key=lambda a: (
            SEVERITY_ORDER[a["severity"]],
            a["mon_var_kusd"] if a["mon_var_kusd"] is not None else 0.0,
        ),
    )
    by_sev = {s: sum(1 for a in alerts if a["severity"] == s) for s in SEVERITY_ORDER}
    by_rule = {
        r["id"]: sum(1 for a in alerts if any(h["rule"] == r["id"] for h in a["hits"])) for r in cfg.rules
    }
    return views.clean(
        {
            "load_id": load.load_id,
            "period": period,
            "as_of": load.manifest.get("as_of", [None])[0],
            "status": "provisional",
            "alerts": alerts,
            "summary": {
                "total": len(alerts),
                "by_severity": by_sev,
                "by_rule": by_rule,
                "evaluated": evaluated,
                "skipped": skipped,
                "previous_as_of": idx.as_of if idx else None,
                "rules_not_evaluated": not_evaluated,
            },
        }
    )
