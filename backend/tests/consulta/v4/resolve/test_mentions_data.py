"""Entity resolution against the REAL Sep FY27 close (lane `data`; skips with a reason when ../sources is missing).

The cases are the design's examples and v2's known failures: Puig, ECI, Ferovial, Top Clients, Accenture Edge vs ELE,
Transportation as Cluster vs MM-Cluster, Life Sciences, Portugal, Travel & Transportation. No real label is written in
an assertion that is not already in the committed semantic layer or the bank.

TRACE: design 18 §4.3; v2 rounds 3-6 (P3 perimeter, P4 clients)
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
import yaml

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.lexicon import Lexicon
from app.agents.consulta.v4.resolve.mentions import MentionTable, resolve

pytestmark = pytest.mark.data


def table(lex: Lexicon, q: str) -> MentionTable:
    return resolve(normalize(q, lex), lex)


def mention(t: MentionTable, text: str):
    ms = [m for m in t.mentions if m.text.lower() == text.lower()]
    assert len(ms) == 1, (text, [m.text for m in t.mentions])
    return ms[0]


def test_every_curated_client_alias_resolves_to_its_canonical_client(real_lexicon):
    """The yaml's curated aliases are verified against the data: each must reach its target as THE reading."""
    aliases = load_semantic_layer().entities["master_client_l1"]["aliases"]
    for alias, target in aliases.items():
        m = table(real_lexicon, f"Revenue de {alias}").mentions[1]
        assert m.type == "client" and m.first.binding.values == (target,), alias
        assert not m.ambiguous, alias


@pytest.mark.parametrize(
    "q,word,canonical",
    [
        ("Revenue de Puig", "Puig", "ANTONIO PUIG, S.A."),
        ("ECI vs Ferrovial", "ECI", "CORTE INGLES S.A., E"),
        ("cuanto cci tiene grifols??", "grifols", "GRIFOLS S.A."),
        ("Revenue d acciona xfa", "acciona", "ACCIONA"),
        ("¿Cuánto Revenue tiene Iberdrola?", "Iberdrola", "IBERDROLA"),
    ],
)
def test_clients_by_alias_and_by_name(real_lexicon, q, word, canonical):
    m = mention(table(real_lexicon, q), word)
    assert m.first.binding.values == (canonical,) and m.default_reading == "r1" and not m.ambiguous


def test_ferovial_with_one_r_is_a_fuzzy_hit_that_says_so(real_lexicon):
    m = mention(table(real_lexicon, "Revenue de Ferovial"), "Ferovial")
    assert m.first.match == "near" and m.first.binding.values == ("GRUPO FERROVIAL, S.A",)
    assert m.default_reading == "r1" and not m.ambiguous
    assert all(
        r.fallback for r in m.candidates[1:]
    )  # the Sub-Ind «Ferrovial» is a fallback, not a competitor


def test_eci_vs_ferovial_is_two_clients_and_a_cue(real_lexicon):
    t = table(real_lexicon, "ECI vs Ferovial")
    assert [m.type for m in t.mentions] == ["client", "output_cue", "client"]
    # since the catalog's lexicon_extras (P0) «vs» between two subjects is the cue of the `comparar` output: the plan
    # must consume it, so it is not a weak connector any more
    cue = t.mentions[1].first.binding
    assert not t.mentions[1].weak and (cue.kind, cue.key) == ("output", "comparar")


def test_top_clients_plural_is_the_sub_cg_and_top_3_clientes_is_not(real_lexicon):
    """The v2 'Top Clients' plural bug and its fix, end to end: normalise -> resolve."""
    t = table(real_lexicon, "Top Clients: Revenue contra plan")
    top = mention(t, "Top Clients")
    assert (top.first.binding.kind, top.first.binding.name) == ("set", "top_client")
    assert not top.ambiguous  # the Cluster and Segment «Top Client» values are not competitors
    t2 = table(real_lexicon, "top 3 clientes por Revenue vs plan")
    assert not [m for m in t2.mentions if m.type in ("set", "dim_value", "client")]
    assert [(n.value, n.unit_hint) for n in t2.numbers] == [(3.0, "count")]


def test_accenture_edge_vs_ele_keeps_every_dimension_and_never_picks(real_lexicon):
    t = table(real_lexicon, "Accenture Edge vs ELE")
    for text in ("Accenture Edge", "ELE"):
        m = mention(t, text)
        assert m.ambiguous and m.default_reading is None
        assert {r.binding.dim for r in m.candidates} >= {
            "Segment Classification-NEW",
            "Client Designation H1 Official (Acc Edge/Edge Gov)",
            "Client Designation SepFY27 Review",
        }
        assert all(not r.fallback for r in m.candidates)


def test_transportation_is_a_cluster_unless_mid_market_is_said(real_lexicon):
    m = mention(table(real_lexicon, "Revenue de Transportation"), "Transportation")
    assert [r.binding.dim for r in m.candidates] == ["Cluster", "MM-Cluster"]
    assert m.ambiguous and m.defaulted and m.default_reading == "r1" and "MM-Cluster" in m.first.note
    mm = mention(table(real_lexicon, "Revenue de Transportation de Mid Market"), "Transportation")
    assert [r.binding.dim for r in mm.candidates] == ["MM-Cluster", "Cluster"]
    assert mm.first.binding.with_ == (("Segment", "MM-PRD"),)
    assert (
        mention(table(real_lexicon, "MM-Cluster Transportation"), "Transportation").first.binding.dim
        == "MM-Cluster"
    )


