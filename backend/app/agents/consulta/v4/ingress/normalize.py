"""Step 1 of Consulta v3: `normalize(text) -> NormQuestion` (design §4.2).

What it does, in this order:
  1. NFKC, whitespace collapsed (`raw` is kept untouched).
  2. Typo folding, ONLY toward product words (metrics, dimensions, «cliente»...), never toward proper nouns, and
     never on a token that is already a product word, a capitalised mid-sentence word or an ALL-CAPS code. The v2
     bug that motivated these rules: «Top Clients» was «fixed» to «Top Clientes», which no longer names the Sub-CG
     «Top Client» (v2 `fold_typos`, English-plural exemption). Every fold is recorded in `typo_folds` (trace).
  3. `folded` = lower-case, accents removed, SAME LENGTH as `text`, so a span means the same in both strings.
  4. `tokens` and `numbers`: es-ES numbers with their unit hint. k$ and k€ stay distinct; `%`, `pp` and `bps`
     are NOT converted here (QV-09 does it with the measure kind in hand): the value is the one the user wrote.

The module has no dependency on the lexicon: it asks for a `TypoVocabulary` (the Lexicon implements it) and falls
back to the small built-in core vocabulary of v2 `rules.fold_typos` when none is given.

TRACE: REQ FR-11 (TDS §7); design 18 §4.2; ADR-0038; v2/rules.py fold_typos, _to_float
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

UnitHint = Literal["k$", "k€", "M$", "%", "pp", "bps", "x", "months", "count", "none"]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Token(_Frozen):
    """A word (`\\w+`) or one of the symbols & $ € % of the question, with its span in `NormQuestion.text`."""

    text: str
    folded: str
    start: int
    end: int


class NumberMention(_Frozen):
    """A number the user wrote, with the unit it carries. `value` is as written (50 % -> 50); `M€` is the only
    unit rewritten (to k€ x 1000) because the design's unit set has no M€ and k$/k€ must never blur."""

    id: str  # n1, n2...
    value: float
    unit_hint: UnitHint
    span: tuple[int, int]
    text: str
    notes: tuple[str, ...] = ()
    year_like: bool = False  # a bare 4-digit 19xx/20xx: may be a period word instead of a threshold
    claim: bool = (
        False  # a figure the user quotes as a premise («voy -16%», «es 80 M$»): checked, never a threshold
    )


class TypoFold(_Frozen):
    raw: str
    to: str
    span: tuple[int, int]  # in `NormQuestion.text` (after folding)


class NormQuestion(_Frozen):
    raw: str
    text: str
    folded: str
    tokens: tuple[Token, ...]
    numbers: tuple[NumberMention, ...]
    typo_folds: tuple[TypoFold, ...] = ()

    def slice(self, span: tuple[int, int]) -> str:
        return self.text[span[0] : span[1]]


class TypoVocabulary(Protocol):
    """What the typo folder needs from a lexicon: words to fold TOWARD, and words that are never touched."""

    @property
    def fold_targets(self) -> Collection[str]: ...

    @property
    def known_words(self) -> Collection[str]: ...


# ---------------------------------------------------------------- text
_WS = re.compile(r"\s+")
_ORD_MARK = re.compile(r"(?<=\d)\.?[ºª°]")


def _nfkc(s: str) -> str:
    """NFKC, except the ordinal marks after a digit («2º»): NFKC would turn them into «2o» and lose the ordinal."""
    out, pos = [], 0
    for m in _ORD_MARK.finditer(s):
        out.append(unicodedata.normalize("NFKC", s[pos : m.start()]) + m.group(0))
        pos = m.end()
    out.append(unicodedata.normalize("NFKC", s[pos:]))
    return "".join(out)


def fold_text(s: str) -> str:
    """lower-case + accents removed, one output char per input char (spans stay valid). «ñ» -> «n»."""
    out: list[str] = []
    for ch in s:
        base = "".join(
            c for c in unicodedata.normalize("NFD", ch) if unicodedata.category(c) != "Mn"
        ).casefold()
        out.append(base if len(base) == 1 else ch.lower() if len(ch.lower()) == 1 else ch)
    return "".join(out)


