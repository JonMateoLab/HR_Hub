"""Synthetic close for D-AMBIG (controller 2026-11-05): invented names that live in MORE THAN ONE dimension.

  Zenith  = Sub-CG and client          Omega   = client and Sub-Ind
  Gamma   = Cluster and MM-Cluster     Beta    = client only (control: never asked)
  Sigma   = Sub-CG and client with the SAME figures (rule A: not asked, the reading is declared)
Zenith / Omega / Gamma each have a second row, so their readings give DIFFERENT figures.
"""

from __future__ import annotations

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.synthetic import base_row, make_raw_book1


def ambiguity_rows() -> list[dict]:
    spec = [
        # Sub-CG,  Sub-Ind,  client,   Cluster,  MM-Cluster, Segment, revenue
        ("Zenith", "ind-a", "Zenith", "CL-a", "MM-a", "MM-PRD", 400.0),
        ("LS", "Omega", "Omega", "Gamma", "Gamma", "MM-PRD", 300.0),
        ("I&S", "ind-c", "Beta", "CL-c", "MM-c", "OTHER", 200.0),
        ("Zenith", "ind-d", "Other-z", "CL-d", "MM-d", "OTHER", 150.0),  # Sub-CG Zenith 550 vs client Zenith 400
        ("TRV", "Omega", "Other-o", "CL-e", "MM-e", "OTHER", 90.0),  # Sub-Ind Omega 390 vs client Omega 300
        ("CGS", "ind-f", "Other-g", "Gamma", "MM-f", "OTHER", 60.0),  # Cluster Gamma 360 vs MM-Cluster Gamma 300
        ("Sigma", "ind-s", "Sigma", "CL-s", "MM-s", "OTHER", 70.0),  # Sub-CG Sigma = client Sigma
    ]
    rows = []
    for sub, ind, client, cl, mm, seg, rev in spec:
        rows.append(
            base_row(
                **{
                    "Sub-CG": sub, "Sub-Ind": ind, "Master Client Level 1 Name": client, "Master Client Level 1#": f"M-{client}",
                    "Cluster": cl, "MM-Cluster": mm, "Segment": seg,
                    "Revenue": rev, "Revenue Plan": rev * 1.1, "Revenue B/(W) Plan": rev - rev * 1.1,
                    "Revenue Restated": rev, "Revenue Prior Year": rev * 0.9, "Sales": rev / 2, "Sales Plan": rev / 2,
                    "Contract CI": rev / 10, "Contract CI Plan": rev / 10,
                }
            )
        )
    return rows


@pytest.fixture()
def amb_tools(tmp_path) -> ConsultaTools:
    load = build_load(make_raw_book1(ambiguity_rows()), "cd" * 32, "synthetic-ambiguity.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    state = AppState(repo=repo, auto_book1=None, reports_dir=tmp_path / "reports",
                     tracking_db=tmp_path / "t.sqlite", conversations_db=tmp_path / "c.sqlite")
    rec = SessionRecorder(session_file=tmp_path / "session.jsonl", question_id="q-amb", log_path=tmp_path / "log.jsonl")
    return ConsultaTools(state, rec)
