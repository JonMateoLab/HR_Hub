"""WP-B (design 20): QV-05 counts the `vs` a `set_vs` patch carries as consuming the base / form mention."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import MentionInfo, ValidationContext, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.qpl.validate import qv05

CAT = load_catalog()


def ctx(*ms):
    return ValidationContext(mentions={m.id: m for m in ms})


def patch(*ops):
    return parse_turn_plan({"type": "patch", "ops": list(ops)})


def test_set_vs_consumes_the_base_mention():
    p = patch({"op": "set_vs", "vs": {"base": "lfy", "form": "abs"}})
    errs = qv05(p, CAT, ctx(MentionInfo("m1", "vs_lfy", "lfy")))
    assert [e.code for e in errs] == []


def test_set_vs_consumes_the_form_mention():
    p = patch({"op": "set_vs", "vs": {"base": "plan", "form": "pct"}})
    errs = qv05(p, CAT, ctx(MentionInfo("m1", "form", "pct")))
    assert [e.code for e in errs] == []


def test_set_vs_does_not_cover_another_base():
    p = patch({"op": "set_vs", "vs": {"base": "plan", "form": "abs"}})
    errs = qv05(p, CAT, ctx(MentionInfo("m1", "vs_lfy", "lfy")))
    assert [e.code for e in errs] == ["QV-05"]


# ---- ISSUE-041: a bare amount threshold is the measure's unit (design §4.2), with a note
def test_bare_amount_threshold_reads_in_the_measure_unit():
    import pytest

    from app.agents.consulta.v4.qpl import NumberInfo, to_engine
    from app.agents.consulta.v4.qpl.units import UnitError

    assert to_engine(100, None, "k$") == 100
    assert to_engine(100, None, "k€") == 100
    with pytest.raises(UnitError):  # a percentage unit on money stays a QV-09
        to_engine(5, "%", "k$")
    plan = parse_turn_plan(
        {
            "type": "query",
            "steps": [
                {
                    "id": "s1",
                    "output": "valor",
                    "measures": [{"key": "Revenue"}],
                    "condition": {
                        "op": "cmp",
                        "measure": {"key": "Revenue"},
                        "cmp": ">",
                        "threshold": {"number": "n1"},
                    },
                }
            ],
        }
    )
    c = ValidationContext(numbers={"n1": NumberInfo("n1", 100, None)})
    assert [e.code for e in validate(plan, CAT, c)] == []
