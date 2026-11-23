"""Step 3 of Consulta v3: `resolve(nq, lexicon) -> MentionTable` (design §4.3).

The deterministic reader of the question. It finds, longest span first, everything the lexicon knows (clients by exact
name, alias or fuzzy match; Sub-CG / Sub-Ind / Cluster / MM-Cluster / Country values; Responsable blocks; metrics and
families; cues; ordinals and references; the period words of the loaded close), reads the numbers with their units, and
reports what it could NOT resolve (`unknown`, with the closest candidates) instead of guessing.

The rules this module enforces, each with a test:
  - An ambiguous mention keeps EVERY candidate, ranked; it never silently picks. `ambiguous` says there is more than one
    primary reading, `default_reading` is set only when the catalog's `ambiguities` policy (or a single primary reading)
    decides it, and `Reading.note` carries the «Leo X como Y; en Z sería otra cifra» line.
  - A fuzzy hit (difflib >= 0.85, question word >= 5 letters) is `match="near"` and says so; it never replaces a name of
    another family: «Travel & Transportation» is `unknown` with its three closest labels, not Travel & Hospitality.
  - An industry word reads as Sub-CG (K-058); the PRD industry FIELDS are fallback readings unless the user names the field.
  - Cluster vs MM-Cluster, Portugal's three readings and «cartera» are ranked by the catalog's `ambiguities` (design §3.2).
  - Q2-Q4 next to «backlog» are members of the `backlog_trimestre` axis before they are periods (axis first, period after).

TRACE: REQ FR-11 (TDS §7); design 18 §4.2-§4.3, §9.1 HN-4, §9.2 CL-5; ADR-0038; v2/pairs.py _mentions
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.agents.consulta.v4.ingress.normalize import WORD_NUMBERS, NormQuestion, NumberMention, fold_text
from app.agents.consulta.v4.resolve import _defaults as D
from app.agents.consulta.v4.resolve.lexicon import (
    AmbiguityRule,
    Binding,
    Entry,
    Lexicon,
    MentionType,
    family_of,
    phrase_key,
)
from app.agents.consulta.v4.resolve.thresholds import read_thresholds

NEAR_CUTOFF = 0.85
NEAR_SURE = 0.93  # below it a fuzzy hit is a typo of a NAME only when it is written like one (capitalised, or after a cue noun)
NEAR_MIN_LETTERS = 5
UNKNOWN_NEAR_CUTOFF = 0.6

_PERIMETER_TYPES = frozenset({"client", "dim_value", "block", "set", "lens"})


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Reading(_Frozen):
    id: str  # r1, r2... within its mention, in rank order
    type: MentionType
    binding: Binding
    label: str  # the canonical label to show: «GRUPO FERROVIAL, S.A», «Cluster: Transportation»
    match: Literal["exact", "alias", "near", "none"]  # none: the reader knows nothing of it (unknown_term)
    score: float
    fallback: bool = (
        False  # a lower-grade reading kept for a later patch (industry FIELD, MM-Cluster without Mid Market)
    )
    note: str | None = None  # «Leo «Transportation» como Cluster; en MM-Cluster sería otra cifra.»
    source: str = ""


class NearLabel(_Frozen):
    label: str
    score: float
    type: MentionType


class Mention(_Frozen):
    id: str  # m1, m2... in text order
    span: tuple[int, int]  # in NormQuestion.text
    text: str
    type: MentionType  # the type of the first reading
    candidates: tuple[Reading, ...]
    ambiguous: bool = False  # more than one primary reading
    default_reading: str | None = None  # a reading id, only when a policy or a single primary reading decides
    defaulted: bool = (
        False  # the default came from the catalog's `ambiguities` policy (CL-5: say so in the answer)
    )
    weak: bool = False  # connector / filler: need not be consumed by the plan
    qualifies: str | None = None  # «Mid Market» next to a Cluster value: the id of the mention it qualifies
    near: tuple[
        NearLabel, ...
    ] = ()  # unknown_term only: the <= 3 closest labels of the loaded close (may be empty)

    @property
    def first(self) -> Reading:
        return self.candidates[0]

    def reading(self, rid: str) -> Reading | None:
        return next((r for r in self.candidates if r.id == rid), None)

    def has(self, kind: str) -> bool:
        return any(r.binding.kind == kind for r in self.candidates)


class Unknown(_Frozen):
    """A phrase that looks like a named entity and resolves to nothing (HN-4): never silently mapped."""

    id: str  # u1...
    span: tuple[int, int]
    text: str
    hint: Literal["client", "entity", "compound", "term", "confirm"]  # term: an `unknown_term` mention seen as a phrase; confirm: a doubtful fuzzy hit
    near: tuple[NearLabel, ...] = ()  # the <= 3 closest labels of the loaded close
    kind: str | None = None  # the noun the user put before the name («bloque ZZ» -> bloque), for «No encuentro un bloque…»
    readings: tuple[Reading, ...] = ()  # hint "confirm": the fuzzy readings to offer («¿Te refieres a PORTUGAL?»), never applied


class MentionTable(_Frozen):
    text: str
    mentions: tuple[Mention, ...]
    numbers: tuple[NumberMention, ...]
    unknown: tuple[Unknown, ...] = ()
    doubtful: tuple[Unknown, ...] = ()  # fuzzy hits that only RESEMBLE a name (hint "confirm"): asked, never applied (ISSUE-093)
    families: frozenset[str] = (
        frozenset()
    )  # metric families named: margin, b2b, backlog, missing, sales, revenue
    lexicon_hash: str = ""
    load_id: str = ""

    def get(self, mid: str) -> Mention | None:
        return next((m for m in self.mentions if m.id == mid), None)

    def of_type(self, *types: str) -> tuple[Mention, ...]:
        return tuple(m for m in self.mentions if m.type in types)

    def with_kind(self, kind: str) -> tuple[Mention, ...]:
        """Mentions with at least one reading of this binding kind (a span can read as set AND glossary)."""
        return tuple(m for m in self.mentions if m.has(kind))

    @property
    def perimeter_mentions(self) -> tuple[Mention, ...]:
        return tuple(m for m in self.mentions if m.type in _PERIMETER_TYPES)


# ---------------------------------------------------------------- scanning
@dataclass(frozen=True, slots=True)
class _Match:
    i: int  # first token
    j: int  # last token (inclusive)
    start: int
    end: int
    key: tuple[str, ...]
    entries: tuple[Entry, ...]


def _is_caps(raw: str) -> bool:
    return any(c.isalpha() for c in raw) and raw == raw.upper()


def _scan(nq: NormQuestion, lex: Lexicon) -> list[_Match]:
    toks = nq.tokens
    keys = [t.folded for t in toks]
    out: list[_Match] = []
    for i in range(len(toks)):
        for n in range(min(lex.max_len, len(toks) - i), 0, -1):
            es = lex.index.get(tuple(keys[i : i + n]))
            if es:
                out.append(
                    _Match(
                        i, i + n - 1, toks[i].start, toks[i + n - 1].end, tuple(keys[i : i + n]), tuple(es)
                    )
                )
    return out


_Q_TOKEN = re.compile(r"q[1-4]")
_FY_TOKEN = re.compile(r"fy(?:20)?\d\d")
_ORD_DIGITS = re.compile(r"(?<![\w.,])(\d{1,2})\s*\.?\s*[º°ª]")


def _special_entries(key: tuple[str, ...], lex: Lexicon, families: set[str], asked: str) -> list[Entry]:
    """Q1..Q4 and FYnn tokens: axis member (next to backlog) BEFORE period, period loaded or other (§4.2)."""
    out: list[Entry] = []
    tok = key[0]
    loaded = tok in lex.period_tokens
    if _Q_TOKEN.fullmatch(tok) and "backlog" in families:
        out.append(Entry("axis", Binding(kind="axis_member", name="backlog_trimestre", member=tok.upper()),
                         f"Trimestre (backlog FY actual): {tok.upper()}", "exact", 5, "q_axis"))  # fmt: skip
    if _Q_TOKEN.fullmatch(tok) or _FY_TOKEN.fullmatch(tok):
        out.append(
            Entry(
                "time",
                Binding(kind="time", key="loaded" if loaded else "other"),
                asked,
                "exact",
                15,
                "time_special",
            )
        )
    return out


def _block_case_ok(nq: NormQuestion, i: int, j: int) -> bool:
    """A block code in lower case (v2 `code_token_in`): opens the question, follows «bloque / responsable / cartera», closes
    it after en/de/del/para/con, or sits next to another code across vs / o / frente a / contra."""
    toks = nq.tokens
    prev = toks[i - 1].folded if i > 0 else ""
    if i == 0:
        return True
    if prev in {"bloque", "responsable", "portfolio", "cartera", "lider"}:
        return True
    tail = nq.text[toks[j].end :]
    if prev in {"en", "de", "del", "para", "con"} and re.fullmatch(r"[\s?.!]*", tail):
        return True
    return False


def _entry_ok(
    e: Entry, nq: NormQuestion, m: _Match, families: set[str], lex: Lexicon, codes_near: bool
) -> bool:
    raw = nq.text[m.start : m.end]
    if e.upper_only and not _is_caps(raw):
        if not (e.mtype == "block" and (_block_case_ok(nq, m.i, m.j) or codes_near)):
            return False
    if e.raw_exact is not None and raw.lower() != e.raw_exact:
        return False
    if e.gate is not None and e.gate not in families:
        return False
    if (
        e.mtype == "output_cue"
        and e.binding.key == "definicion"
        and m.i > 0
        and nq.tokens[m.i - 1].folded == "lo"
    ):
        return False  # «lo que es Portugal (país)» is a relative clause («Portugal como país»), not «¿qué es Portugal?»
    return True


def _near_codes(nq: NormQuestion, lex: Lexicon, matches: list[_Match]) -> set[int]:
    """Token indices of block codes written between two codes («ns frente a jmp»): allowed in any case."""
    codes = {phrase_key(c) for c in lex.blocks}
    pos = [m for m in matches if m.key in codes and len(m.key) == 1]
    ok: set[int] = set()
    for a in pos:
        for b in pos:
            if (
                a.j < b.i
                and b.i - a.j <= 3
                and {nq.tokens[k].folded for k in range(a.j + 1, b.i)}
                <= {"vs", "o", "frente", "a", "contra", "versus", "y", "e", "u"}
            ):
                ok.update({a.i, b.i})
    return ok


def _select(nq: NormQuestion, lex: Lexicon) -> tuple[list[tuple[_Match, tuple[Entry, ...]]], set[str]]:
    matches = _scan(nq, lex)
    families = {
        e.binding.family for m in matches for e in m.entries if e.mtype == "metric" and e.binding.family
    }
    if any(  # a B/(W) or vs-plan reading is in the question: the Operations / estándar variant words are cues then
        (e.mtype == "metric" and "B/(W)" in (e.binding.key or ""))
        or (e.mtype == "vs_cue" and e.binding.key == "plan")
        for m in matches
        for e in m.entries
    ):
        families.add("bw")
    # special tokens (Q1-Q4, FYnn) unless an index phrase already covers a longer span
    tok_cover = {k for m in matches if len(m.key) > 1 for k in range(m.i, m.j + 1)}
    for k, t in enumerate(nq.tokens):
        if k in tok_cover or not (_Q_TOKEN.fullmatch(t.folded) or _FY_TOKEN.fullmatch(t.folded)):
            continue
        extra = _special_entries((t.folded,), lex, families, nq.text[t.start : t.end])
        kept = [x for x in next((m.entries for m in matches if m.i == k and m.j == k), ())
                if x.mtype != "time"]  # fmt: skip
        matches = [m for m in matches if not (m.i == k and m.j == k)]
        matches.append(_Match(k, k, t.start, t.end, (t.folded,), tuple(extra + kept)))
    codes_ok = _near_codes(nq, lex, matches)
    filtered: list[tuple[_Match, tuple[Entry, ...]]] = []
    for m in matches:
        es = tuple(e for e in m.entries if _entry_ok(e, nq, m, families, lex, m.i in codes_ok))
        if es:
            filtered.append((m, es))
    filtered.sort(key=lambda x: (-(x[0].end - x[0].start), x[0].start))
    taken: list[tuple[int, int]] = []
    chosen: list[tuple[_Match, tuple[Entry, ...]]] = []
    for m, es in filtered:
        if any(m.start < b and a < m.end for a, b in taken):
            continue
        taken.append((m.start, m.end))
        chosen.append((m, es))
    chosen.sort(key=lambda x: x[0].start)
    return chosen, families


# ---------------------------------------------------------------- readings
def _reading_label(e: Entry) -> str:
    b = e.binding
    if b.kind == "filter" and b.dim and b.dim != "Master Client Level 1 Name" and e.mtype == "dim_value":
        return (
            f"{b.dim}: {e.label}"
            if b.dim != "Sub-CG" or e.source != "industry_word"
            else f"Sub-CG: {e.label}"
        )
    return e.label


def _spec_matches(spec: tuple[tuple[str, str], ...], r: Reading) -> bool:
    s = dict(spec)
    b = r.binding
    if "dim" in s and b.dim != s["dim"]:
        return False
    if "value" in s and fold_text(s["value"]) not in {fold_text(v or "") for v in b.values}:
        return False
    if "set" in s and not (b.kind == "set" and b.name == s["set"]):
        return False
    return True


def _rule_applies(rule: AmbiguityRule, text: str, readings: list[Reading]) -> bool:
    if rule.get("with"):
        return False  # a context rule: it needs ANOTHER mention (`_context_rules`), not only these readings
    mtype = rule.get("mention_type")
    values_in = rule.get("values_in")
    label = rule.get("mention_label")
    if label is not None:
        return fold_text(text) == fold_text(str(label))
    if mtype == "block":  # «NS» or «cartera»: the lenses' block (D6) and the Portfolio column compete
        return any(
            r.binding.kind == "set" and r.binding.name == "responsable_block" for r in readings
        ) and any(r.binding.dim == "Portfolio" for r in readings)
    if mtype == "dim_value" and values_in:
        dims = {r.binding.dim for r in readings if r.binding.dim in set(values_in)}
        return len(dims) >= 2
    return False


@dataclass
class _Ctx:
    mm: bool
    named_dims: set[str]
    country: bool


def _context(chosen: list[tuple[_Match, tuple[Entry, ...]]], skip: _Match | None = None) -> _Ctx:
    mm = False
    dims: set[str] = set()
    country = False
    for m, es in chosen:
        if m is skip:
            continue
        for e in es:
            if e.binding.name == "mid_market" or (e.mtype == "axis" and e.binding.dim == "MM-Cluster"):
                mm = True
            if e.mtype == "axis" and e.binding.dim:
                dims.add(e.binding.dim)
            if e.binding.dim == "Country/ Location":
                country = True
    return _Ctx(mm, dims, country)


def _is_field_or_nested(dim: str | None, lex: Lexicon) -> bool:
    """A PRD industry FIELD or a nested Sub-Ind: readings that give way to a curated industry word / client name."""
    return dim in D.INDUSTRY_FIELD_DIMS or lex.dim_info.get(dim or "", {}).get("hierarchy") == "nested"


def _requires_filter(dim: str | None, lex: Lexicon) -> bool:
    return bool(lex.dim_info.get(dim or "", {}).get("requires_filter"))


def _build_readings(
    text: str,
    es: tuple[Entry, ...],
    lex: Lexicon,
    ctx: _Ctx,
    with_sets: dict[str, tuple[tuple[str, str], ...]],
) -> tuple[list[Reading], str | None, bool]:
    """Ranked readings of one span, the default reading id and whether a catalog policy chose it."""
    # An industry word reads as Sub-CG and a client name as the client (K-058): the industry FIELDS and the nested
    # Sub-Ind value of the same text stay as fallback readings, never as competitors. A named set («Top Client») IS
    # its Sub-CG value (one reading, not two) and the same word in another dimension is a fallback.
    has_curated = any(e.source in {"industry_word", "client", "client_alias"} for e in es)
    set_vals = {
        (sp.get("dim"), tuple(sp.get("values") or ()))
        for e in es
        if e.source == "set" and e.binding.kind == "set"
        for sp in [lex.named_sets.get(e.binding.name or "", {})]
        if sp.get("dim")
    }
    best: dict[tuple[str, Binding], tuple[Entry, int]] = {}
    for e in es:
        if e.mtype == "dim_value" and (e.binding.dim, tuple(e.binding.values)) in set_vals:
            continue
        rank = e.rank - (100 if e.mtype == "dim_value" and e.binding.dim in ctx.named_dims else 0)
        key = (e.mtype, e.binding)
        if key not in best or rank < best[key][1]:
            best[key] = (
                e,
                rank,
            )  # the user named the dimension («cluster Transportation»): its values go first
    readings: list[Reading] = []
    for e, _ in sorted(best.values(), key=lambda x: (x[1], x[0].order)):
        named = e.binding.dim in ctx.named_dims
        demoted = (
            e.mtype == "dim_value"
            and not named
            and ((has_curated and _is_field_or_nested(e.binding.dim, lex)) or bool(set_vals))
        )
        readings.append(
            Reading(
                id="",
                type=e.mtype,
                binding=e.binding,
                label=_reading_label(e),
                match=e.match,
                score=1.0 if e.match == "exact" else 0.95,
                source=e.source,
                fallback=demoted,
            )  # fmt: skip
        )
    rule = next((r for r in lex.ambiguities if _rule_applies(r, text, readings)), None)
    picked = _apply_rule(rule, readings, ctx, with_sets, text) if rule is not None else None
    if picked is not None:
        readings = [replace_id(r, k + 1) for k, r in enumerate(picked)]
        return readings, readings[0].id, True
    if rule is None:
        # a MM-Cluster-style value (it requires a filter) is a fallback unless Mid Market is in the question
        has_plain = any(
            r.binding.kind == "filter" and not _requires_filter(r.binding.dim, lex) for r in readings
        )
        readings = [
            r.model_copy(update={"fallback": True})
            if (r.binding.kind == "filter" and _requires_filter(r.binding.dim, lex) and not ctx.mm
                and has_plain and r.binding.dim not in ctx.named_dims)
            else r
            for r in readings
        ]  # fmt: skip
    readings.sort(key=lambda r: r.fallback)  # stable: primary readings first, ranked order kept
    return [replace_id(r, k + 1) for k, r in enumerate(readings)], None, False


def _same_group(a: str, b: str) -> bool:
    """Readings compete only inside one family: perimeters with perimeters, everything else by type."""
    return a == b or (a in _PERIMETER_TYPES and b in _PERIMETER_TYPES)


def replace_id(r: Reading, k: int) -> Reading:
    return r.model_copy(update={"id": f"r{k}"})


def _apply_rule(
    rule: AmbiguityRule,
    readings: list[Reading],
    ctx: _Ctx,
    with_sets: dict[str, tuple[tuple[str, str], ...]],
    text: str,
) -> list[Reading] | None:
    """The readings in the order the catalog policy lists them, its default FIRST and a note on it; None when the
    policy has no default (the mention then stays ambiguous: CL-1 asks)."""
    d = dict(rule.default)
    if not d or ("pick" not in d and "if_context" not in d and "if_paired_with_country" not in d):
        return None
    present: list[
        tuple[int, Reading]
    ] = []  # (index in the policy's list, reading) for the readings this load has
    for si, spec in enumerate(rule.readings):
        r = next((x for x in readings if _spec_matches(spec, x)), None)
        if r is None:
            continue
        w = dict(spec).get("with")
        if (
            w in with_sets
        ):  # MM-Cluster only exists inside Segment = MM-PRD (K-059): the filter travels with it
            r = r.model_copy(update={"binding": r.binding.model_copy(update={"with_": with_sets[w]})})
        present.append((si, r))
    if not present:
        return None
    # design §3.2 default: {if_paired_with_country: i, if_context: ctx, pick: j, else: k}
    wanted = d.get("pick", 0)
    if "if_paired_with_country" in d and ctx.country:
        wanted = d["if_paired_with_country"]
    elif "if_context" in d:
        wanted = d.get("pick", 0) if ctx.mm else d.get("else", 0)
    first = next(
        (p for p in present if p[0] == wanted), present[0]
    )  # absent in this load: the first one present
    ordered = [first, *[p for p in present if p is not first]]
    out: list[Reading] = []
    for k, (_, r) in enumerate(ordered):
        if k == 0 and len(ordered) > 1 and rule.note:
            o = ordered[1][1]
            note = rule.note.format(
                label=text, reading=r.binding.dim or r.binding.name or r.label,
                other=o.binding.dim or o.binding.name or o.label,
            )  # fmt: skip
            r = r.model_copy(update={"note": note})
        out.append(r)
    rest = [r for r in readings if not any(_spec_matches(sp, r) for sp in rule.readings)]
    return [*out, *rest]


# ---------------------------------------------------------------- near and unknown
def _word_ok(tok_folded: str, lex: Lexicon) -> bool:
    return tok_folded.isalpha() and tok_folded not in D.STOPWORDS


def _sure_near(nq: NormQuestion, lex: Lexicon, i: int, j: int, best: float) -> bool:
    """A fuzzy hit is read as the name it resembles only when it is almost the same spelling, or it is WRITTEN like a name
    (capitalised in mid-sentence, or after «cliente» / «cuenta»…). A lower-case ordinary word that merely looks like a name
    («portal» / PORTUGAL, «accion» / ACCIONA) is never turned into it silently (hold-out FUZZY): it is asked about."""
    toks = nq.tokens
    if best >= NEAR_SURE:
        return True
    if i > 0 and toks[i - 1].folded in lex.entity_cue_words:
        return True
    before = nq.text[: toks[i].start].rstrip()
    sentence_start = not before or before[-1] in ".?!¿¡:"
    return nq.text[toks[i].start : toks[i].start + 1].isupper() and not sentence_start


def _near(
    nq: NormQuestion, lex: Lexicon, covered: set[int], runs: list[tuple[int, int]]
) -> tuple[
    list[tuple[int, int, list[tuple[float, Entry]]]], list[tuple[int, int, list[tuple[float, Entry]]]]
]:
    """Fuzzy hits over windows of uncovered tokens: (first token, last token, [(ratio, entry)...]), split into the SURE
    ones and the DOUBTFUL ones (`_sure_near`). A capitalised run of several words («ZORGLUB INDUSTRIES») is matched as a
    WHOLE only: a word of it is never read on its own."""
    toks = nq.tokens
    out: list[tuple[int, int, list[tuple[float, Entry]]]] = []
    doubtful: list[tuple[int, int, list[tuple[float, Entry]]]] = []
    used = set(covered)
    multi = [(a, b) for a, b in runs if b > a]
    for n in (4, 3, 2, 1):
        for i in range(len(toks) - n + 1):
            idx = range(i, i + n)
            if any(k in used for k in idx):
                continue
            if any(a <= i + n - 1 and i <= b and (i, i + n - 1) != (a, b) for a, b in multi):
                continue
            ws = [toks[k].folded for k in idx]
            if not (_word_ok(ws[0], lex) and _word_ok(ws[-1], lex)):
                continue
            if not all(w.isalpha() or w == "&" for w in ws):
                continue
            s = " ".join(ws)
            if n == 1 and (len(s) < NEAR_MIN_LETTERS or s in lex.known_words):
                continue
            if len(s) < NEAR_MIN_LETTERS:
                continue
            if all(w in lex.known_words for w in ws):
                continue
            lo, hi = int(len(s) * 0.7), int(len(s) / 0.7) + 1
            pool = [(c, es) for ln in range(lo, hi + 1) for c, es in lex.near_pool.get(ln, ()) if c != s]
            hits = difflib.get_close_matches(s, [c for c, _ in pool], n=6, cutoff=NEAR_CUTOFF)
            if not hits:
                continue
            by = dict(pool)
            scored: list[tuple[float, Entry]] = []
            for h in hits:
                ratio = difflib.SequenceMatcher(None, s, h).ratio()
                scored += [(ratio, e) for e in by[h]]
            (out if _sure_near(nq, lex, i, i + n - 1, max(r for r, _ in scored)) else doubtful).append((i, i + n - 1, scored))
            used.update(idx)
    return out, doubtful


# the nouns that introduce the NAME of a perimeter entity: «el bloque ZZ», «el Sub-CG XYZ», «el segmento Platino». What follows
# one that the close does not have is an unknown entity (HN-4) even when it is short or written in lower case (ISSUE-092).
_ENTITY_NOUNS = {
    "bloque": "bloque", "bloques": "bloque", "block": "bloque", "sub-cg": "Sub-CG", "subcg": "Sub-CG", "cluster": "cluster",
    "clusters": "cluster", "mm-cluster": "MM-Cluster", "segmento": "segmento", "segmentos": "segmento",
}  # fmt: skip
_ENTITY_TAIL = re.compile(r"\s*(?:[?.!,;:)]|$|y\b|o\b|en\b|de\b|vs\b|frente\b|con\b|por\b|y\b)")


def _unknown_runs(
    nq: NormQuestion, lex: Lexicon, covered: set[int], lone_axis: frozenset[int] = frozenset()
) -> list[tuple[int, int, str, str | None]]:
    """Runs of uncovered tokens that look like a named entity: capitalised (not opening a sentence) or after «cliente»
    / «bloque» / «Sub-CG» / «cluster» / «segmento». The 4th item is the noun the user used (None when there is none)."""
    toks = nq.tokens
    runs: list[tuple[int, int, str, str | None]] = []
    k = 0
    n = len(toks)

    def sentence_start(i: int) -> bool:
        before = nq.text[: toks[i].start].rstrip()
        return not before or before[-1] in ".?!¿¡:"

    def entity_like(i: int) -> bool:
        t = toks[i]
        w = t.folded
        raw = nq.text[t.start : t.end]
        return (
            i not in covered and w.isalpha() and len(w) >= 3 and w not in D.STOPWORDS and w not in D.ACRONYMS
            and w not in lex.common_words
            and (raw[:1].isupper() and not sentence_start(i))
        )  # fmt: skip

    while k < n:
        if entity_like(k) and (len(toks[k].folded) >= 4):
            j = k
            while j + 1 < n and entity_like(j + 1):
                j += 1
            hint = "client" if k > 0 and toks[k - 1].folded in lex.entity_cue_words else "entity"
            runs.append((k, j, hint, None))
            k = j + 1
        elif (
            toks[k].folded in {"cliente", "cuenta", "client", "account"}
            and (k not in covered or k in lone_axis)
            and k + 1 < n
        ):
            j = k + 1
            while j < n and toks[j].folded in {"llamado", "llamada", "de", "del"}:
                j += 1
            s = j
            while (
                j < n
                and j not in covered
                and toks[j].folded.isalpha()
                and toks[j].folded not in D.STOPWORDS
                and toks[j].folded not in lex.common_words
                and j - s < 2
            ):
                j += 1
            tail = nq.text[toks[j - 1].end :] if j > s else ""
            if j > s and re.match(r"\s*(?:[?.!,;:)]|$|y\b|o\b|en\b|de\b|vs\b|frente\b)", tail):
                runs.append((s, j - 1, "client", None))
            k = max(j, k + 1)
        elif toks[k].folded in _ENTITY_NOUNS and k + 1 < n:
            j = k + 1
            while j < n and toks[j].folded in {"llamado", "llamada", "de", "del"}:
                j += 1
            s = j
            while j < n and j - s < 2 and _entity_name_token(nq, toks, j, covered, lex):
                j += 1
            tail = nq.text[toks[j - 1].end :] if j > s else ""
            if j > s and _ENTITY_TAIL.match(tail):
                runs.append((s, j - 1, "entity", _ENTITY_NOUNS[toks[k].folded]))
            k = max(j, k + 1)
        else:
            k += 1
    return runs


def _entity_name_token(nq: NormQuestion, toks: Any, j: int, covered: set[int], lex: Lexicon) -> bool:
    """A token that can be the NAME after «bloque» / «Sub-CG» / «cluster» (a code or a capitalised word, never a plain word
    of the language or of the vocabulary): «ZZ», «Platino», «b7»; not «grande», «mayor», «de»."""
    w = toks[j].folded
    raw = nq.text[toks[j].start : toks[j].end]
    return (
        j not in covered and w.isalnum() and any(c.isalpha() for c in w) and w not in D.STOPWORDS
        and w not in D.GENERIC_WORDS and w not in D.COMMON_VERBS and w not in WORD_NUMBERS
        and w not in lex.known_words and w not in lex.common_words
        and (raw[:1].isupper() or len(w) <= 3)
    )  # fmt: skip


def _near_labels(s: str, lex: Lexicon, limit: int = 3) -> tuple[NearLabel, ...]:
    pool = [
        (c, es)
        for ln, items in lex.near_pool.items()
        if abs(ln - len(s)) <= max(4, len(s))
        for c, es in items
    ]
    hits = difflib.get_close_matches(s, [c for c, _ in pool], n=12, cutoff=UNKNOWN_NEAR_CUTOFF)
    by = dict(pool)
    seen: set[str] = set()
    out: list[NearLabel] = []
    for h in hits:
        ratio = round(difflib.SequenceMatcher(None, s, h).ratio(), 3)
        for e in by[h]:
            if e.label in seen:
                continue
            seen.add(e.label)
            out.append(NearLabel(label=e.label, score=ratio, type=e.mtype))
    out.sort(key=lambda x: (-x.score, x.label))
    return tuple(out[:limit])


def _compound_unknown(nq: NormQuestion, lex: Lexicon) -> list[tuple[int, int]]:
    """«Travel & Transportation»: «X & Y» where a loaded label has the same X or the same Y but not both. Token spans."""
    toks = nq.tokens
    labels = [lab for labs in lex.dim_labels.values() for lab in labs if "&" in lab]
    out: list[tuple[int, int]] = []
    for i, t in enumerate(toks):
        if t.folded != "&" or i == 0 or i + 1 >= len(toks):
            continue
        left, right = toks[i - 1].folded, toks[i + 1].folded
        if not (left.isalpha() and right.isalpha()):
            continue
        key = (left, "&", right)
        if lex.index.get(key):
            continue
        for lab in labels:
            lk = phrase_key(lab)
            if "&" in lk:
                p = lk.index("&")
                if (lk[:p] == (left,) or lk[p + 1 :] == (right,)) and lk != key:
                    out.append((i - 1, i + 1))
                    break
    return out


# ---------------------------------------------------------------- numbers, ordinals
def _filter_numbers(
    nq: NormQuestion, mentions_spans: list[tuple[tuple[int, int], str]]
) -> tuple[NumberMention, ...]:
    keep: list[NumberMention] = []
    for nm in nq.numbers:
        a, b = nm.span
        if any(
            s <= a
            and b <= e
            and t in {"glossary", "set", "dim_value", "time", "metric", "no_source_topic", "client", "block"}
            for (s, e), t in mentions_spans
        ):
            continue
        keep.append(nm)
    return tuple(keep)


_ACRONYM = re.compile(r"^[A-ZÁÉÍÓÚÑ]{2,6}$")


def _verb_like(w: str) -> bool:
    return w in D.COMMON_VERBS or w.endswith(("mos", "ando", "iendo", "ado", "ido"))


def _unknown_terms(nq: NormQuestion, lex: Lexicon, covered: set[int], raws: list[_Raw]) -> list[_Raw]:
    """F8: a word the question asks FOR and the reader knows nothing about («dame el NPS», «cuánto overhead», «y el
    forecast», «el BAU») is a mention of type `unknown_term`, so the plan cannot silently drop it and assume Revenue.
    Only in the slots where a question asks for a thing (after a quantity word, after «dame el / cuál es el / y el»), or
    for an unknown ALL-CAPS acronym; a verb, an adjective or a chart word elsewhere is never one."""
    toks = nq.tokens
    taken = [(r.start, r.end) for r in raws]
    out: list[_Raw] = []
    for k, t in enumerate(toks):
        w = t.folded
        raw = nq.text[t.start : t.end]
        if (
            k in covered
            or not w.isalpha()
            or len(w) < 3
            or w in D.STOPWORDS
            or w in lex.known_words
            or w in D.GENERIC_WORDS
            or w in D.ACRONYMS
            or w in WORD_NUMBERS  # «sus tres mayores»: a number word is never a thing asked for
            or _verb_like(w)
            or any(a < t.end and t.start < b for a, b in taken)
        ):
            continue
        p1 = toks[k - 1].folded if k >= 1 else ""
        p2 = toks[k - 2].folded if k >= 2 else ""
        slot = p1 in D.QUANTITY_WORDS or (p1 in D.DETERMINERS and p2 in D.REQUEST_WORDS)
        acro = bool(_ACRONYM.match(raw)) and not nq.text[t.end : t.end + 1] == ":"
        if not (slot or acro):
            continue
        b = Binding(kind="unknown", key=w)
        rd = Reading(
            id="r1", type="unknown_term", binding=b, label=raw, match="none", score=0.0, source="unknown_term"
        )
        out.append(_Raw(t.start, t.end, raw, [rd], "r1", False, False, _near_labels(w, lex)))
        covered.add(k)
    return out


_SIGNED = re.compile(r"^[+\-−–]")


def _mark_claims(nq: NormQuestion, numbers: tuple[NumberMention, ...]) -> tuple[NumberMention, ...]:
    """Numbers the user asserts (`claim=True`): the plan need not consume them and the verifier compares them with the
    engine's figure. Never a count («top 3»), a year, or a number a comparator introduces («más de 1 M$»)."""
    toks = nq.tokens
    out: list[NumberMention] = []
    reads = {r.number_id: r for r in read_thresholds(nq)}
    for nm in numbers:
        if nm.year_like or nm.unit_hint == "count":
            out.append(nm)
            continue
        if (r := reads.get(nm.id)) is not None:  # ISSUE-084: a comparator phrase makes it a threshold, signed by the phrase
            out.append(nm.model_copy(update={"claim": False, "value": r.value}))
            continue
        idx = next((k for k, t in enumerate(toks) if t.end > nm.span[0]), len(toks))
        before = [t.folded for t in toks[max(0, idx - 3) : idx]]
        after = [t.folded for t in toks[idx + 1 : idx + 3]] if idx < len(toks) else []
        raw_before = nq.text[max(0, nm.span[0] - 3) : nm.span[0]]
        symbol = bool(re.search(r"[<>≥≤]=?\s*$", raw_before))
        threshold = (
            symbol or bool(set(before) & D.COMPARATOR_WORDS) or bool({"mas", "menos"} & set(after[:1]))
        )
        signed = bool(_SIGNED.match(nq.text[nm.span[0] : nm.span[1]].lstrip()))
        asserted = bool(set(before) & D.CLAIM_VERBS)
        out.append(nm.model_copy(update={"claim": True}) if (not threshold and (signed or asserted)) else nm)
    return tuple(out)


