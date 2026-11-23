"""WP-C: every follow-up type of the taxonomy (design 20 §1) has >= 2 validated patch/follow-up examples, and retrieval
is state-aware."""

from __future__ import annotations

from collections import Counter

import yaml

from app.agents.consulta.v4.qpl.schema import parse_turn_plan
from app.agents.consulta.v4.translate.examples import (
    EXAMPLES_DIR,
    MIN_PATCHES,
    ExampleLibrary,
    default_library,
    load_examples,
)
from tests.consulta.v4.translate.seeds_patches import CASES, SCENES, bind_case, library_documents

TAXONOMY = {
    "seg_hermano": "T1",
    "seg_metrica": "T2",
    "seg_variante": "T2b",
    "seg_base_forma": "T3",
    "seg_bajar_nivel": "T4",
    "seg_subir_nivel": "T5",
    "seg_lista": "T6",
    "seg_pronombre": "T7",
    "seg_comparar_previo": "T8",
    "seg_exclusion": "T9",
    "seg_formato": "T10",
    "seg_por_que": "T11",
    "seg_correccion": "T12",
    "seg_tema_nuevo": "T13",
    "seg_meta": "T16",
}


def test_every_taxonomy_type_has_at_least_two_examples_in_the_library():
    lib = default_library()
    counts = Counter(e.capability for e in lib.examples if e.capability in TAXONOMY)
    assert set(counts) == set(TAXONOMY)
    assert {k: v for k, v in counts.items() if v < 2} == {}


def test_patch_examples_are_a_real_share_of_the_library():
    lib = default_library()
    assert sum(e.is_patch for e in lib.examples) >= 25


def test_each_example_validates_against_the_schema_and_its_state(lex, cat):
    for c in CASES:
        _, _, bound = bind_case(c, lex, cat)  # raises BindError when the plan would not validate in its state
        assert bound is not None, c.id
    for e in default_library().examples:
        parse_turn_plan(e.turnplan)  # QV-01 on load, also for these


def test_checked_in_patches_yaml_is_what_the_cases_generate():
    on_disk = yaml.safe_load((EXAMPLES_DIR / "patches.yaml").read_text(encoding="utf-8"))
    assert on_disk == library_documents()["patches.yaml"], (
        "run `python -m tests.consulta.v4.translate.seeds_patches`"
    )


def test_signatures_carry_the_focus_shape_of_their_scene():
    for e in load_examples():
        if e.id.startswith("conv-"):
            assert "#foco:" in e.signature, e.id


def test_patch_examples_are_not_figures_or_labels():
    for e in load_examples():
        if e.id.startswith("conv-"):
            assert '"filter"' not in e.plan_text()


def test_with_a_focus_retrieval_brings_patch_examples():
    lib = default_library()
    for scene in ("valor_cluster", "ranking_clientes", "comparar"):
        sig = f"METRICA:Sales#{SCENES[scene].shape()}"
        got = lib.retrieve("y en ⟨METRICA:Sales⟩", sig)
        assert sum(e.is_patch for e in got) >= MIN_PATCHES, [e.id for e in got]


def test_without_a_focus_no_patch_example_is_shown_and_the_ranking_is_plain():
    lib = default_library()
    q, sig = (
        "los ⟨NUM:count⟩ clientes con peor ⟨METRICA:Revenue⟩ ⟨VS:plan⟩",
        "NUM:count|METRICA:Revenue#sin_foco",
    )
    plain = ExampleLibrary(e for e in lib.examples if not e.is_patch)
    got = [e.id for e in lib.retrieve(q, sig)]
    assert got == [e.id for e in plain.retrieve(q, sig)]
    assert not any(e.is_patch for e in lib.retrieve("y por ⟨EJE:Sub-CG⟩", "EJE:Sub-CG#sin_foco", k=10))


def test_focus_retrieval_is_deterministic():
    lib = default_library()
    a = [e.id for e in lib.retrieve("y por ⟨EJE:Sub-CG⟩", "EJE:Sub-CG#foco:valor:-")]
    b = [
        e.id
        for e in ExampleLibrary(reversed(load_examples())).retrieve(
            "y por ⟨EJE:Sub-CG⟩", "EJE:Sub-CG#foco:valor:-"
        )
    ]
    assert a == b
