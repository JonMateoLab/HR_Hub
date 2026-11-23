"""ISSUE-082 (round 2, P1): «las 3 alertas de Revenue más grandes» said «La mayor es −513,77 k$» while the alerts API
had −1.893,47 k$: the biggest was taken by the signed value (the least negative), not by its size. Unit lane: the
verifier net; the real-close lane is test_r2_g_alerts_data.py."""

from __future__ import annotations

from app.agents.consulta.v4.verify.checks import vc01
from tests.consulta.v4.verify._fakes import Env, Fact, Sentence, codes


def _env(largest: float, display: str) -> Env:
    rows = (
        Fact("f1", "Valor de Revenue B/(W) Plan", "Revenue", -1893.47, "k$", "−1.893,47 k$"),
        Fact("f2", "Valor de Revenue B/(W) Plan", "Revenue", -513.77, "k$", "−513,77 k$"),
        Fact("f3", "La mayor", "Revenue", largest, "k$", display),
    )
    body = (Sentence("meta.alerts.largest", {"F_valor": "f3"}),)
    md = f"La mayor es de {display}. Valor −1.893,47 k$ y −513,77 k$.\n\n*Perímetro: todo el cierre*"
    return Env(facts=rows, doc={"body": body}, answer_md=md)


def test_vc_rejects_a_largest_that_is_not_the_largest_alert_amount():
    found = vc01(_env(-513.77, "−513,77 k$").input())
    assert "alerts_largest_not_largest" in codes(found, "VC-01")


def test_vc_accepts_the_largest_by_size():
    found = vc01(_env(-1893.47, "−1.893,47 k$").input())
    assert "alerts_largest_not_largest" not in codes(found, "VC-01")
