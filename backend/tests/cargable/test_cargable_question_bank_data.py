"""The question bank on the REAL cuts: questions the user actually asked, and what the answer must be. Each figure is checked
against the view the portal already shows, so Consulta can never disagree with the pages. Skipped without the confidential sources.

A question that failed once is added here with the answer it should have given (that is how the answer stops failing)."""

from __future__ import annotations

import pytest

from app.cargable import ask, views


class FakeRepo:
    """Just what Consulta asks of a repository: every cut, the one before another, and an id to key caches by."""

    root = "question-bank"

    def __init__(self, loads):
        self.by_id = {ld.load_id: ld for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0])}

    def previous_load_id(self, load_id=None):
        ids = list(self.by_id)
        i = ids.index(load_id)
        return ids[i - 1] if i else None

    def get(self, load_id=None, as_of=None):
        return self.by_id[load_id]

    def get_previous(self, load_id=None):
        pid = self.previous_load_id(load_id)
        return self.by_id[pid] if pid else None

    def get_all(self):
        return list(self.by_id.values())

    def cuts(self):
        return [{"load_id": i, "as_of": ld.manifest["as_of"][0]} for i, ld in self.by_id.items()]


@pytest.fixture(scope="module")
def loads(real_cuts):
    from tests.cargable.conftest import stored

    return [stored(c) for c in real_cuts]


@pytest.fixture(scope="module")
def cur(loads):
    return next(ld for ld in loads if ld.manifest["as_of"][0] == "2026-11-15")


@pytest.fixture(scope="module")
def repo(loads):
    return FakeRepo(loads)


def ask_(q, cur, repo, period="PTD"):
    return ask.answer(q, cur, period, repo)


def tbl(a, i=0):
    return [c for c in a["components"] if c["type"] == "table"][i]


def by_label(t):
    return {r["label"]: {k: v["value"] for k, v in r["values"].items()} for r in t["rows"]}


# 1 ---------------------------------------------------------------------------------------------------------------
def test_where_are_the_problems_in_digital_core(cur, repo):
    a = ask_("¿Dónde tengo los problemas en Digital Core?", cur, repo)
    assert a["verified"] and "Digital Core" in a["understood"]
    t = tbl(a)
    assert t["rows"][0]["label"] == "AI and Data"  # the biggest money loss comes first
    kids = {c["label"]: c for c in views.tree(cur, "PTD", "Digital Core")["children"]}
    for label, vals in by_label(t).items():
        assert vals["Impact"] == pytest.approx(kids[label]["mon_var_kusd"]), label
        assert vals["Chargeability"] == pytest.approx(kids[label]["chg"]), label
    assert sum(v["FTE"] for v in by_label(t).values()) == pytest.approx(views.by_service(cur, "PTD")["rows"][0]["fte"], rel=0.01)
    assert "AI and Data (−8,9 pp" in a["answer_md"] and "Active alerts within Digital Core" in a["answer_md"]


# 2 ---------------------------------------------------------------------------------------------------------------
def test_where_are_the_problems_in_ai_and_data_of_digital_core(cur, repo):
    a = ask_("¿Dónde tengo los problemas de AI&Data de Digital Core?", cur, repo)
    assert "Digital Core > AI and Data" in a["understood"] and not a["clarify_options"]
    kids = {c["label"]: c for c in views.tree(cur, "PTD", "Digital Core > AI and Data")["children"]}
    got = by_label(tbl(a))
    assert {"Keepler", "Advanced AI"} <= set(got) and set(got) == set(kids)
    assert got["Keepler"]["Chargeability"] == pytest.approx(kids["Keepler"]["chg"])
    assert a["answer_md"].index("Keepler") < a["answer_md"].index("AI-ready Data")  # the worst money loss is named first


# 3 ---------------------------------------------------------------------------------------------------------------
def test_where_has_the_chargeable_of_finance_increased(cur, repo, loads):
    a = ask_("¿Dónde se ha incrementado el cargable de Finance?", cur, repo)
    prev = repo.get_previous(cur.load_id)
    assert prev.manifest["as_of"][0] == "2026-10-31" and "2026-10-31" in tbl(a)["title"]
    now = {c["label"]: c for c in views.tree(cur, "PTD", "Finance")["children"]}
    before = {c["label"]: c for c in views.tree(prev, "PTD", "Finance")["children"]}
    rows = by_label(tbl(a))
    assert rows  # Finance has units of 10+ FTE
    for label, vals in rows.items():
        assert vals["Change"] == pytest.approx((now[label]["chg"] - before[label]["chg"]) * 100), label
        assert vals["Previous cut"] == pytest.approx(before[label]["chg"]), label
    deltas = [v["Change"] for v in rows.values()]
    assert deltas == sorted(deltas, reverse=True)


# 4 ---------------------------------------------------------------------------------------------------------------
def test_the_chargeable_of_talent_by_job_family_group(cur, repo):
    a = ask_("¿Me puedes pasar el cargable de Talent por Job Family Group?", cur, repo)
    ref = {r["label"]: r for r in views.by_dimension(cur, "PTD", "job_family", "Talent")["rows"]}
    got = by_label(tbl(a))
    assert tbl(a)["title"] == "Talent by Job Family Group" and set(got) == set(ref)
    for label, vals in got.items():
        assert vals["FTE"] == pytest.approx(ref[label]["fte"]) and vals["Chargeability"] == pytest.approx(ref[label]["chg"]), label
    fte = [v["FTE"] for v in got.values()]
    assert fte == sorted(fte, reverse=True)