_PREP_BEFORE_YEAR = {"en", "de", "del", "durante", "ano", "fy", "ejercicio", "cierre"}
_CMP_BEFORE = {"mayor", "menor", "superior", "inferior", "mas", "menos", "sobre", "bajo", "que", "a"}


@dataclass
class _Raw:
    """A mention before ids: span, ranked readings and what the policy said about them."""

    start: int
    end: int
    text: str
    readings: list[Reading]
    default_id: str | None = None
    defaulted: bool = False
    weak: bool = False
    near: tuple[NearLabel, ...] = ()


def _single(binding: Binding, mtype: MentionType, label: str, match: str, source: str) -> list[Reading]:
    return [Reading(id="r1", type=mtype, binding=binding, label=label, match=match, score=1.0, source=source)]  # type: ignore[arg-type]


def _near_readings(scored: list[tuple[float, Entry]], lex: Lexicon) -> list[Reading]:
    """Fuzzy readings, best ratio first; the industry FIELDS / nested Sub-Ind of a curated hit give way to it."""
    best: dict[Binding, tuple[float, Entry]] = {}
    for ratio, e in scored:
        if e.binding not in best or ratio > best[e.binding][0]:
            best[e.binding] = (ratio, e)
    rs = sorted(best.values(), key=lambda x: (-x[0], x[1].rank, x[1].order))
    curated = any(e.source in {"client", "client_alias", "industry_word"} for _, e in rs)
    readings = [
        Reading(
            id="", type=e.mtype, binding=e.binding, label=_reading_label(e), match="near", score=round(ratio, 3),
            source=e.source, fallback=curated and e.mtype == "dim_value" and _is_field_or_nested(e.binding.dim, lex),
        )
        for ratio, e in rs
    ]  # fmt: skip
    readings.sort(key=lambda r: r.fallback)
    return [replace_id(r, k + 1) for k, r in enumerate(readings)]


