"""Writer (step 5): plan + evidence + findings + component ids -> Spanish GFM answer (LLM, no tools).

The user prompt is built here, deterministically: facts as `id | label | display` lines, findings with their
text hint, components with the reason the policy chose them. Labels are untrusted data and are fenced in
`<spp_data>` (they were already sanitised by `catalog.fence_label` when the facts were created).

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0006, ADR-0007, ADR-0025
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from app.analysis.contracts import Component, ComponentChoice, Evidence, Finding, Plan

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "v2" / "writer.md"


@lru_cache(maxsize=1)
def writer_system_prompt() -> str:
    raw = PROMPT_PATH.read_text(encoding="utf-8")
    return re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.S).strip()


def _fence(text: str) -> str:
    return f"<spp_data>{text}</spp_data>"


def writer_user_prompt(
    question: str,
    plan: Plan,
    evidence: Evidence,
    findings: list[Finding],
    choices: list[ComponentChoice],
    links: list[str] | None = None,
    repair: str | None = None,
) -> str:
    plan_view = {
        "intent": plan.intent,
        "metrics": plan.metrics,
        "perimetro": plan.perimeter.filters,
        "bloque_responsable": plan.perimeter.block,
        "group_by": plan.group_by,
        "n": plan.n,
    }
    parts = [f"<plan>{json.dumps(plan_view, ensure_ascii=False)}</plan>"]
    lines = [f"{f.id} | {_fence(f.label)} | {f.display}" for f in evidence.facts]
    parts.append("<evidencia>\n" + ("\n".join(lines) if lines else "(sin hechos)") + "\n</evidencia>")
    hl = [f"{h.id} [{h.kind}] hechos {','.join(h.facts)} | {_fence(h.text_hint)}" for h in findings]
    parts.append("<hallazgos>\n" + ("\n".join(hl) if hl else "(sin hallazgos)") + "\n</hallazgos>")
    cl = [
        f"{c.id} | {c.type}{'/' + c.kind if c.kind else ''} | {_fence(c.title)} | elegido porque: {c.reason}"
        for c in choices
    ]
    parts.append(
        "<componentes>\n"
        + ("\n".join(cl) if cl else "(ninguno: no escribas bloques ui)")
        + "\n</componentes>"
    )
    if links:
        parts.append("<enlaces>" + ", ".join(links) + "</enlaces>")
    parts.append(f"Pregunta: {question}")
    if repair:
        parts.append(
            f"Tu respuesta anterior fue rechazada por el verificador: {repair}\n"
            "Reescríbela usando SOLO los `display` literales del paquete y solo los ids de componente dados."
        )
    return "\n\n".join(parts)


def ensure_components_placed(answer_md: str, components: list[Component]) -> str:
    """The policy chose these components: if the writer forgot one, append its fence (never drop a visual)."""
    missing = [c["id"] for c in components if f'"{c["id"]}"' not in answer_md]
    extra = "".join(f'\n\n```ui\n{{"id": "{i}"}}\n```' for i in missing)
    return answer_md.rstrip() + extra
