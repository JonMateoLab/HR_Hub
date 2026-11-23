"""resolve(): the MentionTable of design §4.3 on a synthetic close (the real-data twin is test_mentions_data.py).

TRACE: design 18 §4.2-§4.3, §9.1 HN-4, §9.2 CL-5; v2 failures: Top Clients, Cluster vs MM-Cluster, Portugal, Ferovial
"""

from __future__ import annotations

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import MentionTable, resolve


def table(lexicon, q: str) -> MentionTable:
    return resolve(normalize(q, lexicon), lexicon)


def only(t: MentionTable, text: str):
    ms = [m for m in t.mentions if m.text.lower() == text.lower()]
    assert len(ms) == 1, (text, [m.text for m in t.mentions])
    return ms[0]


def labels(m):
    return [r.label for r in m.candidates]


# ---------------------------------------------------------------- clients
def test_clients_by_alias_and_exact_name(lexicon):
    t = table(lexicon, "Revenue de Puig y ECI frente al plan")
    assert [m.type for m in t.mentions] == ["metric", "client", "client", "vs_cue"]
    puig, eci = only(t, "Puig"), only(t, "ECI")
    assert puig.first.label == "ANTONIO PUIG, S.A." and puig.first.match == "alias"
    assert eci.first.binding.values == ("CORTE INGLES S.A., E",)
    assert not puig.ambiguous and puig.default_reading == "r1"
    assert table(lexicon, "ACCIONA").mentions[0].first.match == "exact"


def test_fuzzy_client_is_near_and_says_so_with_the_canonical_name(lexicon):
    """«Ferovial» (one r short) -> GRUPO FERROVIAL, S.A, match=near, never silent."""
    m = table(lexicon, "Revenue de Ferovial").mentions[1]
    assert m.first.match == "near" and m.first.label == "GRUPO FERROVIAL, S.A" and 0.85 <= m.first.score < 1
    assert m.default_reading == "r1" and not m.ambiguous


def test_near_needs_five_letters_and_a_ratio_of_085(lexicon):
    assert not any(
        r.match == "near" for m in table(lexicon, "Revenue de Pugi").mentions for r in m.candidates
    )
    assert table(lexicon, "Revenue de Gifols").mentions[1].first.match == "near"  # 5 letters, one missing
    assert not [m for m in table(lexicon, "el reparto de lunes").mentions if m.type == "client"]


def test_a_client_name_beats_its_own_sub_ind_value(lexicon):
    """«Puig» is also a Sub-Ind value: the client is the reading, the Sub-Ind one a fallback (not a competitor)."""
    m = table(lexicon, "Puig").mentions[0]
    assert m.type == "client" and not m.ambiguous
    assert [(r.type, r.fallback) for r in m.candidates] == [("client", False), ("dim_value", True)]


# ---------------------------------------------------------------- unknown entities (HN-4)
def test_unknown_entity_goes_to_unknown_with_closest_labels_not_to_a_guess(lexicon):
    t = table(lexicon, "¿Cuál es el Revenue de un cliente que no existe, ZORGLUB INDUSTRIES?")
    assert [u.text for u in t.unknown] == ["ZORGLUB INDUSTRIES"]
    assert not [
        m for m in t.mentions if m.type in ("client", "dim_value")
    ]  # «INDUSTRIES» did not become «Industrials»
    assert len(t.unknown[0].near) <= 3


def test_unknown_after_cliente_even_in_lowercase_but_not_after_plural(lexicon):
    assert [u.text for u in table(lexicon, "revenue del cliente zorglub").unknown] == ["zorglub"]
    assert table(lexicon, "dame los clientes ordenados y marca").unknown == ()
    assert table(lexicon, "¿Qué cuenta Top Client necesita atención y por qué?").unknown == ()


def test_family_names_are_never_substituted(lexicon):
    """«Travel & Transportation» is not «Travel & Hospitality»: unknown, with the closest labels."""
    t = table(lexicon, "Revenue de Travel & Transportation")
    assert [u.text for u in t.unknown] == ["Travel & Transportation"] and t.unknown[0].hint == "compound"
    assert "Travel & Hospitality" in [n.label for n in t.unknown[0].near]
    assert not [m for m in t.mentions if m.type == "dim_value"]
    # the real label is exact
    assert table(lexicon, "Revenue de Travel & Hospitality").unknown == ()


def test_acronyms_and_plain_capitals_are_not_unknown_entities(lexicon):
    assert (
        table(lexicon, "Dame los cuatro KPIs clave de SPP contra plan: Sales, Revenue y CCI%").unknown == ()
    )
    assert table(lexicon, "Cuál es el Revenue del cierre").unknown == ()


