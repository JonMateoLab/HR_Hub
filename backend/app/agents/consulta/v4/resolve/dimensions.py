"""A name the reader finds in MORE THAN ONE dimension (D-AMBIG, decisión del controller 2026-11-05; ISSUE-134).

«Zenith» can be a Sub-CG and a client, «Transportation» a Cluster and an MM-Cluster, «Acciona» a client and a Sub-Ind: the
figures differ, so the user is ASKED, each reading an option the engine computes. This is ONE rule driven by the mention
table (what the reader found), not a list of pairs:

  - `competing(m)`         the readings of ONE mention that sit in different dimensions, in the reader's rank order, one per
                           dimension (the PRD's industry FIELDS are not among them: K-058 keeps them as fallback readings and
                           D-INDUSTRIA owns that question; a curated named set such as Top Client or Mid Market is ONE thing
                           the catalog defines, not a name in several places);
  - `fixed_by_context()`   True when the question or the conversation already says which dimension it is: a dimension word
                           right next to the name («cliente X», «Sub-CG X», «cartera X», «X (país)»), the dimension of the
                           data in focus, a dimension that requires another filter the question names (MM-Cluster + Mid
                           Market) or the block the user's «mi bloque» was resolved to.

Pure functions over a `MentionTable`, the question text and the focus: no data access, no translator.

TRACE: hold-out v4p-promotion D-AMBIG; ISSUE-096 (the Cluster / MM-Cluster ask this generalises)
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.agents.consulta.v4.ingress.normalize import fold_text
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.patch import perimeter_atoms
from app.agents.consulta.v4.qpl.schema import PFilter, PSet, Query
from app.agents.consulta.v4.resolve import _defaults as D
from app.agents.consulta.v4.resolve.lexicon import phrase_key
from app.agents.consulta.v4.resolve.mentions import Mention, MentionTable, Reading

CLIENT_DIM = "Master Client Level 1 Name"
BLOCK_KEY = "responsable_block"
_NAME_TYPES = frozenset({"dim_value", "client", "block"})
_JOINERS = frozenset({"de", "del", "el", "la", "los", "las", "como", "en", "llamado", "llamada", "que", "se", "llama"})
_BLOCK_NOUN = re.compile(r"(?:^|\s)(?:bloques?|blocks?)\s*(?:de\s+|del\s+)?(?:responsables?\s+)?$")
_WORD = {CLIENT_DIM: "cliente", BLOCK_KEY: "bloque de Responsable"}


def dimension_key(r: Reading) -> str | None:
    """The dimension this reading names, or None when it is not a perimeter-by-name reading the user could mean."""
    b = r.binding
    if r.type not in _NAME_TYPES:
        return None
    if r.type == "block" or (b.kind == "set" and b.name == BLOCK_KEY):
        return BLOCK_KEY
    if b.kind != "filter" or not b.dim or b.dim in D.INDUSTRY_FIELD_DIMS:
        return None
    return b.dim  # a client is a filter on the client dimension: the same shape as any other dimension


_SHORT = 16  # a column name longer than this reads badly in a question: its first Spanish alias is used instead


def dimension_word(key: str, lex: Any = None) -> str:
    """How the question says the dimension: «Sub-CG», «cliente», «MM-Cluster»… A long Book1 column name
    («Client Designation H1 Official (Acc Edge/Edge Gov)») is said with its first Spanish alias of the semantic layer."""
    if key in _WORD:
        return _WORD[key]
    if len(key) > _SHORT and lex is not None:
        es = [a for a in (getattr(lex, "dim_info", {}).get(key, {}).get("es") or ()) if "/" not in a]
        if es:
            return str(es[0])
    return key


def competing(m: Mention) -> tuple[tuple[str, Reading], ...]:
    """(dimension, reading) pairs of one mention, one per dimension, the reader's rank order. Fewer than two: nothing to ask."""
    if m.weak or m.type not in _NAME_TYPES:
        return ()
    seen: dict[str, Reading] = {}
    for r in m.candidates:
        k = dimension_key(r)
        if k is not None and k not in seen:
            seen[k] = r
    return tuple(seen.items()) if len(seen) >= 2 else ()