# ---------------------------------------------------------------- typos
# Core words of the product, always fold targets (v2 `_TYPO_TARGETS`). A lexicon adds its own single-word terms.
CORE_FOLD_TARGETS: frozenset[str] = frozenset(
    {
        "revenue",
        "clientes",
        "cliente",
        "cuentas",
        "cluster",
        "backlog",
        "margen",
        "desviacion",
        "cuenta",
        "plan",
        "sales",
        "ventas",
        "ingresos",
    }  # fmt: skip
)
# English product words and Spanish question words that are one edit from a target and are NOT typos
# («clients» vs «clientes» is the Top Clients bug; «cuantas» vs «cuentas» is a substitution, also not folded).
EXEMPT_WORDS: frozenset[str] = frozenset(
    {
        "clients",
        "client",
        "accounts",
        "account",
        "plans",
        "sales",
        "cuantas",
        "cuantos",
        "cuanta",
        "cuanto",
        "planes",
        "plana",
        "plano",
        "cuenten",
        "clientas",
        "margin",
        "margins",
        "cluster",
        "clusters",
    }  # fmt: skip
)
_WORD = re.compile(r"(?<![\w&])[^\W\d_]{4,}(?![\w&])")
_SENTENCE_START = re.compile(r"(?:^|[.!?¿¡:;]\s*|\n\s*)$")


def _adjacent_swap(a: str, b: str) -> bool:
    return (
        len(a) == len(b)
        and sum(x != y for x, y in zip(a, b, strict=True)) == 2
        and any(a[i] == b[i + 1] and a[i + 1] == b[i] for i in range(len(a) - 1))
    )


def _one_insdel(a: str, b: str) -> bool:
    """One inserted / deleted letter, never a substitution."""
    if abs(len(a) - len(b)) != 1:
        return False
    a, b = (a, b) if len(a) < len(b) else (b, a)
    return any(b[:i] + b[i + 1 :] == a for i in range(len(b)))


def _fold_target(f: str, targets: Collection[str]) -> str | None:
    """The ONE target `f` is a typo of, else None (two candidates = ambiguous = leave the word alone)."""
    hits: set[str] = set()
    for t in targets:
        if f == t or f + "s" == t or t + "s" == f:  # singular / plural is not a typo
            return None
        if _adjacent_swap(f, t):
            hits.add(t)
        elif (
            len(t) >= 6
            and len(f) >= 5
            and f[0] == t[0]
            and _one_insdel(f, t)
            and not (t.startswith(f) or f.startswith(t))
        ):
            hits.add(t)
    return next(iter(hits)) if len(hits) == 1 else None


def fold_typos(text: str, vocab: TypoVocabulary | None = None) -> tuple[str, tuple[TypoFold, ...]]:
    """`text` with typos of product words fixed, plus the record of every change (spans in the RETURNED text).
    Words that stay untouched: product words (`known_words`), exempt English/Spanish pairs, ALL-CAPS codes and
    capitalised words that do not open a sentence (proper nouns: a client or a value is never «corrected»)."""
    targets = CORE_FOLD_TARGETS | frozenset(vocab.fold_targets if vocab else ())
    known = frozenset(vocab.known_words) if vocab else frozenset()
    parts: list[str] = []
    folds: list[TypoFold] = []
    pos = out_len = 0
    for m in _WORD.finditer(text):
        w = m.group(0)
        f = fold_text(w)
        parts.append(text[pos : m.start()])
        out_len += m.start() - pos
        new = w
        proper = (w[:1].isupper() and not _SENTENCE_START.search(text[: m.start()])) or (
            len(w) > 1 and w.isupper()
        )
        if not proper and f not in targets and f not in known and f not in EXEMPT_WORDS:
            t = _fold_target(f, targets)
            if t is not None:
                new = t if w.islower() else t.capitalize()
        if new != w:
            folds.append(TypoFold(raw=w, to=new, span=(out_len, out_len + len(new))))
        parts.append(new)
        out_len += len(new)
        pos = m.end()
    parts.append(text[pos:])
    return "".join(parts), tuple(folds)


# ---------------------------------------------------------------- numbers (es-ES)
def to_float(s: str) -> float:
    """es-ES: «1.000» = 1000, «0,5» = 0.5, «1.000,5» = 1000.5, «0.5» = 0.5, «12.5» = 12.5; a leading − / - signs it."""
    s = s.strip()
    if s[:1] in "-−–":
        return -to_float(s[1:].strip())
    if "." in s and "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    else:
        s = s.replace(",", ".")
    return float(s)


