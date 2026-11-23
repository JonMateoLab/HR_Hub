"""One "so what" sentence per lens (R1): a deterministic template over figures the engine already put in the page's
own sections. No LLM, no arithmetic beyond one share (small accounts / total gap) taken over the engine's figures.

Every figure printed in the sentence is also returned in `figures` (same V objects as the sections), so a test can
check that each one equals the engine's figure and that the text carries no other number.

TRACE: REQ FR-06; ADR-0026 (one hero, one line that matters); UX audit R1
"""

from __future__ import annotations

from typing import Any

from app.api.lens_models import Section
from app.lenses.common import v, vc

Fig = dict[str, Any]


def _sg(x: Fig) -> Fig:
    """Signed display: a gain carries an explicit "+" (the engine's display only carries the minus)."""
    if x.get("value") is not None and x["value"] > 0 and not x["display"].startswith("+"):
        return {**x, "display": "+" + x["display"]}
    return x


class _Line:
    """Builds the text and the list of figures together, so they cannot drift apart."""

    def __init__(self) -> None:
        self.figures: list[Fig] = []

    def f(self, x: Fig | None, signed: bool = True) -> str:
        assert x is not None
        out = _sg(x) if signed else x
        self.figures.append(out)
        return out["display"]


def _data(sections: list[Section], sid: str) -> dict | None:
    return next((s.data for s in sections if s.id == sid), None)


def _kpi(sections: list[Section], key: str) -> dict | None:
    h = _data(sections, "headline")
    return next((k for k in (h or {}).get("kpis", []) if k["key"] == key), None)


def _val(x: Fig | None) -> float | None:
    return None if x is None else x.get("value")


def cg_lead(sections: list[Section]) -> tuple[str, list[Fig]] | None:
    k, bridge = _kpi(sections, "Revenue"), _data(sections, "bridge")
    if not k or not k.get("vs_plan"):
        return None
    ln = _Line()
    split = k.get("split")
    worst = None
    if bridge:
        adverse = [s for s in bridge["steps"] if s["kind"] == "contributor" and (_val(s["value"]) or 0) < 0]
        worst = min(adverse, key=lambda s: s["value"]["value"], default=None)
    if not split:
        text = f"Revenue {ln.f(k['vs_plan'])} frente a plan"
        if worst:
            text += f", con {worst['label']} como mayor desviación ({ln.f(worst['value'])})"
        return text + ".", ln.figures
    total, small, perf = split["total"], split["small_accounts"], split["performance"]
    if (_val(total) or 0) < 0 and (_val(small) or 0) < 0:
        share = v(small["value"] / total["value"], "ratio")
        if share["value"] >= 50:
            # build in reading order so the figures list follows the sentence
            ln = _Line()
            t = ln.f(total)
            s_ = ln.f(small)
            sh = ln.f(share, signed=False)
            p = ln.f(perf)
            tail = f", con {worst['label']} como mayor desviación ({ln.f(worst['value'])})" if worst else ""
            return (
                f"Revenue {t} frente a plan: {s_} ({sh}) es plan de pequeñas cuentas sin cliente; "
                f"el rendimiento de cuentas asignadas es {p}{tail}.",
                ln.figures,
            )
    ln = _Line()
    t, p, s_ = ln.f(total), ln.f(perf), ln.f(small)
    tail = f"; mayor desviación: {worst['label']} ({ln.f(worst['value'])})" if worst else ""
    return (
        f"Revenue {t} frente a plan: rendimiento de cuentas asignadas {p} y plan de pequeñas cuentas sin cliente {s_}{tail}.",
        ln.figures,
    )


def top_clients(sections: list[Section]) -> tuple[str, list[Fig]] | None:
    k, acc, conc = _kpi(sections, "Revenue"), _data(sections, "accounts"), _data(sections, "concentration")
    if not k or not k.get("vs_plan") or not acc or not acc["rows"]:
        return None
    ln = _Line()
    text = f"Revenue {ln.f(k['vs_plan'])} frente a plan"
    if k.get("vs_plan_pct"):
        text += f" ({ln.f(k['vs_plan_pct'])})"
    n_sig = sum(1 for r in acc["rows"] if r["signals"])
    text += f"; {ln.f(vc(n_sig), False)} de {ln.f(vc(acc['rows_total']), False)} cuentas con señales"
    adverse = [r for r in acc["rows"] if (_val(r["values"]["rev_vs_plan"]) or 0) < 0]
    if adverse:
        w = min(adverse, key=lambda r: r["values"]["rev_vs_plan"]["value"])
        text += f"; mayor desviación: {w['label']} ({ln.f(w['values']['rev_vs_plan'])})"
    if conc and conc["groups"] and conc["groups"][0]["top_share"]["value"] is not None:
        text += f"; las {ln.f(vc(conc['top_n']), False)} primeras cuentas suman {ln.f(conc['groups'][0]['top_share'], False)} del Revenue"
    return text + ".", ln.figures


