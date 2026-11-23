"""Contamination control (design 18 §10.6): is a candidate case too close to a sealed (promotion) question?

Similarity = Jaccard of character trigrams between the candidate and EVERY question of the hold-out half of qset2 and of
qset3, taking the maximum, computed on the delexicalised text (numbers and capitalised names replaced by placeholders,
so «ranking de Iberdrola» and «ranking de Repsol» are the same shape) and, to be conservative, also on the plain
folded text. `too_close` is `max >= 0.6` (the design's threshold).

The sealed texts are loaded inside the function, compared, and dropped. The result carries ONLY a boolean and a coarse
bucket: no id, no text, no position, no set name, and the exact score is never exposed (a precise score would let a
caller binary-search the hold-out one question at a time).

  python -m evals.consulta.gate.contamination "¿Cuál es el CCI% de Iberdrola?"
  python -m evals.consulta.gate.contamination --file candidates.txt        # one question per line
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from evals.consulta.gate.common import EVALS_LOCAL

THRESHOLD = 0.6  # design 18 §10.6
BUCKETS = (
    (0.3, "<0.30"),
    (0.45, "0.30-0.45"),
    (THRESHOLD, "0.45-0.60"),
    (0.8, "0.60-0.80"),
    (1.01, ">=0.80"),
)


@dataclass(frozen=True)
class Contamination:
    """Deliberately minimal: a boolean and a bucket."""

    too_close: bool
    bucket: str

    @property
    def ok(self) -> bool:
        return not self.too_close

    def __str__(self) -> str:
        return f"{'too_close' if self.too_close else 'ok'} bucket={self.bucket}"


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%$€ ]+", " ", t)).strip()


_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_NAME = re.compile(
    r"(?<![¿¡.?!]\s)(?<!^)\b[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ&]+(?:\s+[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ&]+)*"
)


def delex(text: str) -> str:
    """Stand-in for the v3 deslexicalised form (§4.4) until `resolve/` exists: numbers -> #, mid-sentence names -> <e>.

    A heuristic by design: it only has to make two questions that differ in client or figure look alike. The plain-folded
    comparison runs as well, so a weak delex can only make the control stricter, never more lenient.
    """
    t = _NUM.sub("#", text or "")
    t = _NAME.sub("<e>", t)
    return fold(t).replace("<e>", "e").replace("#", "n")


def trigrams(text: str) -> set[str]:
    t = f"  {text} "
    return {t[i : i + 3] for i in range(len(t) - 2)}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def bucket(score: float) -> str:
    return next(label for ceil, label in BUCKETS if score < ceil)


def _max_similarity(candidate: str, corpus: list[str]) -> float:
    cd, cf = trigrams(delex(candidate)), trigrams(fold(candidate))
    best = 0.0
    for q in corpus:
        best = max(best, jaccard(cd, trigrams(delex(q))), jaccard(cf, trigrams(fold(q))))
    return best


def check(candidate: str, corpus: list[str] | None = None) -> Contamination:
    """`corpus` is for tests; by default the sealed questions are read from evals-local and dropped after the call."""
    pool = corpus if corpus is not None else sealed_questions()
    score = _max_similarity(candidate, pool)
    return Contamination(score >= THRESHOLD, bucket(score))


def sealed_questions(root: Path | None = None) -> list[str]:
    """Every question of qset2's hold-out half and of qset3 (all turns). Never log or return these outside this module."""
    base = root or EVALS_LOCAL
    out: list[str] = []
    q2 = base / "qset2"
    ids = {
        ln.strip() for ln in (q2 / "split_holdout.txt").read_text(encoding="utf-8").splitlines() if ln.strip()
    }
    for ln in (q2 / "qset2.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            it = json.loads(ln)
            if it["id"] in ids:
                out += [t["q"] for t in it["turns"]]
    for ln in (base / "qset3" / "qset3.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            out.append(json.loads(ln)["question"])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m evals.consulta.gate.contamination", description=__doc__.split("\n\n")[0]
    )
    ap.add_argument("question", nargs="?", help="candidate question text")
    ap.add_argument("--file", help="file with one candidate per line")
    a = ap.parse_args(argv)
    cands = (
        [ln.strip() for ln in Path(a.file).read_text(encoding="utf-8").splitlines() if ln.strip()]
        if a.file
        else []
    )
    if a.question:
        cands.append(a.question)
    if not cands:
        ap.error("give a question or --file")
    pool = sealed_questions()
    rc = 0
    for i, c in enumerate(cands, 1):
        r = check(c, pool)
        print(f"{i}\t{r}")
        rc |= int(r.too_close)
    return rc


if __name__ == "__main__":
    sys.exit(main())