# 5 ---------------------------------------------------------------------------------------------------------------
def test_is_there_a_chargeable_problem_by_job_family_in_portugal(cur, repo):
    a = ask_("¿Tengo algún problema de cargable por Job Family Group en Portugal?", cur, repo)
    portugal = next(r for r in views.by_dimension(cur, "PTD", "country")["rows"] if r["label"] == "Portugal")
    got = by_label(tbl(a))
    assert sum(v["FTE"] for v in got.values()) == pytest.approx(portugal["fte"])  # the job families add up to Portugal
    assert a["answer_md"].startswith("Yes. ") and "Portugal" in a["answer_md"]
    below = [r["label"] for r in tbl(a)["rows"] if (r["values"]["vs target"]["value"] or 0) < 0 and r["values"]["FTE"]["value"] >= 10]
    assert below and all(label in a["answer_md"] for label in below[:3])  # it names where, not just «yes»


# 6 ---------------------------------------------------------------------------------------------------------------
def test_why_is_the_chargeable_of_hps_as_an_industry_so_low(cur, repo):
    a = ask_("¿Por qué está tan bajo el cargable de HPS como industria?", cur, repo)
    hps = next(r for r in views.by_dimension(cur, "PTD", "industry")["rows"] if r["label"] == "Health & Public Service")
    assert "Health & Public Service (industry)" in a["understood"] and not a["clarify_options"]
    assert f"{hps['chg'] * 100:.1f}".replace(".", ",") + " %" in a["answer_md"]
    first, second = tbl(a, 0), tbl(a, 1)
    assert sum(v["FTE"] for v in by_label(first).values()) == pytest.approx(hps["fte"], rel=0.001)
    assert second["columns"][1] == "Iberia" and len(second["rows"]) == 5  # the five non-chargeable categories against Iberia
    assert "Iberia is at" in a["answer_md"]


def test_hps_alone_asks_which_hps_and_each_answer_is_a_real_answer(cur, repo):
    a = ask_("¿Por qué está tan bajo el cargable de HPS?", cur, repo)
    assert a["outcome"] == "clarify" and len(a["clarify_options"]) == 2 and a["components"] == []
    for opt in a["clarify_options"]:
        b = ask_(opt["question"], cur, repo)
        assert b["outcome"] == "verified" and not b["clarify_options"], opt["label"]
    industry = next(o for o in a["clarify_options"] if o["label"].endswith("(industry)"))
    unit = next(o for o in a["clarify_options"] if o["label"].endswith("(organisation unit)"))
    assert "(industry)" in ask_(industry["question"], cur, repo)["understood"]
    assert "Industry and Enterprise > Health & Public Service" in ask_(unit["question"], cur, repo)["understood"]


# the older questions keep their answers --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("q", "title"),
    [
        ("¿Qué servicios van peor frente al objetivo?", "By service"),
        ("¿Y por país?", "By country"),
        ("¿Cómo ha evolucionado la chargeability por corte?", "Evolution by cut"),
    ],
)
def test_the_questions_that_already_worked_still_do(cur, repo, q, title):
    assert tbl(ask_(q, cur, repo))["title"] == title


# the same six questions in English and Portuguese: the same slice, the same rows --------------------------------------
SIX = [
    ("¿Dónde tengo los problemas en Digital Core?", "Where are the problems in Digital Core?", "Onde estão os problemas em Digital Core?"),
    ("¿Dónde tengo los problemas de AI&Data de Digital Core?", "Where are the problems in AI&Data of Digital Core?", "Onde estão os problemas de AI&Data de Digital Core?"),
    ("¿Dónde se ha incrementado el cargable de Finance?", "Where has the chargeability of Finance increased?", "Onde aumentou a chargeability de Finance?"),
    ("¿Me puedes pasar el cargable de Talent por Job Family Group?", "Can you give me the chargeability of Talent by Job Family Group?", "Podes dar-me a chargeability de Talent por Job Family Group?"),
    ("¿Tengo algún problema de cargable por Job Family Group en Portugal?", "Do I have any chargeability problem by Job Family Group in Portugal?", "Tenho algum problema de chargeability por Job Family Group em Portugal?"),
    ("¿Por qué está tan bajo el cargable de HPS como industria?", "Why is the chargeability of HPS as an industry so low?", "Porque está tão baixo o chargeability de HPS como indústria?"),
]


@pytest.mark.parametrize("trio", SIX, ids=[f"q{i + 1}" for i in range(len(SIX))])
def test_each_real_question_gets_the_same_answer_in_english_spanish_and_portuguese(cur, repo, trio):
    es, en, pt = (ask_(q, cur, repo) for q in trio)
    for a in (en, pt):
        assert a["outcome"] == es["outcome"] == "verified"
        assert a["answer_md"] == es["answer_md"]  # the answer is the same text whatever the language of the question
        assert [r["label"] for r in tbl(a)["rows"]] == [r["label"] for r in tbl(es)["rows"]]