_PAREN_OPEN = re.compile(r"\s*\(\s*$")
_PAREN_CLOSE = re.compile(r"^\s*\)")


def _merge_appositives(raws: list[_Raw], nq: NormQuestion) -> list[_Raw]:
    """«IE (industrial equipment)»: a parenthesis that restates the entity before it is ONE mention, never two to be
    AND-ed. The readings both spellings agree on come first (the user said the same thing twice); what only one of them
    says stays as a fallback reading. Without a reading in common the two are separate things («Pharma (Cluster)»)."""
    out: list[_Raw] = []
    for r in raws:
        prev = out[-1] if out else None
        if (
            prev is not None
            and prev.readings
            and r.readings
            and prev.readings[0].type in _PERIMETER_TYPES
            and r.readings[0].type in _PERIMETER_TYPES
            and _PAREN_OPEN.search(nq.text[prev.end : r.start])
            and _PAREN_CLOSE.search(nq.text[r.end :])
        ):
            theirs = {x.binding for x in r.readings if not x.fallback}
            shared = [x for x in prev.readings if x.binding in theirs]
            if shared:
                keep = {x.binding for x in shared}
                rest = [x for x in [*prev.readings, *r.readings] if x.binding not in keep]
                seen: set[Binding] = set()
                tail = []
                for x in rest:
                    if x.binding not in seen:
                        seen.add(x.binding)
                        tail.append(x.model_copy(update={"fallback": True}))
                merged = [replace_id(x, k + 1) for k, x in enumerate([*shared, *tail])]
                close = _PAREN_CLOSE.search(nq.text[r.end :])
                end = r.end + (close.end() if close else 0)
                out[-1] = _Raw(prev.start, end, nq.text[prev.start : end], merged, None, False, False)
                continue
        out.append(r)
    return out


