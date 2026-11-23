"""v1 vs v2 comparison table and the promotion rule (ADR-0025, 06-EVALUATION).

v2 replaces v1 as default ONLY IF: v2 >= v1 on the 10 original questions AND v2 >= 8/9 on the new set AND
0 unverified-accepted answers. This module reports; it never flips `SPP_CONSULTA_VERSION`.

Run: `uv run python -m evals.consulta.compare` (reads reports/consulta-evals-v1.json and -v2.json).
"""

from __future__ import annotations

import json
from typing import Any

from app.paths import REPORTS_DIR


def _n(score: str) -> int:
    return int(score.split("/")[0])


def promotion(v1: dict[str, Any], v2: dict[str, Any]) -> dict[str, Any]:
    o1, o2, new2 = _n(v1["orig"]["score"]), _n(v2["orig"]["score"]), _n(v2["new"]["score"])
    checks = {
        "v2_orig_ge_v1_orig": o2 >= o1,
        "v2_new_ge_8_of_9": new2 >= 8,
        "zero_unverified_accepted": v2["unverified_in_accepted"] == 0,
    }
    return {"promote": all(checks.values()), **checks, "v1_orig": o1, "v2_orig": o2, "v2_new": new2}


def table(v1: dict[str, Any], v2: dict[str, Any]) -> str:
    rows = [
        ("score (10 orig)", v1["orig"]["score"], v2["orig"]["score"]),
        ("score (9 new)", v1["new"]["score"], v2["new"]["score"]),
        ("units", v1["unit_correct"], v2["unit_correct"]),
        ("verified", v1["verified"], v2["verified"]),
        ("unverified accepted", v1["unverified_in_accepted"], v2["unverified_in_accepted"]),
        ("LLM calls", v1["llm_calls"], v2["llm_calls"]),
        ("tool/requests", v1["requests"], v2["requests"]),
        ("latency p50 s", v1["latency_p50_s"], v2["latency_p50_s"]),
        ("latency p95 s", v1["latency_p95_s"], v2["latency_p95_s"]),
        ("cost USD", v1["cost_usd_total"], v2["cost_usd_total"]),
    ]
    out = ["| metric | v1 | v2 |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in rows]
    return "\n".join(out)


def main() -> None:
    v1 = json.loads((REPORTS_DIR / "consulta-evals-v1.json").read_text(encoding="utf-8"))
    v2 = json.loads((REPORTS_DIR / "consulta-evals-v2.json").read_text(encoding="utf-8"))
    print(table(v1, v2))
    print(json.dumps(promotion(v1, v2), indent=2))


if __name__ == "__main__":
    main()