_NUM = re.compile(
    r"(?<![\w.,])(?P<sign>(?<![\w)])[-−–]\s?)?(?P<num>\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
)
# (regex on the folded tail, unit_hint, value multiplier, note). Order matters: the first that matches wins.
_UNITS: tuple[tuple[re.Pattern[str], UnitHint, float, str | None], ...] = tuple(
    (re.compile(rx), u, mul, note)
    for rx, u, mul, note in (
        (r"\s*(?:millones?\s+de\s+(?:euros?|eur)|m\s*€|mm?\s*eur)", "k€", 1000.0, "M€ -> k€ x 1000"),
        (r"\s*(?:millones?\s+de\s+(?:dolares?|usd)|m\s*\$|mm?\s*usd)", "M$", 1.0, None),
        (r"\s*millones?\b", "M$", 1.0, "«millones» sin moneda: leo M$"),
        (r"\s*(?:k\s*€|k\s*eur(?:os)?\b|miles?\s+de\s+euros)", "k€", 1.0, None),
        (r"\s*(?:k\s*\$|k\s*usd\b|miles?\s+de\s+(?:dolares|\$))", "k$", 1.0, None),
        (r"\s*(?:%|por\s*ciento\b|porciento\b)", "%", 1.0, None),
        (r"\s*(?:puntos?\s+basicos?\b|bps\b|pbs?\b)", "bps", 1.0, None),
        (r"\s*(?:p\.p\.|pp\b|puntos?\s+porcentuales?\b|puntos?\b)", "pp", 1.0, None),
        (r"\s*(?:meses|mes)\b", "months", 1.0, None),
        (r"\s?x(?![\w$€%])", "x", 1.0, None),  # «1,2x» / «2 x»: a multiple (B2B = Sales / Revenue), never a currency
        (r"\s*€", "k€", 1.0, "sin «k»: leo el número como k€"),
        (r"\s*\$", "k$", 1.0, "sin «k»: leo el número como k$"),
        (r"\s*(?:euros?|eur)\b", "k€", 1.0, "sin «k»: leo el número como k€"),
        (r"\s*(?:dolares?|usd)\b", "k$", 1.0, "sin «k»: leo el número como k$"),
        (r"k\b", "k$", 1.0, "«k» sin moneda: leo k$"),
    )
)
_COUNT_BEFORE = re.compile(
    r"(?:\btop|\blos|\blas|\bprimer[oa]s|\bultim[oa]s|\bpeores|\bmejores|\bsolo|\bunicamente|\botr[oa]s)\s*$"
)
_COUNT_AFTER = re.compile(
    r"\s*(?:clientes|cuentas|bloques|contratos|alertas|sub-?cg|clusters|empresas|paises|industrias|partidas|primer\w+|mejores|peores|mayores|menores|principales|grandes|pequen[oa]s)\b"
)
_ORDINAL_TAIL = re.compile(r"(?:\.?\s*[º°ª]|\.\s*(?:er|o|a)\b)")
_YEAR = re.compile(r"(?:19|20)\d\d")


# Spelled-out numbers (es): «los tres clientes», «un par de bloques», «una docena de cuentas». «un / una / uno» alone are
# the article and never a number; the larger the word the less likely it is a name, so they all need the same count
# context as a digit does (`_COUNT_BEFORE` / `_COUNT_AFTER`) unless a unit follows («seis meses»).
WORD_NUMBERS: dict[str, int] = {
    "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17,
    "dieciocho": 18, "diecinueve": 19, "veinte": 20, "un par": 2, "una docena": 12,
}  # fmt: skip
_WORD_NUM = re.compile(
    r"(?<![\w])(?P<w>" + "|".join(sorted(map(re.escape, WORD_NUMBERS), key=len, reverse=True)) + r")(?![\w])"
)


_STRONG_BEFORE = re.compile(
    r"(?:\btop|\bprimer[oa]s|\bultim[oa]s|\bpeores|\bmejores|\bsolo|\bunicamente)\s*$"
)
_ARTICLE_AFTER_PREP = re.compile(r"\b(?:de|del|entre|a|al|en|con|por|para|sobre|ambos)\s+(?:los|las)\s*$")


