"""API test fixtures. `synthetic_*` build a tiny invented Book1 (labelled SYNTHETIC); `real_client` uses the real
load of ../sources through the session `real_repo` fixture (skips with an explicit reason if missing).

TRACE: TDS §9 (unit lane synthetic, data lane real)
"""

from __future__ import annotations

import warnings

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.paths import REPORTS_DIR
from app.repo.parquet import ParquetRepository
from tests.synthetic import base_row, make_raw_book1

warnings.filterwarnings("ignore", message=".*httpx.*")


def synthetic_book1_rows() -> list[dict]:
    """SYNTHETIC: invented labels/numbers shaped so every lens has a node (Top Client, LS, I&S, 0)."""
    rows = []
    spec = [("Top Client", 1000.0, 900.0, 300.0, 270.0, 400.0, 350.0), ("LS", 800.0, 1000.0, 200.0, 320.0, 100.0, 600.0),
            ("I&S", 500.0, 450.0, 50.0, 90.0, 80.0, 70.0), ("0", 50.0, 400.0, 10.0, 80.0, 20.0, 500.0)]  # fmt: skip
    for i, (sub, rev, rev_plan, cci, cci_plan, sales, sales_plan) in enumerate(spec):
        for client in ("CLIENT-A", "CLIENT-B"):
            rows.append(
                base_row(
                    **{
                        "Sub-CG": sub,
                        "Sub-Ind": sub,
                        "Cluster": f"CL-{sub}",
                        "MM-Cluster": f"MM-{sub}",
                        "Segment": "MM-PRD",
                        "Segment Classification-NEW": "Accenture Edge",
                        "Master Client Level 1 Name": client,
                        "Master Client Level 1#": f"M{i}",
                        "Revenue": rev / 2,
                        "Revenue Plan": rev_plan / 2,
                        "Revenue B/(W) Plan": (rev - rev_plan) / 2,
                        "Revenue B/(W) Plan Operations": (rev - rev_plan) / 2 + 1.0,
                        "Revenue Restated": rev / 2 * 1.1,
                        "Revenue Prior Year": rev / 2 * 0.9,
                        "Contract CI": cci / 2,
                        "Contract CI Plan": cci_plan / 2,
                        "Contract CI Prior Year": cci / 2 * 0.8,
                        "Sales": sales / 2,
                        "Sales B/(W) Plan": (sales - sales_plan) / 2,
                        "Sales B/(W) Plan Operations": (sales - sales_plan) / 2 + 1.0,
                        "Sales Restated": sales / 2,
                        "Sales Prior Year": sales / 2 * 1.2,
                    }
                )
            )
    rows.append(
        base_row(
            B="Missing Revenues",
            **{
                "Sub-CG": "LS",
                "Sub-Ind": "LS",
                "Master Client Level 1 Name": "CLIENT-A",
                "Master Client Level 1#": "M1",
                "Service Group": "CON",
                "Missing Revenues": 150.0,
                "Missing CCI": 150.0,
                "Quarter": "0",
                "Month": "0",
            },
        )  # fmt: skip
    )
    return rows


@pytest.fixture()
def synthetic_state(tmp_path) -> AppState:
    load = build_load(make_raw_book1(synthetic_book1_rows()), "ab" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    return AppState(
        repo=repo,
        auto_book1=None,
        reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "consulta.sqlite",
    )


@pytest.fixture()
def synthetic_client(synthetic_state):
    with TestClient(create_app(synthetic_state, autoload=False)) as c:
        yield c


@pytest.fixture(scope="session")
def real_client(real_repo, tmp_path_factory):
    state = AppState(
        repo=real_repo,
        auto_book1=None,
        reports_dir=REPORTS_DIR,
        tracking_db=tmp_path_factory.mktemp("trk") / "t.sqlite",
        conversations_db=tmp_path_factory.mktemp("cv") / "consulta.sqlite",
    )
    with TestClient(create_app(state, autoload=False)) as c:
        yield c


TEST_UNAVAILABLE = "Consulta no disponible: CLI no disponible en tests"


@pytest.fixture(autouse=True)
def _no_real_claude(monkeypatch):
    """API tests never spawn the real `claude` CLI (60 s, needs auth): the agent reports 'unavailable'.
    Tests that need an answer monkeypatch `runner.run_consulta` (history) or `runner.answer` (T4 wiring)."""
    from app.agents.consulta.agent import AskResult
    from app.consulta import runner

    monkeypatch.setattr(runner, "answer", lambda q, ctx=None, hist=None: AskResult(error=TEST_UNAVAILABLE))
    # v1 and v2 are stubbed so no test can reach the CLI (the product path is v4 only) so no test can reach the CLI
    monkeypatch.setattr(  # the product path (v4 = v3 core) must not reach the CLI either
        "app.agents.consulta.v4.pipeline.answer_v3",
        lambda q, ctx=None, hist=None: AskResult(error=TEST_UNAVAILABLE),
    )
    monkeypatch.setattr(
        "app.agents.consulta.v2.answer_v2", lambda q, ctx=None, hist=None: AskResult(error=TEST_UNAVAILABLE)
    )
