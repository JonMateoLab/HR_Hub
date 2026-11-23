"""The demo generator (scripts/make_synthetic_book1.py) writes a Book1 the ingest accepts, with the demo story.

SYNTHETIC: no confidential file is read. Small variant (scale 0.2) keeps it fast.

TRACE: demo-video v2-panel; knowledge/reference/ref-synthetic-demo-data.md
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.ingest.loader import read_book1
from app.ingest.pipeline import build_load, sha256_file
from app.ingest.schema import load_schema

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "make_synthetic_book1.py"


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location("make_synthetic_book1", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def book(gen, tmp_path_factory):
    out = tmp_path_factory.mktemp("synth") / "Book1.xlsx"
    assert gen.main(["--out", str(out), "--scale", "0.2"]) == 0
    return out


def test_passes_ingest_schema_checks(book):
    load = build_load(read_book1(book), sha256_file(book), book.name)
    assert load.manifest["columns"] == 95
    assert set(load.manifest["rows_by_source"]) == {"MMB", "EAC", "Missing Revenues"}
    assert load.manifest["period"] == {"quarter": "Q1", "month": "Sep"}


def test_deterministic(gen):
    a, b = gen.build(seed=3, scale=0.15), gen.build(seed=3, scale=0.15)
    assert a.equals(b)


def test_story_numbers(gen):
    df = gen.build(scale=0.2)
    mmb = df[df["B"] == "MMB"]
    assert mmb["Revenue B/(W) Plan"].sum() < 0  # below plan overall
    small = mmb[mmb["Sub-CG"].astype(str) == "0"]
    assert small["Revenue B/(W) Plan"].sum() < 0  # plan sitting in small accounts
    perf = mmb["Revenue B/(W) Plan"].sum() - small["Revenue B/(W) Plan"].sum()
    assert perf < 0
    b2b = mmb.groupby(mmb["Sub-CG"].astype(str))[["Sales", "Revenue"]].sum()
    ratio = b2b["Sales"] / b2b["Revenue"]
    assert ratio.between(0.25, 1.3).all()  # a plain ratio, never a percentage
    assert (df[df["B"] == "Missing Revenues"]["Missing Revenues"] > 0).all()


def test_bw_identity_and_units(gen):
    df = gen.build(scale=0.2)
    m = df[df["B"] == "MMB"]
    assert ((m["Revenue"] - m["Revenue Plan"] - m["Revenue B/(W) Plan"]).abs() < 0.002).all()
    assert ((m["Sales"] - m["Sales Plan"] - m["Sales B/(W) Plan"]).abs() < 0.002).all()
    # k€ columns are k$ / fixed rate: Restated is the k$ figure divided by FX
    assert ((m["Revenue"] / gen.FX - m["Revenue Restated"]).abs() < 0.002).all()


def test_only_invented_names_and_marked_ids(gen):
    df = gen.build(scale=0.3)
    text = " ".join(df["Master Client Level 1 Name"].dropna().astype(str).unique()).lower()
    assert not [d for d in gen.DENY if d in text]
    assert df["Master Client Level 1#"].astype(str).str.startswith("SYN-").all()
    assert set(df.columns) == set(load_schema().names)
