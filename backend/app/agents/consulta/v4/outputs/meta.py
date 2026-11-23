"""`meta`: a `MetaData` of `v3/meta/sources.py` as an `OutputDoc` (design §5.4, §5.7, §7.2).

The meta sources are not Book1 aggregates, so they do not go through the compiler and the executor; they get here from
`policy.answers.meta_answer`. Everything else is the same contract as a data answer: every figure is a `Fact` whose
provenance names the engine request that produced it (VC-01), the sentences are template ids over fact ids and label
ids, the table is cells of fact ids, and the text of every sentence is in `templates.es.yaml`.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.4, §5.7, §7.2; VC-01
"""

from __future__ import annotations

from dataclasses import replace

from app.agents.consulta.v4.answer.doc import Fact, Note, OutputDoc, Provenance, Sentence, VisualRequest
from app.agents.consulta.v4.meta.model import Fig, Line, MetaData
from app.agents.consulta.v4.outputs.base import Labels
from app.analysis.contracts import stable_hash


class _Facts:
    """One `Fact` per distinct figure (memoised by key), ids F1, F2, … in first-use order."""

    def __init__(self, load_id: str, source: str, request: dict):
        self.load_id, self.source, self.request = load_id, source, request
        self.facts: list[Fact] = []
        self._by_key: dict[tuple, Fact] = {}

    def of(self, f: Fig) -> Fact:
        key = (f.key, f.display, f.request)
        if key in self._by_key:
            return self._by_key[key]
        h = stable_hash(
            {"load": self.load_id, "call": f.request or f"meta.{self.source}", "key": f.key, **self.request}
        )
        fact = Fact(
            id=f"F{len(self.facts) + 1}", label=f.label, path=f"{self.source} | {f.label}", metric=f.label,
            value=f.value, unit=f.unit, display=f.display,
            provenance=Provenance(load_id=self.load_id, request_hashes=(h,), term_signs=(1,), row_types=f.row_types, n_rows=f.n_rows),
            formula=f.formula or f"meta:{self.source}", flags=("n/s",) if f.value is None else (),
        )  # fmt: skip
        self.facts.append(fact)
        self._by_key[key] = fact
        return fact


def _sentence(line: Line, fb: _Facts, labels: Labels) -> Sentence:
    slots = {k: fb.of(v).id if isinstance(v, Fig) else labels.add(v) for k, v in line.slots.items()}
    return Sentence(template=line.template, slots=slots)


def _rows_fig(md: MetaData, listed: int) -> Fig:
    """The number of table rows is a figure too (VC-01 reads every number of a component): a fact of the same request."""
    n = md.rows_total or listed
    return Fig("filas_tabla", "Filas de la tabla", float(n), "count", f"{n:,}".replace(",", "."),
               f"meta.{md.source}", n_rows=0)  # fmt: skip


def build_meta(
    md: MetaData, load_id: str, period_label: str | None = None, output: str = "meta"
) -> OutputDoc:
    fb, labels = _Facts(load_id, md.source, md.request), Labels()
    headline = _sentence(md.headline, fb, labels)
    body = tuple(_sentence(b, fb, labels) for b in md.body)
    notes = tuple(
        Note(
            template=n.template,
            slots={k: fb.of(v).id if isinstance(v, Fig) else v for k, v in n.slots.items()},
        )
        for n in md.notes
    )
    data: dict = {"title": md.title or md.source}
    if md.rows and md.columns:
        data["table"] = {
            "columns": [{"key": c.key, "label": c.label, "unit": c.unit} for c in md.columns],
            "rows": [
                {"label": r.label, "path": f"{md.title} | {r.label}",
                 "values": {k: fb.of(f).id for k, f in r.cells.items()}}
                for r in md.rows
            ],
            "rows_total": int(fb.of(_rows_fig(md, len(md.rows))).value or 0),
        }  # fmt: skip
    return OutputDoc(
        output=output, headline=headline, body=body, notes=notes, facts=tuple(fb.facts), data=data,
        labels=labels.map,
        visual=VisualRequest(output=output, n_points=len(md.rows), n_groups=len(md.rows), meta_source=md.source if output == "meta" else None) if md.rows else None,
        perimeter_text=md.scope,
    )  # fmt: skip


