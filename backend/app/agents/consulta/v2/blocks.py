"""Responsable blocks (NS, JMP, AM, JC, BP, AG, MO) and the «Fuera de portfolio» parallel accounts as a perimeter of
Consulta, resolved EXACTLY like the portal lenses: block -> Sub-Ind set read from config/lenses.yaml + the block
views (`agents.diagnostico.owners.block_map`); the parallel accounts are the Sub-Ind values no block owns
(`api.parallel_accounts.derive`, K-078). The LLM only names the block; the validator writes the Sub-Ind set into
`perimeter.filters` and keeps the block name in `perimeter.block` for the perimeter footer.

TRACE: REQ FR-09, FR-11 (TDS §7); K-078; ADR-0025; battery 2026-10-27 (g16)
"""

from __future__ import annotations

import re
from typing import Any

from app import parallel as PAR
from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold
from app.agents.diagnostico import owners
from app.analysis.contracts import Filters

SUB_IND = "Sub-Ind"
OUT = PAR.OUT_OF_PORTFOLIO  # "Fuera de portfolio"
MAX_LISTED = 8  # Sub-Ind values named in the perimeter footer before «… +N»
_BLOCK_KEYS = {
    "responsable", "bloque", "block", "lider", "líder", "responsable (bloque)", "perimetro", "perímetro",
}  # fmt: skip
_OUT_WORDS = {
    "fuera de portfolio", "fuera del portfolio", "fuera-portfolio", "sin-bloque", "sin bloque",
    "cuentas paralelas", "cuenta paralela", "cuentas en paralelo", "parallel",
}  # fmt: skip


def codes() -> tuple[str, ...]:
    return owners.block_map()[1]


def _alt() -> str:
    return "|".join(re.escape(c) for c in codes())


def parse_block(value: Any) -> str | None:
    """«ns» / «NS» -> NS; «fuera de portfolio» -> OUT; anything else -> None."""
    f = fold(str(value))
    for c in codes():
        if fold(c) == f:
            return c
    return OUT if f in _OUT_WORDS else None


def block_in_question(question: str) -> str | None:
    """«el bloque NS», «responsable JMP», «cuentas paralelas»: a block named in words."""
    if re.search(
        r"fuera\s+(?:de|del)\s+portfolio|cuentas?\s+paralelas?|cuentas?\s+en\s+paralelo", question, re.I
    ):
        return OUT
    m = re.search(
        rf"\b(?:bloque|responsable|portfolio|cartera)\s+(?:de\s+|del\s+)?({_alt()})\b", question, re.I
    )
    return parse_block(m.group(1)) if m else None


def code_token_in(question: str) -> str | None:
    """A bare block code in the question («qué hago en NS»): only used for action questions. UPPERCASE anywhere; in
    any case when it opens the question («jmp qué persigo esta semana», «am, dime…») or closes it after «en / de /
    para» («qué hago en ns?»): block codes are case-insensitive (qset S120)."""
    m = re.search(rf"(?<![\w/])({_alt()})(?![\w/])", question)
    if m:
        return parse_block(m.group(1))
    m = re.match(rf"^\s*¿?\s*({_alt()})\b(?=\s*[:,;.\-]|\s+\w)", question, re.I) or re.search(
        rf"\b(?:en|de|del|para|con)\s+({_alt()})\s*[?.!]*\s*$", question, re.I
    )
    return parse_block(m.group(1)) if m else None


def _is_sub_cg_or_ind(key: str) -> bool:
    try:
        return C.resolve_dimension(key) in ("Sub-CG", SUB_IND)
    except C.ToolError:
        return False


def split_block(filters: Filters, question: str, block_in: str | None = None) -> tuple[str | None, Filters]:
    """(block, filters without the block pseudo-filter). The planner may write `Responsable: NS`, `block: NS`, or
    mistake the code for a Sub-CG/Sub-Ind value (`Sub-CG: JMP`): all become the block perimeter."""
    block = parse_block(block_in) if block_in else None
    rest: Filters = {}
    for k, v in (filters or {}).items():
        vals = v if isinstance(v, list) else [v]
        parsed = [parse_block(x) for x in vals]
        if fold(k) in _BLOCK_KEYS and parsed and all(parsed):
            block = block or parsed[0]
        elif _is_sub_cg_or_ind(k) and parsed and parsed[0] != OUT and all(p and p != OUT for p in parsed):
            block = block or parsed[0]  # `Sub-CG: JMP` (a code, never a Sub-CG value)
        else:
            rest[k] = v
    return block or block_in_question(question), rest


def sub_inds_of(block: str, data: Any) -> list[str]:
    """Sub-Ind values of a block (view order), or the Sub-Ind values owned by no block for «Fuera de portfolio»."""
    if block == OUT:
        fn = getattr(data, "parallel_sub_inds", None)
        if fn is None:
            raise C.ToolError("este acceso a datos no conoce las cuentas paralelas")
        return list(fn())
    owned = owners.block_map()[0]
    subs = [s for s, b in owned.items() if b == block]
    if not subs:
        raise C.ToolError(f"Bloque desconocido: '{block}'. Bloques: {', '.join(codes())}, {OUT}")
    return subs


def apply_block(block: str, filters: Filters, data: Any) -> Filters:
    """Add the block's Sub-Ind set to the (already canonical) filters; intersect with an explicit Sub-Ind."""
    subs = data.canonical_filters({SUB_IND: sub_inds_of(block, data)})[SUB_IND]
    subs = subs if isinstance(subs, list) else [subs]
    out: Filters = dict(filters)
    for k in list(out):
        if _is_sub_ind(k):
            have = {fold(x) for x in (out[k] if isinstance(out[k], list) else [out[k]])}
            subs = [s for s in subs if fold(s) in have]
            if not subs:
                raise C.ToolError(f"El Sub-Ind pedido no pertenece al bloque {block}.")
            del out[k]
    out[SUB_IND] = subs
    return out


def _is_sub_ind(key: str) -> bool:
    try:
        return C.resolve_dimension(key) == SUB_IND
    except C.ToolError:
        return False


def block_text(block: str, subs: list[str]) -> str:
    """«Responsable NS (Sub-Ind: LS, Grifols)» / «Fuera de portfolio (Sub-Ind: Airbus, TRV…)»."""
    shown = [C.label_display(x) for x in subs[:MAX_LISTED]]
    more = f", … +{len(subs) - MAX_LISTED}" if len(subs) > MAX_LISTED else ""
    head = block if block == OUT else f"Responsable {block}"
    return f"{head} ({SUB_IND}: {', '.join(shown)}{more})"


def vocabulary_lines(parallel: list[str] | None = None) -> list[str]:
    """Planner vocabulary, generated from the same config as the lenses."""
    out = []
    for c in codes():
        subs = [s for s, b in owners.block_map()[0].items() if b == c]
        out.append(f"- {c} → Sub-Ind {', '.join(subs)}")
    out.append(f"- {OUT} → los Sub-Ind que ningún bloque posee (cuentas paralelas)")
    return out