# ---------------------------------------------------------------- Top Client, Cluster / MM-Cluster, Portugal, industries
def test_top_clients_is_the_set_and_top_3_clientes_is_a_ranking(lexicon):
    t = table(lexicon, "Top Clients: Revenue contra plan")
    top = only(t, "Top Clients")
    assert top.first.binding.kind == "set" and top.first.binding.name == "top_client"
    assert top.has("glossary") and not top.ambiguous  # Cluster/Segment «Top Client» are not competitors
    t2 = table(lexicon, "top 3 clientes por Revenue")
    assert not [m for m in t2.mentions if m.type in ("set", "dim_value")]
    assert [(n.value, n.unit_hint) for n in t2.numbers] == [(3.0, "count")]
    assert only(t2, "top").weak


def test_transportation_is_cluster_by_default_and_mm_cluster_with_mid_market(lexicon):
    plain = only(table(lexicon, "Revenue de Transportation"), "Transportation")
    assert plain.ambiguous and plain.defaulted and plain.default_reading == "r1"
    assert [r.binding.dim for r in plain.candidates] == ["Cluster", "MM-Cluster"]
    assert plain.first.note == "Leo «Transportation» como Cluster; en MM-Cluster sería otra cifra."
    mm = only(table(lexicon, "Revenue de Transportation en Mid Market"), "Transportation")
    assert [r.binding.dim for r in mm.candidates] == ["MM-Cluster", "Cluster"]
    assert mm.first.binding.with_ == (
        ("Segment", "MM-PRD"),
    )  # MM-Cluster only exists inside Mid Market (K-059)
    assert mm.first.note.startswith("Leo «Transportation» como MM-Cluster")


def test_mid_market_next_to_a_cluster_value_qualifies_it(lexicon):
    t = table(lexicon, "Transportation de Mid Market")
    mid = only(t, "Mid Market")
    assert mid.qualifies == only(t, "Transportation").id
    assert table(lexicon, "Mid Market").mentions[0].qualifies is None


def test_naming_the_dimension_picks_it(lexicon):
    t = table(lexicon, "mm-cluster Transportation")
    assert only(t, "Transportation").first.binding.dim == "MM-Cluster"
    t = table(lexicon, "cluster Transportation")
    assert only(t, "Transportation").first.binding.dim == "Cluster"


def test_portugal_keeps_its_three_readings_ranked_by_the_policy(lexicon):
    m = only(table(lexicon, "Revenue de Portugal"), "Portugal")
    assert [(r.binding.dim, r.binding.values) for r in m.candidates] == [
        ("Sub-CG", ("PORTUGAL",)),
        ("Country/ Location", ("Portugal",)),
        ("MM-Cluster", ("PRD-Portugal",)),
    ]
    assert m.ambiguous and m.defaulted and m.default_reading == "r1"
    paired = only(table(lexicon, "Spain frente a Portugal"), "Portugal")
    assert paired.first.binding.dim == "Country/ Location"  # paired with a country: the Country reading
    mm = only(table(lexicon, "Portugal en Mid Market"), "Portugal")
    assert mm.first.binding.dim == "MM-Cluster" and mm.first.binding.with_


def test_life_sciences_reads_as_sub_cg_ls_and_keeps_the_fields_as_fallback(lexicon):
    m = only(table(lexicon, "Life Sciences vs plan"), "Life Sciences")
    assert (m.first.binding.dim, m.first.binding.values) == ("Sub-CG", ("LS",))
    assert not m.ambiguous and m.default_reading == "r1"
    assert [r.binding.dim for r in m.candidates if r.fallback] == ["MM-Cluster", "Industry Segment"]
    named = only(table(lexicon, "Industry Segment Life Sciences"), "Life Sciences")
    assert (
        named.first.binding.dim == "Industry Segment" and not named.first.fallback
    )  # the user named the field


def test_a_value_in_several_dimensions_without_a_policy_stays_ambiguous_and_ranked(lexicon):
    t = table(lexicon, "Accenture Edge vs ELE")
    edge, ele = only(t, "Accenture Edge"), only(t, "ELE")
    for m in (edge, ele):
        assert m.ambiguous and m.default_reading is None and not m.defaulted
        assert len(m.candidates) == 3 and len({r.binding.dim for r in m.candidates}) == 3
        assert [r.id for r in m.candidates] == ["r1", "r2", "r3"]
    assert [r.binding.dim for r in edge.candidates] == [
        r.binding.dim for r in ele.candidates
    ]  # deterministic order


