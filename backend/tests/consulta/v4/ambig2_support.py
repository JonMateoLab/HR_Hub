"""Synthetic close for D-AMBIG 2 (controller 2026-11-05): a name in several dimensions is ANSWERED with the usual reading.

  Zenith = Sub-CG and client        Omega = client and Sub-Ind         Kappa = Sub-CG and Sub-Ind
  Theta  = Cluster and Sub-Ind      Gamma = Cluster and MM-Cluster     Rtl    = the Sub-CG RTL (industry word «retail») and the Sub-Ind RTL
  Qux    = a fragment of the MM-Cluster «PRD-Qux» (no declared alias)
  JMP    = a Responsable block, and the Portfolio «PTF.JMP» (a fragment of that value, never the value)
Each name has a second row, so its readings give DIFFERENT figures. Beta is a control that lives in one dimension only.
"""

from __future__ import annotations

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.synthetic import base_row, make_raw_book1


def ambig2_rows() -> list[dict]:
    spec = [
        # Sub-CG, Sub-Ind, client, Cluster, MM-Cluster, Segment, Portfolio, revenue
        ("Zenith", "ind-a", "Zenith", "CL-a", "MM-a", "MM-PRD", "0", 400.0),
        ("Zeta", "Omega", "Omega", "CL-b", "MM-b", "MM-PRD", "0", 300.0),
        ("Kappa", "Kappa", "Beta", "CL-c", "MM-c", "OTHER", "0", 200.0),
        ("Zenith", "ind-d", "Other-z", "CL-d", "MM-d", "OTHER", "0", 150.0),
        ("TRV", "Omega", "Other-o", "CL-e", "MM-e", "OTHER", "0", 90.0),
        ("CGS", "Theta", "Other-t", "Theta", "MM-f", "OTHER", "0", 60.0),
        ("CGS", "ind-g", "Other-g", "Gamma", "MM-g", "OTHER", "0", 50.0),
        ("CGS", "Theta", "Other-u", "CL-u", "MM-u", "OTHER", "0", 8.0),  # Sub-Ind Theta 68 vs Cluster Theta 60
        ("LS", "ind-h", "Other-h", "CL-h", "Gamma", "MM-PRD", "0", 40.0),
        ("RTL", "RTL", "Other-i", "CL-i", "MM-i", "OTHER", "0", 30.0),
        ("RTL", "ind-n", "Other-n", "CL-n", "MM-n", "OTHER", "0", 5.0),
        ("Kappa", "ind-k", "Other-k", "CL-k", "MM-k", "OTHER", "0", 25.0),
        ("I&S", "ind-j", "Other-j", "CL-j", "MM-j", "OTHER", "PTF.JMP", 20.0),
        ("I&S", "ind-m", "Other-m", "CL-m", "PRD-Qux", "MM-PRD", "0", 10.0),
    ]
    rows = []
    for sub, ind, client, cl, mm, seg, ptf, rev in spec:
        rows.append(
            base_row(
                **{
                    "Sub-CG": sub, "Sub-Ind": ind, "Master Client Level 1 Name": client, "Master Client Level 1#": f"M-{client}",
                    "Cluster": cl, "MM-Cluster": mm, "Segment": seg, "Portfolio": ptf,
                    "Revenue": rev, "Revenue Plan": rev * 1.1, "Revenue B/(W) Plan": rev - rev * 1.1,
                    "Revenue Restated": rev, "Revenue Prior Year": rev * 0.9, "Sales": rev / 2, "Sales Plan": rev / 2,
                    "Contract CI": rev / 10, "Contract CI Plan": rev / 10,
                }
            )
        )
    return rows


@pytest.fixture()
def amb2_tools(tmp_path) -> ConsultaTools:
    load = build_load(make_raw_book1(ambig2_rows()), "ef" * 32, "synthetic-ambig2.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    state = AppState(repo=repo, auto_book1=None, reports_dir=tmp_path / "reports",
                     tracking_db=tmp_path / "t.sqlite", conversations_db=tmp_path / "c.sqlite")
    rec = SessionRecorder(session_file=tmp_path / "session.jsonl", question_id="q-amb2", log_path=tmp_path / "log.jsonl")
    return ConsultaTools(state, rec)
