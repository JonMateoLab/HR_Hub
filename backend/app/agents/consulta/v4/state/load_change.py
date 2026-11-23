"""A load change in the middle of a conversation (design §6.6).

The state holds PLANS, not results (the focus is a `Query`), so a new load needs no migration: the focus is re-executed
on the load in force. What cannot survive is anything that points at ROWS shown under the old load: a reference such as
«el segundo» would mean a row the user can no longer see. Those rows stay in `state.results` stamped with their
`load_id`, so QV-18 and `patch.resolve_ref` reject them with the load-change message, and the next data turn drops them.
Figures are never mixed between loads: nothing computed under one load is ever shown as if from the other.

The user is always told: «La carga ha cambiado (Sep → Oct); repito con la carga actual».

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §6.6; QV-18; ADR-0038
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.agents.consulta.v4.state.model import ConversationState


@dataclass(frozen=True)
class LoadChange:
    old: str
    new: str
    note_es: str  # what the answer says first
    stale_results: int  # shown results whose rows can no longer be referenced
    rerun_focus: bool  # there is a data focus to re-execute on the new load


def detect(
    state: ConversationState | None, current_load_id: str, labels: Mapping[str, str] | None = None
) -> LoadChange | None:
    """None when there is no state or the load is the same; else what changed. `labels` maps load ids to what the user
    knows them by («Sep», «Oct»); an id without a label is shown as it is."""
    if state is None or state.load_id == current_load_id:
        return None
    lab = labels or {}
    old, new = lab.get(state.load_id, state.load_id), lab.get(current_load_id, current_load_id)
    return LoadChange(
        old=state.load_id,
        new=current_load_id,
        note_es=f"La carga ha cambiado ({old} → {new}); repito con la carga actual.",
        stale_results=sum(1 for r in state.results if r.load_id != current_load_id),
        rerun_focus=state.focus is not None,
    )


def rebase(state: ConversationState, current_load_id: str) -> ConversationState:
    """The same conversation on the new load: plans (focus, stack, meta focus, pending options) are kept, `load_id` moves.
    Stale shown results are kept on purpose (see module docstring); they are dropped by the next data turn."""
    return state if state.load_id == current_load_id else state.with_load(current_load_id)
