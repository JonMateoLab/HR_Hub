"""Verdict, outcome, the single retry and the honest fallback (design 18 §8.3, §8.4, §8.6).

Rules this module owns:
  - A hard failure NEVER shows figures: `failed` carries a `Fallback` whose text is built from fixed reasons and the
    plan description, with every fact display scrubbed (a wrong verified answer is the one failure we cannot afford).
  - ONE retry, and only for a plan fault (VC-03, VC-04, VC-10, or a `sin_fuente` the catalog does not prove). An
    execution/template fault (VC-01, 02, 05, 06, 07, 09, 13) is a bug: no retry, `bug=True`, to the fallback, and the
    nightly turns it into a bank case.
  - Annotations (VC-11, VC-12) never change the outcome: they only add caveats the render must append. The one
    exception is VC-15's note (D-2: a fresh question answered over a wider perimeter than the conversation's), which
    makes the passing outcome `verified_with_assumption`.

TRACE: design 18 §8.3, §8.4, §8.6; ADR-0038 (D-V3-9)
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.agents.consulta.v4.qpl import plan_hash as qpl_plan_hash
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.qpl.winner import lead_by_variation
from app.agents.consulta.v4.verify.checks import (
    Finding,
    VerifyInput,
    run_checks,
    status_by_check,
)
from app.agents.consulta.v4.verify.claims import claim_caveats

Outcome = Literal[
    "verified", "verified_with_assumption", "clarify", "honest_no", "refused", "failed", "unavailable"
]

PLAN_CHECKS = frozenset(
    {"VC-03", "VC-04", "VC-10", "VC-14", "VC-15", "VC-16", "VC-17"}
)  # §8.4: a re-translation can fix these
EXEC_CHECKS = frozenset(
    {"VC-01", "VC-02", "VC-05", "VC-06", "VC-07", "VC-09", "VC-13"}
)  # §8.4: a bug, no retry
# VC-08 is not classed in §8.4: a `sin_fuente` the catalog does not prove is the plan's fault (retry); a negation in
# the text is the template's (bug). Reported as an open point.
_PLAN_CODES_VC08 = frozenset({"sin_fuente_without_rule", "QV-22"})

# Fixed, figure-free reason per check: what the user reads in the fallback (§8.6 «motivo legible del VC que falló»).
REASONS: dict[str, str] = {
    "VC-01": "una cifra de la respuesta no tenía un dato del motor que la respaldara",
    "VC-02": "las unidades de una cifra no cuadraban con las de su medida",
    "VC-03": "no he usado algo que mencionaste en la pregunta, o la respuesta no encaja con lo que pedías",
    "VC-04": "he aplicado un filtro que no sale de tu pregunta",
    "VC-05": "a la respuesta le faltaba alguna medida o algún miembro de los que pedías",
    "VC-06": "las cuentas de la respuesta no cuadraban entre sí",
    "VC-07": "una afirmación de la respuesta no coincidía con los datos",
    "VC-08": "la respuesta decía que no hay un dato sin poder demostrarlo",
    "VC-09": "la respuesta traía texto interno que no debe verse",
    "VC-10": "al ajustar tu pregunta anterior se me cambió algo que no habías pedido cambiar",
    "VC-14": "el resultado salió vacío o sin contenido: la consulta no medía lo que preguntabas",
    "VC-15": "tu pregunta seguía la conversación anterior y la respuesta se había salido de su perímetro",
    "VC-16": "tu pregunta cambiaba solo la medida y la respuesta perdió la comparación, la forma o el perímetro de la anterior",
    "VC-17": "tu pregunta pedía filas «sin … asignado» y la respuesta no limitaba esa dimensión",
    "VC-13": "faltaba un aviso sobre un elemento que explica gran parte de la desviación",
}
_REASON_ORDER = tuple(REASONS)


@dataclass(frozen=True)
class RetryDecision:
    """§8.4: re-translate ONCE with the failure code as the repair, forbidding the rejected canonical plan."""

    codes: tuple[str, ...]  # failure codes handed to the translator as the repair (VC id + code)
    forbid_plan_hash: str | None
    drop_cache: bool  # the plan came from T0/T1: evict the entry and translate cold
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class FallbackOption:
    id: str
    label: str  # describe(plan): a deterministic "He entendido…" fragment, no figures
    query: Query | None
    source: Literal["first_attempt", "retry", "ambiguity", "variant"]


@dataclass(frozen=True)
class Fallback:
    understood: str
    reason: str
    options: tuple[FallbackOption, ...]
    text: str  # §8.6 verbatim shape; never a figure


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome
    verified: bool  # the API flag (§8.3)
    show_figures: bool
    checks: dict[str, str]  # VC-xx -> pass | fail | annotated (the trace shape)
    findings: tuple[Finding, ...] = ()
    retry: RetryDecision | None = None
    bug: bool = False
    caveats_to_add: tuple[str, ...] = ()  # VC-11 / VC-12 annotations the render must append
    fallback: Fallback | None = None

    @property
    def failures(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.kind == "fail")


_VERIFIED_API = {
    "verified": True, "verified_with_assumption": True, "clarify": False, "honest_no": True, "refused": True,
    "failed": False, "unavailable": False,
}  # fmt: skip
_SHOWS_FIGURES = {"verified": True, "verified_with_assumption": True}


def _make(outcome: Outcome, findings: Sequence[Finding], **kw: Any) -> Verdict:
    return Verdict(
        outcome=outcome,
        verified=_VERIFIED_API[outcome],
        show_figures=_SHOWS_FIGURES.get(outcome, False),
        checks=kw.pop("checks", None) or status_by_check(findings),
        findings=tuple(findings),
        **kw,
    )


def refused_verdict() -> Verdict:
    """Guard or RF policy refusal (§9.3): decided before any figure exists."""
    return _make("refused", ())


def unavailable_verdict() -> Verdict:
    """LLM or engine not available, or the time cap (§8.3)."""
    return _make("unavailable", ())


def _passing_outcome(v: VerifyInput, findings: Sequence[Finding] = ()) -> Outcome:
    outs = {s.output for s in v.plan.steps}
    if outs == {"sin_fuente"}:
        return "honest_no"
    if outs == {"aclarar"}:
        return "clarify"
    noted = any(f.check == "VC-15" and f.kind == "annotate" for f in findings)  # D-2: answered, with a note
    return "verified_with_assumption" if v.doc.assumptions or noted else "verified"


def _is_plan_fault(f: Finding) -> bool:
    if f.bug:
        return False
    if f.check in PLAN_CHECKS:
        return True
    return f.check == "VC-08" and f.code in _PLAN_CODES_VC08


def verify(
    v: VerifyInput,
    *,
    attempt: int = 0,
    from_cache: bool = False,
    describe: Callable[[Query], str] | None = None,
    alternatives: Sequence[Alternative] = (),
) -> Verdict:
    """Run VC-01…VC-13 and decide. `attempt` = 0 for the first execution, 1 after the retry (no more retries).

    `alternatives` feed the fallback options (§8.6) and are only read when the verdict is `failed`.
    """
    findings = run_checks(v)
    fails = [f for f in findings if f.kind == "fail"]
    notes = tuple(dict.fromkeys(f.caveat for f in findings if f.kind == "annotate" and f.caveat))
    if v.claims:  # F12: the user's own figure is corrected with the engine's, never consumed as a threshold
        notes = tuple(dict.fromkeys((*notes, *claim_caveats(v.claims, v.doc.facts))))
    if not fails:
        return _make(_passing_outcome(v, findings), findings, caveats_to_add=notes)
    bug = any(not _is_plan_fault(f) for f in fails)
    if attempt == 0 and not bug:
        return _make(
            "failed",  # provisional: the pipeline re-translates and calls `verify` again with attempt=1
            findings,
            retry=RetryDecision(
                codes=tuple(dict.fromkeys(f"{f.check}:{f.code}" for f in fails)),
                forbid_plan_hash=qpl_plan_hash(v.plan),
                drop_cache=from_cache,
                paths=tuple(dict.fromkeys(f.path for f in fails if f.path)),
            ),
        )
    return _make(
        "failed",
        findings,
        bug=bug,
        fallback=build_fallback(v, fails, describe=describe, alternatives=alternatives),
    )


# ---------------------------------------------------------------- fallback (§8.6)
@dataclass(frozen=True)
class Alternative:
    """A candidate `BoundQuery` for the fallback options. `ok` = it passed the EXECUTION checks (it is only a plan
    the user may prefer); `source` says where it came from."""

    query: Query
    source: Literal["first_attempt", "retry", "ambiguity", "variant"]
    label: str | None = None  # the ambiguity reading's own label; otherwise describe(query)
    ok: bool = True


def exec_ok(findings: Iterable[Finding]) -> bool:
    """True when the findings contain no execution/template failure (the plan alone was at fault or fine)."""
    return not any(f.kind == "fail" and f.check in EXEC_CHECKS for f in findings)


_DROPPABLE = ("condition", "order", "materiality")


def variant_without_slot(plan: Query, findings: Iterable[Finding]) -> Alternative | None:
    """The same query without the slot that could not be bound (e.g. the condition), when a finding names it."""
    slots: dict[int, set[str]] = {}
    for f in findings:
        m = re.match(r"steps\[(\d+)\]\.(\w+)", f.path)
        if m and m.group(2) in _DROPPABLE:
            slots.setdefault(int(m.group(1)), set()).add(m.group(2))
    if not slots:
        return None
    steps = list(plan.steps)
    for i, names in slots.items():
        if i < len(steps):
            upd: dict[str, Any] = {n: None for n in names if n != "materiality"}
            if "materiality" in names:
                upd["materiality"] = type(steps[i].materiality)()
            steps[i] = steps[i].model_copy(update=upd)
    return Alternative(plan.model_copy(update={"steps": tuple(steps)}), "variant")


_FIG = re.compile(r"[−–-]?\d[\d.,]*\s*(?:k\$|k€|pp|%|x)(?![\w])")
MAX_OPTIONS = 3


def build_options(
    plans: Sequence[Alternative], describe: Callable[[Query], str] | None, exclude_hash: str | None = None
) -> tuple[FallbackOption, ...]:
    """Distinct alternatives (by canonical `plan_hash`), at most 3, the rejected plan excluded."""
    seen = {exclude_hash} if exclude_hash else set()
    out: list[FallbackOption] = []
    for a in plans:
        if not a.ok:
            continue
        h = qpl_plan_hash(a.query)
        if h in seen:
            continue
        seen.add(h)
        label = a.label or (describe(a.query) if describe else "")
        out.append(FallbackOption(id=f"opt{len(out) + 1}", label=label, query=a.query, source=a.source))
        if len(out) == MAX_OPTIONS:
            break
    return tuple(out)


def scrub(text: str, v: VerifyInput) -> str:
    """No figure of the rejected answer survives: fact displays and any `number + unit` are removed."""
    t = text
    for f in sorted(v.doc.facts, key=lambda x: len(x.display), reverse=True):
        t = t.replace(f.display, "…")
    return _FIG.sub("…", t) if _FIG.search(t) and any(f.display for f in v.doc.facts) else t


def _led_by_plan(a: Alternative, v: VerifyInput, describe: Callable[[Query], str] | None) -> Alternative:
    """An option of a «¿quién cumple mejor?» question decides by the % against the plan too (ISSUE-081): the click that
    follows runs this plan, whatever the translator's attempts looked like."""
    q = lead_by_variation(a.query, v.question or v.asked, v.catalog)
    if q is a.query:
        return a
    return Alternative(q, a.source, describe(q) if describe else a.label, a.ok)


