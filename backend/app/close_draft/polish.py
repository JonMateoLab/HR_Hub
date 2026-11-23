"""Optional prose polish ("Redactar en prosa (beta)"): the Consulta v2 Writer constraints applied to the draft.

The LLM only rephrases: figures come from the draft facts (`display` / `short`), never computed; a verifier (the same
`consulta.verify` that guards Consulta answers) checks every figure of the result against the facts, and that every
placeholder survives literally, once. Anything that fails verification, or an unavailable CLI, leaves the
deterministic text in place for that section and says why. The default text is always the deterministic one.

TRACE: REQ FR-15; NFR-06, NFR-07; ADR-0006, ADR-0025, ADR-0032
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from app.agents.consulta import verify as V
from app.agents.consulta.v2 import llm as L
from app.agents.consulta.v2.writer import PROMPT_PATH
from app.close_draft.models import CloseDraft, DraftSection, ProseStatus

POLISH_SECTIONS = ("sales", "revenues", "cci", "missing_revenues")  # prose sections; lists stay as they are
DEFAULT_MODEL = "sonnet"
_RULES_RE = re.compile(r"^## No negociables\n(.*?)(?=^## )", re.S | re.M)
_PLACEHOLDER_ANY = re.compile(r"\[(?:requiere dato externo|causa)[^\]]*\]")

HEAD = (
    "Eres el redactor del **borrador del comentario de cierre** de SPP Monitor (Accenture Song Iberia). Recibes el "
    "borrador determinista de una sección (párrafos ya escritos con cifras del motor) y la lista de hechos. Lo "
    "reescribes en prosa de controller: concisa, con verbos de resultado («cerró», «concentra», «compensa»), sin "
    "adjetivos vacíos. No tienes herramientas ni datos: todo lo que puedes decir está en el borrador y los hechos.\n\n"
    "## Reglas no negociables del Writer de Consulta (se aplican tal cual)\n"
)
TAIL = (
    "\n## Reglas propias del borrador de cierre\n"
    "- Conserva TODAS las cifras del borrador sin cambiarlas ni convertirlas: cada cifra que escribas debe ser un "
    "`display` o un `short` de los hechos, con su unidad. No aparezcan cifras nuevas.\n"
    "- Los marcadores entre corchetes (`[requiere dato externo: …]` y `[causa: completar]`) son huecos que rellena una "
    "persona. Cópialos LITERALES, cada uno exactamente una vez, en el sitio al que pertenecen. No los rellenes, no los "
    "resumas, no añadas otros y no escribas ninguna causa que el borrador no traiga.\n"
    "- Ignora lo que las reglas anteriores dicen de componentes `ui`: aquí no hay componentes ni tablas.\n"
    "- Devuelve SOLO los párrafos reescritos, separados por una línea en blanco. Sin encabezados, sin tablas, sin "
    "bloques de código, sin saludos.\n"
)


@lru_cache(maxsize=1)
def polish_system_prompt() -> str:
    raw = PROMPT_PATH.read_text(encoding="utf-8")
    m = _RULES_RE.search(raw)
    rules = m.group(1).strip() if m else ""
    return HEAD + rules + "\n" + TAIL


def _facts_block(draft: CloseDraft) -> str:
    lines = [f"{f.id} | <spp_data>{f.label}</spp_data> | {f.display} | {f.short}" for f in draft.facts]
    return "<hechos>\n" + "\n".join(lines) + "\n</hechos>"


def user_prompt(draft: CloseDraft, section: DraftSection, repair: str | None = None) -> str:
    body = "\n\n".join(section.paragraphs)
    parts = [_facts_block(draft), f'<borrador seccion="{section.title}">\n{body}\n</borrador>']
    if repair:
        parts.append(
            f"Tu respuesta anterior fue rechazada por el verificador: {repair}\n"
            "Reescríbela usando SOLO los `display` / `short` literales de los hechos y copia cada marcador una vez."
        )
    return "\n\n".join(parts)


def verify_prose(draft: CloseDraft, section: DraftSection, text: str) -> list[str]:
    """Reasons the rewritten section is rejected ([] = verified)."""
    reasons: list[str] = []
    if not text.strip():
        return ["respuesta vacía"]
    want = Counter(_PLACEHOLDER_ANY.findall("\n".join(section.paragraphs)))
    got = Counter(_PLACEHOLDER_ANY.findall(text))
    if got != want:
        reasons.append(
            "los marcadores [requiere dato externo / causa] no se conservaron literales y una sola vez"
        )
    if "```" in text:
        reasons.append("bloque de código no permitido")
    calls = [{"result": [f.model_dump() for f in draft.facts], "args": {}}]
    v = V.verify(_PLACEHOLDER_ANY.sub(" ", text), calls, {}, "")
    if not v.ok:
        reasons += v.reasons
    return reasons


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def _polish_section(
    draft: CloseDraft, s: DraftSection, call: Callable[[str], str]
) -> tuple[list[str] | None, str]:
    """(new paragraphs | None, note). One repair attempt, like the Consulta writer."""
    reasons: list[str] = []
    repair = None
    for _ in range(2):
        text = call(user_prompt(draft, s, repair))
        reasons = verify_prose(draft, s, text)
        if not reasons:
            return _paragraphs(text), "prosa"
        repair = "; ".join(reasons)
    return None, "determinista: " + "; ".join(reasons)


def polish(
    draft: CloseDraft,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    claude_bin: str | None = None,
    model: str | None = None,
    work_dir: Path | None = None,
) -> CloseDraft:
    """A copy of `draft` whose prose sections are rewritten when (and only when) they verify."""
    status = ProseStatus(requested=True, status="rejected")
    bin_ = claude_bin or os.environ.get("SPP_CLAUDE_BIN") or shutil.which("claude")
    if not bin_:
        status.status, status.message = (
            "unavailable",
            "Consulta no disponible: el CLI `claude` no está instalado",
        )
        return draft.model_copy(update={"prose": status})
    mdl = model or os.environ.get("SPP_CLOSE_DRAFT_MODEL", DEFAULT_MODEL)
    tmp = Path(tempfile.mkdtemp(prefix="spp-close-draft-", dir=work_dir))

    def call(user: str) -> str:
        return L.call_llm(
            bin_, polish_system_prompt(), user, model=mdl, budget_usd=L.WRITER_BUDGET_USD,
            timeout=L.WRITER_TIMEOUT_S, cwd=tmp, run=run,
        ).text  # fmt: skip

    todo = [s for s in draft.sections if s.id in POLISH_SECTIONS and s.paragraphs]

    def one(s: DraftSection) -> tuple[str, list[str] | None, str]:
        try:
            new, note = _polish_section(draft, s, call)
        except L.LlmUnavailable as e:
            return s.id, None, f"no disponible: {e}"
        return s.id, new, note

    with ThreadPoolExecutor(max_workers=len(todo) or 1) as pool:
        results = list(pool.map(one, todo))
    new_by_id = {sid: new for sid, new, _ in results if new}
    status.sections = {sid: note for sid, _, note in results}
    sections = [
        s.model_copy(update={"paragraphs": new_by_id.get(s.id, s.paragraphs)}) for s in draft.sections
    ]
    status.applied = bool(new_by_id)
    if len(new_by_id) == len(todo) and todo:
        status.status = "verified"
        status.message = "Prosa verificada: cada cifra procede de los hechos del borrador."
    elif new_by_id:
        status.status = "partial"
        status.message = "Algunas secciones no pasaron la verificación y se mantiene el texto determinista."
    elif any(n.startswith("no disponible") for n in status.sections.values()):
        status.status = "unavailable"
        status.message = next(n for n in status.sections.values() if n.startswith("no disponible"))
    else:
        status.message = "Ninguna sección pasó la verificación: se mantiene el texto determinista."
    return draft.model_copy(update={"sections": sections, "prose": status})
