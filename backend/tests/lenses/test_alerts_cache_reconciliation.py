"""Prove-It: the lens cache key knows the reconciliation report (hardening H2).

The control alerts of a lens read `reports/reconciliation.json`. The cache key used to be `(load_id, lens, cfg, filters)`
only, so after a reconcile run the portal and Consulta kept serving the lens built BEFORE it until a restart (and the
`-m data` alert-count test passed or failed by test order).
"""

from __future__ import annotations

import json
import os

from app.api import lenses as L


def _report(load_id: str, pct: float) -> dict:
    return {
        "load": {"load_id": load_id},
        "sheets": [
            {"sheet": "Sub CG", "pct": pct, "diff_classes": {"unknown": 1}, "diffs": []},
        ],
    }


def _control_alerts(state) -> list[str]:
    built = L.build_lens(state, "cg-lead", {})
    return [a.id for a in built.alerts if a.level == "control" and a.id.endswith(":Sub CG")]


def test_a_new_reconciliation_report_rebuilds_the_lens(synthetic_state):  # SYNTHETIC
    state = synthetic_state
    state.reports_dir.mkdir(parents=True, exist_ok=True)
    assert _control_alerts(state) == []  # no report yet: no control alert (and the lens is cached)

    path = state.reports_dir / "reconciliation.json"
    path.write_text(json.dumps(_report(state.current().load_id, 80.0)), encoding="utf-8")
    assert _control_alerts(state), "the lens was served from before the reconcile"

    # a second reconcile that now matches: the alert goes away without a restart
    path.write_text(json.dumps(_report(state.current().load_id, 100.0)), encoding="utf-8")
    os.utime(path, ns=(1, 2))  # a fast rewrite can keep the mtime: the identity must still move
    assert _control_alerts(state) == []