def _word_is_count(before: str, tail: str) -> bool:
    """«los tres clientes» / «top tres» / «solo dos»: a count. «cuál de los dos va peor» and a closing «compara los dos»
    refer to two things already named, so a bare article before the word is not enough: it must name WHAT is counted."""
    if _STRONG_BEFORE.search(before) or _COUNT_AFTER.match(tail):
        return True
    return bool(
        re.search(r"\b(?:los|las|sus|mis|tus|nuestros|nuestras)\s*$", before)
        and not _ARTICLE_AFTER_PREP.search(before)
        and tail.strip(" ?.!,;")
    )


def _word_numbers(text: str, folded: str) -> list[NumberMention]:
    out: list[NumberMention] = []
    for m in _WORD_NUM.finditer(folded):
        s, e = m.span()
        w = m.group("w")
        tail = folded[e:]
        unit: UnitHint = "none"
        notes: list[str] = []
        end = e
        for rx, u, mult, _note in _UNITS:
            um = rx.match(tail)
            if um and um.end() > 0 and mult == 1.0 and u in ("months", "%", "pp", "bps"):
                unit, end = u, e + um.end()
                break
        if unit == "none":
            if w in ("un par", "una docena"):
                if not re.match(r"\s+de\b", tail):
                    continue
            elif not _word_is_count(folded[:s], tail):
                continue
            unit = "count"
        out.append(
            NumberMention(
                id="",
                value=float(WORD_NUMBERS[w]),
                unit_hint=unit,
                span=(s, end),
                text=text[s:end],
                notes=tuple(notes),
            )  # fmt: skip
        )
    return out


def parse_numbers(text: str, folded: str) -> tuple[NumberMention, ...]:
    """Every number of the question with its unit hint (design §4.2); spelled-out ones up to twenty count too."""
    out: list[NumberMention] = []
    for m in _NUM.finditer(folded):
        s, e = m.span()
        raw_num = m.group("num")
        tail = folded[e:]
        if _ORDINAL_TAIL.match(tail) and not re.match(
            r"\s", tail[:1]
        ):  # «2º», «3.er»: an ordinal, not a number
            continue
        unit: UnitHint = "none"
        mul = 1.0
        notes: list[str] = []
        end = e
        for rx, u, mult, note in _UNITS:
            um = rx.match(tail)
            if um and um.end() > 0:
                unit, mul, end = u, mult, e + um.end()
                if note:
                    notes.append(note)
                break
        else:
            nxt = folded[e : e + 1]
            if nxt and (nxt.isalnum() or nxt in "_ºª°"):  # glued to a word («3x», «27a»): not a number
                continue
        if unit == "none" and (tail[:1] in ("%", "$", "€")):
            continue
        value = to_float((m.group("sign") or "").replace(" ", "") + raw_num) * mul
        year_like = unit == "none" and bool(_YEAR.fullmatch(raw_num))
        if unit == "none" and re.fullmatch(r"\d+", raw_num) and "." not in raw_num and value == int(value):
            before = folded[:s]
            if (_COUNT_BEFORE.search(before) or _COUNT_AFTER.match(folded[e:])) and 0 < value <= 100:
                unit = "count"
        out.append(
            NumberMention(
                id=f"n{len(out) + 1}",
                value=value,
                unit_hint=unit,
                span=(m.start("sign") if m.group("sign") else s, end),
                text=text[(m.start("sign") if m.group("sign") else s) : end],
                notes=tuple(notes),
                year_like=year_like,
            )
        )
    merged = sorted([*out, *_word_numbers(text, folded)], key=lambda n: n.span)
    return tuple(n.model_copy(update={"id": f"n{k + 1}"}) for k, n in enumerate(merged))


# ---------------------------------------------------------------- entry point
_TOKEN = re.compile(r"[^\W_]+|[&$€%]")


def tokenize(text: str, folded: str) -> tuple[Token, ...]:
    return tuple(
        Token(text=m.group(0), folded=folded[m.start() : m.end()], start=m.start(), end=m.end())
        for m in _TOKEN.finditer(text)
    )


def normalize(text: str, vocab: TypoVocabulary | None = None) -> NormQuestion:
    """`NormQuestion` of a raw question. Pass the Lexicon as `vocab` to fold typos against the compiled lexicon."""
    raw = text if isinstance(text, str) else str(text or "")
    t = _WS.sub(" ", _nfkc(raw)).strip()
    t, folds = fold_typos(t, vocab)
    folded = fold_text(t)
    return NormQuestion(
        raw=raw,
        text=t,
        folded=folded,
        tokens=tokenize(t, folded),
        numbers=parse_numbers(t, folded),
        typo_folds=folds,
    )
