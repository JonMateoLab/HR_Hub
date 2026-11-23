"""Template catalog of the answer layer (design 18 §7.2): load, fill and policy lookup.

Text lives in `config/consulta_v3/templates.es.yaml`; this module only loads it and fills `{slot}` holes. Filling
is strict: a missing slot raises `TemplateError` instead of printing a half-sentence, and the output is a pure
function of (template id, slots), so the same AnswerDoc always renders the same bytes.

Also here: the helpers that build the assumption / exclusion / caveat / perimeter-footer lines the output
constructors put into an AnswerDoc, so those lines have one home too.

TRACE: design 18 §7.1-§7.3, D-V3-4
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.paths import CONFIG_DIR

TEMPLATES_PATH = CONFIG_DIR / "consulta_v3" / "templates.es.yaml"
_SLOT = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
STYLES = ("headline", "inline", "para", "bullet", "line")


class TemplateError(ValueError):
    """Unknown template id, bad style or missing slot: a bug in the caller, never a user-facing text."""


@dataclass(frozen=True)
class Template:
    id: str
    text: str
    style: str

    @property
    def slots(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(_SLOT.findall(self.text)))

    def fill(self, values: Mapping[str, str]) -> str:
        missing = [s for s in self.slots if s not in values]
        if missing:
            raise TemplateError(f"template {self.id!r}: missing slot(s) {missing}")
        return _SLOT.sub(lambda m: str(values[m.group(1)]), self.text)


@dataclass(frozen=True)
class VisualRule:
    rule: str
    type: str
    kind: str | None
    reason: str
    min_points: int | None = None
    max_points: int | None = None
    max_groups: int | None = None
    requires_shares: bool = False
    all: bool = False


@dataclass(frozen=True)
class Catalog:
    version: int
    max_components: int
    templates: Mapping[str, Template]
    visual: Mapping[str, tuple[VisualRule, ...]]
    digest: str  # sha256 of the yaml: `versions.templates` in the trace

    def get(self, template_id: str) -> Template:
        try:
            return self.templates[template_id]
        except KeyError:
            raise TemplateError(f"unknown template id {template_id!r}") from None


@lru_cache(maxsize=4)
def load_catalog(path: Path | None = None) -> Catalog:
    p = path or TEMPLATES_PATH
    raw = p.read_bytes()
    doc = yaml.safe_load(raw.decode("utf-8"))
    templates: dict[str, Template] = {}
    for tid, spec in doc["templates"].items():
        style = spec["style"]
        if style not in STYLES:
            raise TemplateError(f"template {tid!r}: bad style {style!r}")
        templates[tid] = Template(tid, spec["text"], style)
    visual = {
        out: tuple(
            VisualRule(
                rule=r["rule"],
                type=r["type"],
                kind=r.get("kind"),
                reason=r["reason"],
                min_points=r.get("min_points"),
                max_points=r.get("max_points"),
                max_groups=r.get("max_groups"),
                requires_shares=bool(r.get("requires_shares", False)),
                all=bool(r.get("all", False)),
            )
            for r in rules
        )
        for out, rules in doc["visual"].items()
    }
    return Catalog(
        version=int(doc["version"]),
        max_components=int(doc.get("max_components", 2)),
        templates=templates,
        visual=visual,
        digest=hashlib.sha256(raw).hexdigest()[:12],
    )


def templates_version() -> str:
    return load_catalog().digest


# ---------------------------------------------------------------- lines the constructors put in an AnswerDoc
def line(template_id: str, **slots: str) -> str:
    """A fixed one-line text (assumption / exclusion / caveat / footer) with its slots already resolved."""
    return load_catalog().get(template_id).fill(slots)


def perimeter_footer(perimeter_text: str) -> str:
    """«*Perímetro: …*», the AnswerDoc footer (perimeter_text comes from the compiler's normal form)."""
    return line("footer.perimeter", perimetro=perimeter_text)


def perimeter_from_footer(footer: str) -> str:
    """Inverse of `perimeter_footer`, used to stamp component subtitles; '' when the footer is empty."""
    m = re.fullmatch(r"\*Perímetro: (.*)\*", footer.strip(), flags=re.S)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- visual policy (§7.3)
def choose_components(
    output: str, *, n_points: int = 0, n_groups: int = 0, shares: bool = True, meta_source: str | None = None
) -> list[dict[str, Any]]:
    """Which components an output asks for: [{rule, type, kind, reason}], capped at `max_components`.

    `n_points` is what a chart would DRAW (the hard floor is 2), `n_groups` the groups the output lists, `shares`
    False for mixed signs (no stacked bar). First matching rule wins, except rules marked `all` (acciones).
    """
    cat = load_catalog()
    key = f"{output}.{meta_source}" if output == "meta" and f"meta.{meta_source}" in cat.visual else output
    chosen: list[dict[str, Any]] = []
    for r in cat.visual.get(key, ()):
        if r.type == "chart" and n_points < 2:
            continue  # hard floor, whatever the rule says
        if r.min_points is not None and n_points < r.min_points:
            continue
        if r.max_points is not None and n_points > r.max_points:
            continue
        if r.max_groups is not None and n_groups > r.max_groups:
            continue
        if r.requires_shares and not shares:
            continue
        chosen.append({"rule": r.rule, "type": r.type, "kind": r.kind, "reason": r.reason})
        if not r.all:
            break
    return chosen[: cat.max_components]
