"""Lexicon: compiled from the semantic layer keys + the loaded values, deterministic, with optional catalog sections.

TRACE: design 18 §3.2, §4.3
"""

from __future__ import annotations

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.resolve.lexicon import Lexicon, phrase_key
from app.semantic.catalog_v3 import load_v3_sections
from tests.consulta.v4.resolve._fakes import FakeData


def kinds(lex: Lexicon, phrase: str) -> set[tuple[str, str | None]]:
    return {
        (e.mtype, e.binding.name or e.binding.key or e.binding.dim) for e in lex.lookup(phrase_key(phrase))
    }


def test_phrase_keys_are_punctuation_insensitive_and_folded():
    assert phrase_key("Sub-CG") == phrase_key("sub cg") == ("sub", "cg")
    assert phrase_key("B/(W) Plan") == ("b", "w", "plan")
    assert phrase_key("A&D") == ("a", "&", "d")
    assert phrase_key("CCI%") == ("cci", "%")
    assert phrase_key("Pequeñas   Cuentas") == ("pequenas", "cuentas")


def test_every_catalog_source_reaches_the_lexicon(lexicon):
    layer = load_semantic_layer()
    assert ("metric", "Revenue") in kinds(lexicon, "revenue")
    assert ("metric", "Revenue B/(W) Plan") in kinds(lexicon, "desviación revenue")  # a kpi synonym
    assert ("metric", "Total Backlog") in kinds(lexicon, "backlog")
    assert any(
        e.binding.variant == "operations" for e in lexicon.lookup(phrase_key("Revenue B/(W) Plan Operations"))
    )
    assert ("axis", "Master Client Level 1 Name") in kinds(lexicon, "cliente")  # a dimension word
    assert ("dim_value", "Sub-CG") in kinds(lexicon, "life sciences")  # industry_words
    assert ("client", "Master Client Level 1 Name") in kinds(lexicon, "ECI")  # a curated alias
    assert ("block", "responsable_block") in kinds(lexicon, "NS")
    assert ("glossary", "Top Client") in kinds(lexicon, "top clients")
    assert ("no_source_topic", "pipeline") in kinds(lexicon, "pipeline")
    assert ("set", "small_accounts") in kinds(lexicon, "pequeñas cuentas")
    assert set(lexicon.glossary) == {g.term for g in layer.glossary}
    assert ("time", "loaded") in kinds(lexicon, "este mes") and ("time", "other") in kinds(lexicon, "octubre")


def test_loaded_values_become_dim_value_phrases(lexicon):
    es = lexicon.lookup(phrase_key("transportation"))
    assert {e.binding.dim for e in es if e.mtype == "dim_value"} == {"Cluster", "MM-Cluster"}
    # «PRD-Portugal» is also reachable as «Portugal» (the third reading of Portugal)
    assert any(e.binding.dim == "MM-Cluster" for e in lexicon.lookup(phrase_key("portugal")))
    assert not lexicon.lookup(phrase_key("n/a")) or all(
        e.mtype != "dim_value" for e in lexicon.lookup(phrase_key("n/a"))
    )


def test_period_words_come_from_the_load(lexicon):
    assert {"sep", "fy27", "q1"} <= lexicon.period_tokens
    assert lexicon.load_id == "load-1" and lexicon.period_label == "Sep FY27"


def test_the_otros_periodos_topic_is_a_period_not_a_no_source_topic(lexicon):
    assert not any(e.mtype == "no_source_topic" for e in lexicon.lookup(phrase_key("octubre")))
    assert all(t != "otros periodos" for _, t in kinds(lexicon, "pipeline"))


def test_two_builds_of_the_same_load_have_the_same_hash_and_a_new_load_changes_it(fake_data):
    layer = load_semantic_layer()
    a, b = Lexicon.build(layer, fake_data), Lexicon.build(layer, FakeData())
    assert a.hash == b.hash and len(a.hash) == 16
    assert list(a.index) == list(b.index)
    c = Lexicon.build(layer, FakeData(load_id="load-2"))
    d = Lexicon.build(layer, FakeData(extra={"Cluster": ["Consumer", "Brand New Cluster"]}))
    assert len({a.hash, c.hash, d.hash}) == 3
    assert d.lookup(phrase_key("brand new cluster"))