def test_industry_words_and_blocks(lexicon):
    assert only(table(lexicon, "Revenue de Retail"), "Retail").first.binding.values == ("RTL",)
    assert only(table(lexicon, "industriales"), "industriales").first.binding.values == (
        "A&D",
        "AUTO SUPP",
        "I&S",
        "IE",
        "MOBILITY",
    )
    ns = only(table(lexicon, "qué hago en NS"), "NS")
    assert ns.type == "block" and ns.first.binding.member == "NS"
    assert ns.default_reading == "r1" and not ns.ambiguous  # the block only: «NS» is no fragment of the Portfolio «PTF.NS» (ISSUE-155)
    assert only(table(lexicon, "NS frente a JMP"), "JMP").type == "block"
    assert only(table(lexicon, "ns frente a jmp"), "ns").type == "block"  # lower case between two codes
    assert not [
        m for m in table(lexicon, "los datos am son pocos").mentions if m.type == "block"
    ]  # lower case in prose
    assert (
        only(table(lexicon, "las cuentas paralelas"), "cuentas paralelas").first.binding.member
        == "fuera_de_portfolio"
    )


# ---------------------------------------------------------------- metrics, families, cues
def test_metrics_and_families_longest_span_first(lexicon):
    t = table(lexicon, "Revenue vs plan y CCI% de backlog")
    assert only(t, "Revenue vs plan").first.binding.key == "Revenue B/(W) Plan"
    assert t.families == {"revenue", "margin", "backlog"}
    assert only(t, "CCI%").first.binding.key == "CCI%"
    assert only(t, "backlog").first.binding.key == "Total Backlog"
    op = table(lexicon, "B/(W) Plan de Revenue en Operations")
    assert (
        only(op, "Operations").first.binding.key == "variant:operations"
    )  # next to a B/(W): the variant, not a dimension
    plain = only(table(lexicon, "Revenue de Operations"), "Operations")
    assert all(r.binding.kind != "form" for r in plain.candidates) and plain.type == "dim_value"


def test_derived_and_refused_columns_are_metrics_with_their_flags(lexicon):
    assert only(table(lexicon, "meses de backlog"), "meses de backlog").first.binding.key == "Backlog Months"
    forecast = only(table(lexicon, "Sales Forecast"), "Sales Forecast")
    assert forecast.first.binding.queryable is False


def test_vs_cues_and_the_dual_reading_of_ano_pasado(lexicon):
    after = only(table(lexicon, "Revenue de Puig frente al año pasado"), "año pasado")
    assert [r.type for r in after.candidates][:2] == ["vs_cue", "time"] and after.first.binding.key == "lfy"
    bare = only(table(lexicon, "Revenue del año pasado"), "año pasado")
    assert [r.type for r in bare.candidates] == ["vs_cue"] and bare.first.binding.key == "lfy"  # hold-out TIME: beside a metric it is the basis
    alone = only(table(lexicon, "¿qué pasó el año pasado?"), "año pasado")
    assert [r.type for r in alone.candidates][:2] == ["time", "vs_cue"] and alone.first.binding.key == "other"
    assert only(table(lexicon, "Revenue contra plan"), "contra plan").first.binding.key == "plan"


def test_forms_outputs_and_meta_cues(lexicon):
    assert only(table(lexicon, "cuántos clientes"), "cuántos").first.binding.key == "conteo"
    assert only(table(lexicon, "¿por qué baja el Revenue?"), "por qué").first.binding.key == "drivers"
    assert (
        only(table(lexicon, "¿de dónde viene el cambio del Revenue?"), "de dónde viene").first.binding.key
        == "drivers"
    )
    assert only(table(lexicon, "qué alertas hay"), "alertas").first.binding.name == "alerts"
    assert only(table(lexicon, "margen en porcentaje"), "en porcentaje").first.binding.key == "pct"


# ---------------------------------------------------------------- time words
def test_time_words_of_the_loaded_close(lexicon):
    for q in (
        "Revenue este mes",
        "Revenue de Sep FY27",
        "Revenue del cierre",
        "Revenue de FY27",
        "Revenue en Q1",
        "revenue actual",
    ):
        ts = [m for m in table(lexicon, q).mentions if m.type == "time"]
        assert ts and all(m.first.binding.key == "loaded" for m in ts), q
    for q in (
        "Revenue de octubre",
        "Revenue en FY26",
        "Revenue en Q3",
        "Revenue del mes anterior",
        "Revenue en 2025",
    ):
        ts = [m for m in table(lexicon, q).mentions if m.type == "time"]
        assert ts and ts[0].first.binding.key == "other", q
    assert not [m for m in table(lexicon, "Revenue mayor que 2025 k$").mentions if m.type == "time"]


