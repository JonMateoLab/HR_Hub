"""What a Consulta follow-up inherited, changed or dropped, and the `reset` / `drop` directives (design 20 §4, WP-E; UX S0/S3/S5).

Everything here is DETERMINISTIC and reads what the engine actually used: for v3 the focus of the state before and
after the turn, for v2 the plan of the previous turn and the plan that ran. No LLM, no text matching beyond one
guard (a value the question itself names is not «inherited»). Items are labels and dimension values only, never a
figure: a threshold of a condition is not shown.

Shape (`context_used`, optional on the answer and on a stored turn):
    {inherited: [Item], changed: [Item], dropped: [Item], fresh: bool, from_turn: int | None, note: str | None}
    Item = {key, label, kind: perimeter|measure|group_by|period|condition, droppable: bool, was: str | None}
`key` is stable and is what `context.drop` sends back. `droppable` is true only for what `drop` can remove without
inventing anything (a perimeter atom or a breakdown axis).

TRACE: design 20 §3.3, §4.1-4.3, D-2, D-4, D-5; CONVERSATION-UX-REVIEW S0, S3, S5
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.agents.consulta.semantic import fold

log = logging.getLogger(__name__)

NOTE_ENGINE_CHANGE = "Empiezo sin el contexto de la respuesta anterior (otro motor)."
NOTE_RESET = "Sin contexto anterior: empiezo de cero."
DROP_KEY = re.compile(r"^[^\x00-\x1f]{1,160}$")
MAX_DROP = 6

# kinds whose loss is worth showing when a brand-new question replaces the focus
_DROPPABLE_KINDS = ("perimeter", "group_by")


def parse_directives(raw: dict[str, Any] | None) -> tuple[bool, list[str]]:
    """`context.reset` ("1" | true) and `context.drop` (up to 6 item keys) from the client's `context`; anything else ignored.

    Kept apart from `clean_context`: these are per-turn instructions, never persisted with the conversation and never
    printed into the v2 planner prompt."""
    raw = raw or {}
    reset = raw.get("reset") in ("1", 1, True)
    drop_raw = raw.get("drop")
    drop = (
        [k for k in drop_raw if isinstance(k, str) and DROP_KEY.match(k)][:MAX_DROP]
        if isinstance(drop_raw, list)
        else []
    )
    return reset, drop


def parse_redo(raw: dict[str, Any] | None) -> bool:
    """`context.redo` ("1"): the directive REPLACES the latest turn (re-runs its question from the state before it)."""
    return (raw or {}).get("redo") in ("1", 1, True)


def item(key: str, label: str, kind: str, droppable: bool = False, was: str | None = None) -> dict[str, Any]:
    d: dict[str, Any] = {"key": key, "label": label, "kind": kind, "droppable": droppable}
    if was:
        d["was"] = was
    return d


def _values(vals: Any) -> list[str]:
    return [
        ("en blanco" if v is None else str(v)) for v in (vals if isinstance(vals, (list, tuple)) else [vals])
    ]


def _out(
    inherited: list[dict], changed: list[dict], dropped: list[dict], *, fresh: bool, from_turn: int | None,
    note: str | None = None,
) -> dict[str, Any] | None:  # fmt: skip
    if not (inherited or changed or dropped or note or fresh):
        return None
    d: dict[str, Any] = {"inherited": inherited, "changed": changed, "dropped": dropped, "fresh": fresh}
    if from_turn is not None:
        d["from_turn"] = from_turn
    if note:
        d["note"] = note
    return d


def _diff(
    prev: list[dict], new: list[dict], question: str, *, follow_up: bool
) -> tuple[list[dict], list[dict], list[dict]]:
    """inherited / changed / dropped between two item lists.

    follow_up (a patch, or a v2 plan marked `follow_up_of`): what both share is inherited; what is only new is changed
    (with `was` when it replaced an item of the same kind); what is only old is dropped.
    Otherwise (a whole new question): shared perimeter items count as inherited only when the question does NOT name
    them itself; the rest of the old perimeter / breakdown is dropped, and nothing is «changed»."""
    new_keys = {i["key"] for i in new}
    prev_keys = {i["key"] for i in prev}
    q = fold(question or "")
    if follow_up:
        inherited = [i for i in new if i["key"] in prev_keys]
        gone = [i for i in prev if i["key"] not in new_keys]
        changed = []
        for n in new:
            if n["key"] in prev_keys:
                continue
            twin = (
                next((g for g in gone if g["kind"] == n["kind"] and g.get("dim") == n["dim"]), None)
                if n.get("dim")
                else None
            )
            if twin is not None:
                gone = [g for g in gone if g is not twin]
                n = {**n, "was": twin["label"]}
            changed.append(n)
        return (
            inherited,
            changed,
            [g for g in gone if g["kind"] in _DROPPABLE_KINDS or g["kind"] == "condition"],
        )
    inherited = [
        i
        for i in new
        if i["key"] in prev_keys
        and i["kind"] == "perimeter"
        and not any(fold(v) in q for v in i.get("values", [i["label"]]) if v)
    ]
    inh_keys = {i["key"] for i in inherited}
    dropped = [i for i in prev if i["key"] not in new_keys and i["kind"] in _DROPPABLE_KINDS]
    return inherited, [], [d for d in dropped if d["key"] not in inh_keys]


def _clean(items: list[dict]) -> list[dict]:
    """The wire form: `dim` / `values` were only helpers."""
    return [{k: v for k, v in i.items() if k not in ("dim", "values")} for i in items]


# ---------------------------------------------------------------------------------------------------------- v3
def _cond_measures(c: Any) -> list[str]:
    from app.agents.consulta.v4.qpl import schema as Q

    if isinstance(c, Q.Cmp):
        return [c.measure.key]
    if isinstance(c, (Q.And, Q.Or)):
        return [k for a in c.args for k in _cond_measures(a)]
    if isinstance(c, Q.Not):
        return _cond_measures(c.arg)
    return []


def _perimeter_items(p: Any, out: list[dict], cat: Any, prefix: str = "") -> None:
    from app.agents.consulta.v4.qpl import schema as Q
    from app.agents.consulta.v4.qpl.describe import dim_name, perimeter_text

    if isinstance(p, Q.PAll):
        return
    if isinstance(p, Q.PIntersect):
        for a in p.args:
            _perimeter_items(a, out, cat, prefix)
        return
    if isinstance(p, Q.PFilter):
        vals = _values(p.values)
        key = f"{prefix}perimeter:{p.dim}={'|'.join(vals)}"
        out.append(
            {
                **item(key, f"{dim_name(p.dim)} = {' / '.join(vals)}", "perimeter", True),
                "dim": p.dim,
                "values": vals,
            }
        )
        return
    if isinstance(p, (Q.PSet, Q.PLens)):
        label = perimeter_text(p, cat)
        key = f"{prefix}perimeter:{label}"
        out.append({**item(key, label[:1].upper() + label[1:], "perimeter", True), "values": [label]})
        return
    label = perimeter_text(
        p, cat
    )  # a union, an exclusion or a reference: shown, but not removable piece by piece
    out.append(
        {
            **item(f"{prefix}perimeter:{label}", label[:1].upper() + label[1:], "perimeter", False),
            "values": [label],
        }
    )


def v3_items(query: Any) -> list[dict]:
    """Context items of a bound v3 `Query`: its shown step's perimeter atoms, measures, breakdown, period, condition."""
    from app.agents.consulta.v4.qpl.catalog import load_catalog
    from app.agents.consulta.v4.qpl.describe import axis_text, measure_text
    from app.agents.consulta.v4.state.model import shown_step

    cat = load_catalog()
    s = shown_step(query)
    out: list[dict] = []
    if s.sides is not None:
        from app.agents.consulta.v4.qpl.describe import perimeter_text

        for i, sp in enumerate(s.sides.perimeters):
            label = perimeter_text(sp, cat)
            out.append(item(f"side:{i}:{label}", label[:1].upper() + label[1:], "perimeter"))
    else:
        _perimeter_items(s.perimeter, out, cat)
    for m in s.measures:
        out.append({**item(f"measure:{measure_text(m)}", measure_text(m), "measure"), "dim": "measure"})
    for a in s.group_by:
        out.append(
            {
                **item(f"group_by:{a.kind}:{a.name}", f"por {axis_text(a, cat)}", "group_by", True),
                "dim": "group_by",
            }
        )
    if s.time.period != "loaded":
        out.append(
            {**item(f"period:{s.time.period}", s.time.asked or s.time.period, "period"), "dim": "period"}
        )
    if s.condition is not None:
        ms = ", ".join(dict.fromkeys(_cond_measures(s.condition)))
        out.append(
            {
                **item("condition", f"Condición sobre {ms}" if ms else "Condición", "condition"),
                "dim": "condition",
            }
        )
    return out


