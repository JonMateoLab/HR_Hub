"""GET /api/alerts/rules exposes the YAML rulebook read-only (no LLM, provisional thresholds)."""

from fastapi.testclient import TestClient

from app.agents.diagnostico.rules import load_rulebook
from app.api.main import app


def test_rules_endpoint_mirrors_yaml():
    book = load_rulebook()
    with TestClient(app) as c:
        r = c.get("/api/alerts/rules")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "config/alerts.yaml"
    assert [x["id"] for x in body["rules"]] == [x.id for x in book.rules]
    by_id = {x["id"]: x for x in body["rules"]}
    assert by_id["rev-vs-plan"]["threshold"] == -0.05 and by_id["rev-vs-plan"]["unit"] == "ratio"
    assert by_id["cci-vs-plan"]["unit"] == "pp"
    assert by_id["missing-rev"]["unit"] == "k$"
    assert by_id["cci-vs-lfy"]["enabled"] is False and by_id["cci-vs-lfy"]["disabled_reason"]
    assert all(x["status"] == "provisional" for x in body["rules"])
