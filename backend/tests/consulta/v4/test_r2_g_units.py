"""ISSUE-087 (round 2, P3): last year's k€ (Restated / Prior Year) printed next to k$ amounts without the «sin convertir»
note. The note is added by the answer builder, on every path; VC-02 is the net."""

from __future__ import annotations

from app.agents.consulta.v4.answer.doc import Fact, OutputDoc, Provenance, Sentence, build_answer_doc
from app.agents.consulta.v4.verify.checks import vc02
from tests.consulta.v4.verify._fakes import FOOTER, Env, codes
from tests.consulta.v4.verify._fakes import Fact as VFact

NOTE = "sin convertir"


def _fact(i: str, value: float, unit: str, display: str) -> Fact:
    return Fact(
        id=i, label="Sales", path="Sales", metric="Sales", value=value, unit=unit, display=display,
        provenance=Provenance(load_id="L1", request_hashes=("h",), term_signs=(1,), row_types=("MMB",), n_rows=1),
    )


def _od(*facts: Fact) -> OutputDoc:
    return OutputDoc(
        output="valor", headline=Sentence(template="valor.headline", slots={"F_valor": facts[0].id}),
        facts=tuple(facts), perimeter_text="todo el cierre",
    )


def test_builder_adds_the_note_when_k_eur_sits_next_to_k_usd():
    od = _od(_fact("F1", 1561.41, "k$", "1.561,41 k$"), _fact("F2", -1786.79, "k€", "−1.786,79 k€"))
    doc = build_answer_doc(od).doc
    assert any(NOTE in c for c in doc.caveats)


def test_builder_does_not_repeat_a_note_the_patch_already_made():
    od = _od(_fact("F1", 1561.41, "k$", "1.561,41 k$"), _fact("F2", -1786.79, "k€", "−1.786,79 k€"))
    already = "El año pasado solo existe en k€ (Restated frente a Prior Year): lo muestro en su unidad, sin convertir."
    doc = build_answer_doc(od, assumptions=(already,)).doc
    assert not any(NOTE in c for c in doc.caveats)


def test_builder_adds_no_note_without_mixing():
    assert not any(NOTE in c for c in build_answer_doc(_od(_fact("F1", 1.0, "k$", "1,00 k$"))).doc.caveats)
    assert not any(NOTE in c for c in build_answer_doc(_od(_fact("F2", 1.0, "k€", "1,00 k€"))).doc.caveats)


def _mixed(md_tail: str) -> Env:
    facts = (
        VFact("f1", "Sales", "Sales", 1561.41, "k$", "1.561,41 k$"),
        VFact("f2", "Sales LY", "Sales B/(W) LFY", -1786.79, "k€", "−1.786,79 k€"),
    )
    return Env(facts=facts, answer_md=f"Sales **1.561,41 k$**; frente al año pasado **−1.786,79 k€**.{md_tail}\n\n{FOOTER}")


def test_vc02_rejects_k_eur_next_to_k_usd_without_the_note():
    assert "k_eur_without_note" in codes(vc02(_mixed("").input()), "VC-02")


def test_vc02_accepts_it_with_the_note():
    tail = "\n\nEl año pasado solo existe en k€: lo muestro en su unidad, sin convertir."
    assert "k_eur_without_note" not in codes(vc02(_mixed(tail).input()), "VC-02")


# ---------------------------------------------------------------- real close
import shutil  # noqa: E402

import pytest  # noqa: E402

from tests.consulta.v4.e2e_support import ask, make_engine, q1, s  # noqa: E402


@pytest.mark.data
def test_lfy_next_to_k_usd_carries_the_note_on_the_real_close(real_tools):
    from app.paths import REPORTS_DIR
    from tests.consulta.v4.e2e_support import data_access

    d = data_access(real_tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPORTS_DIR / "reconciliation.json", d.state.reports_dir / "reconciliation.json")
    eng = make_engine(d)
    lfy = {"base": "lfy", "form": "abs"}
    plan = q1(s(measures=[{"key": "Sales"}, {"key": "Sales", "vs": lfy}, {"key": "Revenue"}, {"key": "Revenue", "vs": lfy}]))
    r = ask(eng, "Sales y Revenue y comparado con el año pasado", plan)
    assert r.meta["outcome"].startswith("verified"), r.answer_md
    assert "k€" in r.answer_md and "k$" in r.answer_md
    assert "sin convertir" in r.answer_md
