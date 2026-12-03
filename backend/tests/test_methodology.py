"""The Methodology & data quality page: every area of the hub has its written entry, and the live checks run.

The written part is ``frontend/src/lib/methodology.ts``; the live part is ``app/methodology.py``. A new area must be in both.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import methodology
from app.attrition.store import AttritionStore
from app.cargable.api import create_app
from app.hcplan.store import PlanStore
from app.talent.engine import Talent
from app.talent.store import TalentStore
from tests.hcplan.conftest import synthetic_plan
from tests.talent.conftest import CANDS, DEMAND, REPORT, cands, frame, reqs

FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib"


def _ids(text: str, pattern: str) -> list[str]:
    return re.findall(pattern, text)


def test_every_area_of_the_hub_has_a_methodology_entry():
    modules = (FRONT / "modules.ts").read_text(encoding="utf8")
    method = (FRONT / "methodology.ts").read_text(encoding="utf8")
    hub = _ids(modules, r'id: "([a-z-]+)",\n\s+title:')
    written = _ids(method, r'\n    id: "([a-z-]+)",\n    name:')
    assert hub, "no areas found in modules.ts"
    missing = [i for i in hub if i not in written]
    assert not missing, f"add the methodology entry (lib/methodology.ts) of: {', '.join(missing)}"
    extra = [i for i in written if i not in hub]
    assert not extra, f"methodology.ts describes areas that are not in modules.ts: {', '.join(extra)}"


def test_the_status_and_review_date_of_each_entry_are_set():
    modules = (FRONT / "modules.ts").read_text(encoding="utf8")
    method = (FRONT / "methodology.ts").read_text(encoding="utf8")
    for mid, status in re.findall(r'id: "([a-z-]+)",\n\s+title: "[^"]+",(?:.|\n)*?status: "(live|soon)"', modules):
        block = re.search(rf'id: "{mid}",\n    name:(?:.|\n)*?reviewed: "(\d{{4}}-\d{{2}}-\d{{2}})"', method)
        assert block, f"{mid}: no review date in methodology.ts"
        assert f'id: "{mid}",\n    name: ' in method
        entry = method[method.index(f'id: "{mid}",\n    name:') :][:200]
        assert f'status: "{status}"' in entry, f"{mid}: its status in methodology.ts differs from modules.ts ({status})"


def test_every_live_area_has_live_checks_in_the_backend():
    modules = (FRONT / "modules.ts").read_text(encoding="utf8")
    live = [m for m, s in re.findall(r'id: "([a-z-]+)",\n\s+title: "[^"]+",(?:.|\n)*?status: "(live|soon)"', modules) if s == "live"]
    source = Path(methodology.__file__).read_text(encoding="utf8")
    for area in live:
        assert f'"{area}"' in source, f"{area}: add its live checks in backend/app/methodology.py"


def _talent_engine(extra: list[dict] | None = None) -> Talent:
    return Talent({"2026-10": frame(reqs(DEMAND) + cands(CANDS) + (extra or []))}, {"2026-10": REPORT})


def test_talent_checks_pass_on_clean_data():
    checks = {c["id"]: c for c in methodology.talent_checks(_talent_engine())}
    assert checks["positions-reconcile"]["status"] == "ok" and checks["candidates-reconcile"]["status"] == "ok"
    assert checks["status-dates"]["status"] == "ok" and checks["start-dates"]["status"] == "ok"
    assert checks["report-date"]["status"] == "info" and "2026-10-31" in checks["report-date"]["detail"]


def test_talent_checks_warn_about_missing_dates_and_units():
    bad = cands([("Joiners", "Alpha", "11-Analyst", "Spain", None, "Job Boards", None, 3)])
    for row in bad:
        row["l3"] = None  # a candidate without an Org Unit L3 and without a start date
    checks = {c["id"]: c for c in methodology.talent_checks(_talent_engine(bad))}
    assert checks["start-dates"]["status"] == "warn" and "3 are left out" in checks["start-dates"]["detail"]
    assert checks["org-unit-coverage"]["status"] == "warn"


def test_hcplan_total_is_the_five_segments():
    checks = {c["id"]: c for c in methodology.hcplan_checks(synthetic_plan())}
    assert checks["total-is-the-five-segments-cur"]["status"] == "ok" and checks["total-is-the-five-segments-prior"]["status"] == "ok"
    assert checks["actuals"]["status"] == "ok"


def _attrition_engine():
    from datetime import date

    from app.attrition import source
    from app.attrition.engine import Attrition
    from tests.attrition.conftest import sheet

    return Attrition(source.parse(sheet(), "synthetic")[0], date(2026, 10, 31))


def test_the_endpoint_reports_every_area_and_survives_a_broken_one():
    client = TestClient(create_app(hcplan=PlanStore(plan=synthetic_plan()), talent=TalentStore(engine=_talent_engine()), attrition=AttritionStore(engine=_attrition_engine())))
    r = client.get("/api/methodology/quality")
    assert r.status_code == 200
    areas = {a["id"]: a for a in r.json()["areas"]}
    assert set(areas) == {"chargeability", "hc-plan", "talent-acquisition", "attrition", "supply-demand"}
    assert areas["hc-plan"]["summary"]["fail"] == 0 and areas["talent-acquisition"]["summary"]["ok"] >= 3
    assert areas["supply-demand"]["status"] == "soon"
    assert areas["attrition"]["status"] == "live" and areas["attrition"]["summary"]["fail"] == 0 and areas["attrition"]["summary"]["ok"] >= 2
    # Chargeability may have no load in the test environment: it then reports why instead of breaking the page
    assert areas["chargeability"]["checks"], "an area always reports something"


@pytest.mark.parametrize("status", ["ok", "warn", "fail", "info"])
def test_check_shape(status):
    c = methodology.check("x", "A check", status, "detail")
    assert set(c) == {"id", "label", "status", "detail"}


def test_every_live_area_has_a_semantic_layer():
    """The metric dictionary of the page is generated from config/hr_semantic/<area>: a live area without one would show none."""
    from app.hr_semantic.catalog import HR_SEMANTIC_DIR

    modules = (FRONT / "modules.ts").read_text(encoding="utf8")
    live = re.findall(r'id: "([a-z-]+)",\n\s+title:[^\n]*\n(?:[^\n]*\n){0,3}?\s+status: "live"', modules)
    assert live, "no live areas found in modules.ts"
    missing = [a for a in live if not (HR_SEMANTIC_DIR / a / "metrics.yaml").exists()]
    assert not missing, f"add config/hr_semantic/<area>/ for: {', '.join(missing)}"