_DIM_JOINERS = frozenset({"de", "del", "el", "la", "como", "en"})


def _name_the_dimension(mentions: list[Mention], nq: NormQuestion) -> list[Mention]:
    """«cluster Transportation», «Portugal (país)», «el país de Portugal»: a dimension word right beside a value of that
    dimension names the value's kind; it is no axis to group by (weak, qualifies the value)."""
    out = list(mentions)
    for k, a in enumerate(out):
        if a.first.type != "axis" or a.weak or not a.first.binding.dim:
            continue
        for j in (k - 1, k + 1):
            if not 0 <= j < len(out):
                continue
            v = out[j]
            if v.first.type != "dim_value" or v.weak:
                continue
            r = (v.reading(v.default_reading) if v.default_reading else None) or v.first
            if r.binding.dim != a.first.binding.dim:
                continue
            lo, hi = (v.span[1], a.span[0]) if j < k else (a.span[1], v.span[0])
            between = [t for t in re.findall(r"[^\W_]+|[()]", nq.text[lo:hi].lower())]
            if all(t in _DIM_JOINERS or t in "()" for t in between):
                out[k] = a.model_copy(update={"weak": True, "qualifies": v.id})
                break
    return out


def _year_mentions(nq: NormQuestion, lex: Lexicon) -> list[_Raw]:
    """«en 2025»: a year after a period word is a period, not a threshold («mayor que 2025 k$»)."""
    toks = nq.tokens
    out: list[_Raw] = []
    loaded_years = {t[-2:] for t in lex.period_tokens if t.startswith("fy")}
    for nm in nq.numbers:
        if not nm.year_like:
            continue
        idx = next((k for k, t in enumerate(toks) if t.start == nm.span[0]), None)
        prev = toks[idx - 1].folded if idx else ""
        if prev in _PREP_BEFORE_YEAR and not (idx and idx > 1 and toks[idx - 2].folded in _CMP_BEFORE):
            b = Binding(kind="time", key="loaded" if nm.text[-2:] in loaded_years else "other")
            out.append(
                _Raw(
                    nm.span[0],
                    nm.span[1],
                    nm.text,
                    _single(b, "time", "otro periodo", "exact", "time_special"),
                )
            )
    return out