# ---------------------------------------------------------------- a clarifier that names one reading («IE (industrial equipment)»)
_PAREN = re.compile(r"\(([^()]{1,80})\)\s*$")
_APPOSITION = re.compile(r"^\s*(?:\(([^()]{1,80})\)|[,;:–—-]\s*(?:es decir|o sea|esto es|i\.e\.)?\s*([^,;.?!()]{1,60}))")


def clarifier_of(m: Mention, text: str) -> str | None:
    """The words a parenthesis or an apposition adds to the name: «(industrial equipment)» inside the mention's own text or right
    after it («IE (industrial equipment)», «IE, es decir industrial equipment»). None when there is none."""
    inside = _PAREN.search(m.text)
    if inside is not None:
        return inside.group(1).strip()
    after = _APPOSITION.match(text[m.span[1] :])
    if after is not None:
        return (after.group(1) or after.group(2) or "").strip() or None
    return None


def _entry_dimension(e: Any) -> str | None:
    """The dimension a lexicon entry names (the entry-side twin of `dimension_key`)."""
    b = e.binding
    if e.mtype == "client":
        return CLIENT_DIM
    if e.mtype == "block" or (b.kind == "set" and b.name == BLOCK_KEY):
        return BLOCK_KEY
    if e.mtype == "dim_value" and b.kind == "filter" and b.dim and b.dim not in D.INDUSTRY_FIELD_DIMS:
        return b.dim
    return None


def narrow_by_clarifier(
    m: Mention, text: str, comp: tuple[tuple[str, Reading], ...], lex: Any
) -> tuple[tuple[str, Reading], ...]:
    """The readings a clarifier names: the clarifier is looked up in the lexicon like any phrase (a value, a client name, an industry
    word) and the dimensions of what it finds say which readings of the name it means («IE (industrial equipment)»: «industrial
    equipment» is an industry word and a Cluster value, not a Sub-Ind). The readings unchanged when it names none of them or all of
    them (it then decides nothing)."""
    clar = clarifier_of(m, text)
    if clar is None:
        return comp
    dims: set[str] = set()
    words = fold_text(clar).split()
    for lo in (0, 1, 2):  # «el cluster iota works»: leading articles and a dimension word are not part of the name
        key = phrase_key(" ".join(words[lo:]))
        dims |= {d for e in lex.lookup(key) if (d := _entry_dimension(e)) is not None}
    named = tuple((d, r) for d, r in comp if d in dims)
    return named if 0 < len(named) < len(comp) else comp


# ---------------------------------------------------------------- a name coordinated with a name of ONE dimension («Spain frente a Portugal»)
_COORD_WORDS = frozenset({"y", "e", "o", "u", "ni", "con", "vs", "versus", "frente", "a", "contra", "comparado", "comparada", "respecto", "entre"})


def _coordinated(text: str) -> bool:
    """The words between two names are only a coordination («y», «frente a», «vs», «,», «/»): the two are listed side by side."""
    words = re.findall(r"[^\W_]+", text.lower())
    return bool(words or re.search(r"[,/;]", text)) and all(w in _COORD_WORDS for w in words)


def narrow_by_sibling(
    m: Mention, table: MentionTable, text: str, comp: tuple[tuple[str, Reading], ...]
) -> tuple[tuple[str, Reading], ...]:
    """The reading of the dimension a coordinated name has: «Revenue de Spain frente a Portugal» lists two names, one of them read in ONE
    dimension (a country), so the other is that dimension's value too; the question says it by its shape, as with a dimension word.
    The readings unchanged when no sibling names exactly one of this name's dimensions (it then decides nothing). ISSUE-160."""
    keys = {k for k, _r in comp}
    for o in table.mentions:
        if o.id == m.id or o.weak or o.type not in _NAME_TYPES or competing(o):
            continue
        dim = dimension_key(o.first)
        if dim is None or dim not in keys:
            continue
        lo, hi = (o.span[1], m.span[0]) if o.span[1] <= m.span[0] else (m.span[1], o.span[0])
        if lo <= hi and _coordinated(text[lo:hi]):
            return tuple((d, r) for d, r in comp if d == dim)
    return comp


