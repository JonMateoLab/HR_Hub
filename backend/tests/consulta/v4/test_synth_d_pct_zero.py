"""Decisión del controller 2026-11-04 (ISSUE-076): a sign condition (`< 0` / `> 0`) over a PERCENTAGE or pp measure follows what is
displayed too: a deviation that shows «0,00 %» is zero, not negative / positive, and the answer says how many were left out
(same note as the amounts). One helper gives the display precision of each unit (`display_precision.zero_band`)."""

from __future__ import annotations

import pathlib
import tempfile
from functools import lru_cache

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend
from app.agents.consulta.v4.pipeline import V3Engine
from app.agents.consulta.v4.translate.backends import ReplayTranslator
from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_PCT, ask, mention, q1, s
from tests.consulta.v4.test_synth_a_sign_zero import _row
from tests.consulta.v4.test_wpi_list_ops_e2e import follow

OK = ("verified", "verified_with_assumption")
DUST, NEG, POS = "PCT-DUST", "PCT-NEG", "PCT-POS"


def test_zero_band_is_the_display_precision_of_each_unit():
    from app.analysis.display_precision import zero_band

    assert zero_band("k$") == zero_band("k€") == 0.005
    assert zero_band("ratio") == zero_band("pp") == 0.00005  # 2 decimals of a % / pp: the ratio x 100
    assert zero_band("ratio", "x") == 0.005  # a multiple is shown unscaled
    assert zero_band("ratio", "pb") == pytest.approx(0.0000005)  # basis points


@lru_cache(maxsize=1)
def _repo():
    from app.ingest.pipeline import build_load
    from app.repo.parquet import ParquetRepository
    from tests.api.conftest import synthetic_book1_rows
    from tests.synthetic import make_raw_book1

    rows = [*synthetic_book1_rows(), _row(DUST, 999_980.0, 1_000_000.0), _row(NEG, 400_000.0, 1_000_000.0),
            _row(POS, 1_500_000.0, 1_000_000.0)]  # fmt: skip
    repo = ParquetRepository(pathlib.Path(tempfile.mkdtemp(prefix="v4pctzero")))
    repo.save_load(build_load(make_raw_book1(rows), "ef" * 32, "synthetic-pct-zero.xlsx"))
    return repo


@pytest.fixture()
def listed(tmp_path):
    from app.agents.consulta.session import SessionRecorder
    from app.agents.consulta.tools import ConsultaTools
    from app.api.state import AppState

    state = AppState(repo=_repo(), auto_book1=None, reports_dir=tmp_path / "reports", tracking_db=tmp_path / "t.sqlite",
                     conversations_db=tmp_path / "c.sqlite")  # fmt: skip
    rec = SessionRecorder(session_file=tmp_path / "s.jsonl", question_id="q-pz", log_path=tmp_path / "log.jsonl")
    eng = V3Engine(EngineDataAccess(ConsultaTools(state, rec)), ReplayTranslator(None), CacheStore(MemoryBackend()), None)
    r = ask(eng, "Revenue de Life Sciences frente al plan en % por cliente", q1(s(
        "ranking", measures=[REV, REV_PLAN_PCT], group_by=[{"kind": "dim", "name": CLIENT}],
        perimeter=mention("m2"), order={"by": REV_PLAN_PCT, "dir": "asc"},
    )))  # fmt: skip
    assert r.meta["outcome"] in OK and DUST in r.answer_md, r.answer_md
    return eng, r


def test_a_count_of_negatives_over_a_percentage_leaves_out_the_client_that_shows_zero(listed):
    r = follow(listed, "¿cuántos están en negativo?")
    assert "1 cliente en 0,00 no cuenta" in r.answer_md, r.answer_md
    assert "3 de 5" in r.answer_md, r.answer_md  # the two synthetic clients under plan + PCT-NEG; DUST and POS out


def test_a_count_of_positives_does_not_count_it_either(listed):
    r = follow(listed, "¿cuántos están en positivo?")
    assert "1 cliente en 0,00 no cuenta" in r.answer_md and "1 de 5" in r.answer_md, r.answer_md