# «cuántos k$ de revenue…», «cuántos euros…», «cuántos meses de backlog…»: the quantity asked for is an AMOUNT (of money,
# of months, of points); «cuántos» there is no count cue
_MONEY_AFTER = re.compile(
    r"\s*(?:k\s*[$€]|k\s*(?:usd|eur)\b|euros?\b|eur\b|dolares?\b|usd\b|millones?\b|miles\b"
    r"|mes(?:es)?\s+de\b|puntos?\s+(?:porcentuales|basicos)\b|pp\b|bps\b)"  # «cuántos meses de backlog»: an amount of months
)


def _asks_an_amount(nq: NormQuestion, m: _Match, es: tuple[Entry, ...]) -> bool:
    """True for a count cue («cuántos / cuántas») written right before a money / month / point unit: it asks «how much», not «how many».
    Counting it would answer a different question (a number of clients where an amount of k$ was asked)."""
    is_count = any(e.mtype == "output_cue" and e.binding.key == "conteo" for e in es) and all(
        e.mtype in ("output_cue", "filler") for e in es
    )
    return is_count and _MONEY_AFTER.match(nq.folded[m.end :]) is not None


def resolve(nq: NormQuestion, lex: Lexicon) -> MentionTable:
    """The `MentionTable` of a normalised question under `lex` (design §4.3)."""
    chosen, families = _select(nq, lex)
    toks = nq.tokens
    number_spans = [nm.span for nm in nq.numbers]
    # unit words inside a number («2 pp», «3 puntos») are no cues
    chosen = [(m, es) for m, es in chosen if not any(a < m.start and m.end <= b for a, b in number_spans)]
    chosen = [(m, es) for m, es in chosen if not _asks_an_amount(nq, m, es)]
    covered = {k for m, _ in chosen for k in range(m.i, m.j + 1)}
    with_sets = {
        name: ((spec["dim"], str(spec["values"][0])),)
        for name, spec in lex.named_sets.items()
        if spec.get("dim") and spec.get("values")
    }

    raws: list[_Raw] = []
    for m, es in chosen:
        text = nq.text[m.start : m.end]
        readings, default_id, defaulted = _build_readings(text, es, lex, _context(chosen, skip=m), with_sets)
        raws.append(_Raw(m.start, m.end, text, readings, default_id, defaulted, all(e.weak for e in es)))

    # fuzzy hits over what is left (a capitalised run of several words is matched as a whole only)
    lone_axis = frozenset(m.i for m, es in chosen if m.i == m.j and all(e.mtype == "axis" for e in es))
    runs = [(i, j) for i, j, _, _k in _unknown_runs(nq, lex, covered, lone_axis)]
    near_hits, doubtful_hits = _near(nq, lex, covered, runs)
    for i, j, scored in near_hits:
        covered.update(range(i, j + 1))
        s, e = toks[i].start, toks[j].end
        raws.append(_Raw(s, e, nq.text[s:e], _near_readings(scored, lex)))
    confirm: list[Unknown] = []
    for i, j, scored in doubtful_hits:  # not a mention: the word stays a plain word until the user says it is the name
        covered.update(range(i, j + 1))
        s, e = toks[i].start, toks[j].end
        rs = [r for r in _near_readings(scored, lex) if not r.fallback]
        if not rs:
            continue
        near = tuple(NearLabel(label=r.label, score=r.score, type=r.type) for r in rs[:3])
        confirm.append(Unknown(id="c", span=(s, e), text=nq.text[s:e], hint="confirm", near=near, readings=tuple(rs[:3])))

    # «Travel & Transportation»: a compound that is not a label of the load but shares one side with one
    unknown_spans: list[tuple[int, int, str, str, str | None]] = []
    for i, j in _compound_unknown(nq, lex):
        s, e = toks[i].start, toks[j].end
        raws = [x for x in raws if not (s <= x.start and x.end <= e)]
        covered.update(range(i, j + 1))
        unknown_spans.append((s, e, "compound", fold_text(nq.text[s:e]), None))
    for i, j, hint, kind in _unknown_runs(nq, lex, covered, lone_axis):
        s, e = toks[i].start, toks[j].end
        unknown_spans.append((s, e, hint, fold_text(nq.text[s:e]), kind))
        covered.update(range(i, j + 1))

    # ordinals written with digits («2º», «3.º») and years after a period word
    for om in _ORD_DIGITS.finditer(nq.text):
        b = Binding(kind="ordinal", key=om.group(1))
        raws.append(
            _Raw(
                om.start(),
                om.end(),
                om.group(0),
                _single(b, "ordinal", om.group(1) + "º", "exact", "ordinal"),
            )
        )
    raws += _year_mentions(nq, lex)
    raws += _unknown_terms(nq, lex, covered, raws)

    raws.sort(key=lambda x: (x.start, x.end))
    raws = _merge_appositives(raws, nq)
    mentions: list[Mention] = []
    has_metric = any(x.readings and x.readings[0].type == "metric" for x in raws)
    for k, r in enumerate(raws):
        rs = _vs_or_period(r.text, r.readings, nq, r.start, has_metric)
        distinct = {x.binding for x in rs if not x.fallback and _same_group(x.type, rs[0].type)}
        default_id = r.default_id or (rs[0].id if len(distinct) == 1 else None)
        mentions.append(
            Mention(id=f"m{k + 1}", span=(r.start, r.end), text=r.text, type=rs[0].type, candidates=tuple(rs),
                    ambiguous=len(distinct) >= 2, default_reading=default_id, defaulted=r.defaulted, weak=r.weak, near=r.near)
        )  # fmt: skip
    mentions = _qualify(mentions)
    mentions = _absorb(mentions, nq)
    mentions = _ratio_percent(mentions, lex)
    mentions = _name_the_dimension(mentions, nq)
    mentions = _context_rules(mentions, lex)
    unknown = tuple(
        Unknown(id=f"u{k + 1}", span=(s, e), text=nq.text[s:e], hint=hint, near=_near_labels(key, lex), kind=kind)  # type: ignore[arg-type]
        for k, (s, e, hint, key, kind) in enumerate(sorted(unknown_spans, key=lambda x: x[:4]))
    )
    doubtful = tuple(u.model_copy(update={"id": f"d{k + 1}"}) for k, u in enumerate(confirm))
    return MentionTable(
        text=nq.text,
        mentions=tuple(mentions),
        numbers=_mark_claims(nq, _filter_numbers(nq, [(m.span, m.type) for m in mentions])),
        unknown=unknown,
        doubtful=doubtful,
        families=frozenset(families - {"bw"}),
        lexicon_hash=lex.hash,
        load_id=lex.load_id,
    )


