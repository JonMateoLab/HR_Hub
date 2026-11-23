"""Library: seeded from the design and the bank, deterministic BM25, contamination wired in."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise
from app.agents.consulta.v4.translate.examples import (
    DEFAULT_K,
    EXAMPLES_DIR,
    Example,
    ExampleLibrary,
    TooCloseToHoldout,
    admit,
    check_library,
    default_library,
    load_examples,
    tokens,
)
from tests.consulta.v4.translate.seeds import TOO_CLOSE, library_documents


def test_checked_in_yaml_is_what_the_seed_cases_generate():
    for name, doc in library_documents().items():
        on_disk = yaml.safe_load((EXAMPLES_DIR / name).read_text(encoding="utf-8"))
        assert on_disk == doc, f"{name} drifted: run `python -m tests.consulta.v4.translate.seeds`"


def test_library_has_design_and_bank_entries_without_figures_or_labels():
    lib = default_library()
    assert len(lib) >= 25
    assert {e.source for e in lib.examples} == {"design", "bank", "seed"}
    assert not (TOO_CLOSE & {e.id for e in lib.examples})
    for e in lib.examples:
        txt = e.plan_text()
        assert '"filter"' not in txt and "AIRBUS" not in txt.upper()  # entities are ids, never labels


def test_stored_delex_is_what_the_reader_gives_the_question(lex):
    for e in default_library().examples[:12]:
        d = delexicalise(resolve(normalize(e.question, lex), lex))
        assert d.delex == e.delex, e.id


def test_retrieval_is_deterministic_and_k_is_three():
    lib = default_library()
    q = "los ⟨NUM:count⟩ clientes con peor ⟨METRICA:Revenue⟩ ⟨VS:plan⟩ en ⟨SUBCG⟩"
    runs = [[e.id for e in lib.retrieve(q, "NUM:count|METRICA:Revenue#sin_foco")] for _ in range(5)]
    assert all(r == runs[0] for r in runs) and len(runs[0]) == DEFAULT_K == 3
    # rebuilding the library (file order, process) changes nothing
    again = ExampleLibrary(reversed(load_examples()))
    assert [e.id for e in again.retrieve(q, "NUM:count|METRICA:Revenue#sin_foco")] == runs[0]


def test_ties_break_on_id_and_signature_bonus_wins():
    plan = {"type": "refusal", "policy": "injection"}

    def ex(i, sig="a"):
        return Example(
            id=i,
            source="seed",
            capability="x",
            question="q",
            delex="hola mundo",
            signature=sig,
            turnplan=plan,
            added="d",
        )

    lib = ExampleLibrary([ex("b"), ex("a"), ex("c", "z")])
    assert [e.id for e in lib.retrieve("hola mundo", "")] == ["a", "b", "c"]
    assert lib.retrieve("hola mundo", "z")[0].id == "c"


def test_tags_match_by_head_too():
    assert tokens("⟨METRICA:Revenue⟩ ⟨VS:plan⟩") == ["⟨METRICA:Revenue⟩", "⟨METRICA", "⟨VS:plan⟩", "⟨VS"]


def test_same_shape_question_retrieves_its_own_example_first(lex):
    lib = default_library()
    d = delexicalise(resolve(normalize("¿Cómo va Grifols frente al plan?", lex), lex))
    assert lib.retrieve(d.delex, d.signature)[0].id == "design-E01"


def _ex(question):
    return Example(id="new-1", source="real", capability="x", question=question, delex="d", signature="s",
                   turnplan={"type": "refusal", "policy": "injection"}, added="d")  # fmt: skip


def test_contamination_check_is_wired_into_admission():
    corpus = ["¿Cuál es el Revenue de Iberdrola frente al plan por Sub-CG en Sep?"]
    lib = ExampleLibrary([])
    with pytest.raises(TooCloseToHoldout):
        admit(_ex("¿Cuál es el Revenue de Repsol frente al plan por Sub-CG en Sep?"), lib, corpus)
    assert len(admit(_ex("Explícame la diferencia entre Sub-CG y Sub-Ind"), lib, corpus)) == 1
    bad = ExampleLibrary([_ex("¿Cuál es el Revenue de Repsol frente al plan por Sub-CG en Sep?")])
    assert check_library(bad, corpus) == ["new-1"]


_SEALED = Path(os.environ.get("SPP_EVALS_LOCAL", Path(__file__).resolve().parents[5].parent / "evals-local"))


@pytest.mark.skipif(not (_SEALED / "qset3").exists(), reason="evals-local (sealed sets) not available here")
def test_checked_in_library_is_clear_of_the_sealed_sets():
    assert check_library(default_library()) == []