def test_q2_to_q4_inside_backlog_are_axis_members_before_periods(lexicon):
    t = table(lexicon, "backlog en Q2")
    q2 = only(t, "Q2")
    assert [r.type for r in q2.candidates] == ["axis", "time"]
    assert (q2.first.binding.name, q2.first.binding.member) == ("backlog_trimestre", "Q2")
    assert q2.candidates[1].binding.key == "other"
    q1 = only(table(lexicon, "backlog Q1"), "Q1")
    assert q1.first.type == "axis" and q1.candidates[1].binding.key == "loaded"
    no_backlog = only(table(lexicon, "Revenue en Q2"), "Q2")
    assert [r.type for r in no_backlog.candidates] == ["time"] and no_backlog.first.binding.key == "other"
    assert (
        only(table(lexicon, "backlog por trimestre"), "por trimestre").first.binding.name
        == "backlog_trimestre"
    )
    assert (
        only(table(lexicon, "backlog FY siguiente"), "FY siguiente").first.binding.name == "backlog_horizonte"
    )
    assert not [m for m in table(lexicon, "FY siguiente").mentions if m.type == "axis"]  # gated on backlog


# ---------------------------------------------------------------- numbers, ordinals, references
def test_numbers_travel_with_their_units_and_are_absorbed_by_names(lexicon):
    t = table(lexicon, "Revenue mayor que 1.000 k$ y CCI% menor que -2 pp")
    assert [(n.id, n.value, n.unit_hint) for n in t.numbers] == [("n1", 1000.0, "k$"), ("n2", -2.0, "pp")]
    assert not [m for m in t.mentions if m.type == "form_cue"]  # «pp» is the unit of n2, not a cue
    glossary = table(lexicon, "qué es Sub-CG 0")
    assert glossary.numbers == ()  # the «0» belongs to the glossary term
    assert glossary.mentions[-1].has("glossary")


def test_ordinals_and_references(lexicon):
    t = table(lexicon, "¿y el segundo? ¿y ese? ¿y él? el 3º cliente, el último, de esos")
    types = [(m.text, m.type) for m in t.mentions]
    assert ("segundo", "ordinal") in types and ("ese", "anaphora") in types and ("él", "anaphora") in types
    assert ("3º", "ordinal") in types and ("último", "ordinal") in types and ("de esos", "anaphora") in types
    assert only(t, "segundo").first.binding.key == "2" and only(t, "último").first.binding.key == "last"
    assert only(t, "3º").first.binding.key == "3"
    # the article «el» is not a reference; only the accented pronoun is
    assert not [m for m in table(lexicon, "el revenue").mentions if m.type == "anaphora"]


def test_severity_and_glossary_and_no_source(lexicon):
    assert only(table(lexicon, "clientes a revisar"), "a revisar").first.binding.key == "REVISAR"
    assert only(table(lexicon, "pipeline de Puig"), "pipeline").type == "no_source_topic"
    g = only(table(lexicon, "qué es Mid Market"), "Mid Market")
    assert g.first.binding.name == "mid_market" and g.has("glossary")


# ---------------------------------------------------------------- invariants
def test_spans_slice_the_text_ids_are_in_order_and_every_mention_has_candidates(lexicon):
    for q in (
        "Revenue de Puig y ECI frente al plan en Transportation",
        "top 3 clientes por Revenue vs plna",
        "backlog Q2 de NS",
    ):
        nq = normalize(q, lexicon)
        t = resolve(nq, lexicon)
        assert [m.id for m in t.mentions] == [f"m{k + 1}" for k in range(len(t.mentions))]
        starts = [m.span[0] for m in t.mentions]
        assert starts == sorted(starts)
        for m in t.mentions:
            assert nq.text[m.span[0] : m.span[1]] == m.text and m.candidates
            assert [r.id for r in m.candidates] == [f"r{k + 1}" for k in range(len(m.candidates))]


def test_resolution_is_deterministic_and_carries_the_lexicon_hash(lexicon):
    q = "Accenture Edge vs ELE, Transportation, Portugal, Life Sciences"
    a, b = table(lexicon, q), table(lexicon, q)
    assert a == b and a.lexicon_hash == lexicon.hash and a.load_id == lexicon.load_id


def test_empty_and_garbage_questions_resolve_to_an_empty_table(lexicon):
    for q in ("", "   ", "nonsense asdkj 123 qwe ¿¿??"):
        t = table(lexicon, q)
        assert not [m for m in t.mentions if m.type in ("client", "dim_value", "metric")]


def test_en_percent_on_a_ratio_with_no_comparison_is_a_weak_cue(lexicon):
    """qset2 S219: «el b2b de LS en %» — the display unit of a ratio is not a form the plan must consume."""
    pct = lambda q: [m for m in table(lexicon, q).mentions if m.first.type == "form_cue"]  # noqa: E731
    assert [m.weak for m in pct("el b2b de LS en %")] == [True]
    assert [m.weak for m in pct("revenue de LS en %")] == [False]  # an amount: «en %» asks for a form
    assert [m.weak for m in pct("b2b de LS vs plan en %")] == [False]  # compared with a base: the form is the plan's