_COMPARISON_BEFORE = re.compile(
    r"(?:frente\s+al?|vs\.?|versus|respecto\s+(?:a|al)|contra|(?:se\s+)?compar(?:a|an|ar|ad[oa]s?)\s+con|con\s+respecto\s+al|en\s+comparacion\s+con)\s*(?:el\s+|al\s+)?$"
)
_LFY_OR_PERIOD = ("ano pasado", "ano anterior", "ejercicio anterior", "ano fiscal anterior")
# written the way the business says last year: only ever the comparison basis when a metric is asked beside it (hold-out TIME)
_LFY_WORDS = ("ly", "py", "last year", "vs ly", "vs py")


def _vs_or_period(text: str, rs: list[Reading], nq: NormQuestion, start: int, has_metric: bool = False) -> list[Reading]:
    """«año pasado» / «año anterior»: a vs-LFY cue after a comparison word or beside a metric (the year before IS the k€
    Restated / Prior Year basis), another period only on its own (v2 guards; hold-out TIME: «Revenue año pasado», «LY», «vs PY»)."""
    key = fold_text(text)
    if key not in _LFY_OR_PERIOD and key not in _LFY_WORDS:
        return rs
    if key in _LFY_WORDS and not has_metric:
        return rs  # «¿qué es el PY?» stays the glossary term
    vs = Reading(
        id="",
        type="vs_cue",
        binding=Binding(kind="vs", key="lfy"),
        label="lfy",
        match="alias",
        score=0.95,
        source="vs",
    )
    per = Reading(id="", type="time", binding=Binding(kind="time", key="other"), label="otro periodo", match="alias", score=0.95, source="time_other")  # fmt: skip
    own = [r for r in rs if r.binding not in (vs.binding, per.binding)]
    if (has_metric or key in _LFY_WORDS) and not _COMPARISON_BEFORE.search(nq.folded[:start]):
        return [replace_id(r, k + 1) for k, r in enumerate([vs, *own])]  # one reading: the comparison, no «otro periodo»
    ordered = [vs, per] if _COMPARISON_BEFORE.search(nq.folded[:start]) else [per, vs]
    return [replace_id(r, k + 1) for k, r in enumerate([*ordered, *own])]


