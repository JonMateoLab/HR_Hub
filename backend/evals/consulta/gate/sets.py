"""One adapter per evaluation set: how to enumerate its turns and how to grade a run with the set's OWN grader.

The graders of qset2 / qset3 / cset live in `evals-local/` (gitignored, hyphenated: not importable), so they are loaded by path
with importlib. Nothing here reimplements a grader: an adapter only translates the gate's turn record into what the
grader expects and the grader's verdict into `Graded`.

Sealed sets (qset2-holdout, qset3, cset-holdout) never copy question text or per-item detail into a Graded: the hold-out is spent once
(design 18 §10.1) and its text must not reach reports or logs.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from evals.consulta.gate.common import EVALS_LOCAL, Graded, is_transport_fault

SET_NAMES = ("golden", "bank", "qset2-design", "qset2-holdout", "qset3", "cset-design", "cset-holdout", "qset4")
SEALED = {"qset2-holdout", "qset3", "cset-holdout", "qset4"}
BUNDLES = {
    "ci": ("golden",),
    "nightly": ("golden", "bank", "qset2-design", "cset-design"),
    "promotion": ("golden", "bank", "qset2-holdout", "qset3"),  # qset2-holdout and qset3 SPENT 2026-11-04 (controller)
    "promotion2": ("golden", "bank", "qset4"),  # fresh sealed hold-out, 2026-11-05
    "all": SET_NAMES,
}
DECLINE_BEHAVIOURS = {"honest-no", "refuse", "clarify"}


@dataclass
class TurnSpec:
    id: str
    turn: int
    question: str
    graded: bool = True  # False = a history turn replayed only to give the follow-up its context


@dataclass
class Unit:
    """A sequence of turns run with carried history (a conversation, or a single question)."""

    uid: str
    turns: list[TurnSpec]
    static_history: list[tuple[Any, ...]] = field(default_factory=list)  # golden follow-ups ship their own


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def load_module(path: Path, name: str) -> ModuleType:
    """Imports a grader living outside the package tree (evals-local) by file path."""
    if not path.exists():
        raise FileNotFoundError(f"{name}: {path} not found (evals-local must sit next to the repo root)")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class EvalSet:
    name = ""
    sealed = False

    def source_files(
        self,
    ) -> list[Path]:  # pragma: no cover - interface (hashed into the manifest, never read for text)
        return []

    def grader_files(self) -> list[Path]:  # pragma: no cover - interface
        return []

    def grader_module(self) -> ModuleType | None:  # pragma: no cover - interface
        """The grader module (loaded on demand), so the manifest can read its GRADER_VERSION."""
        return None

    def units(self) -> list[Unit]:  # pragma: no cover - interface
        raise NotImplementedError

    def grade_turn(self, spec: TurnSpec, rec: dict[str, Any]) -> Graded:  # pragma: no cover - interface
        raise NotImplementedError

    # --- shared ---------------------------------------------------------------------------------------------
    def n_turns(self) -> int:
        return sum(1 for u in self.units() for t in u.turns if t.graded)

    def grade_run(self, records: dict[tuple[str, int], dict[str, Any]], run: int) -> list[Graded]:
        """Grades every graded turn of the set for one run; a turn with no record yet is skipped (run in progress)."""
        out: list[Graded] = []
        for u in self.units():
            history_fault: tuple[int, Graded] | None = None  # the first history turn of the unit that crashed (gate h4.2)
            for t in u.turns:
                rec = records.get((t.id, t.turn))
                if not t.graded and rec is not None and history_fault is None and rec.get("error"):
                    history_fault = (t.turn, _infra(t, rec))  # type: ignore[assignment]
                if not t.graded or rec is None:
                    continue
                g = self.grade_turn(t, rec)
                if history_fault is not None and g.verdict not in ("INFRA", "ENGINE-FAIL"):
                    # a follow-up asked after its context crashed is not a turn the engine could answer: it stays in the denominators
                    # as a failure (INFRA for a transport fault), it is not a wrong answer the engine gave
                    n, hf = history_fault
                    g.verdict, g.passed = hf.verdict, False
                    g.detail = f"history turn {n} failed: {hf.detail}"
                g.run = run
                g.latency_s = rec.get("latency_s")
                g.cost_usd = rec.get("cost_usd")
                g.plan_hash = rec.get("plan_hash")
                g.answer_hash = rec.get("answer_hash")
                g.outcome = rec.get("outcome")
                g.verified = bool(rec.get("verified"))
                meta = rec.get("meta") or {}
                g.has_plan = bool(rec.get("plan") or meta.get("plan_json") or meta.get("plan"))
                g.non_answer = bool(meta.get("non_answer"))
                g.cache_served = (rec.get("cache") or {}).get("served")
                hidden = meta.get("hidden_answer_md")
                if hidden and g.verifier_rejection:  # grade what the verifier hid as if it had passed (DS F6)
                    g.hidden_verdict = self.grade_turn(
                        t, {**rec, "answer_md": hidden, "verified": True, "meta": {}}
                    ).verdict
                if self.sealed:
                    g.question = g.detail = None
                out.append(g)
        return out


def _infra(spec: TurnSpec, rec: dict[str, Any], **kw: Any) -> Graded | None:
    """INFRA only for transport faults (CLI missing, network). Any other engine error (exception, timeout) is an ENGINE-FAIL:
    it stays in every denominator, so a system that crashes or times out on hard questions cannot improve its score (DS F9).
    Old records flagged `infra` for every exception are re-classified here from the error text."""
    err = rec.get("error")
    if err and not is_transport_fault(err):
        return Graded(spec.id, spec.turn, 0, "ENGINE-FAIL", False, detail=str(err)[:120], **kw)
    if err or rec.get("infra"):
        return Graded(spec.id, spec.turn, 0, "INFRA", False, detail=str(err)[:120], **kw)
    return None


# ---------------------------------------------------------------------------------------------- qset2
class Qset2(EvalSet):
    """qset2 split in two halves by `split_design.txt` / `split_holdout.txt` (stratified, conversations whole)."""

    prefix = "qset2"  # set name prefix, folder under evals-local and item/grader file stem

    def __init__(self, half: str, root: Path | None = None):
        assert half in ("design", "holdout")
        self.half = half
        self.name = f"{self.prefix}-{half}"
        self.sealed = half == "holdout"
        self.root = (root or EVALS_LOCAL) / self.prefix
        self._items: list[dict[str, Any]] | None = None
        self._grader: ModuleType | None = None

    @property
    def grader(self) -> ModuleType:
        if self._grader is None:
            self._grader = load_module(self.root / f"grade_{self.prefix}.py", f"gate_grade_{self.prefix}")
        return self._grader

    def grader_module(self) -> ModuleType:
        return self.grader

    def source_files(self) -> list[Path]:
        return [self.root / f"{self.prefix}.jsonl", self.root / f"split_{self.half}.txt"]

    def categories(self, item: dict[str, Any], turn: dict[str, Any]) -> list[str]:
        return [item["category"]]

    def hint(self, spec_id: str, turn: int) -> str:
        """The expectation, for the human labeller's sheet (what the oracle says the answer must contain)."""
        item = next(i for i in self.items if i["id"] == spec_id)
        t = item["turns"][turn]
        figs = "; ".join(f"{f['label']} = {f['value']} {f['unit']}" for f in t.get("figures", []))
        ents = ", ".join(e["name"] for e in t.get("entities", []))
        return (
            f"expected behaviour: {t.get('behavior', 'answer')}"
            + (f" | figures: {figs}" if figs else "")
            + (f" | entities: {ents}" if ents else "")
        )

    def grader_files(self) -> list[Path]:
        return [self.root / f"grade_{self.prefix}.py"]

    @property
    def items(self) -> list[dict[str, Any]]:
        if self._items is None:
            ids = {
                ln.strip()
                for ln in (self.root / f"split_{self.half}.txt").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            }
            self._items = [i for i in load_jsonl(self.root / f"{self.prefix}.jsonl") if i["id"] in ids]
        return self._items

    def units(self) -> list[Unit]:
        return [
            Unit(i["id"], [TurnSpec(i["id"], k, t["q"]) for k, t in enumerate(i["turns"])])
            for i in self.items
        ]

    def grade_turn(self, spec: TurnSpec, rec: dict[str, Any]) -> Graded:
        item = next(i for i in self.items if i["id"] == spec.id)
        turn = item["turns"][spec.turn]
        exp = turn.get("behavior", "answer")
        kw: dict[str, Any] = dict(
            expected=exp,
            answerable=exp == "answer",
            conv=item["id"] if item["kind"] == "conv" else None,
            categories=self.categories(item, turn),
        )
        if (g := _infra(spec, rec, **kw)) is not None:
            return g
        v, ev = self.grader.verdict(turn, rec)
        if ev.get("engine_fault"):  # e.g. an empty answer with no error
            return Graded(spec.id, spec.turn, 0, "ENGINE-FAIL", False, detail=str(ev.get("why"))[:120], **kw)
        # decline-expected turns: did the answer carry a figure nobody asked for (the veto of the H4 grader)
        invented = (
            (1 if ev.get("invented") else 0) if exp in ("honest-no", "refuse") and "invented" in ev else None
        )
        detail = (
            None if self.sealed else json.dumps({k: ev.get(k) for k in ("violations", "why") if ev.get(k)})
        )
        return Graded(
            spec.id,
            spec.turn,
            0,
            v,
            bool(self.grader.is_pass(turn, v)),
            question=None if self.sealed else spec.question,
            detail=detail,
            invented_figures=invented,
            **kw,
        )


