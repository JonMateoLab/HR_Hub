"""The QPL schema as specified in §3.1, and the JSON schema the translator is constrained by (drift test)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.agents.consulta.v4.qpl import Query, parse_turn_plan, turnplan_json_schema

SCHEMA_FILE = Path(__file__).resolve().parents[4] / "app/agents/consulta/v4/qpl/turnplan.schema.json"


def test_json_schema_has_no_filter_and_no_free_threshold_value():
    s = turnplan_json_schema()
    text = json.dumps(s)
    assert "PFilter" not in text and '"filter"' not in text
    th = s["$defs"]["Threshold"]["properties"]
    assert "unit" not in th
    assert th["value"]["anyOf"][0] == {"const": 0}


def test_json_schema_matches_checked_in_file():
    """If this fails the model changed: regenerate `turnplan.schema.json` (and review the diff: it is the LLM contract)."""
    assert SCHEMA_FILE.exists(), "run: uv run python -m app.agents.consulta.v4.qpl.schema"
    assert json.loads(SCHEMA_FILE.read_text(encoding="utf-8")) == turnplan_json_schema()


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "query", "steps": [{"id": "s7", "output": "valor"}]},  # StepId s1..s6
        {
            "type": "query",
            "steps": [{"id": "s1", "output": "valor", "perimeter": {"op": "mention", "id": "x1"}}],
        },
        {
            "type": "query",
            "steps": [{"id": "s1", "output": "valor", "perimeter": {"op": "union", "args": [{"op": "all"}]}}],
        },
        {"type": "query", "steps": [{"id": "s1", "output": "valor", "limit": 51}]},
        {
            "type": "query",
            "steps": [{"id": "s1", "output": "valor", "group_by": [{"kind": "dim", "name": "a"}] * 3}],
        },
        {"type": "query", "steps": [{"id": "s1", "output": "nope"}]},
        {"type": "query", "qpl_version": "2.0", "steps": [{"id": "s1", "output": "valor"}]},
        {"type": "patch", "ops": []},
        {"type": "patch", "pop": 5, "ops": [{"op": "set_output", "output": "valor"}]},
        {"type": "refusal", "policy": "other"},
        {
            "type": "query",
            "steps": [
                {
                    "id": "s1",
                    "output": "valor",
                    "condition": {"op": "cmp", "measure": {"key": "R"}, "cmp": "~", "threshold": {}},
                }
            ],
        },
        {
            "type": "query",
            "steps": [
                {
                    "id": "s1",
                    "output": "valor",
                    "condition": {
                        "op": "cmp",
                        "measure": {"key": "R"},
                        "cmp": ">",
                        "threshold": {"value": float("nan")},
                    },
                }
            ],
        },
    ],
)
def test_schema_rejects(bad):
    with pytest.raises(ValidationError):
        parse_turn_plan(bad)


def test_models_are_frozen_and_forbid_extras():
    q = parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "valor"}]})
    assert isinstance(q, Query)
    with pytest.raises(ValidationError):
        q.show = ("s1",)  # frozen
    with pytest.raises(ValidationError):
        parse_turn_plan({"type": "refusal", "policy": "injection", "why": "x"})


def test_every_patch_op_parses():
    ops = [
        {"op": "set_measures", "measures": [{"key": "B2B"}]},
        {"op": "replace_measure", "new": {"key": "Sales"}},
        {"op": "add_measure", "measure": {"key": "Sales"}},
        {"op": "set_vs", "vs": None},
        {"op": "swap", "new": "m1", "reading": "r2"},
        {"op": "set_perimeter", "perimeter": {"op": "all"}},
        {"op": "narrow", "perimeter": {"op": "set", "name": "top_client"}},
        {"op": "exclude", "perimeter": {"op": "set", "name": "small_accounts"}},
        {"op": "set_group_by", "group_by": []},
        {"op": "set_condition", "condition": None},
        {"op": "add_condition", "condition": {"op": "in", "ref": {"turn": -1}}},
        {"op": "set_order", "order": {"by": "label", "dir": "asc"}},
        {"op": "set_output", "output": "ranking"},
        {"op": "focus", "ref": {"turn": -1, "select": "nth", "n": 2}},
        {"op": "set_materiality", "materiality": {"min_base": "none"}},
    ]
    for op in ops:
        assert parse_turn_plan({"type": "patch", "ops": [op]}).ops[0].op == op["op"]

    SCHEMA_FILE.write_text(
        json.dumps(turnplan_json_schema(), indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
