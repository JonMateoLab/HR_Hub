"""How an answer is DRAWN when the user asks for it: «en barras», «en tarta», «en tabla», «en línea» (ADR-0043).

The presentation is a preference of the conversation, never part of the plan: the same executed plan, the same facts, only
the component changes. Two pieces live here and nowhere else:

  - the deterministic recogniser (`read_presentation` anywhere in a question, `format_only` for a whole follow-up such as
    «ahora en tarta»): no LLM reads chart words;
  - the validity rules (`present`): the ENGINE decides whether the asked shape is honest for the output. A pie needs parts
    of one sign that add up to a total of an additive amount (never a ratio, never a signed gap); a line needs a time axis;
    anything that cannot be drawn as asked says so in one sentence and falls back to bars (or to its own component).

Every number a new component shows is a `Fact` of the doc: the pie's «% del total» are derived facts with the provenance
of the part they are a share of (VC-01 reads them like any other figure). Nothing else in the answer changes.

TRACE: ADR-0043; non-negotiables 1, 2, 4
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any, Literal

from app.agents.consulta.v4.answer.doc import Fact, OutputDoc, Sentence

Presentation = Literal["auto", "bar", "pie", "line", "table"]
PRESENTATIONS: tuple[str, ...] = ("auto", "bar", "pie", "line", "table")
AMOUNT_UNITS = ("k$", "k€")
TIME_AXES = frozenset({"Month", "Quarter", "Mes", "Trimestre", "backlog_trimestre"})


# ---------------------------------------------------------------- recogniser
def _norm(text: str) -> str:
    t = "".join(
        c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[¿?¡!,;:.()«»\"]", " ", t).split())


_KIND = {
    "pie": r"(?:tartas?|quesitos?|quesos?|sectores|circular)",
    "bar": r"(?:barras?|columnas)",
    "line": r"(?:lineas?)",
    "table": r"(?:tablas?)",
}
_CHART_NOUN = r"(?:un\s+|una\s+|el\s+|la\s+)?(?:grafico|grafica|diagrama)"
# «en barras», «en un gráfico de tarta», «como gráfico de barras», «a línea», «con una tabla», «una tabla con …»
_PHRASES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(rx))
    for kind, word in _KIND.items()
    for rx in (
        rf"\b(?:en|como|a|con)\s+(?:un\s+|una\s+|el\s+|la\s+|forma\s+de\s+)?(?:(?:grafico|grafica|diagrama)\s+(?:de\s+|en\s+)?)?{word}\b",
        rf"\b{_CHART_NOUN}\s+(?:de\s+|en\s+)?{word}\b",
        *((rf"\b(?:una|la)\s+{word}\b",) if kind == "table" else ()),
    )
)
# «en línea con el plan» is an idiom (in line with), never a chart
_IDIOM = re.compile(r"\ben\s+linea\s+(?:con|de)\b")
# a bare «gráfico» (no kind): the answer's own chart, or bars when it has none
_BARE_CHART = re.compile(
    rf"\b(?:en|como|a|con)\s+{_CHART_NOUN}\b(?!\s+(?:de|en)\s+\w)|\b(?:dibujalo|dibujala|graficalo)\b"
)

_LEAD = r"(?:(?:y|e|ahora|mejor|pues|vale|ok|venga|oye|bueno|perfecto|genial|gracias|y\s+ahora|y\s+si\s+lo\s+pones|puedes|podrias|me\s+lo\s+puedes)\s+)*"
_VERB = (
    r"(?:(?:ponlo|ponla|ponlos|ponlas|ponmelo|ponmela|pasalo|pasala|pasalos|pasamelo|muestralo|muestrala|muestramelo|"
    r"dalo|damelo|damela|dibujalo|dibujala|hazlo|hazmelo|ensenamelo|ensenalo|cambialo|cambiamelo|lo\s+quiero|quiero\s+verlo|"
    r"prefiero\s+verlo|prefiero|verlo|ponerlo|pasarlo|mostrarlo|dibujarlo|ver)\s+)?"
)
_TAIL = r"(?:\s+(?:por\s+favor|porfa|mejor|mejor\s+asi|si\s+puede\s+ser|gracias|ahora|entonces))*"


def read_presentation(text: str) -> str | None:
    """The chart shape a question asks for, anywhere in it («…? En barras por Sub-CG» -> "bar"), or None. A bare «en
    gráfico» is "chart" (the answer's own chart). When two are named the LAST wins («en tabla, no, mejor en tarta»)."""
    t = _IDIOM.sub(" ", _norm(text))
    hits: list[tuple[int, str]] = []
    for kind, rx in _PHRASES:
        hits += [(m.start(), kind) for m in rx.finditer(t)]
    hits += [(m.start(), "chart") for m in _BARE_CHART.finditer(t)]
    return max(hits)[1] if hits else None


def format_only(text: str) -> str | None:
    """The shape when the WHOLE question is a presentation request («ahora en tarta», «ponlo en tabla», «¿y en barras?»,
    «pásalo a línea», «mejor en tabla»), else None: then it also asks for data and the plan is read as usual."""
    t = _IDIOM.sub(" § ", _norm(text))
    kind = read_presentation(t)
    if kind is None:
        return None
    word = _KIND.get(kind, r"(?:grafico|grafica)")
    body = (
        rf"(?:(?:en|como|a|con)\s+)?(?:un\s+|una\s+|el\s+|la\s+|forma\s+de\s+)?(?:(?:grafico|grafica|diagrama)\s+(?:de\s+|en\s+)?)?{word}"
        if kind != "chart"
        else r"(?:(?:en|como|a|con)\s+)?(?:un\s+|una\s+|el\s+|la\s+)?(?:grafico|grafica|diagrama)|dibujalo|dibujala|graficalo"
    )
    return kind if re.fullmatch(rf"{_LEAD}{_VERB}(?:{body}){_TAIL}", t) else None


def coerce(value: Any) -> str:
    """A stored preference (state / pinned card), or "auto" for anything unknown: never a crash on an old payload."""
    return value if value in PRESENTATIONS else "auto"


# ---------------------------------------------------------------- validity + build
ACK = {
    "bar": "presentation.ack.bar", "pie": "presentation.ack.pie", "line": "presentation.ack.line",
    "table": "presentation.ack.table",
}  # fmt: skip
KEPT = {
    "bar": "presentation.kept.bar", "pie": "presentation.kept.pie", "line": "presentation.kept.line",
    "table": "presentation.kept.table",
}  # fmt: skip


class _Ctx:
    """What the rules read: the doc, the shown step's measures and axes, and the facts by id."""

    def __init__(
        self,
        od: OutputDoc,
        measures: Sequence[Any],
        group_dims: Sequence[str],
        rows_shown: int,
        rows_all: int,
    ):
        self.od = od
        self.measures = list(measures)
        self.group_dims = tuple(group_dims)
        self.rows_shown = rows_shown
        self.rows_all = rows_all
        self.facts = {f.id: f for f in od.facts}
        self.new_facts: list[Fact] = []
        self.data: dict[str, Any] = {}

    def fact(self, fid: str) -> Fact:
        return self.facts[fid]

    def chart_points(self) -> list[dict[str, Any]]:
        ch = self.od.data.get("chart") or {}
        series = ch.get("series") or []
        if (
            self.od.output == "composicion"
        ):  # a stacked bar: one series per group, one point each -> one point per group
            return [{"label": s["name"], "fact": s["points"][0]["fact"]} for s in series if s.get("points")]
        return [dict(p) for p in (series[0]["points"] if len(series) == 1 else [])]

    def rest_fact(self) -> str | None:
        """The «resto» a list states (composición / ranking recortado): a part of the total, kept as its own slice."""
        for s in self.od.body:
            if s.template in ("composicion.rest", "ranking.rest") and s.slots.get("F_valor") in self.facts:
                return s.slots["F_valor"]
        return None

    def unit(self) -> str:
        ch = self.od.data.get("chart") or {}
        if ch.get("unit"):
            return str(ch["unit"])
        pts = self.chart_points()
        return self.fact(pts[0]["fact"]).unit if pts else ""

    def main_measure(self) -> Any:
        return self.measures[0] if self.measures else None


def present(
    od: OutputDoc, pref: str | None, *, measures: Sequence[Any] = (), group_dims: Sequence[str] = (),
    rows_shown: int = 0, rows_all: int = 0, inherited: bool = False,
) -> tuple[OutputDoc, str]:  # fmt: skip
    """(the doc drawn as asked, the shape actually used). "auto" / None / a text output: the doc unchanged."""
    pref = pref or "auto"
    if pref == "auto" or od.visual is None or not od.data:
        return od, "auto"
    c = _Ctx(od, measures, group_dims, rows_shown, rows_all)
    notes: list[str] = []
    if pref == "chart":
        auto = _auto_types(od)
        if "chart" in auto:
            return od, "auto"
        pref = "bar"
    used, choice = _choose(c, pref, notes)
    if (
        choice is None
    ):  # nothing can be drawn as asked nor as bars: the answer's own components, and it says so
        body = (*od.body, *(Sentence(template=n, slots={}) for n in notes))
        return od.model_copy(update={"body": body}), "auto"
    tmpl = (KEPT if inherited else ACK)[used] if not notes else None
    said = [*notes, *([tmpl] if tmpl else [])]
    body = (*od.body, *(Sentence(template=n, slots={}) for n in said))
    data = {**od.data, **c.data}
    return od.model_copy(update={
        "body": body, "data": data, "facts": (*od.facts, *c.new_facts), "presentation": (choice,),
    }), used  # fmt: skip


def _auto_types(od: OutputDoc) -> set[str]:
    from app.agents.consulta.v4.answer.templates import choose_components

    v = od.visual
    if v is None:
        return set()
    kw: dict[str, Any] = {"n_points": v.n_points, "n_groups": v.n_groups, "shares": v.shares}
    if v.meta_source:
        kw["meta_source"] = v.meta_source
    return {x["type"] for x in choose_components(v.output, **kw)}


def _choose(c: _Ctx, pref: str, notes: list[str]) -> tuple[str, dict[str, Any] | None]:
    if pref == "table":
        t = _table(c)
        if t is not None:
            return "table", t
        notes.append("presentation.no_table")
        return "table", None
    if pref == "line":
        if not (set(c.group_dims) & TIME_AXES):
            notes.append("presentation.no_line.time")
        else:
            ln = _bars(c, kind="line")
            if ln is not None:
                return "line", ln
    if pref == "pie":
        why = _pie_refusal(c)
        if why is None:
            pie = _pie(c)
            if pie is not None:
                return "pie", pie
            why = "presentation.no_pie.parts"
        notes.append(why)
    bars = _bars(c, kind="bar")
    if bars is not None:
        return "bar", bars
    # no bars either (one figure, one group): the reason said above would promise bars that are not there
    notes[:] = ["presentation.no_chart.single" if c.od.output == "valor" else "presentation.no_chart.keep"]
    return "bar", None


def _choice(rule: str, type_: str, kind: str | None, data_key: str, reason: str) -> dict[str, Any]:
    return {"rule": rule, "type": type_, "kind": kind, "reason": reason, "data_key": data_key}


# ---- table: the same rows the chart draws, with its totals / resto
def _table(c: _Ctx) -> dict[str, Any] | None:
    od = c.od
    if od.output == "valor" and od.data.get("kpi"):
        k = od.data["kpi"]
        cols, vals = [], {}
        main = c.fact(k["value"])
        cols.append({"key": "valor", "label": k.get("label") or main.metric, "unit": main.unit})
        vals["valor"] = main.id
        for key, head in (("vs_plan", "frente a plan"), ("vs_lfy", "frente al año pasado")):
            for form, suffix in (("abs", ""), ("pct", " (%)")):
                fid = (k.get(key) or {}).get(form)
                if fid in c.facts:
                    cols.append(
                        {"key": f"{key}_{form}", "label": f"{head}{suffix}", "unit": c.fact(fid).unit}
                    )
                    vals[f"{key}_{form}"] = fid
        c.data["table_presented"] = {
            "columns": cols,
            "rows": [{"label": main.label.split(" · ")[-1], "values": vals}],
        }
        return _choice("presentation-table", "table", None, "table_presented", "Pedido en tabla.")
    if od.data.get("table"):
        t = dict(od.data["table"])
        rest = c.rest_fact()
        if od.output == "composicion" and rest is not None and len(t.get("columns") or ()) == 1:
            key = t["columns"][0]["key"]
            t["rows"] = [*t["rows"], {"label": "Resto", "values": {key: rest}}]
        c.data["table_presented"] = t
        return _choice("presentation-table", "table", None, "table_presented", "Pedido en tabla.")
    ch = od.data.get("chart") or {}
    series = ch.get("series") or []
    if len(series) != 1:
        return None
    unit = c.unit()
    col = {
        "key": "valor",
        "label": series[0]["name"],
        "unit": c.fact(series[0]["points"][0]["fact"]).unit if series[0]["points"] else unit,
    }
    rows = [{"label": p["label"], "values": {"valor": p["fact"]}} for p in series[0]["points"]]
    if len(rows) < 1:
        return None
    c.data["table_presented"] = {"columns": [col], "rows": rows}  # no rows_total: the steps are not groups
    return _choice(
        "presentation-table",
        "table",
        None,
        "table_presented",
        "Pedido en tabla: las mismas filas que el gráfico.",
    )


# ---- bars / line: one bar per part, signed
def _bar_points(c: _Ctx) -> list[dict[str, Any]]:
    od = c.od
    if od.output == "puente":  # one bar per contribution (small accounts, groups, resto), never Plan / Real
        return [
            {"label": p["label"], "fact": p["fact"]} for p in c.chart_points() if p.get("role") == "delta"
        ]
    if od.output == "composicion":
        pts = c.chart_points()
        rest = c.rest_fact()
        return [*pts, *([{"label": "Resto", "fact": rest}] if rest else [])]
    pts = c.chart_points()
    if pts:
        return [{"label": p["label"], "fact": p["fact"]} for p in pts]
    t = od.data.get("table") or {}
    cols = t.get("columns") or []
    for col in cols:  # contribución / drivers / conteo: the first numeric column of the table
        key = col.get("key")
        cells = [(r["label"], r["values"].get(key)) for r in t.get("rows") or []]
        if cells and all(
            f in c.facts and c.fact(f).value is not None and c.fact(f).unit != "text" for _l, f in cells
        ):
            return [{"label": lab, "fact": f} for lab, f in cells]
    return []


def _series_name(c: _Ctx, pts: list[dict[str, Any]]) -> str:
    ch = c.od.data.get("chart") or {}
    series = ch.get("series") or []
    if c.od.output != "composicion" and len(series) == 1:
        return str(series[0]["name"])
    m = c.main_measure()
    return str(getattr(m, "label", None) or c.fact(pts[0]["fact"]).metric)


def _bars(c: _Ctx, kind: str) -> dict[str, Any] | None:
    pts = [p for p in _bar_points(c) if c.fact(p["fact"]).value is not None]
    if len(pts) < 2:
        return None
    units = {c.fact(p["fact"]).unit for p in pts}
    if len(units) != 1:  # units are never mixed on one axis
        return None
    key = f"chart_{kind}"
    c.data[key] = {
        "unit": _engine_unit(units.pop()),
        "series": [{"name": _series_name(c, pts), "points": pts}],
    }
    reason = (
        "Pedido en línea: serie en el tiempo."
        if kind == "line"
        else "Pedido en barras: una barra por parte, con signo."
    )
    return _choice(f"presentation-{kind}", "chart", kind, key, reason)


def _engine_unit(display_unit: str) -> str:
    return {"%": "ratio"}.get(display_unit, display_unit)


# ---- pie: parts of one sign that add up to a total of an additive amount
def _pie_refusal(c: _Ctx) -> str | None:
    od = c.od
    if od.output == "puente":
        return "presentation.no_pie.signed"
    if od.output not in ("composicion", "ranking"):
        return "presentation.no_pie.parts"
    m = c.main_measure()
    if m is not None and getattr(getattr(m, "spec", None), "vs", None) is not None:
        return "presentation.no_pie.signed"
    pts = _bar_points(c)
    if not pts:
        return "presentation.no_pie.parts"
    units = {c.fact(p["fact"]).unit for p in pts}
    if not units <= set(AMOUNT_UNITS) or (
        m is not None and getattr(m, "kind", "amount") not in (None, "amount")
    ):
        return "presentation.no_pie.ratio"
    vals = [c.fact(p["fact"]).value for p in pts]
    if any(v is None for v in vals):
        return "presentation.no_pie.parts"
    if any(v < 0 for v in vals) or (m is not None and getattr(m, "signed", False)):  # type: ignore[operator]
        return "presentation.no_pie.signed"
    if od.output == "ranking" and c.rows_shown < c.rows_all and c.rest_fact() is None:
        return "presentation.no_pie.cut"  # a cut list with no «resto» is not the whole: its slices would lie
    return None


def _pie(c: _Ctx) -> dict[str, Any] | None:
    from app.agents.consulta.v4.outputs.base import format_value

    pts = [dict(p) for p in _bar_points(c)]
    if c.od.output == "ranking" and (rest := c.rest_fact()) is not None:
        pts.append({"label": "Resto", "fact": rest})
    pts = [p for p in pts if (c.fact(p["fact"]).value or 0) > 0]
    total = sum(float(c.fact(p["fact"]).value or 0) for p in pts)
    if len(pts) < 2 or total <= 0:
        return None
    n0 = len(c.od.facts)
    for i, p in enumerate(pts, 1):
        part = c.fact(p["fact"])
        shown, text = format_value(float(part.value or 0) / total, "ratio")
        f = Fact(
            id=f"F{n0 + i}", label=f"Cuota de {p['label']} en el total", path=f"derivado | cuota tarta | {p['label']}",
            metric="cuota", value=shown, unit="%", display=text, provenance=part.provenance,
            formula="valor de la parte / Σ partes de la tarta",
        )  # fmt: skip
        c.new_facts.append(f)
        c.facts[f.id] = f
        p["share"] = f.id
    c.data["chart_pie"] = {
        "unit": _engine_unit(c.fact(pts[0]["fact"]).unit),
        "series": [{"name": _series_name(c, pts), "points": pts}],
    }
    return _choice(
        "presentation-pie",
        "chart",
        "pie",
        "chart_pie",
        "Pedido en tarta: partes del mismo signo de un total aditivo.",
    )