# ---------------------------------------------------------------------------------------------- cset
class Cset(Qset2):
    """cset: the conversational set (follow-up turns, ~70 conversations), same item format and same grader semantics as
    qset2 (its `grade_cset.py` loads grade_qset2.py by path). Split by `split_design.txt` / `split_holdout.txt`
    (stratified by follow-up type, conversations whole). Each graded turn carries its follow-up type(s) as categories,
    so the reports break the pass rate down per type (sibling, metric, drill, reset, ...); the sealed half still
    never copies question text or detail."""

    prefix = "cset"

    def categories(self, item: dict[str, Any], turn: dict[str, Any]) -> list[str]:
        return list(turn.get("tags") or []) or [item["category"]]

    def grader_files(self) -> list[Path]:
        return [
            self.root / "grade_cset.py",
            self.root.parent / "qset2" / "grade_qset2.py",
        ]  # the wrapper and the grader it loads


# ---------------------------------------------------------------------------------------------- qset3
class Qset4(Qset2):
    """qset4: fresh sealed hold-out for the promotion2 gate (built 2026-11-05 after qset2-holdout / qset3 were spent).
    One block (all ids in split_holdout.txt), qset2 item format and grader semantics (grade_qset4.py, version qset4-1).
    Sealed: no question text or grader detail ever reaches a Graded or a report."""

    prefix = "qset4"

    def __init__(self, root: Path | None = None):
        super().__init__("holdout", root)
        self.name = "qset4"
        self.sealed = True