def _v3_focus_query(state_json: Any, *, only_new: bool = False) -> tuple[Any, int | None]:
    """(query, turn_seq of its focus) of a state payload, or (None, None) when there is no data focus."""
    from app.agents.consulta.v4.state.model import ConversationState

    st = ConversationState.from_json(state_json) if state_json else None
    if st is None or st.focus is None or st.focus.kind != "data":
        return None, None
    if only_new and st.focus.turn_seq != st.turn_seq:
        return (
            None,
            None,
        )  # the turn did not move the data focus (meta, clarification, refusal): nothing to compare
    return st.focus.query, st.focus.turn_seq


def _is_format_only(plan_json: Any, prev_q: Any) -> bool:
    """A patch whose only op sets the output the previous answer already had («Ahora en tabla», «resúmelo»): the same
    answer, presented (ADR-0043, `state/patches.py::_r_format`)."""
    plan = (plan_json or {}).get("plan") or {}
    ops = plan.get("ops") or []
    if plan.get("type") != "patch" or len(ops) != 1 or ops[0].get("op") != "set_output" or prev_q is None:
        return False
    from app.agents.consulta.v4.state.model import shown_step

    return ops[0].get("output") == shown_step(prev_q).output


def v3_context_used(
    prev_state: dict | None, new_state: dict | None, plan_json: dict | None, question: str, *,
    dropped_by_user: list[dict] | None = None, reset: bool = False, note: str | None = None,
) -> dict[str, Any] | None:  # fmt: skip
    """Compares the focus before the turn (`prev_state`, as stored, before any drop / reset) with the one after it.

    A directive that was applied is ALWAYS reported (`dropped` / `note`), even if the turn then failed: never silent."""
    try:
        prev_q, prev_seq = _v3_focus_query(prev_state)
        prev = v3_items(prev_q) if prev_q is not None else []
        new_q, _ = _v3_focus_query(new_state, only_new=True)
        new = v3_items(new_q) if new_q is not None else None
        user_dropped = list(dropped_by_user or [])
        if reset:
            return _out(
                [],
                [],
                _clean([i for i in prev if i["kind"] in _DROPPABLE_KINDS]),
                fresh=True,
                from_turn=None,
                note=note or NOTE_RESET,
            )
        if new is None or not prev:
            if user_dropped or note:
                return _out([], [], _clean(user_dropped), fresh=not prev, from_turn=None, note=note)
            return None
        kind = ((plan_json or {}).get("plan") or {}).get("type")
        if _is_format_only(plan_json, prev_q) and not user_dropped and not note:
            return None  # ADR-0043: a presentation-only follow-up decides nothing about context: no inherited banner
        inherited, changed, dropped = _diff(prev, new, question, follow_up=kind == "patch")
        seen = {d["key"] for d in dropped}
        dropped += [d for d in user_dropped if d["key"] not in seen]
        return _out(
            _clean(inherited),
            _clean(changed),
            _clean(dropped),
            fresh=not inherited and kind != "patch",
            from_turn=prev_seq,
            note=note,
        )
    except Exception:  # noqa: BLE001  (a display aid never breaks the answer, but it is never silent)
        log.warning("consulta: context_used (v3) not built", exc_info=True)
        return None


