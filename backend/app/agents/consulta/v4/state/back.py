"""«Volviendo a lo de antes» (design §6.4): going back to an earlier DATA topic.

`pop = k` takes `stack[-k]`, the k-th data focus before the current one (meta foci never count). The current focus goes
to the stack and the one taken leaves it, so saying it twice alternates between the last two topics, as people do.
The transition itself is `ConversationState.after_patch`; this module owns the phrase and the empty-stack answer.

v2 did this only for «¿y el <métrica>?» (`_back_to_topic`, qset M07.T3: the follow-up must apply to the last DATA answer,
not to the aside — a definition, a «sin fuente» — in between). In v3 any patch can follow the prefix, and meta asides
cannot interfere because they never enter the stack (§6.2).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §6.4; v2 followup._back_to_topic (qset M07.T3)
"""

from __future__ import annotations

import re

from app.agents.consulta.v4.qpl.schema import ClarifySpec, Patch, Query, SetMateriality, Step
from app.agents.consulta.v4.state.model import ConversationState, Focus, shown_step

# The words of the phrase. The reader (`resolve/`) builds its «back» cue from the SAME lists, so what it marks as a
# mention is exactly what `split_back` takes as the prefix.
BACK_VERBS = ("volviendo", "volvamos", "retomando", "retomemos", "regresando", "regresemos", "vuelve")
BACK_PREPS = ("a", "con")
BACK_TARGETS = ("lo de antes", "lo anterior", "el tema anterior", "la pregunta anterior")
BACK_RE = re.compile(
    r"^\s*¿?\s*(?:" + "|".join(BACK_VERBS) + r")\s+(?:(?:" + "|".join(BACK_PREPS) + r")\s+)?"
    r"(?:" + "|".join(t.replace(" ", r"\s+") for t in BACK_TARGETS) + r")\s*[,:;.]?\s*(?P<rest>.*)$",
    re.I | re.S,
)
NO_PREVIOUS_TOPIC = "No hay un tema anterior en esta conversación."


def split_back(text: str) -> tuple[int, str]:
    """(pop, the rest of the sentence): (1, «¿y el B2B?») for «volviendo a lo de antes, ¿y el B2B?»; (0, text) otherwise."""
    m = BACK_RE.match(text or "")
    return (1, m.group("rest").strip()) if m else (0, text)


def effective_pop(state: ConversationState, pop: int) -> int:
    """How many data foci back «lo de antes» really goes.

    Right after a meta aside (a definition, a «sin fuente», an alert list), «volviendo a lo de antes» returns FROM the
    aside to the data focus in force: that focus IS «lo de antes» (v2 qset M07.T3: «por cierto, ¿qué es el GILC?» then
    «volviendo a lo de antes, ¿y el Sales?» keeps the LS perimeter of the data answer). Otherwise the k-th data focus
    before the current one (§6.4)."""
    aside = state.meta_focus is not None and state.meta_focus.turn_seq == state.turn_seq
    return pop - 1 if pop > 0 and aside else pop


def previous_topic(state: ConversationState, pop: int = 1) -> Focus | None:
    """The data focus «lo de antes» points at, or None (empty stack: §6.4 asks instead of guessing)."""
    return state.focus_for(pop) if pop > 0 else state.focus


def no_previous_topic() -> Query:
    """§6.4: with nothing to go back to the result is `aclarar(output)`; the text of the answer is `NO_PREVIOUS_TOPIC`."""
    return Query(steps=(Step(id="s1", output="aclarar", clarify=ClarifySpec(slot="output")),))


def bare_back(base: Focus, pop: int = 1) -> Patch:
    """«volviendo a lo de antes» with nothing else: show that topic again, unchanged (a no-op patch that only moves the
    focus; the materiality it carries is the focus's own)."""
    return Patch(pop=pop, ops=(SetMateriality(materiality=shown_step(base.query).materiality),))
