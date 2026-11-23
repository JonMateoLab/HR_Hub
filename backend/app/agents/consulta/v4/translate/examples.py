"""The validated-example library and its deterministic retrieval (design §4.7, §10.6).

A library entry is `{id, delex, signature, turnplan, capability, source, question, added}`: the plan is the one a
reviewer validated for the delexicalised question, carries NO figure (numbers are ids) and NO client label (entities
are mention ids). `question` is the text the entry came from; it is what the contamination control compares with the
sealed promotion sets (`evals/consulta/gate/contamination.py`) before an entry may join the library (§10.6 step 5).

Retrieval is BM25 over the delexicalised text (words, whole tags and tag heads as tokens: ⟨METRICA:Revenue⟩ matches
⟨METRICA:CCI%⟩ a little and ⟨METRICA:Revenue⟩ a lot) with a fixed bonus for an equal signature. Ties break on score,
then id, so the same question and state always retrieve the same K examples in the same order. No randomness, no
clock, no dependence on file-system order (files and ids are sorted).

TRACE: design 18 §4.7, §10.6; ADR-0038 (D-V3-1); tests/consulta/v4/translate
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

from app.agents.consulta.v4.qpl.canonical import canonical_json
from app.agents.consulta.v4.qpl.schema import parse_turn_plan
from app.paths import CONFIG_DIR

EXAMPLES_DIR = CONFIG_DIR / "consulta_v3" / "examples"
DEFAULT_K = 3  # design §4.7 says 6; leave-one-out shape coverage is the same at 3 (21/28), at half the bytes
BM25_K1, BM25_B = 1.5, 0.75
SIGNATURE_BONUS = 2.0
# State-aware retrieval (design 20 §5.1, WP-C): with a focus in force the question is, most often, a patch, but BM25 over
# a short delexicalised follow-up («y por ⟨EJE⟩») finds few lexical neighbours. A patch example earns a bonus, one that
# was written for the same focus shape a second one, and at least MIN_PATCHES of the K are patches when the library has them.
PATCH_BONUS = 1.0
SAME_FOCUS_BONUS = 1.0
MIN_PATCHES = 2
FOCUS_MARK = "#foco:"  # `state_shape()` writes it into the signature when a data focus is in force


class Example(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    source: Literal["bank", "design", "real", "seed"]
    capability: str
    question: str  # where it came from; compared with the sealed sets, never shown to the translator
    delex: str
    signature: str
    turnplan: dict[str, Any]
    added: str

    @property
    def is_patch(self) -> bool:
        return self.turnplan.get("type") == "patch"

    def plan_text(self) -> str:
        """The plan as the prompt shows it: canonical (sorted keys, defaults written out would bloat, so the stored
        sparse form is dumped sorted and compact)."""
        return json.dumps(self.turnplan, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    def canonical_plan(self) -> str:
        return canonical_json(self.turnplan)


_TOKEN = re.compile(r"⟨[^⟩]+⟩|[^\W_]+(?:[%$€])?|[%$€]")


def tokens(delex: str) -> list[str]:
    """Words, whole tags and tag heads («⟨METRICA:Revenue⟩» -> that token and «⟨METRICA»)."""
    out: list[str] = []
    for t in _TOKEN.findall(delex):
        out.append(t)
        if t.startswith("⟨") and ":" in t:
            out.append(t.split(":", 1)[0])
    return out


class ExampleLibrary:
    def __init__(self, examples: Iterable[Example]):
        self.examples: tuple[Example, ...] = tuple(sorted(examples, key=lambda e: e.id))
        ids = [e.id for e in self.examples]
        if len(set(ids)) != len(ids):
            dup = sorted(i for i, c in Counter(ids).items() if c > 1)
            raise ValueError(f"duplicate example ids: {dup}")
        for e in self.examples:
            parse_turn_plan(e.turnplan)  # a library plan must meet the schema (QV-01) when it loads
        self._docs = [Counter(tokens(e.delex)) for e in self.examples]
        n = len(self._docs)
        self._len = [sum(d.values()) for d in self._docs]
        self._avg = (sum(self._len) / n) if n else 1.0
        df: Counter[str] = Counter()
        for d in self._docs:
            df.update(d.keys())
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def __len__(self) -> int:
        return len(self.examples)

    def score(self, i: int, query: Sequence[str]) -> float:
        d, ln = self._docs[i], self._len[i]
        s = 0.0
        for t in set(query):
            f = d.get(t, 0)
            if f:
                s += self._idf[t] * f * (BM25_K1 + 1) / (f + BM25_K1 * (1 - BM25_B + BM25_B * ln / self._avg))
        return s

    def retrieve(self, delex: str, signature: str = "", k: int = DEFAULT_K) -> list[Example]:
        """The K closest examples, best first. Deterministic: score (9 decimals), then id.

        With a focus in force (the signature carries `#foco:`) patch examples are favoured and at least `MIN_PATCHES`
        of the K are patches when the library has that many; without a focus no patch example is shown and the ranking is plain BM25 + signature."""
        q = tokens(delex)
        focus = FOCUS_MARK in signature
        shape = signature.split(FOCUS_MARK, 1)[1] if focus else ""
        scored = []
        for i, e in enumerate(self.examples):
            s = self.score(i, q) + (SIGNATURE_BONUS if signature and e.signature == signature else 0.0)
            if e.is_patch and not focus:
                continue  # a patch means nothing without a focus: never show one to a first question
            if focus and e.is_patch:
                s += PATCH_BONUS
                if FOCUS_MARK in e.signature and e.signature.split(FOCUS_MARK, 1)[1] == shape:
                    s += SAME_FOCUS_BONUS
            if s > 0:
                scored.append((-round(s, 9), e.id, e))
        scored.sort(key=lambda x: (x[0], x[1]))
        ranked = [e for _, _, e in scored]
        top = ranked[:k]
        if focus:
            need = MIN_PATCHES - sum(e.is_patch for e in top)
            if need > 0:
                extra = [e for e in ranked[k:] if e.is_patch][:need]
                keep = list(top)
                for _ in extra:  # drop the weakest non-patches to make room
                    drop = next((e for e in reversed(keep) if not e.is_patch), None)
                    if drop is None:
                        break
                    keep.remove(drop)
                top = sorted(
                    [*keep, *extra[: k - len(keep)]],
                    key=lambda e: next(j for j, x in enumerate(ranked) if x is e),
                )
        return top


def load_examples(directory: Path | None = None) -> list[Example]:
    out: list[Example] = []
    for f in sorted((directory or EXAMPLES_DIR).glob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        out += [Example.model_validate(x) for x in data.get("examples", [])]
    return out


_LIB: ExampleLibrary | None = None


def default_library() -> ExampleLibrary:
    global _LIB
    if _LIB is None:
        _LIB = ExampleLibrary(load_examples())
    return _LIB


# ---------------------------------------------------------------- contamination (design §10.6 step 5)
class TooCloseToHoldout(ValueError):
    """The candidate's question is too close to a sealed promotion question: it stays out of the library."""


