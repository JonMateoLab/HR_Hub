"""The gate of ADR-0059 etapa 0: every metric reaches its figure through the request the catalogue declares.

Why this test and not the loader's validation: the loader can only check that the contract is complete and
self-consistent. Whether `api: {query: summary, field: chg}` really comes back from `/api/cargable/summary` can
only be answered by calling it. So this walks EVERY metric of EVERY area in scope, calls the declared request on
the SYNTHETIC fixtures and asserts the field is there.

It is the test that catches a renamed response field, which is exactly how the layer would rot: the metric
dictionary would still read beautifully while the agent called into thin air. No real data, no network, no model.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.attrition import source as at_source
from app.attrition.engine import Attrition
from app.cargable.api import create_app
from app.cargable.ingest import build_load
from app.cargable.repo import CargableRepository
from app.hr_semantic.catalog import crosswalk, load
from app.talent.engine import Talent
from tests.attrition.conftest import sheet as at_sheet
from tests.cargable.synthetic_detalle import make_raw
from tests.hcplan.conftest import synthetic_plan
from tests.talent.conftest import CANDS, DEMAND, REPORT, cands, frame, reqs

AREAS = crosswalk()["areas"]["in_scope"]


class _Stub:
    """A store whose `get()` hands back the synthetic engine (the API only ever calls `get`)."""

    def __init__(self, obj: Any):
        self._o = obj

    def get(self) -> Any:
        return self._o


@pytest.fixture(scope="module")
def client(tmp_path_factory) -> TestClient:
    repo = CargableRepository(tmp_path_factory.mktemp("loads"))
    repo.save_load(build_load(make_raw(), "0" * 64, "synthetic.xlsx"))
    attrition = Attrition(at_source.parse(at_sheet(), "synthetic")[0], date(2026, 10, 31))
    talent = Talent({"2026-10": frame(reqs(DEMAND) + cands(CANDS))}, {"2026-10": REPORT})
    return TestClient(
        create_app(
            repo=repo,
            hcplan=_Stub(synthetic_plan()),
            talent=_Stub(talent),
            attrition=_Stub(attrition),
        )
    )


def _dig(body: Any, path: str) -> Any:
    """Walk a dotted path; `"."` and `""` are the body itself. Raises KeyError naming the step that failed."""
    cur = body
    for step in (p for p in path.split(".") if p and p != "."):
        if not isinstance(cur, dict) or step not in cur:
            raise KeyError(step)
        cur = cur[step]
    return cur


def _call(client: TestClient, area: str, qid: str, extra: dict[str, Any] | None = None) -> Any:
    q = load(area).queries[qid]
    params = {k: p["example"] for k, p in (q.get("params") or {}).items() if p.get("required")}
    params.update(extra or {})
    r = client.get(q["path"], params=params)
    assert r.status_code == 200, f"{area}.{qid} -> {r.status_code}: {r.text[:200]}"
    return r.json()


def _sample(client: TestClient, area: str, qid: str, extra: dict[str, Any] | None = None) -> Any:
    """One object carrying the metric fields of that query: the object itself, or the first row."""
    body = _call(client, area, qid, extra)
    kind, path, under = load(area).locus(qid)
    at = _dig(body, path)
    if kind == "object":
        return at
    assert isinstance(at, list) and at, f"{area}.{qid}: `{path}` came back empty, so nothing can be checked"
    return _dig(at[0], under) if under else at[0]


# ---------------------------------------------------------------- the gate
@pytest.mark.parametrize("area", AREAS)
def test_every_declared_query_answers(client, area):
    for qid in load(area).queries:
        _call(client, area, qid)


@pytest.mark.parametrize("area", AREAS)
def test_every_metric_reaches_its_field(client, area):
    cat, broken = load(area), []
    for mid in cat.served_metrics():
        api = cat.binding(mid)
        sample = _sample(client, area, api["query"], api.get("with"))
        if api.get("at"):  # the figure lives beside the query's main locus (talent's candidate pipeline)
            body = _call(client, area, api["query"], api.get("with"))
            sample = _dig(body, api["at"])
        try:
            _dig(sample, api["field"])
        except KeyError as e:
            broken.append(f"{mid}: {api['query']} does not return {api['field']!r} (missing {e.args[0]!r})")
    assert not broken, "\n".join(broken)


@pytest.mark.parametrize("area", AREAS)
def test_the_cut_comes_back_and_looks_like_a_date(client, area):
    ao = load(area).as_of
    value = _dig(_call(client, area, ao["query"]), ao["field"])
    assert isinstance(value, str) and date.fromisoformat(value), f"{area}: as_of {value!r} is not a date"


@pytest.mark.parametrize("area", AREAS)
def test_an_internal_metric_says_why_it_is_not_served(area):
    cat = load(area)
    for mid, m in cat.metrics.items():
        if "internal" in m["api"]:
            assert len(m["api"]["internal"]) > 20, f"{area}.{mid}: «internal» without a real reason"


# ---------------------------------------------------------------- the whole contract is served
def test_the_api_serves_the_contract_an_agent_needs(client):
    for area in AREAS:
        body = client.get(f"/api/semantic/hr/{area}").json()
        assert {"queries", "as_of", "served_metrics", "vocabulary", "rules", "metrics", "dimensions"} <= set(
            body
        )
        assert body["as_of"]["grain"] and body["rules"]["materiality"]["text"]
        assert len(body["queries"]) == len(load(area).queries)

    index = client.get("/api/semantic/hr").json()
    assert set(index["in_scope"]) == set(AREAS)
    assert index["org_trees"]["joinable"] is False  # ADR-0059: no join by organisation unit
    assert [j["kind"] for j in index["joins"]] == ["narrative"] * len(index["joins"])
    assert index["out_of_scope"] and all(x["answer"] for x in index["out_of_scope"])