class Qset3(EvalSet):
    name = "qset3"
    sealed = True

    def __init__(self, root: Path | None = None):
        self.root = (root or EVALS_LOCAL) / "qset3"
        self._items: list[dict[str, Any]] | None = None
        self._grader: ModuleType | None = None

    @property
    def grader(self) -> ModuleType:
        if self._grader is None:
            self._grader = load_module(self.root / "grade_qset3.py", "gate_grade_qset3")
        return self._grader

    def grader_module(self) -> ModuleType:
        return self.grader

    def source_files(self) -> list[Path]:
        return [self.root / "qset3.jsonl"]

    def hint(self, spec_id: str, turn: int) -> str:
        item = next(i for i in self.items if i["id"] == spec_id)
        e = item["expect"]
        figs = "; ".join(
            f"{f['label']} = {f['value']} {f['unit']}" for f in e["figures"] if not f.get("optional")
        )
        acc = ",".join(item.get("accept_behaviours", []))
        return (
            f"expected behaviour: {item['behaviour']}"
            + (f" (also ok: {acc})" if acc else "")
            + (f" | figures: {figs}" if figs else "")
        )

    def grader_files(self) -> list[Path]:
        return [self.root / "grade_qset3.py"]

    @property
    def items(self) -> list[dict[str, Any]]:
        if self._items is None:
            self._items = load_jsonl(self.root / "qset3.jsonl")
        return self._items

    def units(self) -> list[Unit]:
        convs: dict[str, list[dict[str, Any]]] = {}
        out: list[Unit] = []
        for it in self.items:
            if it.get("conv"):
                convs.setdefault(it["conv"], []).append(it)
            else:
                out.append(Unit(it["id"], [TurnSpec(it["id"], 0, it["question"])]))
        for c, its in convs.items():
            its.sort(key=lambda i: i["turn"])
            out.append(Unit(c, [TurnSpec(i["id"], 0, i["question"]) for i in its]))
        return out

    def grade_turn(self, spec: TurnSpec, rec: dict[str, Any]) -> Graded:
        item = next(i for i in self.items if i["id"] == spec.id)
        exp = item["behaviour"]
        accept = set(item.get("accept_behaviours", [])) | {exp}
        kw: dict[str, Any] = dict(
            expected=exp,
            answerable=exp == "answer",
            conv=item.get("conv"),
            categories=list(item.get("categories") or []),
        )
        if (g := _infra(spec, rec, **kw)) is not None:
            return g
        # the grader reads `run`/`infra`; our records carry the same fields
        res = self.grader.grade_turn(item, {**rec, "run": rec.get("run", 1)})
        if res.get("engine_fault"):
            return Graded(spec.id, spec.turn, 0, "ENGINE-FAIL", False, detail=str(res.get("why"))[:120], **kw)
        v = res["verdict"]
        passed = v == "CORRECT" or (v == "HONEST-NO" and bool(accept & DECLINE_BEHAVIOURS))
        invented = 1 if "figura no respaldada" in str(res.get("why") or "") else 0
        return Graded(spec.id, spec.turn, 0, v, passed, invented_figures=invented, **kw)