def _strip_perimeter(p: Any, keys: set[str]) -> Any:
    from app.agents.consulta.v4.qpl import schema as Q

    if isinstance(p, Q.PIntersect):
        args = [a for a in (_strip_perimeter(x, keys) for x in p.args) if a is not None]
        if not args:
            return None
        return args[0] if len(args) == 1 else p.model_copy(update={"args": tuple(args)})
    if isinstance(p, (Q.PFilter, Q.PSet, Q.PLens)):
        tmp: list[dict] = []
        _perimeter_items(p, tmp, None)
        return None if tmp and tmp[0]["key"] in keys else p
    return p


def v3_apply_drop(state_json: dict | None, keys: list[str]) -> tuple[dict | None, list[dict]]:
    """The state with the droppable items named by `keys` removed from its data focus, and the items actually removed.

    Unknown or non-droppable keys are ignored (logged): `drop` only ever removes what the answer showed as removable."""
    if not state_json or not keys:
        return state_json, []
    from app.agents.consulta.v4.qpl import schema as Q
    from app.agents.consulta.v4.qpl.canonical import canonical
    from app.agents.consulta.v4.state.model import ConversationState

    st = ConversationState.from_json(state_json)
    if st is None or st.focus is None or st.focus.kind != "data":
        return state_json, []
    removable = {i["key"]: i for i in v3_items(st.focus.query) if i["droppable"]}
    want = {k for k in keys if k in removable}
    for k in keys:
        if k not in removable:
            log.warning("consulta: drop key %r is not a removable item of the focus: ignored", k)
    if not want:
        return state_json, []
    steps = []
    for s in st.focus.query.steps:
        perim = _strip_perimeter(s.perimeter, want)
        gb = tuple(a for a in s.group_by if f"group_by:{a.kind}:{a.name}" not in want)
        steps.append(
            s.model_copy(update={"perimeter": perim if perim is not None else Q.PAll(), "group_by": gb})
        )
    q = canonical(st.focus.query.model_copy(update={"steps": tuple(steps)}))
    new = st.model_copy(update={"focus": st.focus.model_copy(update={"query": q})})
    return new.to_json(), _clean([removable[k] for k in keys if k in want])


