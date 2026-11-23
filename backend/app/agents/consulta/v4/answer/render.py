"""AnswerDoc -> `answer_md` + components (design 18 §7.1, §7.3).

Order is fixed: headline (+ inline pieces), body, one ```ui fence per component, assumptions, caveats, footer.
Same AnswerDoc, same bytes: no timestamps, no dict-order dependence. Every figure printed, in text or in a
component, is a `Fact.display` / `Fact.value` of the doc; `unbacked_figures` proves it.

Components are built from `ComponentData` (figures as fact ids) with the same shapes the portal renders today
(`UiKpi` / `UiTable` / `UiChart` / `UiAlertList`, frontend/src/lib/types.ts). A chart with fewer than 2 drawn points
degrades to a KPI card (hard floor of the visual policy), and at most `max_components` are kept.

TRACE: design 18 §7.1, §7.3, §8.6
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.agents.consulta.v4.answer.templates import (
    Catalog,
    Template,
    TemplateError,
    load_catalog,
    perimeter_from_footer,
)
from app.analysis.contracts import stable_hash

_FIGURE = re.compile(r"\d[\d.,]*")
_UI_FENCE = re.compile(r"```ui.*?```", re.S)
_CHART_FLOOR = 2


class RenderError(ValueError):
    """A doc points at a fact / component field that does not exist: a constructor bug, never a figure to guess."""


def _fact(facts: Mapping[str, Any], fid: str, where: str) -> Mapping[str, Any]:
    try:
        return facts[fid]
    except KeyError:
        raise RenderError(f"{where}: el hecho {fid!r} no existe en el doc") from None


def _need(d: Mapping[str, Any], key: str, where: str) -> Any:
    try:
        return d[key]
    except KeyError:
        raise RenderError(f"{where}: falta el campo {key!r}") from None


@dataclass
@dataclass
class RenderedAnswer:
    answer_md: str
    components: list[dict[str, Any]]
    choices: list[dict[str, Any]]
    unbacked: list[str] = field(default_factory=list)  # figures in answer_md that no fact / label backs
    dropped: list[str] = field(
        default_factory=list
    )  # ids of components chosen but not drawn (trace, never silent)


def coerce_doc(doc: Any) -> dict[str, Any]:
    """A mapping shaped like §7.1, or any object with `model_dump()` (E's pydantic AnswerDoc)."""
    if hasattr(doc, "model_dump"):
        return doc.model_dump()
    return dict(doc)


# ---------------------------------------------------------------- slot resolution
class Resolver:
    """Slot value -> text. A fact id gives `display`, a label id gives the catalog label, anything else is fixed text.
    In token mode figures become ⟦F#⟧ and labels ⟦L#⟧ (the wording pass, §7.4); numbering follows first use."""

    def __init__(
        self, facts: Iterable[Mapping[str, Any]], labels: Mapping[str, str] | None, tokens: bool = False
    ):
        self.facts = {f["id"]: f for f in facts}
        self.labels = dict(labels or {})
        self.tokens = tokens
        self.map: dict[str, str] = {}  # token -> real text
        self._ids: dict[tuple[str, str], str] = {}

    def _token(self, kind: str, key: str, text: str) -> str:
        if (kind, key) not in self._ids:
            n = sum(1 for k, _ in self._ids if k == kind) + 1
            self._ids[(kind, key)] = f"⟦{kind}{n}⟧"
            self.map[self._ids[(kind, key)]] = text
        return self._ids[(kind, key)]

    def __call__(self, value: str) -> str:
        if value in self.facts:
            text = str(self.facts[value]["display"])
            return self._token("F", value, text) if self.tokens else text
        if value in self.labels:
            text = self.labels[value]
            return self._token("L", value, text) if self.tokens else text
        return value


def _fill(tpl: Template, slots: Mapping[str, str], res: Resolver) -> str:
    return tpl.fill({k: res(v) for k, v in slots.items()})


def _end_sentence(text: str) -> str:
    return text if text.endswith((".", ":", "?", "…")) else text + "."


def prose(doc: Mapping[str, Any], res: Resolver, cat: Catalog | None = None) -> str:
    """Headline paragraph, then body (inline pieces, paragraphs, bullet lists), as markdown."""
    cat = cat or load_catalog()
    blocks: list[str] = []
    para: str | None = None
    bullets: list[str] = []

    def flush() -> None:
        nonlocal para, bullets
        if para is not None:
            blocks.append(_end_sentence(para))
            para = None
        if bullets:
            blocks.append("\n".join(bullets))
            bullets = []

    for i, s in enumerate([doc["headline"], *doc["body"]]):
        tpl = cat.get(s["template"])
        text = _fill(tpl, s["slots"], res)
        style = "headline" if i == 0 else tpl.style
        if style == "headline":
            flush()  # a headline-style template in the body starts a paragraph: the one before it is not lost
            para = text
        elif style == "inline":
            if para is None:
                raise TemplateError(f"inline template {tpl.id!r} has no paragraph to continue")
            para += text
        elif style == "bullet":
            if para is not None:
                blocks.append(_end_sentence(para))
                para = None
            bullets.append(f"- {text}")
        else:  # para / line
            flush()
            para = text
    flush()
    return "\n\n".join(blocks)


# ---------------------------------------------------------------- components
def _v(fact: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return {"value": fact["value"], "unit": fact["unit"], "display": fact["display"]}
    except KeyError as e:
        raise RenderError(f"el hecho {fact.get('id', '?')!r} no trae el campo {e.args[0]!r}") from None


def _chart_unit(unit: str) -> str:
    return unit if unit in ("k$", "k€", "ratio", "pp", "x") else ("pp" if unit == "%" else "k$")  # "x": a multiple (B2B)


def _kpi(
    cid: str, title: str, data: Mapping[str, Any], facts: Mapping[str, Any], src: Mapping[str, str]
) -> dict[str, Any]:
    f = _fact(facts, _need(data, "value", f"kpi {cid}"), f"kpi {cid}")
    out: dict[str, Any] = {
        "id": cid, "type": "kpi", "label": data.get("label") or title, "value": _v(f), "unit": _v(f)["unit"],
        "vs_plan": None, "vs_lfy": None, "source": dict(src),
    }  # fmt: skip
    for key in ("vs_plan", "vs_lfy"):
        d = data.get(key)
        if d:
            # a plan that asks only «vs plan %» has no abs fact (bind completes it, but a render never trusts that)
            out[key] = {
                "abs": _v(facts[d["abs"]]) if d.get("abs") in facts else None,  # optional by design
                "pct": _v(facts[d["pct"]]) if d.get("pct") in facts else None,
            }
    return out


def _degraded_kpi(
    choice: Mapping[str, Any], data: Mapping[str, Any], facts: Mapping[str, Any]
) -> dict[str, Any] | None:
    """A chart that would draw one point is a number in a box: the KPI card of that point."""
    pts = [p for s in data.get("series", []) for p in s["points"]]
    if not pts:
        return None
    p = pts[0]
    h = stable_hash({"degraded": choice["id"], "fact": _need(p, "fact", f"chart {choice['id']}")})
    body = {"label": p["label"], "value": p["fact"]}
    return _kpi(f"kp_{h[:10]}", choice["title"], body, facts, {"tool": "visualizer", "args_hash": h})


def build_components(
    choices: Iterable[Mapping[str, Any]],
    data: Mapping[str, Mapping[str, Any]],
    facts: Mapping[str, Mapping[str, Any]],
    subtitle: str = "",
    max_components: int = 2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """(components, choices actually kept, ids dropped). Drops what cannot be drawn and SAYS which (the trace reads
    `dropped`); degrades 1-point charts to a KPI card."""
    comps: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    dropped: list[str] = []
    choices = list(choices)
    for pos, ch in enumerate(choices):
        d = data.get(ch["id"])
        if d is None:
            dropped.append(ch["id"])
            continue
        h = stable_hash({"id": ch["id"], "data": d, "title": ch["title"]})
        src = {"tool": "visualizer", "args_hash": h}
        comp: dict[str, Any] | None = None
        new = dict(ch)
        if ch["type"] == "kpi":
            comp = _kpi(ch["id"], ch["title"], d, facts, src)
        elif ch["type"] == "chart":
            series = [
                {"name": s["name"], "points": [
                    {"label": p["label"], "value": _fact(facts, p["fact"], f"chart {ch['id']}")["value"], **({"role": p["role"]} if p.get("role") else {}),
                     **({"share": _fact(facts, p["share"], f"chart {ch['id']}")["value"]} if p.get("share") else {})}
                    for p in s["points"]
                ]}
                for s in d.get("series", [])
            ]  # fmt: skip
            drawn = (
                len(series)
                if ch.get("kind") == "stacked_bar"
                else max((len(x["points"]) for x in series), default=0)
            )
            if drawn < _CHART_FLOOR:
                comp = _degraded_kpi(ch, d, facts)
                if comp:
                    new = {**ch, "id": comp["id"], "type": "kpi", "kind": None, "rule": "v3-floor-kpi",
                           "reason": "Un gráfico con un solo punto es un valor: tarjeta KPI."}  # fmt: skip
            else:
                unit = d.get("unit") or next(
                    (
                        _fact(facts, p["fact"], f"chart {ch['id']}")["unit"]
                        for s in d["series"]
                        for p in s["points"]
                    ),
                    None,
                )
                if unit is None:  # no declared unit and no point to read it from: never a silent «k$»
                    raise RenderError(f"chart {ch['id']}: sin unidad (ni declarada ni en sus hechos)")
                comp = {"id": ch["id"], "type": "chart", "kind": ch["kind"], "title": ch["title"],
                        "unit": _chart_unit(unit), "series": series, "source": src}  # fmt: skip
        elif ch["type"] == "table":
            rows = [
                {"label": r["label"], "path": r.get("path", r["label"]),
                 "values": {k: _v(_fact(facts, fid, f"tabla {ch['id']}")) for k, fid in r["values"].items()}, "drill_link": None}
                for r in d.get("rows", [])
            ]  # fmt: skip
            if rows:
                comp = {"id": ch["id"], "type": "table", "title": ch["title"], "columns": list(_need(d, "columns", f"tabla {ch['id']}")),
                        "rows": rows, "source": src}  # fmt: skip
                if (
                    d.get("rows_total") is not None
                ):  # unknown total: omitted, never the shown count passed off as it
                    comp["rows_total"] = int(d["rows_total"])
                if d.get("total"):
                    comp["total"] = {
                        k: _v(_fact(facts, fid, f"tabla {ch['id']}")) for k, fid in d["total"].items()
                    }
        elif ch["type"] == "alert_list":
            if d.get("alerts"):
                comp = {
                    "id": ch["id"],
                    "type": "alert_list",
                    "title": ch["title"],
                    "alerts": list(d["alerts"]),
                    "source": src,
                }
        if comp is None:
            dropped.append(ch["id"])
            continue
        if subtitle:
            comp["subtitle"] = subtitle
        comps.append(comp)
        kept.append(new)
        if len(comps) >= max_components:
            dropped += [c["id"] for c in choices[pos + 1 :]]  # over the cap: named, not vanished
            break
    return comps, kept, dropped


# ---------------------------------------------------------------- the answer
def _pool(doc: Mapping[str, Any], labels: Mapping[str, str], cat: Catalog) -> str:
    """Every string a figure may legitimately come from: fact displays, catalog labels, the doc's own lines and
    the fixed template texts. Literal slot values are NOT in it, so a hand-typed number is flagged."""
    parts = [str(f["display"]) for f in doc["facts"]] + list(labels.values())
    parts += [doc.get("understood", ""), doc.get("footer", ""), *doc["assumptions"], *doc["caveats"]]
    parts += [t.text for t in cat.templates.values()]
    return "\n".join(parts)


def unbacked_figures(md: str, doc: Mapping[str, Any], labels: Mapping[str, str] | None = None) -> list[str]:
    """Figures in the text (outside ui fences) that no fact, label or fixed catalog text backs (token check)."""
    pool = _pool(doc, labels or {}, load_catalog())
    out = []
    for m in _FIGURE.findall(_UI_FENCE.sub("", md)):
        fig = m.rstrip(".,")
        if fig and fig not in pool:
            out.append(fig)
    return out


def render_answer(
    doc_in: Any,
    *,
    labels: Mapping[str, str] | None = None,
    component_data: Mapping[str, Mapping[str, Any]] | None = None,
) -> RenderedAnswer:
    doc = coerce_doc(doc_in)
    cat = load_catalog()
    facts = {f["id"]: f for f in doc["facts"]}
    res = Resolver(doc["facts"], labels)
    blocks = [prose(doc, res, cat)]
    comps, kept, dropped = build_components(
        doc["components"],
        component_data or {},
        facts,
        perimeter_from_footer(doc.get("footer", "")),
        cat.max_components,
    )
    blocks += [f'```ui\n{{"id": "{c["id"]}"}}\n```' for c in comps]
    for key in ("assumptions", "caveats"):
        if doc[key]:
            blocks.append("\n".join(doc[key]))
    if doc.get("footer"):
        blocks.append(doc["footer"])
    md = "\n\n".join(b for b in blocks if b)
    return RenderedAnswer(md, comps, kept, unbacked_figures(md, doc, labels), dropped)


def render_fallback(understood: str, reason: str, options: Iterable[str]) -> str:
    """The honest fallback screen of §8.6: what was understood, why it cannot be confirmed, options at one click."""
    cat = load_catalog()
    lines = [
        cat.get("fallback.understood").fill({"describe": understood.rstrip(".")}),
        cat.get("fallback.reason").fill({"motivo": reason.rstrip(".")}),
        cat.get("fallback.ask").text,
        "\n".join(
            [f"- {cat.get('fallback.option').fill({'label': o})}" for o in options]
            + [f"- {cat.get('fallback.reformulate').text}"]
        ),
    ]
    return "\n\n".join(lines)
