"""Golden G26 (root cause): «Dame los datos» names no measure, no perimeter and no output: CL-2 asks what the user wants. «datos» was
not among the words a vague question is made of, so the question counted as «content nobody read», went to the translator and
came back as the Revenue of the whole close under «Asumo Revenue». A request for «the data / the figures / the information» with no
subject is still a request with no subject; one that names a subject is answered."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s


@pytest.mark.parametrize(
    "text",
    [
        "Dame los datos",
        "Quiero ver los datos",
        "Pásame las cifras",
        "Dime la información",
        "enséñame los números",
        "dame todos los resultados",
    ],
)
def test_a_request_for_the_data_with_no_subject_asks_what_data(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text)
    assert not eng.translator.calls, r.answer_md
    assert r.meta["outcome"] == "clarify" and r.meta["path"] == "recognizer", (r.meta["outcome"], r.answer_md)
    assert "Por ejemplo" in r.answer_md or "Revenue" in r.answer_md, r.answer_md


def test_a_request_for_the_data_of_something_is_answered(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Dame los datos de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