_LFY_LEAD = frozenset({"y", "e", "pero", "ahora", "entonces", "el", "en", "tambien", "que", "tal", "como", "estaba", "fue"})


def lfy_in_context(table: MentionTable) -> MentionTable:
    """«¿y el año pasado?» with a figure on screen: the comparison against last year, not a period the close lacks. The reading
    «otro periodo» stays only when the question has more to it than the phrase (the table itself knows nothing of the
    conversation: the caller asks this only when there is a focus). A question that names anything else keeps both readings."""
    own = [m for m in table.mentions if m.type == "time" and any(r.binding == _LFY_VS for r in m.candidates)]
    if len(own) != 1 or any(m is not own[0] and not m.weak for m in table.mentions) or table.numbers or table.unknown:
        return table
    m = own[0]
    rest = (table.text[: m.span[0]] + " " + table.text[m.span[1] :]).lower()
    words = [w for w in re.findall(r"[a-záéíóúñ]+", rest) if w not in _LFY_LEAD]
    if words:
        return table
    vs = next(r for r in m.candidates if r.binding == _LFY_VS)
    one = m.model_copy(
        update={"type": "vs_cue", "candidates": (replace_id(vs, 1),), "ambiguous": False, "default_reading": "r1"}
    )
    return table.model_copy(update={"mentions": tuple(one if x is m else x for x in table.mentions)})


_LFY_VS = Binding(kind="vs", key="lfy")


def _qualify(mentions: list[Mention]) -> list[Mention]:
    """«Mid Market» beside a Cluster value that resolved to MM-Cluster qualifies it: it is no second perimeter."""
    amb = [
        m
        for m in mentions
        if m.defaulted
        and m.default_reading
        and (m.reading(m.default_reading) or m.first).binding.dim == "MM-Cluster"
    ]
    if not amb:
        return mentions
    return [
        m.model_copy(update={"qualifies": amb[0].id})
        if m.first.binding.name == "mid_market" and m.id != amb[0].id
        else m
        for m in mentions
    ]