_MAX_MISSING_REV = 3


def _missing_rev_rows(md: MetaData) -> list:
    """The alerts of a side that are Missing Rev (the rule is the figure's `formula`), in the engine's order, at most
    three: their amounts are engine facts already in the side's table, said in the text too."""
    return [r for r in md.rows if "missing" in str(getattr(r.cells.get("value"), "formula", "")).lower()][
        :_MAX_MISSING_REV
    ]


def build_meta_sides(mds: list[MetaData], load_id: str, period_label: str | None = None) -> OutputDoc:
    """ONE answer for several sides of the same meta source: «{lado} · {cifra}: N» per figure of each side's headline,
    every side labelled, every figure a fact of the engine call that read THAT side. A side is never merged into
    another and no figure sums them (the sides may overlap).

    Wording uses only templates that exist (`definicion.headline` for the fixed intro, `meta.row` for each figure); a
    dedicated para-style line per side is proposed to the template owner (WP-F report)."""
    if len(mds) < 2:
        raise ValueError("build_meta_sides necesita al menos dos lados")
    source = mds[0].source
    fb = _Facts(load_id, source, {"source": source, "sides": [m.scope for m in mds]})
    labels = Labels()
    body: list[Sentence] = []
    for md in mds:
        figs = [v for v in md.headline.slots.values() if isinstance(v, Fig)]
        if md.source != source or not figs:
            raise ValueError(f"{md.source}: sin cifras que mostrar por lado")
        if (
            md.headline.template == "meta.alerts.top"
        ):  # one sentence per side, then its biggest Missing Rev alerts
            body.append(_sentence(replace(md.headline, template="meta.alerts.side"), fb, labels))
            for r in _missing_rev_rows(md):
                body.append(
                    Sentence(
                        template="meta.row",
                        slots={
                            "label": labels.add(f"{md.scope} · {r.label}"),
                            "F_valor": fb.of(r.cells["value"]).id,
                        },
                    )
                )
            continue
        for f in figs:
            body.append(
                Sentence(
                    template="meta.row",
                    slots={"label": labels.add(f"{md.scope} · {f.label}"), "F_valor": fb.of(f).id},
                )
            )
    head = Sentence(template="definicion.headline", slots={"texto": "Cada lado por separado:"})
    notes = tuple(
        Note(
            template=n.template,
            slots={k: fb.of(v).id if isinstance(v, Fig) else v for k, v in n.slots.items()},
        )
        for md in mds
        for n in md.notes
    ) + ((Note(template="meta.alerts.side_note", slots={}),) if source == "alerts" else ())
    rows = [(md, r) for md in mds for r in md.rows]
    data: dict = {"title": mds[0].title or source}
    if rows and mds[0].columns:
        total = sum(md.rows_total or len(md.rows) for md in mds)
        data["table"] = {
            "columns": [{"key": c.key, "label": c.label, "unit": c.unit} for c in mds[0].columns],
            "rows": [
                {"label": f"{md.scope} · {r.label}", "path": f"{md.title} | {md.scope} | {r.label}",
                 "values": {k: fb.of(f).id for k, f in r.cells.items()}}
                for md, r in rows
            ],
            "rows_total": int(fb.of(_rows_fig(replace(mds[0], rows_total=total), len(rows))).value or 0),
        }  # fmt: skip
    return OutputDoc(
        output="meta", headline=head, body=tuple(body), notes=notes, facts=tuple(fb.facts), data=data,
        labels=labels.map,
        visual=VisualRequest(output="meta", n_points=len(rows), n_groups=len(rows), meta_source=source) if rows else None,
        perimeter_text=" y ".join(md.scope for md in mds),
    )  # fmt: skip
