"""The cross-area contract (`config/hr_semantic/crosswalk.yaml`, ADR-0059) against the engines themselves.

The crosswalk is the only thing standing between a transversal agent and a cross that does not hold. Written as
prose it would rot the first time an engine renamed a level. So every claim it makes about the data is checked
here against the engine constant it describes: the six level groups, the four org trees, the homonyms.
"""

from __future__ import annotations

import pytest

from app.attrition import engine as at_engine
from app.cargable import ingest as cg_ingest
from app.hcplan import engine as hc_engine
from app.hr_semantic.catalog import CatalogError, crosswalk, load

CROSS = crosswalk()
JOINS = {j["id"]: j for j in CROSS["joins"]}


def test_supply_is_out_of_scope_and_says_so():
    out = {x["area"]: x for x in CROSS["areas"]["out_of_scope"]}
    assert "supply-demand" in out, (
        "Supply & Demand has no catalogue: it must be declared out of scope, not forgotten"
    )
    assert "construcción" in out["supply-demand"]["answer"]
    with pytest.raises(CatalogError):  # and it really has no catalogue
        load("supply-demand")


def test_every_area_in_scope_has_a_catalogue_with_the_five_pieces():
    for area in CROSS["areas"]["in_scope"]:
        cat = load(area)  # loading validates the contract; this asserts the pieces are reachable
        assert cat.queries and cat.as_of["grain"] and cat.materiality()["text"]
        assert all("api" in m for m in cat.metrics.values())
        assert all("route_to" in n for n in cat.rules.get("no_source", []))


def test_the_level_groups_are_the_engines_own():
    """Chargeability and Attrition share the six groups EXACTLY; HC Plan splits the first and adds «NA»."""
    j = JOINS["by-level-group"]
    canonical = list(j["canonical"])
    assert canonical == list(cg_ingest.LEVEL_ORDER) == list(at_engine.LEVELS)

    mapped = j["mapping"]["hc-plan"]
    hc = list(hc_engine.LEVEL_ORDER)
    # every HC Plan level either is canonical already, or the crosswalk says what it becomes
    for level in hc:
        assert level in canonical or level in mapped, f"HC Plan level {level!r} is in no reading of the join"
    # and the crosswalk invents nothing: it only maps levels HC Plan really has
    assert set(mapped) <= set(hc)
    # the two leadership rows are the reason the mapping exists
    assert {k for k, v in mapped.items() if v == "Accenture Leadership"} == set(cg_ingest.MGMT_LEVEL_TOP)
    assert mapped["NA"] is None  # no equivalence: it is left out and said


def test_talent_is_left_out_of_the_level_join_and_says_why():
    j = JOINS["by-level-group"]
    assert "talent-acquisition" not in j["areas"]
    why = {x["area"]: x["why"] for x in j["excluded"]}
    assert "talent-acquisition" in why and "Management Level" in why["talent-acquisition"]
    # and it is true: Talent describes the fine level, never the group
    assert load("talent-acquisition").dimensions["level"]["source"] == "Management Level"


def test_the_country_join_names_a_real_dimension_in_every_area():
    j = JOINS["by-country"]
    for area in j["areas"]:
        dim = load(area).dimensions[j["dimension_of"][area]]
        assert "ountry" in dim["source"] or dim["source"] == "Country", f"{area}: {dim['source']!r}"
    # the caveat that matters: Chargeability's country is only filled for part of the population
    assert load("chargeability").dimensions["country"]["detail_only"] is True
    assert any("detail_only" in c for c in j["caveats"])


def test_the_org_trees_are_declared_as_they_really_are():
    t = CROSS["org_trees"]
    assert t["joinable"] is False
    for area, decl in t["trees"].items():
        columns = {d["column"] for d in load(area).dimensions.values()}
        assert set(decl["columns"]) <= columns, area
    # Four areas, four different SOURCE fields: that is the reason there is no join.
    assert len({d["source"] for d in t["trees"].values()}) == len(t["trees"])
    # And the trap this guards: HC Plan and Talent use the same internal names (l1/l2/l3) for different source
    # fields, so a join between them would look trivially right in code and be wrong in the data.
    assert t["trees"]["hc-plan"]["columns"] == t["trees"]["talent-acquisition"]["columns"]
    assert t["trees"]["hc-plan"]["source"] != t["trees"]["talent-acquisition"]["source"]


@pytest.mark.parametrize("term", ["headcount", "attrition", "joiners"])
def test_each_homonym_points_at_metrics_that_really_differ(term):
    h = next(x for x in CROSS["homonyms"] if x["term"] == term)
    readings = [(load(r["area"]), r["metric"]) for r in h["readings"]]
    assert len({(c.area, m) for c, m in readings}) == len(readings)  # no reading repeated
    for cat, mid in readings:
        assert mid in cat.metrics, f"{cat.area}.{mid}"
    # a homonym is only dangerous when the definitions differ: the denominators of the two attrition rates do
    if term == "attrition":
        hc, at = load("hc-plan").metrics["attr_rate"], load("attrition").metrics["total_rate_12m"]
        assert hc["denominator"] != at["denominator"]
        assert h["default"] == {"area": "attrition", "metric": "total_rate_12m"}


def test_no_join_is_arithmetic():
    """ADR-0059 D-3. The day one is, it needs a declared derived metric and an owner, and this test must change."""
    assert {j["kind"] for j in CROSS["joins"]} == {"narrative"}


def test_every_refusal_carries_the_words_and_the_reasons():
    for f in CROSS["forbidden"]:
        assert f["why"] and f["answer"].strip() and f["asks"].strip(), f["id"]
        assert len(f["answer"]) > 40, f"{f['id']}: a refusal that short does not explain itself"


def test_the_crosses_that_must_be_refused_are_refused():
    """The four traps of the design, by name. Adding an area must not quietly drop one."""
    ids = {f["id"] for f in CROSS["forbidden"]}
    assert {
        "vacancy-rate",
        "two-attritions",
        "hires-from-deficit",
        "hires-vs-joiners",
        "anything-with-supply",
    } <= ids
    pairs = {frozenset(p) for f in CROSS["forbidden"] for p in f["pairs"]}
    assert frozenset({"hc-plan", "attrition"}) in pairs  # the two attrition rates
    assert frozenset({"chargeability", "talent-acquisition"}) in pairs  # hours -> hires