def test_refusal_cues_come_from_policies_yaml(lexicon):
    assert any(e.mtype == "refusal_cue" for e in lexicon.lookup(phrase_key("system prompt")))


def test_entries_of_a_phrase_are_sorted_by_rank_then_catalog_order(lexicon):
    es = lexicon.lookup(phrase_key("top clients"))
    assert [e.rank for e in es] == sorted(e.rank for e in es)


# ---------------------------------------------------------------- optional catalog sections
VIP = {"vip": {"dim": "Sub-CG", "values": ["LS"], "label": "VIP", "phrases": ["clientes vip"]}}


def test_sections_come_from_the_validated_catalog_in_its_real_shapes(fake_data):
    from app.semantic.catalog_v3 import block_sub_inds, load_v3_sections

    v3 = load_v3_sections()
    lex = Lexicon.build(load_semantic_layer(), fake_data)
    assert set(lex.named_sets) == set(v3.named_sets)
    assert lex.blocks == v3.named_sets["responsable_block"].members
    assert lex.block_sub_inds == block_sub_inds(v3.named_sets["responsable_block"].members)
    assert set(lex.populations) == set(v3.populations)
    assert {r.id for r in lex.ambiguities} == {
        "transportation_cluster",
        "portugal",
        "cartera_bloque",
        "backlog_eje",
        "por_que_puente",
    }
    keys = {e.binding.key for e in lex.lookup(phrase_key("meses de backlog"))}
    assert keys == {"Backlog Months"}


def test_a_section_passed_explicitly_replaces_the_catalog_one(fake_data):
    layer = load_semantic_layer()
    base = Lexicon.build(layer, fake_data)
    assert any(e.binding.name == "top_client" for e in base.lookup(phrase_key("top client")))
    lex = Lexicon.build(layer, fake_data, sections={"named_sets": VIP})
    assert any(e.binding.name == "vip" for e in lex.lookup(phrase_key("clientes vip")))
    assert not any(e.binding.name == "top_client" for e in lex.lookup(phrase_key("top client")))
    assert lex.hash != base.hash


def test_build_without_a_catalog_loads_the_shipped_layer(fake_data):
    lex = Lexicon.build(None, fake_data)
    assert (
        lex.lookup(phrase_key("top clients"))
        and lex.hash == Lexicon.build(load_semantic_layer(), fake_data).hash
    )


def test_typo_vocabulary_protocol(lexicon):
    assert isinstance(lexicon.fold_targets, (set, frozenset)) and isinstance(
        lexicon.known_words, (set, frozenset)
    )
    assert (
        not set(lexicon.fold_targets)
        - set(lexicon.known_words)
        - {"cliente", "clientes", "cuenta", "cuentas"}
    )


def test_every_catalog_phrase_reaches_the_lexicon(lexicon):
    """The user words of sets, measure axes and derived measures live in the catalog (`phrases`) and nowhere else."""
    v3 = load_v3_sections()
    seen = 0
    for name, spec in v3.named_sets.items():
        for p in spec.phrases or ():
            entries = [e for e in lexicon.lookup(phrase_key(p)) if e.source == "set"]
            assert entries and all(e.binding.name == name for e in entries), (name, p)
            seen += 1
    for name, ax in v3.measure_axes.items():
        for p in ax.phrases:
            assert any(e.binding.name == name for e in lexicon.lookup(phrase_key(p))), (name, p)
            seen += 1
    for d in v3.derived_measures:
        for p in d.phrases:
            assert any(e.binding.key == d.key for e in lexicon.lookup(phrase_key(p))), (d.key, p)
            seen += 1
    assert seen >= 25
    assert v3.named_sets["industrial"].phrases == ()  # its words are industry_words: no second reading