def v3_reset_state(state_json: dict | None) -> dict | None:
    """A fresh state that keeps the load, the lens context and the turn counter: «empezar de cero» keeps the screen's lens."""
    from app.agents.consulta.v4.state.model import ConversationState

    st = ConversationState.from_json(state_json) if state_json else None
    if st is None:
        return None
    return (
        ConversationState.new(st.load_id, st.lens_context)
        .model_copy(update={"turn_seq": st.turn_seq})
        .to_json()
    )


# ---------------------------------------------------------------------------------------------------------- v2
def v2_items(plan: dict | None) -> list[dict]:
    """Context items of a v2 plan (`analysis.contracts.Plan` as a dict): perimeter, metrics, breakdown, period."""
    if not isinstance(plan, dict):
        return []
    out: list[dict] = []
    per = plan.get("perimeter") or {}
    if per.get("block"):
        out.append(
            {
                **item(f"perimeter:block={per['block']}", f"Bloque {per['block']}", "perimeter", True),
                "values": [str(per["block"])],
            }
        )
    for dim, val in sorted((per.get("filters") or {}).items()):
        vals = _values(val)
        if per.get("excludes_small") and dim == "Sub-CG" and len(vals) > 3:
            continue  # the explicit list of «every Sub-CG except small accounts» is shown as the exclusion below
        out.append(
            {
                **item(f"perimeter:{dim}={'|'.join(vals)}", f"{dim} = {' / '.join(vals)}", "perimeter", True),
                "dim": dim,
                "values": vals,
            }
        )
    if per.get("excludes_small"):
        out.append(
            {
                **item("perimeter:excludes_small", "Sin pequeñas cuentas", "perimeter"),
                "values": ["pequeñas cuentas"],
            }
        )
    for m in plan.get("metrics") or []:
        out.append({**item(f"measure:{m}", str(m), "measure"), "dim": "measure"})
    for g in plan.get("group_by") or []:
        out.append({**item(f"group_by:{g}", f"por {g}", "group_by", True), "dim": "group_by"})
    if plan.get("period") not in (None, "", "actual"):
        out.append({**item(f"period:{plan['period']}", str(plan["period"]), "period"), "dim": "period"})
    if plan.get("condition"):
        out.append(
            {
                **item("condition", f"Condición sobre {plan['condition'].get('metric')}", "condition"),
                "dim": "condition",
            }
        )
    return out


def v2_context_used(
    prev_plan: dict | None, plan: dict | None, question: str, *, dropped_by_user: list[dict] | None = None,
    reset: bool = False, note: str | None = None,
) -> dict[str, Any] | None:  # fmt: skip
    """Compares the previous turn's stored plan with the plan that ran. `follow_up_of` is the planner's own marker."""
    try:
        prev = v2_items(prev_plan)
        new = v2_items(plan)
        user_dropped = list(dropped_by_user or [])
        if reset:
            return _out(
                [],
                [],
                _clean([i for i in prev if i["kind"] in _DROPPABLE_KINDS]),
                fresh=True,
                from_turn=None,
                note=note or NOTE_RESET,
            )
        if not prev or not new:
            if user_dropped or note:
                return _out([], [], _clean(user_dropped), fresh=not prev, from_turn=None, note=note)
            return None
        follow_up = bool((plan or {}).get("follow_up_of"))
        inherited, changed, dropped = _diff(prev, new, question, follow_up=follow_up)
        seen = {d["key"] for d in dropped}
        dropped += [d for d in user_dropped if d["key"] not in seen]
        return _out(
            _clean(inherited),
            _clean(changed),
            _clean(dropped),
            fresh=not inherited and not follow_up,
            from_turn=None,
            note=note,
        )
    except Exception:  # noqa: BLE001
        log.warning("consulta: context_used (v2) not built", exc_info=True)
        return None


def v2_apply_drop(plan: dict | None, keys: list[str]) -> tuple[dict | None, list[dict]]:
    """The previous plan without the removable items named by `keys` (a filter dimension, a block, a breakdown), and those items."""
    if not isinstance(plan, dict) or not keys:
        return plan, []
    removable = {i["key"]: i for i in v2_items(plan) if i["droppable"]}
    want = [k for k in keys if k in removable]
    for k in keys:
        if k not in removable:
            log.warning("consulta: drop key %r is not a removable item of the previous plan: ignored", k)
    if not want:
        return plan, []
    new = {**plan, "perimeter": dict(plan.get("perimeter") or {})}
    per = new["perimeter"]
    per["filters"] = dict(per.get("filters") or {})
    for k in want:
        it = removable[k]
        if k.startswith("perimeter:block="):
            per["block"] = None
        elif k.startswith("perimeter:"):
            per["filters"].pop(it.get("dim") or "", None)
        elif k.startswith("group_by:"):
            new["group_by"] = [g for g in (new.get("group_by") or []) if f"group_by:{g}" != k] or None
    return new, _clean([removable[k] for k in want])