def clusters(sections: list[Section]) -> tuple[str, list[Fig]] | None:
    c = _data(sections, "contribution")
    if not c:
        return None
    ln = _Line()
    text = (
        f"Revenue {ln.f(c['total_gap'])} frente a plan: rendimiento {ln.f(c['performance'])} "
        f"y pequeñas cuentas sin cliente {ln.f(c['small_accounts'])}"
    )
    perf = [r for r in c["rows"] if not r["small_accounts"]]
    under = [r for r in perf if (_val(r["gap"]) or 0) < 0]
    if perf and under:
        w = min(under, key=lambda r: r["gap"]["value"])
        text += (
            f"; {ln.f(vc(len(under)), False)} de {ln.f(vc(len(perf)), False)} clusters por debajo de plan, "
            f"el mayor desvío es {w['label']} ({ln.f(w['gap'])})"
        )
    return text + ".", ln.figures


def mid_market(sections: list[Section]) -> tuple[str, list[Fig]] | None:
    c = _data(sections, "compliance")
    if not c or not c.get("total"):
        return None
    t = c["total"]
    ln = _Line()
    text = f"Cumplimiento del plan de Revenue {ln.f(t['compliance'], False)} (gap {ln.f(t['gap'])})"
    # plan anomalies are drawn apart but are still clusters: count them, and never let them vanish from "el mayor desvío"
    anomalies = c.get("anomalies") or []
    rows = c["rows"] + anomalies
    under = [r for r in rows if (_val(r["gap"]) or 0) < 0]
    if under:
        w = min(under, key=lambda r: r["gap"]["value"])
        text += (
            f"; {ln.f(vc(len(under)), False)} de {ln.f(vc(len(rows)), False)} clusters por debajo de plan, "
            f"el mayor desvío es {w['label']} ({ln.f(w['compliance'], False)}, gap {ln.f(w['gap'])})"
        )
        if w in anomalies:
            text += ", con un cumplimiento anómalo (revisar el plan)"
            rest = [r for r in under if r not in anomalies]
            if rest:
                w2 = min(rest, key=lambda r: r["gap"]["value"])
                text += f"; le sigue {w2['label']} ({ln.f(w2['compliance'], False)}, gap {ln.f(w2['gap'])})"
    return text + ".", ln.figures


def responsable(sections: list[Section]) -> tuple[str, list[Fig]] | None:
    k, peers = _kpi(sections, "Revenue"), _data(sections, "my_vs_total")
    mc, acts = _data(sections, "my_clients"), _data(sections, "my_actions")
    if not k or not k.get("vs_plan"):
        return None
    block = (mc or peers or acts or {}).get("block", "")
    ln = _Line()
    text = f"{block}: Revenue {ln.f(k['vs_plan'])} frente a plan"
    if peers:
        rev = next((m for m in peers["metrics"] if m["key"] == "rev"), None)
        if rev:
            text += f" ({ln.f(rev['mine'])}, frente a {ln.f(rev['total'])} del total de los bloques)"
    groups = [g for g in (mc or {}).get("groups", []) if (_val(g["gap"]) or 0) < 0]
    if groups:
        w = min(groups, key=lambda g: g["gap"]["value"])
        text += f"; mayor desviación: {w['label']} ({ln.f(w['gap'])})"
    if acts is not None:
        n = len(acts["tasks"])
        text += (
            f"; {ln.f(vc(n), False)} {'tarea' if n == 1 else 'tareas'} esta semana"
            if n
            else "; sin tareas esta semana"
        )
    return text + ".", ln.figures


COMPOSERS = {
    "cg-lead": cg_lead,
    "top-clients": top_clients,
    "clusters": clusters,
    "mid-market": mid_market,
    "responsable": responsable,
}


def attach(lens_id: str, sections: list[Section]) -> list[Section]:
    """Write `so_what` into the headline section's data (re-validated through the section contract)."""
    out = COMPOSERS[lens_id](sections)
    if out is None:
        return sections
    text, figures = out
    res = []
    for s in sections:
        if s.id == "headline":
            s = Section.model_validate(
                {**s.model_dump(), "data": {**s.data, "so_what": {"text": text, "figures": figures}}}
            )
        res.append(s)
    return res