# ---------------------------------------------------------------- words that belong to the mention beside them
_BLOCK_CONNECTORS = frozenset({"de", "del", "bloque", "la", "el"})
_BASE_CONNECTORS = frozenset({"el", "la", "al", "del", "de", "a", "con", "su", "sus"})
_VS_WORDS = {phrase_key(w) for w in ("vs", "vs.", "versus", "frente a", "contra", "respecto a", "respecto al", "comparado", "comparada", "compara", "comparan", "comparar", "compare", "comparo")}


def _is_vs(m: Mention) -> bool:
    return not m.weak and m.first.type == "vs_cue"


def _absorb(mentions: list[Mention], nq: NormQuestion) -> list[Mention]:
    """Two readings of ONE thing are one mention, not two (each is kept in the table, the absorbed one as weak):
    - «desviación respecto al año pasado»: a deviation word with an explicit base next to it is part of that
      comparison. ONE vs cue (design E02), the base the user wrote.
    - «mi cartera NS»: the word «cartera» before a block code is the block's own name (the lenses' reading, D6), not
      a Portfolio axis nor a second perimeter."""
    out = list(mentions)
    based = [m for m in out if _is_vs(m) and phrase_key(m.text) and not set(phrase_key(m.text)) <= _BASELESS]
    for k, m in enumerate(out):
        if _is_vs(m) and based and phrase_key(m.text) in _BASELESS_KEYS:
            out[k] = m.model_copy(update={"weak": True, "qualifies": based[0].id})
    for k, a in enumerate(out[:-1]):  # «caen vs año pasado»: the «vs» is the base's own word, no second slot («comparar»)
        b = out[k + 1]
        if (
            a.first.type == "output_cue"
            and a.first.binding.key == "comparar"
            and not a.weak
            and _is_vs(b)
            and set(phrase_key(nq.text[a.span[1] : b.span[0]])) <= _BASE_CONNECTORS
            and phrase_key(a.text) in _VS_WORDS
        ):
            out[k] = a.model_copy(update={"weak": True, "qualifies": b.id})
    for k, a in enumerate(out[:-1]):
        b = out[k + 1]
        r = a.first
        if not (
            r.binding.kind == "set" and r.binding.name == "responsable_block" and r.binding.member is None
        ):
            continue
        if b.first.type != "block" or a.weak:
            continue
        between = set(phrase_key(nq.text[a.span[1] : b.span[0]]))
        if between <= _BLOCK_CONNECTORS:
            out[k] = a.model_copy(update={"weak": True, "qualifies": b.id})
    return out


def _ratio_percent(mentions: list[Mention], lex: Lexicon) -> list[Mention]:
    """«el B2B de LS en %»: «en %» on a ratio that is compared with nothing is a display unit, not a form the plan must
    carry. Left a required mention, the translator read it as «B2B in % does not exist» and answered sin_fuente (qset2
    S219, QV-22); the policy already let the plan leave it unused (`ignorable_mentions`), now the prompt says so too."""
    metrics = [m for m in mentions if m.first.type == "metric" and not m.weak]
    if not metrics or any(_is_vs(m) for m in mentions):
        return mentions
    if any(lex.measure_units.get(m.first.binding.key or "") != "ratio" for m in metrics):
        return mentions
    return [
        m.model_copy(update={"weak": True})
        if m.first.type == "form_cue" and not m.weak and m.first.binding.key == "pct"
        else m
        for m in mentions
    ]


_BASELESS_KEYS = {phrase_key(w) for w in D.BASELESS_VS_CUES}
_BASELESS = {t for k in _BASELESS_KEYS for t in k}


def _note(rule: AmbiguityRule, **kw: str) -> str | None:
    return rule.note.format(**kw) if rule.note else None


def _reading(b: Binding, mtype: MentionType, label: str, source: str, note: str | None = None) -> Reading:
    return Reading(
        id="", type=mtype, binding=b, label=label, match="alias", score=0.95, source=source, note=note
    )


def _context_rules(mentions: list[Mention], lex: Lexicon) -> list[Mention]:
    """The catalog's `ambiguities` that need ANOTHER mention to decide (match `with:`), applied as the policy says: the
    default reading goes first with its note, the other stays in the table for a later patch (design §3.2, §4.3).

      - `with: measure_axis` («Backlog por trimestre»): a measure named next to an axis of measures reads as the measure
        the axis partitions (`measure_axes[*].measure`), because that is the one whose columns the axis lists; the
        user's own reading stays as the second one. Only for a family word («backlog»): a measure written in full
        («Total Backlog por trimestre») is what the user asked for.
      - `with: vs_cue` («¿por qué estamos por debajo del plan?»): «por qué» on a variation is the bridge from plan to
        actual (`puente`); with a single group already in the perimeter it is `drivers` (design §6.3, E11, RS-09)."""
    out = list(mentions)
    for rule in lex.ambiguities:
        w = rule.get("with")
        mtype = rule.get("mention_type")
        if w == "measure_axis":
            axes = [
                a for m in out if m.first.binding.kind == "axis" and (a := lex.measure_axes.get(m.first.binding.name or ""))
                and a.get("measure")
            ]  # fmt: skip
            for k, m in enumerate(out):
                r = m.first
                if m.type != mtype or r.match == "exact" or r.binding.kind != "measure" or not axes:
                    continue
                ax = next((a for a in axes if family_of(a["measure"]) == r.binding.family), None)
                if ax is None or ax["measure"] == r.binding.key:
                    continue
                new = _reading(Binding(kind="measure", key=ax["measure"], family=r.binding.family), "metric",
                               ax["measure"], r.source, _note(rule, label=m.text, reading=ax["measure"], other=r.label, axis=ax["label"]))  # fmt: skip
                out[k] = _reordered(m, [new, *m.candidates])
        elif w == "vs_cue":
            has_vs = any(_is_vs(x) for x in out)
            amounts = {
                lex.measure_units.get(x.first.binding.key or "") in ("k$", "k€")
                for x in out
                if x.first.type == "metric" and not x.weak  # fmt: skip
            }
            group = any(
                x.first.type in _PERIMETER_TYPES and x.first.binding.kind != "all" and not x.weak for x in out
            )
            for k, m in enumerate(out):
                r = m.first
                if (
                    m.type != mtype
                    or r.binding.kind != "output"
                    or r.binding.key != "drivers"
                    or not has_vs
                    or False in amounts
                ):
                    continue
                bridge = _reading(Binding(kind="output", key="puente"), "output_cue", "puente", r.source)
                pick = rule.dflt("pick_if_group", 1) if group else rule.dflt("pick", 0)
                order = [bridge, r] if pick == 0 else [r, bridge]
                note = _note(
                    rule, label=m.text, reading=order[0].binding.key or "", other=order[1].binding.key or ""
                )
                order[0] = order[0].model_copy(update={"note": note})
                out[k] = _reordered(m, order)
    return out


def _reordered(m: Mention, readings: list[Reading]) -> Mention:
    rs = [replace_id(r, k + 1) for k, r in enumerate(readings)]
    return m.model_copy(update={"type": rs[0].type, "candidates": tuple(rs), "ambiguous": True, "default_reading": "r1",
                                "defaulted": True})  # fmt: skip


__all__ = ["Mention", "MentionTable", "NearLabel", "Reading", "Unknown", "lfy_in_context", "resolve"]
