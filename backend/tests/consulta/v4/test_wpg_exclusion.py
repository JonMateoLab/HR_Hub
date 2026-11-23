"""WP-G item 3: «sin Not Assigned» / «sin pequeñas cuentas» on a client ranking is applied AND consumed."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.validate import MentionInfo
from app.agents.consulta.v4.verify.checks import vc03
from tests.consulta.v4.state.helpers import ranking_by_client
from tests.consulta.v4.verify._fakes import Env

CAT = load_catalog()


def _run(name):
    focus = ranking_by_client()
    patch = parse_turn_plan(
        {"type": "patch", "ops": [{"op": "exclude", "perimeter": {"op": "mention", "id": "m1"}}]}
    )
    from tests.consulta.v4.state.helpers import atom_of

    atoms = {"m1": atom_of(None, {"op": "set", "name": name}, f"set:{name}")}
    out = apply_patch(focus, patch, atoms=atoms, catalog=CAT)
    mentions = {"m1": MentionInfo("m1", "set", name, label=name)}
    ctx = ValidationContext(level="bound", focus=focus, mentions=mentions)
    return out, [f.code for f in vc03(Env(plan=out, ctx=ctx, patch=patch).input())]


def test_not_assigned_on_a_client_ranking_is_applied_and_its_mention_consumed():
    out, codes = _run("not_assigned")
    assert out.steps[0].materiality.exclude_not_assigned == "yes"
    assert codes == []


def test_small_accounts_on_a_client_ranking_is_applied_and_its_mention_consumed():
    out, codes = _run("small_accounts")
    assert out.steps[0].materiality.exclude_small_accounts == "yes"
    assert codes == []


def test_the_recogniser_reads_sin_not_assigned_over_a_client_ranking():
    from app.agents.consulta.v4.state.patches import recognize_followup
    from tests.consulta.v4.state.helpers import Bd, Mn, Rd, convo, q

    mention = Mn("m1", "set", "Not Assigned", (Rd("r1", Bd("set", name="not_assigned")),), "r1")
    st = convo(ranking_by_client())
    for text in ("¿y sin Not Assigned?", "sin Not Assigned", "¿Y sin el Not Assigned?"):
        r = recognize_followup(q(text, mention), st)
        assert r is not None and r.row == "exclude", text