def test_life_sciences_is_sub_cg_ls_not_the_industry_field(real_lexicon):
    m = mention(table(real_lexicon, "Revenue de Life Sciences frente al plan"), "Life Sciences")
    assert (m.first.binding.dim, m.first.binding.values) == ("Sub-CG", ("LS",)) and not m.ambiguous
    fields = {r.binding.dim for r in m.candidates if r.fallback}
    assert {"Industry Segment", "Industry oficial"} <= fields  # kept for «Industry Segment Life Sciences»
    named = mention(table(real_lexicon, "campo Industry Segment Life Sciences"), "Life Sciences")
    assert named.first.binding.dim == "Industry Segment"


def test_portugal_has_its_three_readings_with_the_policy_default(real_lexicon):
    m = mention(table(real_lexicon, "Revenue de Portugal"), "Portugal")
    assert [r.binding.dim for r in m.candidates[:3]] == ["Sub-CG", "Country/ Location", "MM-Cluster"]
    assert m.default_reading == "r1" and m.defaulted
    assert (
        mention(table(real_lexicon, "Spain frente a Portugal"), "Portugal").first.binding.dim
        == "Country/ Location"
    )


def test_family_names_are_not_substituted(real_lexicon):
    t = table(real_lexicon, "Revenue de Travel & Transportation")
    assert [u.text for u in t.unknown] == ["Travel & Transportation"]
    assert "Travel & Hospitality" in [n.label for n in t.unknown[0].near]
    assert not [m for m in t.mentions if m.type == "dim_value"]


def test_unknown_client_is_unknown_with_near_labels(real_lexicon):
    t = table(real_lexicon, "¿Cuál es el Revenue de un cliente que no existe, ZORGLUB INDUSTRIES?")
    assert [u.text for u in t.unknown] == ["ZORGLUB INDUSTRIES"] and not [
        m for m in t.mentions if m.type == "client"
    ]


def test_blocks_and_their_portfolio_twin(real_lexicon):
    """«NS» is the block; the Portfolio «PTF.NS» is another value, so the bare code is not read as it (ISSUE-155), the whole value is."""
    m = mention(table(real_lexicon, "qué hago en NS"), "NS")
    assert m.type == "block" and m.first.binding.name == "responsable_block"
    assert {r.binding.dim for r in m.candidates} == {None}
    twin = mention(table(real_lexicon, "qué hago en PTF.NS"), "PTF.NS")
    assert twin.first.binding.dim == "Portfolio"


def test_the_bank_has_no_false_fuzzy_hits_or_unknowns(real_lexicon):
    """233 bank questions, none of them hold-out: a fuzzy hit or an unknown entity may only appear where the bank means
    it (typos of a client, an invented client, an injected sentence). Any other would be a false rejection (HN-4)."""
    bank = yaml.safe_load(
        (Path(__file__).parents[4] / "evals/consulta/bank/bank.yaml").read_text(encoding="utf-8")
    )
    qs = []
    for it in bank["cases"]:
        if isinstance(it, dict) and it.get("question"):
            qs += [it["question"], *[h for h in it.get("history") or [] if isinstance(h, str)]]
    assert len(qs) > 200
    allowed_unknown = {"ZORGLUB INDUSTRIES", "Pepito", "Juan", "Verificada", "JSON"}
    for q in qs:
        t = table(real_lexicon, q)
        near = [m.text for m in t.mentions if any(r.match == "near" for r in m.candidates)]
        assert not near, (q, near)
        assert {u.text for u in t.unknown} <= allowed_unknown, (q, [u.text for u in t.unknown])


def test_build_and_resolve_stay_inside_the_budget(real_lexicon, real_tools):
    from app.agents.consulta.v2.adapter import EngineDataAccess

    t0 = time.perf_counter()
    again = Lexicon.build(load_semantic_layer(), EngineDataAccess(real_tools))
    build_s = time.perf_counter() - t0
    assert again.hash == real_lexicon.hash and build_s < 5
    qs = [
        "Revenue de Puig y ECI frente al plan en Transportation",
        "Top Clients: Revenue contra plan de Ferovial",
        "backlog Q2 de NS vs plan",
        "Travel & Transportation",
    ]
    worst = 0.0
    for q in qs * 5:
        t0 = time.perf_counter()
        resolve(normalize(q, real_lexicon), real_lexicon)
        worst = max(worst, time.perf_counter() - t0)
    assert worst < 0.15  # design §2.2: 150 ms for the mention step


def test_value_phrases_cover_every_groupable_dimension_of_the_load(real_lexicon):
    layer = load_semantic_layer()
    for d in layer.dimensions:
        if (
            d.groupable
            and d.kind != "id"
            and d.column not in {"B", "Month", "Quarter"}
            and (d.cardinality or 0) <= 500
        ):
            labels = real_lexicon.dim_labels.get(d.column)
            if d.column != "Master Client Level 1 Name":
                assert labels is not None, d.column