# ---------------------------------------------------------------- what the focus is about
def focus_dimensions(query: Query | None, cat: Catalog) -> frozenset[str]:
    """Dimensions the data in focus is about: its perimeter filters and sets, and its grouping axes."""
    if query is None or not query.steps:
        return frozenset()
    out: set[str] = set()
    for step in query.steps:
        for a in perimeter_atoms(step.perimeter):
            if isinstance(a, PFilter):
                out.add(a.dim)
            elif isinstance(a, PSet):
                info = cat.named_set(a.name)
                out.add(BLOCK_KEY if a.name == BLOCK_KEY else (info.dim if info is not None and info.dim else a.name))
        for ax in step.group_by:
            out.add(BLOCK_KEY if ax.kind == "set" and ax.name == BLOCK_KEY else ax.name)
    return frozenset(out)


# ---------------------------------------------------------------- what the question already says
def _between_is_joiners(text: str) -> bool:
    return all(t in _JOINERS or t in "()" for t in re.findall(r"[^\W_]+|[()]", text.lower()))


def _dimension_word_beside(m: Mention, table: MentionTable, text: str, keys: Iterable[str]) -> str | None:
    """A dimension word right before / after the name (joiners only between) that is one of the name's dimensions."""
    keys = set(keys)
    before = text[: m.span[0]]
    if BLOCK_KEY in keys and _BLOCK_NOUN.search(before.lower()):
        return BLOCK_KEY
    for a in table.mentions:
        if a.id == m.id or a.weak and a.qualifies != m.id:
            continue
        r = a.first
        if a.type == "axis" and r.binding.dim in keys:
            dim = r.binding.dim
        elif a.type == "set" and r.binding.name == BLOCK_KEY and r.binding.member is None and BLOCK_KEY in keys:
            dim = BLOCK_KEY  # «cartera NS»: the block word itself
        else:
            continue
        lo, hi = (a.span[1], m.span[0]) if a.span[1] <= m.span[0] else (m.span[1], a.span[0])
        if a.qualifies == m.id or _between_is_joiners(text[lo:hi]):
            return dim
    return None


def _required_filters_said(keys: Iterable[str], table: MentionTable, m: Mention, cat: Catalog) -> str | None:
    """A dimension that only exists inside a filter (MM-Cluster inside Mid Market) is fixed when the question says the filter."""
    for k in keys:
        info = cat.dimension(k)
        req = dict(info.requires_filter) if info is not None and info.requires_filter else {}
        if not req:
            continue
        sets = cat.sets_matching(req)
        for o in table.mentions:
            if o.id == m.id or o.weak:
                continue
            for r in o.candidates:
                b = r.binding
                if (b.kind == "set" and b.name in sets and b.member is None) or (
                    b.kind == "filter" and b.dim in req and req[b.dim] in b.values
                ):
                    return k
    return None


def fixed_by_context(
    m: Mention, table: MentionTable, text: str, cat: Catalog, *, focus: Query | None, own_block: bool = False
) -> bool:
    """True when the question or the conversation already fixes the dimension of the name (so it is not asked)."""
    keys = [k for k, _r in competing(m)]
    if _dimension_word_beside(m, table, text, keys) is not None:
        return True
    if _required_filters_said(keys, table, m, cat) is not None:
        return True
    if own_block and BLOCK_KEY in keys:
        return True
    return bool(set(keys) & focus_dimensions(focus, cat))


