"""Golden grader ho6.1 (2026-11-05): what the grader now recognises that the v4 answers do right (labels written with a qualifier, B2B
shown as a multiple, a sign test at displayed precision), and what it still refuses. Synthetic answers; the case builders are
checked on the real close (data lane)."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

import pytest

from evals.consulta import golden as GD


def res(md: str, verified: bool = True, components: list[dict[str, Any]] | None = None, **meta: Any) -> Any:
    return SimpleNamespace(
        answer_md=md, verified=verified, error=None, meta=meta, components=components or []
    )


def test_the_grader_version_names_this_round():
    assert GD.GRADER_VERSION.startswith("golden-ho6.")


# --------------------------------------------------------------------------------- a label written with a qualifier
CASE = GD.Case(
    14,
    "Compara el CCI% por Sub-CG",
    ["38,14 %", "13,38 %"],
    ["%"],
    ["A&D", "Pequeñas cuentas (sin cliente)"],
    component=None,
)


@pytest.mark.parametrize(
    "tail",
    [
        "Excluye la cartera de pequeñas cuentas (Sub-CG «0»): 13,38 %.",
        "Pequeñas cuentas aparte: 13,38 %.",
        "excluye las PEQUEÑAS CUENTAS (1 grupo): 13,38 %.",
    ],
)
def test_a_label_with_a_qualifier_is_present_when_its_name_is(tail):
    md = f"- A&D: 38,14 %\n\n{tail}"
    assert GD.grade(CASE, res(md))["pass"], GD.grade(CASE, res(md))["why"]


@pytest.mark.parametrize(
    "md",
    [
        "- A&D: 38,14 %\n\nHay otras cuentas: 13,38 %.",  # a fragment of the name is not the name
        "- A&D: 38,14 %\n\nLa cartera de pequeñas cuentas queda fuera.",  # the figure is still required
        "- A&D: 38,14 %\n\nExcluye las pequeñas cuentas: 12,00 %.",  # a wrong figure is still wrong
    ],
)
def test_the_label_rule_does_not_loosen_the_figures_or_the_name(md):
    assert not GD.grade(CASE, res(md))["pass"]


def test_a_plain_label_still_needs_its_exact_name():
    case = GD.Case(4, "top", ["−10,00 k$"], ["k$"], ["SANOFI"])
    assert GD.grade(case, res("SANOFI: −10,00 k$"))["pass"]
    assert not GD.grade(case, res("NOVARTIS: −10,00 k$"))["pass"]


# --------------------------------------------------------------------------------- the case builders (real close)
@pytest.mark.data
def test_the_sign_test_count_and_the_b2b_figures_follow_the_displayed_precision(real_repo, tmp_path):
    from app.analysis.display_precision import at_display
    from app.api.state import AppState
    from evals.consulta.golden_new import CLIENT, _agg, build_new_cases

    state = AppState(
        repo=real_repo,
        auto_book1=None,
        reports_dir=tmp_path / "r",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "c.sqlite",
    )
    cases = {c.n: c for c in build_new_cases(state)}
    mm = [
        r
        for r in _agg(state, [CLIENT], ["Sales", "Sales Plan"], {"Segment": "MM-PRD"}, ["MMB"])
        if r[CLIENT] and r[CLIENT].casefold() != "not assigned"
    ]
    assert cases[34].expected[0] == str(
        sum(at_display(r["Sales"] - r["Sales Plan"]) < 0 for r in mm)
    )  # a figure shown as 0,00 is zero
    assert all(re.fullmatch(r"−?\d+,\d{2}", e) for e in cases[30].expected[2:]) and cases[30].units == []
    # B2B is book to bill: a plain number with 2 decimals, never a % nor «x» (ISSUE-181)


@pytest.mark.data
def test_the_most_deviating_clients_are_by_absolute_value_with_not_assigned_stated(real_repo, tmp_path):
    from app.api.state import AppState
    from evals.consulta.golden_new import CLIENT, _agg, build_new_cases

    state = AppState(
        repo=real_repo,
        auto_book1=None,
        reports_dir=tmp_path / "r",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "c.sqlite",
    )
    case = next(c for c in build_new_cases(state) if c.n == 19)
    rows = [
        r
        for r in _agg(state, [CLIENT], ["Revenue B/(W) Plan"])
        if r[CLIENT] and r[CLIENT].casefold() != "not assigned"
    ]
    biggest = max(rows, key=lambda r: abs(r["Revenue B/(W) Plan"]))
    assert case.labels[0] == biggest[CLIENT]  # the largest |deviation| first, whatever its sign
    assert len(case.expected) == 4 and len(case.labels) == 3  # three clients + the «Not Assigned» line


# --------------------------------------------------------------------------------- ho6.2: a name in several dimensions is ASKED (D-AMBIG)
ASK = GD.Case(
    15, "¿y en Portugal?", [], [], [], behaviour="clarify", must_offer=["Sub-CG", "Country/ Location"]
)
ASK_MD = "«Portugal» puede ser varias cosas. ¿A cuál te refieres?\n\n- Sub-CG: PORTUGAL\n- Country/ Location: Portugal\n- MM-Cluster: PRD-Portugal"


def test_asking_which_reading_passes_when_it_offers_the_readings():
    assert GD.grade(ASK, res(ASK_MD, verified=False, non_answer=True, outcome="clarify"))["pass"]


@pytest.mark.parametrize(
    "md,kw",
    [
        (
            "¿A cuál te refieres?\n\n- Resumen del cierre",
            dict(non_answer=True, outcome="clarify"),
        ),  # asks, offers none of the readings
        (
            ASK_MD + "\n\nRevenue: 2.257,19 k$",
            dict(non_answer=True, outcome="clarify"),
        ),  # a figure with the question
        ("Revenue de PORTUGAL: 2.257,19 k$", dict(outcome="verified")),  # answered one reading without asking
    ],
)
def test_the_ask_expectation_does_not_pass_a_non_ask(md, kw):
    assert not GD.grade(ASK, res(md, **kw))["pass"]


def test_the_two_portugal_follow_ups_expect_the_ask():
    import inspect

    from evals.consulta import golden_new as GN

    src = inspect.getsource(GN)
    assert src.count('behaviour="clarify"') >= 3  # Dame los datos stays; the two «¿y en Portugal?» join it


# --------------------------------------------------------------------------------- ho6.3: the months of backlog are said as an estimate
MONTHS = GD.Case(33, "¿Cuántos meses de backlog tenemos en Top Client?", ["6,77 meses"], ["meses"], ["unos"])


def test_months_of_backlog_pass_only_when_said_as_an_estimate():
    assert GD.grade(
        MONTHS, res("Backlog Months de Top Client: unos 6,77 meses (backlog / revenue mensual).")
    )["pass"]
    assert not GD.grade(MONTHS, res("Backlog Months de Top Client: 6,77 meses."))[
        "pass"
    ]  # the figure alone is not enough
    assert not GD.grade(MONTHS, res("Backlog Months de Top Client: unos 9,10 meses."))[
        "pass"
    ]  # nor a wrong one
