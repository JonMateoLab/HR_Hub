"""H1 D1/D4/D5: undefined stays undefined in the executor; code bugs are not plan faults."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.compile.errors import ExecError
from app.agents.consulta.v4.execute.postops import Params, make_cell
from tests.consulta.v4.exec_support import query, run, step, synthetic_repo

REPO = synthetic_repo()
REV = {"key": "Revenue"}


class Wrap:
    """The synthetic repository with its rows altered by `fn(rows)`."""

    def __init__(self, fn=None, boom=None):
        self.fn, self.boom = fn, boom

    def current_load_id(self):
        return REPO.current_load_id()

    def aggregate(self, req):
        if self.boom:
            raise self.boom
        rows = [dict(r) for r in REPO.aggregate(req)]
        return self.fn(rows) if self.fn else rows


def _drop(col):
    return lambda rows: [{k: v for k, v in r.items() if k != col} for r in rows]


def test_missing_column_is_an_ex02_not_a_zero():
    with pytest.raises(ExecError) as e:
        run(Wrap(_drop("Revenue")), query(step(measures=[REV])))
    assert e.value.code == "EX-02" and "Revenue" in e.value.message


def test_missing_row_count_is_an_ex02():
    with pytest.raises(ExecError) as e:
        run(Wrap(_drop("_n_rows")), query(step(measures=[REV])))
    assert e.value.code == "EX-02"


def test_all_none_group_is_an_undefined_cell():
    def nones(rows):
        for r in rows:
            r["Revenue"] = None
        return rows

    _, res = run(Wrap(nones), query(step(measures=[REV])))
    c = res.result("s1").total["Revenue"]
    assert c.value is None and c.ns and "Revenue" in (c.reason or "")


def test_a_key_error_in_the_repository_is_a_bug_not_an_ex02():
    with pytest.raises(KeyError):
        run(Wrap(boom=KeyError("bug")), query(step(measures=[REV])))


def test_repository_error_stays_ex02():
    from app.repo.parquet import RepositoryError

    with pytest.raises(ExecError) as e:
        run(Wrap(boom=RepositoryError("no load")), query(step(measures=[REV])))
    assert e.value.code == "EX-02"


def test_unknown_column_unit_raises_and_gilc_with_missing_py_is_undefined():
    from app.agents.consulta.v4.execute import postops

    with pytest.raises(ValueError):
        postops._unit_of("Not A Column")
    p = Params(50.0, 1.0, 50.0)

    class M:  # only what make_cell reads
        gilc_py = "Revenue Prior Year"
        leaves = ("Revenue Restated", "Revenue Prior Year")
        spec = None

    c = make_cell(M(), 0.1, False, {"Revenue Restated": 10.0}, p)
    assert c.ns and "PY" in c.reason and "0,00" not in c.reason
    c2 = make_cell(M(), 0.1, False, {"Revenue Prior Year": None}, p)
    assert c2.ns and "no definida" in c2.reason
