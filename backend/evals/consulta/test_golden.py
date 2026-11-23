"""Opt-in golden set (calls the real `claude` CLI): `uv run pytest -m evals`.

TRACE: REQ FR-11 (06-EVALUATION §2: >= 8/10, units 10/10, p50 < 20 s)
"""

from __future__ import annotations

import pytest

from evals.consulta.golden import run

pytestmark = pytest.mark.evals


def test_golden_set():
    rep = run()
    passed = int(rep["score"].split("/")[0])
    assert passed >= 8, rep["score"]
    assert rep["unverified_in_accepted"] == 0