def name_to_ask(
    table: MentionTable, text: str, cat: Catalog, *, focus: Query | None, own_block: bool = False
) -> tuple[Mention, tuple[tuple[str, Reading], ...]] | None:
    """The first name (text order) read in several dimensions the context does not fix, with its readings."""
    for m in table.mentions:
        comp = competing(m)
        if comp and not fixed_by_context(m, table, text, cat, focus=focus, own_block=own_block):
            return m, comp
    return None


# ---------------------------------------------------------------- which reading is the usual one (D-AMBIG 2, controller 2026-11-05)
def _clarify_config() -> dict[str, Any]:
    from app.agents.consulta.v4.policy import (
        policies as POL,  # the precedence is data: policies.yaml, `clarify`
    )

    return POL.clarify()


def ranked(comp: tuple[tuple[str, Reading], ...], precedence: Iterable[str] | None = None) -> tuple[tuple[str, Reading], ...]:
    """The readings in the order of the precedence (config `clarify.dimension_precedence`); a dimension that is not in it goes after
    the ones that are, in the reader's order."""
    prec = list(_clarify_config()["dimension_precedence"] if precedence is None else precedence)
    return tuple(sorted(comp, key=lambda c: prec.index(c[0]) if c[0] in prec else len(prec)))


def usual_reading(
    comp: tuple[tuple[str, Reading], ...],
    precedence: Iterable[str] | None = None,
    ask_between: Iterable[Iterable[str]] | None = None,
) -> tuple[str, Reading] | None:
    """The reading a name is answered with, or None when no reading is clearly the usual one: the first of the precedence, unless it
    is one of a pair that has no usual reading (`clarify.ask_between`: Cluster against MM-Cluster, ISSUE-096) and the other of the pair
    is also a reading of the name, or unless no reading of the name is in the precedence at all."""
    cfg = None if precedence is not None and ask_between is not None else _clarify_config()
    prec = list(cfg["dimension_precedence"] if precedence is None else precedence)  # type: ignore[index]
    pairs = [set(p) for p in (cfg["ask_between"] if ask_between is None else ask_between)]  # type: ignore[index]
    first = ranked(comp, prec)[0] if comp else None
    if first is None or first[0] not in prec:
        return None
    dims = {d for d, _r in comp}
    if any(first[0] in p and (p - {first[0]}) & dims for p in pairs):
        return None
    return first


def value_text(r: Reading) -> str:
    """The value of a reading as the close writes it («A&D», «SONAE GROUP», «AG»), without the dimension."""
    b = r.binding
    if b.kind == "set":
        return str(b.member or r.label)
    return str(b.values[0]) if b.values and b.values[0] is not None else r.label


def reading_phrase(dim: str, r: Reading, lex: Any = None) -> str:
    """«Sub-CG A&D», «cliente SONAE GROUP»: the dimension word and the value, said the way a question can say it again."""
    return f"{dimension_word(dim, lex)} {value_text(r)}"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " y " + parts[-1]


def declared_note(comp: tuple[tuple[str, Reading], ...], usual: tuple[str, Reading], lex: Any = None) -> str:
    """«Leído como Sub-CG A&D; también existe el Sub-Ind A&D.» (the other readings in the order of the precedence). The portal turns
    each «el <dimension> <valor>» into a one-click alternative (`app.consulta.actions.v3_alternatives`)."""
    others = [f"el {reading_phrase(d, r, lex)}" for d, r in ranked(comp) if d != usual[0]]
    verb = "existe" if len(others) == 1 else "existen"
    return f"Leído como {reading_phrase(usual[0], usual[1], lex)}; también {verb} {_join(others)}."


def question_of(name: str, comp: Iterable[tuple[str, Any]], lex: Any = None) -> str:
    words = [f"como {dimension_word(k, lex)}" for k, _r in comp]
    return f"¿«{name}» " + (", ".join(words[:-1]) + " o " + words[-1] if len(words) > 1 else words[0]) + "?"
