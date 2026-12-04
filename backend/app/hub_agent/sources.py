"""The block every answer carries: where the figures came from, which cut they are, and what they do not cover.

ADR-0059 D-5: an answer without this block is not published. It is built from the Outcome alone -- the requests
that were actually made and the cut each area actually returned -- so it cannot drift from the answer above it.
The limits are not a disclaimer written once: each line is there because something in THIS turn put it there (an
area answered with an apportionment, a row fell below the declared minimum base, a join carried a caveat, a
request refused).
"""

from __future__ import annotations

from typing import Any

from app.hub_agent.execute import Outcome

#: the order the block reads in, worst news first
KINDS = ("refusal", "coverage", "estimate", "materiality", "caveat")


def block(out: Outcome) -> dict[str, Any]:
    """Sources, cut and limits, as the answer envelope carries them."""
    areas = sorted({c.area for c in out.calls})
    sources = []
    for area in areas:
        cut = out.cuts.get(area, {})
        sources.append(
            {
                "area": area,
                "as_of": cut.get("as_of"),
                "grain": cut.get("grain"),
                "cut_text": cut.get("text"),
                "requests": sorted({c.path for c in out.calls if c.area == area and c.ok}),
            }
        )
    seen: set[str] = set()
    limits = []
    for kind in KINDS:
        for note in out.notes:
            if note.kind == kind and note.text not in seen:
                seen.add(note.text)
                limits.append({"kind": kind, "area": note.area, "text": note.text})
    return {"sources": sources, "limits": limits, "facts": len(out.facts)}


def markdown(out: Outcome) -> str:
    """The same block as the text that goes under an answer."""
    b = block(out)
    lines = ["**Sources and cut**"]
    for s in b["sources"]:
        when = s["as_of"] or "cut unknown"
        lines.append(
            f"- {s['area']}: {when} ({s['grain']}) — {', '.join(s['requests']) or 'nothing answered'}"
        )
    if b["limits"]:
        lines.append("")
        lines.append("**Limits**")
        lines += [f"- {limit['text']}" for limit in b["limits"]]
    return "\n".join(lines)