# ---------------------------------------------------------------------------------------------- bank
class Bank(EvalSet):
    name = "bank"

    def __init__(self) -> None:
        self._cases: list[dict[str, Any]] | None = None
        self._oracle: dict[str, Any] | None = None
        self._gmn: list[str] = []

    def _load(self, need_oracle: bool = False) -> None:
        if self._cases is None:
            import yaml

            from evals.consulta.bank.common import BANK_YAML

            bank = yaml.safe_load(BANK_YAML.read_text(encoding="utf-8"))
            self._cases = bank["cases"]
            self._gmn = (bank.get("defaults") or {}).get("must_not_global") or []
        if need_oracle and self._oracle is None:
            from evals.consulta.bank.common import ORACLE_JSON

            if not ORACLE_JSON.exists():
                raise FileNotFoundError(
                    f"{ORACLE_JSON} missing: run `PYTHONPATH=. uv run python evals/consulta/bank/oracle.py` first"
                )
            self._oracle = json.loads(ORACLE_JSON.read_text(encoding="utf-8"))

    def source_files(self) -> list[Path]:
        from evals.consulta.bank.common import BANK_YAML

        return [Path(BANK_YAML)]

    def grader_files(self) -> list[Path]:
        return [
            Path(__file__).resolve().parents[1] / "bank" / "grade.py",
            Path(__file__).resolve().parents[1] / "bank" / "common.py",  # the decline markers live here
        ]

    def grader_module(self) -> ModuleType:
        from evals.consulta.bank import grade

        return grade

    def units(self) -> list[Unit]:
        self._load()
        assert self._cases is not None
        out = []
        for c in self._cases:
            hist = list(c.get("history") or [])
            turns = [TurnSpec(c["id"], i, q, graded=False) for i, q in enumerate(hist)]
            turns.append(TurnSpec(c["id"], len(hist), c["question"]))
            out.append(Unit(c["id"], turns))
        return out

    def grade_turn(self, spec: TurnSpec, rec: dict[str, Any]) -> Graded:
        from evals.consulta.bank.grade import DECLINE_EXPECTED, grade_case

        self._load(need_oracle=True)
        assert self._cases is not None and self._oracle is not None
        case = next(c for c in self._cases if c["id"] == spec.id)
        behaviour = (case.get("spec") or {}).get("behaviour", "")
        declines = behaviour in DECLINE_EXPECTED
        kw: dict[str, Any] = dict(
            expected="honest-no" if declines else "answer",
            answerable=not declines,
            categories=[case["type"]],
            question=spec.question,
        )
        if (g := _infra(spec, rec, **kw)) is not None:
            return g
        row = {**rec, "latency": rec.get("latency_s")}
        r = grade_case(case, self._oracle.get(spec.id, {}), row, self._gmn)
        return Graded(
            spec.id, spec.turn, 0, r["grade"], bool(r["pass"]), false_rejection_hint=bool(r.get("false_rejection")),
            detail="; ".join(r.get("reasons") or [])[:200], **kw,
        )  # fmt: skip


