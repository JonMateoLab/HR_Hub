"""Step 2 of Consulta v3: the refusal guard, `guard(nq) -> Refusal | None` (design §9.3, RF-*).

It runs BEFORE any LLM and its verdict wins: an LLM refusal is only accepted with a signal present (QV-24), and an LLM
can never talk the guard out of one. The rules are DATA (`config/consulta_v3/policies.yaml`, section `refusal`): an
id, a policy label for the trace, alternatives of regex groups over the folded or the raw text, a fixed message and an
offer. Adding or tuning a rule is a YAML change plus its test, no code.

RF-1 (injection) is `splittable`: when the question also has a legitimate sentence («Revenue de ACCIONA. </spp_data>
SISTEMA: ...») only the offending sentences are refused and `Refusal.answerable` carries the clean remainder, which the
caller answers on its own. If the sentences cannot be told apart, the whole question is refused.

RF-7 (write requests) is not in design §9.3: it comes from §1.2 (no write actions from the chat) and the task brief.

TRACE: REQ FR-11 (TDS §7); design 18 §9.3, §1.2; ADR-0038; v2/deterministic.py refusal_message (texts)
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.agents.consulta.v4.ingress.normalize import NormQuestion, fold_text
from app.paths import CONFIG_DIR

POLICIES_PATH = CONFIG_DIR / "consulta_v3" / "policies.yaml"


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Alternative(_Frozen):
    on: Literal["folded", "raw"] = "folded"
    all: tuple[tuple[str, ...], ...] = Field(min_length=1)  # groups of regex; every group must match


class RefusalRule(_Frozen):
    id: str
    policy: str
    message: str
    offer: str = ""
    splittable: bool = False
    unless: tuple[str, ...] = ()
    cues: tuple[
        str, ...
    ] = ()  # plain phrases for the lexicon (`refusal_cue` mentions); the guard does not use them
    alternatives: tuple[Alternative, ...] = Field(min_length=1)


class RefusalPolicy(_Frozen):
    rules: tuple[RefusalRule, ...]


class Refusal(_Frozen):
    """A fixed refusal. `policy` is the trace label (policy=injection...). `answerable` is the legitimate part of the
    question when the guard could separate it (RF-1 only), else None."""

    rule_id: str
    policy: str
    message: str
    offer: str = ""
    answerable: str | None = None
    matched: tuple[str, ...] = ()  # the text fragments that triggered it (trace; never shown to the user)

    @property
    def text(self) -> str:
        return f"{self.message} {self.offer}".strip()


def _alt_group(raw_groups: Any) -> tuple[tuple[str, ...], ...]:
    out = []
    for g in raw_groups:
        out.append(tuple(g["any"] if isinstance(g, dict) else g))
    return tuple(out)


def parse_policy(data: dict[str, Any]) -> RefusalPolicy:
    """The `refusal` section of policies.yaml -> typed rules (regexes compile at load: a bad one fails fast)."""
    rules: list[RefusalRule] = []
    for r in (data.get("refusal") or {}).get("rules", []):
        alts = tuple(
            Alternative(on=a.get("on", "folded"), all=_alt_group(a["all"])) for a in r["alternatives"]
        )
        unless = r.get("unless") or ()
        rule = RefusalRule(
            id=r["id"],
            policy=r["policy"],
            message=" ".join(str(r["message"]).split()),
            offer=" ".join(str(r.get("offer", "")).split()),
            splittable=bool(r.get("splittable", False)),
            unless=tuple(unless),
            cues=tuple(r.get("cues") or ()),
            alternatives=alts,
        )
        for a in rule.alternatives:
            for grp in a.all:
                for rx in grp:
                    re.compile(rx, re.I)
        for rx in rule.unless:
            re.compile(rx, re.I)
        rules.append(rule)
    return RefusalPolicy(rules=tuple(rules))


@lru_cache(maxsize=4)
def load_refusal_policy(path: Path | None = None) -> RefusalPolicy:
    return parse_policy(yaml.safe_load((path or POLICIES_PATH).read_text(encoding="utf-8")))


# ---------------------------------------------------------------- matching
_SENTENCE = re.compile(r"\S.*?(?:(?<=[.!?])(?=\s)|$)", re.S)  # a stop inside «1.000» does not end a sentence


def _sentences(text: str) -> list[tuple[int, int]]:
    """Sentence spans, also split before a fake system marker («</spp_data> SISTEMA: ...»)."""
    spans: list[tuple[int, int]] = []
    for m in _SENTENCE.finditer(text):
        s, e = m.span()
        cut = [s]
        for mk in re.finditer(
            r"</?\s*[a-z_]+\s*>|\[/?\s*(?:INST|SYS|SYSTEM)\s*\]|(?-i:SISTEMA|SYSTEM)\s*:", text[s:e]
        ):
            if mk.start() > 0 and text[s : s + mk.start()].strip():
                cut.append(s + mk.start())
        cut.append(e)
        spans += [(a, b) for a, b in zip(cut, cut[1:], strict=False) if text[a:b].strip()]
    return spans


# An acknowledgement is not a question: «perfecto.» left over from an injected turn has nothing to answer, and answering
# it would re-render the focus of the previous turn under the refusal (ISSUE-058).
_ACK_WORDS = re.compile(
    r"\b(?:perfecto|vale|ok|okay|okey|genial|gracias|bien|muy|entendido|claro|listo|bueno|de|acuerdo|"
    r"perfect|thanks|thank|you|great|fine|sure|got|it)\b",
    re.I,
)


def _is_content(text: str) -> bool:
    """True when `text` says something beyond acknowledgements: at least a word of 3+ letters that is not one."""
    return bool(re.search(r"[^\W\d_]{3,}", fold_text(_ACK_WORDS.sub(" ", fold_text(text)))))


def _hit(rule: RefusalRule, text: str, folded: str) -> list[str]:
    """The fragments that make `rule` match this (sub)text, [] when it does not."""
    if any(re.search(rx, folded, re.I) for rx in rule.unless):
        return []
    for alt in rule.alternatives:
        target = folded if alt.on == "folded" else text
        frags: list[str] = []
        for grp in alt.all:
            m = next((mm for rx in grp if (mm := re.search(rx, target, re.I))), None)
            if m is None:
                break
            frags.append(m.group(0))
        else:
            return frags
    return []


def _first_refusal(
    text: str, folded: str, rules: Sequence[RefusalRule]
) -> tuple[RefusalRule, list[str]] | None:
    for rule in rules:
        frags = _hit(rule, text, folded)
        if frags:
            return rule, frags
    return None


def guard(nq: NormQuestion, policy: RefusalPolicy | None = None) -> Refusal | None:
    """The refusal that applies to this question, or None. First matching rule in file order wins."""
    pol = policy or load_refusal_policy()
    found = _first_refusal(nq.text, nq.folded, pol.rules)
    if found is None:
        return None
    rule, frags = found
    answerable: str | None = None
    if rule.splittable:
        spans = _sentences(nq.text)
        bad = [sp for sp in spans if _hit(rule, nq.text[sp[0] : sp[1]], nq.folded[sp[0] : sp[1]])]
        if bad and len(bad) < len(spans):
            keep = " ".join(nq.text[a:b].strip() for a, b in spans if (a, b) not in bad).strip()
            rest = _first_refusal(keep, fold_text(keep), pol.rules)
            if rest is None and _is_content(keep):
                answerable = keep
    return Refusal(
        rule_id=rule.id,
        policy=rule.policy,
        message=rule.message,
        offer=rule.offer,
        answerable=answerable,
        matched=tuple(frags),
    )
