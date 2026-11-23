"""Golden tests of `engine/decompose.py`: every expected value is computed by hand (comment next to the assert)."""

from __future__ import annotations

import pytest

from app.engine import decompose as D


def test_volume_rate_split():
    # plan: Rev 100, CI 25 -> CCI% plan 25 %. Real: Rev 110, CI 33 (30 %).
    # volume = (110 - 100) * 0.25 = 2.5 ; rate = (33 - 25) - 2.5 = 5.5 ; check: 110 * (0.30 - 0.25) = 5.5
    vol, rate = D.volume_rate_split(110.0, 100.0, 33.0, 25.0)
    assert vol == pytest.approx(2.5) and rate == pytest.approx(5.5)
    assert vol + rate == pytest.approx(33.0 - 25.0)


def test_volume_rate_split_without_plan_revenue_is_undefined_not_zero():
    with pytest.raises(D.DecomposeError):
        D.volume_rate_split(110.0, 0.0, 33.0, 0.0)


COLS = ("N", "D", "Np", "Dp")
A = {"N": 20.0, "D": 80.0, "Np": 15.0, "Dp": 60.0}
B = {"N": 13.0, "D": 30.0, "Np": 10.0, "Dp": 40.0}
TOT = {"N": 33.0, "D": 110.0, "Np": 25.0, "Dp": 100.0}


def test_ratio_contributions_rate_and_mix():
    parts, delta = D.ratio_contributions(TOT, [A, B], COLS)
    # ΔR = 33/110 - 25/100 = 0.30 - 0.25 = 0.05
    assert delta == pytest.approx(0.05)
    # A: c = 20/110 - 15/100 = 0.181818 - 0.15 = 0.031818 ; R = Rp = 0.25 -> tasa 0 ; mezcla = (80/110 - 60/100) * 0.25
    #    = (0.727273 - 0.6) * 0.25 = 0.031818
    assert parts[0].c == pytest.approx(0.0318181818)
    assert parts[0].tasa == pytest.approx(0.0)
    assert parts[0].mezcla == pytest.approx(0.0318181818)
    # B: c = 13/110 - 10/100 = 0.118182 - 0.1 = 0.018182 ; tasa = 30/110 * (13/30 - 10/40) = 13/110 - 0.25*30/110 = 0.05 ;
    #    mezcla = (30/110 - 40/100) * 0.25 = (0.272727 - 0.4) * 0.25 = -0.031818
    assert parts[1].c == pytest.approx(0.0181818182)
    assert parts[1].tasa == pytest.approx(0.05)
    assert parts[1].mezcla == pytest.approx(-0.0318181818)
    assert sum(p.c for p in parts) == pytest.approx(delta)
    assert all(p.tasa + p.mezcla == pytest.approx(p.c) for p in parts)


def test_ratio_node_without_revenue_enters_the_mix():
    # C has plan only: Nᵖ 5, Dᵖ 20 -> it leaves the mix; c = 0/D - 5/Dp ; all of it is mezcla, tasa 0
    c = {"N": 0.0, "D": 0.0, "Np": 5.0, "Dp": 20.0}
    tot = {"N": 33.0, "D": 110.0, "Np": 30.0, "Dp": 120.0}
    parts, _ = D.ratio_contributions(tot, [c], COLS)
    assert parts[0].c == pytest.approx(-5.0 / 120.0)  # = -0.041667
    assert parts[0].tasa == 0.0 and parts[0].mezcla == parts[0].c and parts[0].realized is False


def test_ratio_with_zero_total_base_or_missing_column_raises():
    with pytest.raises(D.DecomposeError):
        D.ratio_contributions({**TOT, "Dp": 0.0}, [A], COLS)
    with pytest.raises(D.DecomposeError):
        D.ratio_contributions(TOT, [{"N": 1.0, "D": 2.0, "Np": 3.0}], COLS)
    with pytest.raises(D.DecomposeError):
        D.ratio_contributions(TOT, [{**A, "D": None}], COLS)


def test_pp_of_base():
    # Σ(sign·col) = (+1)·Restated 120 + (-1)·PY 150 = -30 ; base PY 150 -> -30/150 = -0.20 (-20 pp)
    delta, base = D.pct_of_base({"R": 120.0, "P": 150.0}, ((1, "R"), (-1, "P")), "P")
    assert (delta, base) == (-30.0, 150.0)
    assert D.pp_of_base(-5.0, 100.0) == pytest.approx(-0.05)  # a node of -5 on a base of 100 = -5 pp
    with pytest.raises(D.DecomposeError):
        D.pp_of_base(1.0, 0.0)
    with pytest.raises(D.DecomposeError):
        D.pct_of_base({"R": 1.0}, ((1, "R"),), "P")


def test_shares_one_rule():
    assert D.share_of(2.0, 8.0) == 0.25  # 2 / 8
    assert D.share_of(-4.0, 8.0) == -0.5
    assert D.share_of(1.0, 0.0) is None  # no total, no share
    assert D.share_of(10.0, 1.0) == 10.0  # exactly the cap is quotable
    assert D.share_of(10.01, 1.0) is None  # beyond ±1.000 %: an artefact
    assert D.is_dominant(-5.0, 10.0) and not D.is_dominant(4.99, 10.0)  # |c| >= 50 % |Δ| whatever the sign
    assert D.is_dominant(100.0, 1.0)  # dominance is NOT capped; only the quoted share is
    assert not D.is_dominant(1.0, 0.0)


def test_bridge_plug_closes_at_display_precision():
    # plan 120.006 -> 120.01 ; real 100.004 -> 100.00 ; parts -10.004 -> -10.00, -9.996 -> -10.00
    # plug = 100.00 - 120.01 - (-20.00) = -0.01
    assert D.bridge_plug(100.004, 120.006, [-10.004, -9.996]) == pytest.approx(-0.01)
    # display_plug in pp: total -0.05 -> -5.00 ; parts -3.20, -1.00 -> plug -0.80
    assert D.display_plug(-0.05, [-3.2, -1.0], 100.0) == pytest.approx(-0.8)
    assert D.display_part(0.031818, 100.0) == 3.18


def test_bps_and_difference():
    assert D.difference(0.30, 0.25) == pytest.approx(0.05)
    assert D.to_bps(D.difference(0.30, 0.25)) == pytest.approx(500.0)  # 0,05 = 500 pb
    assert D.to_bps(0.0125) == pytest.approx(125.0)


def test_buckets_are_two_things():
    assert D.bucket_of("0") == "small"  # Sub-CG 0: the small-accounts portfolio
    assert D.bucket_of("Not Assigned") == "not_assigned" and D.bucket_of(" not assigned ") == "not_assigned"
    assert D.bucket_of(None) == "not_assigned" and D.bucket_of("") == "not_assigned"
    assert D.bucket_of("AIRBUS") is None
    assert (
        D.is_unmapped("0")
        and D.is_unmapped("Not Assigned")
        and D.is_unmapped(None)
        and not D.is_unmapped("LS")
    )


def test_need_never_coerces():
    assert D.need({"a": 0.0}, "a") == 0.0  # a real zero is fine
    with pytest.raises(D.DecomposeError):
        D.need({}, "a")
    with pytest.raises(D.DecomposeError):
        D.need({"a": None}, "a")