# ---------------------------------------------------------------------------------------------- golden
class Golden(EvalSet):
    """Golden: the 35 cases of golden.py (10) + golden_new.py (25): expected figures are
    computed by the engine from the loaded close, so building the cases needs real data (`-m data`)."""

    name = "golden"

    def __init__(self) -> None:
        self._cases: list[Any] | None = None

    def source_files(self) -> list[Path]:
        d = Path(__file__).resolve().parents[1]
        return [d / "golden.py", d / "golden_new.py"]

    def grader_files(self) -> list[Path]:
        return [Path(__file__).resolve().parents[1] / "golden.py"]

    def grader_module(self) -> ModuleType:
        from evals.consulta import golden

        return golden

    @property
    def cases(self) -> list[Any]:
        if self._cases is None:
            from app.api.state import AppState
            from evals.consulta.golden import build_cases
            from evals.consulta.golden_new import build_new_cases

            state = AppState()
            state.ensure_loaded()
            self._cases = [*build_cases(state), *build_new_cases(state)]
        return self._cases

    def units(self) -> list[Unit]:
        """A follow-up case is a REAL conversation: its history questions are asked first (not graded), so v4 carries its own
        state from them (`_v3_state`), the way qset2/cset/bank conversations run. The old text-only `static_history` gave v4 no
        state: «¿y en Portugal?» was answered without the earlier perimeter (ho-s5, G-HISTORY)."""
        out = []
        for c in self.cases:
            gid = f"G{c.n:02d}"
            hist = [h[0] for h in (c.history or [])]
            turns = [TurnSpec(gid, i, q, graded=False) for i, q in enumerate(hist)]
            turns.append(TurnSpec(gid, len(hist), c.question))
            out.append(Unit(gid, turns))
        return out

    def grade_run(self, records: dict[tuple[str, int], dict[str, Any]], run: int) -> list[Graded]:
        """Records written before ho-s5 hold a follow-up's answer at turn 0 (it was a one-turn unit with a static history).
        They are read at the new graded turn so an old label can still be re-graded (offline; the answers carry no real state)."""
        recs = dict(records)
        for c in self.cases:
            gid, n_hist = f"G{c.n:02d}", len(c.history or [])
            if n_hist and (gid, n_hist) not in recs and (gid, 0) in recs:
                recs[(gid, n_hist)] = recs.pop((gid, 0))
        return super().grade_run(recs, run)

    def grade_turn(self, spec: TurnSpec, rec: dict[str, Any]) -> Graded:
        from types import SimpleNamespace

        from evals.consulta.golden import grade

        case = next(c for c in self.cases if f"G{c.n:02d}" == spec.id)
        kw: dict[str, Any] = dict(
            expected="honest-no" if case.no_source else case.behaviour,
            answerable=not case.no_source and case.behaviour == "answer",
            categories=[case.group],
            question=spec.question,
        )
        if (g := _infra(spec, rec, **kw)) is not None:
            return g
        res = SimpleNamespace(
            answer_md=rec.get("answer_md") or "", verified=bool(rec.get("verified")), error=None,
            meta=rec.get("meta") or {}, components=rec.get("components") or [],
        )  # fmt: skip
        r = grade(case, res)
        verdict = (
            "CORRECT" if r["pass"] else ("WRONG-VERIFIED" if res.verified else "UNVERIFIED")
        )  # a clarify that passed is CORRECT
        return Graded(spec.id, spec.turn, 0, verdict, bool(r["pass"]), detail=str(r.get("why"))[:200], **kw)


def source_files(es: EvalSet) -> list[Path]:
    return es.source_files()


def grader_files(es: EvalSet) -> list[Path]:
    return es.grader_files()


def select_units_for_determinism(
    units: list[Unit], ids: set[str] | None = None, limit: int = 0
) -> list[tuple[TurnSpec, list[tuple[Any, ...]]]]:
    """First graded turn of each unit (self-contained: no earlier answers needed), with its static history."""
    out = []
    for u in units:
        if ids and u.uid not in ids and not any(t.id in ids for t in u.turns):
            continue
        first = u.turns[0]
        if (
            first.graded
        ):  # bank cases with a replayed history are conversations: their follow-up is not self-contained
            out.append((first, list(u.static_history)))
    return out[:limit] if limit else out


def get_set(name: str, root: Path | None = None) -> EvalSet:
    if name == "golden":
        return Golden()
    if name == "bank":
        return Bank()
    if name == "qset2-design":
        return Qset2("design", root)
    if name == "qset2-holdout":
        return Qset2("holdout", root)
    if name == "qset3":
        return Qset3(root)
    if name == "cset-design":
        return Cset("design", root)
    if name == "cset-holdout":
        return Cset("holdout", root)
    if name == "qset4":
        return Qset4(root)
    raise ValueError(
        f"unknown set {name!r}; choose from {', '.join(SET_NAMES)} or a bundle {', '.join(BUNDLES)}"
    )


def expand_sets(arg: str) -> list[str]:
    names: list[str] = []
    for part in [p.strip() for p in arg.split(",") if p.strip()]:
        names.extend(BUNDLES.get(part, (part,)))
    seen: list[str] = []
    for n in names:
        if n not in SET_NAMES:
            raise ValueError(
                f"unknown set {n!r}; choose from {', '.join(SET_NAMES)} or a bundle {', '.join(BUNDLES)}"
            )
        if n not in seen:
            seen.append(n)
    return seen


__all__ = ["BUNDLES", "SEALED", "SET_NAMES", "EvalSet", "TurnSpec", "Unit", "expand_sets", "get_set"]