def build_fallback(
    v: VerifyInput,
    fails: Sequence[Finding],
    *,
    describe: Callable[[Query], str] | None = None,
    alternatives: Sequence[Alternative] = (),
) -> Fallback:
    first = next((c for c in _REASON_ORDER if any(f.check == c for f in fails)), None)
    reason = REASONS.get(first or "", "no he podido comprobar la respuesta con el motor")
    # the doc's line already starts «He entendido:»; the fallback adds its own (qset2: «He entendido: He entendido: …»)
    understood = scrub(re.sub(r"^He entendido:\s*", "", v.doc.understood.strip().rstrip(".")), v)
    variant = variant_without_slot(v.plan, fails)
    options = build_options(
        [_led_by_plan(a, v, describe) for a in [*alternatives, *([variant] if variant else [])]],
        describe,
        qpl_plan_hash(v.plan),
    )
    labels = "  ".join(f"[{o.label}]" for o in options) + ("  " if options else "") + "[Reformular]"
    text = (
        f"He entendido: {understood}.\n"
        f"No puedo confirmar que esto responda a tu pregunta: {reason}.\n"
        f"¿Querías decir…?  {labels}"
    )
    return Fallback(understood, reason, options, scrub(text, v))


# ---------------------------------------------------------------- annotations -> doc
def with_annotations(doc: Any, verdict: Verdict) -> Any:
    """The doc with the verdict's annotations appended to `caveats` (VC-11 mark, VC-12 note). Works with a pydantic
    model (`model_copy`) or a dataclass; the caller re-renders (same doc -> same bytes)."""
    if not verdict.caveats_to_add:
        return doc
    new = (*doc.caveats, *(c for c in verdict.caveats_to_add if c not in doc.caveats))
    if hasattr(doc, "model_copy"):
        return doc.model_copy(update={"caveats": new})
    import dataclasses

    return dataclasses.replace(doc, caveats=new)