def contamination(question: str, corpus: list[str] | None = None):
    """`evals.consulta.gate.contamination.check`: a boolean and a coarse bucket, never the sealed text. `corpus` is for
    tests; by default the sealed questions are read (and dropped) inside the gate module."""
    from evals.consulta.gate.contamination import check

    return check(question, corpus)


def admit(example: Example, library: ExampleLibrary, corpus: list[str] | None = None) -> ExampleLibrary:
    """A new library with `example` added, or `TooCloseToHoldout`. The only way an example enters from triage."""
    verdict = contamination(example.question, corpus)
    if verdict.too_close:
        raise TooCloseToHoldout(
            f"{example.id}: too_close ({verdict.bucket}); stays out until the set is spent"
        )
    return ExampleLibrary([*library.examples, example])


def check_library(library: ExampleLibrary, corpus: list[str] | None = None) -> list[str]:
    """Ids of the entries whose source question is too close to the sealed sets (expected: none)."""
    from evals.consulta.gate.contamination import check, sealed_questions

    pool = corpus if corpus is not None else sealed_questions()
    return [e.id for e in library.examples if check(e.question, pool).too_close]


def main(argv: list[str] | None = None) -> int:  # python -m app.agents.consulta.v4.translate.examples
    bad = check_library(default_library())
    print(f"{len(default_library())} examples; too_close: {bad or 'none'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
