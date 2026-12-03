"""Reads a question as PIECES instead of matching one keyword: what is asked (intent), about what (scope) and cut how (dimension).

    «¿Dónde tengo los problemas de AI&Data de Digital Core?»
        intent = problems · scope = org node «Digital Core > AI and Data» · dimension = its sub-units

Names come from the loaded data (organisation paths, countries, industries, levels), so a new unit is understood the day it
appears in a cut. Names are compared with «&» read as «and», accents and case ignored; a name of three or more words also
answers to its initials («HPS» = Health & Public Service). When a name can mean two things (an organisation unit AND an
industry, or the same unit name under several services) the parser does NOT guess: it returns the options to choose from.

It only recognises; it never computes a figure. Anything it cannot place returns ``None`` and the keyword intents of ``ask`` run.

TRACE: spec §5
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.cargable import views
from app.cargable.kit import norm
from app.cargable.repo import StoredLoad

SEP = views.SEP
STOP = {"and", "of", "the", "de", "del", "la", "el", "y"}
COUNTRY_ALIASES = {"espana": "Spain"}  # the data says «Spain»

INTENTS: list[tuple[str, str]] = [  # first match wins: «por qué» beats «problema» beats «subir/bajar»
    ("why", r"\bpor que\b|\bporque\b|\bmotivo|\brazon|\bcausa|\bexplic"),
    ("increase", r"increment|aument|\bsub(e|en|ido|ida|idos|idas|ieron)\b|\bcrec(e|en|ido|ieron)\b|\bmejor(a|an|ado|ada|ados)\b|\bgana(do|n)?\b"),
    ("decrease", r"\bbaj(a|an|ado|ada|ados)\b|\bcae\b|\bcaido|\bcaida|empeor|disminu|reduc(e|ido|ida)"),
    ("problems", r"problema|\bmal\b|\bpeor|por debajo|riesgo|preocup|\bfalla|donde se pierde|donde (tengo|estan|hay)|no llega|incumpl"),
]
DIMENSIONS: list[tuple[str, str]] = [  # the «por X» of «el cargable por X»
    ("job_family", r"job famil|familia(s)? (de )?(puesto|profesion)|familias"),
    ("mgmt_level", r"management level(?! group)"),
    ("level", r"\bpor nivel(es)?\b|niveles de gestion|management level group|\bnivel(es)? de gestion"),
    ("country", r"\bpor pais(es)?\b|\bpor country\b|\bpor paises\b"),
    ("industry", r"\bpor industria(s)?\b|\bpor industry\b"),
    ("org", r"\bpor (servicio|unidad|org unit|area)s?\b|subunidad|desglos"),
]
LABEL = {"job_family": "Job Family Group", "mgmt_level": "Management Level", "level": "Management Level Group", "country": "país",
         "industry": "industria", "org": "unidad"}


def key(s: str) -> str:
    """A name as compared: ASCII lower case, «&» read as «and», punctuation gone."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", norm(s).replace("&", " and "))).strip()


@dataclass
class Scope:
    """The slice of Iberia a question is about. Every field is an AND.

    ``mgmt_level`` and ``job_family`` are never read from a question (their names collide with the level groups): they
    only ever arrive INHERITED from the screen's perimeter, so a question asked from Foco respects what is on screen.
    """

    path: str = ""  # organisation node ("" = every service)
    country: str | None = None
    industry: str | None = None
    level: str | None = None
    mgmt_level: str | None = None
    job_family: str | None = None

    FIELDS = ("path", "country", "industry", "level", "mgmt_level", "job_family")

    @property
    def filtered(self) -> bool:
        return any(getattr(self, f) for f in self.FIELDS)

    def label(self) -> str:
        parts = [
            self.path or None,
            f"{self.industry} (industria)" if self.industry else None,
            self.country,
            self.level,
            self.mgmt_level,
            self.job_family,
        ]
        return " · ".join(p for p in parts if p) or "Iberia"

    def as_dict(self) -> dict[str, str | None]:
        return {f: (getattr(self, f) or None) for f in self.FIELDS}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Scope | None:
        """A scope sent by the portal: the screen's perimeter, or the one the previous answer used.

        Unknown keys are ignored and an empty one is ``None``, so "no context" and "the whole of Iberia" are never
        confused: the first must make the answer ask, the second must not.
        """
        if not data:
            return None
        got = {f: str(data[f]).strip() for f in cls.FIELDS if data.get(f) is not None and str(data[f]).strip()}
        scope = cls(**{k: v for k, v in got.items() if k != "path"}, path=got.get("path", ""))
        return scope if scope.filtered else None


@dataclass
class Plan:
    intent: str | None  # why | increase | decrease | problems | None
    scope: Scope
    dim: str | None  # job_family | mgmt_level | level | country | industry | org | None
    yes_no: bool = False
    clarify: list[dict[str, str]] = field(default_factory=list)  # set when a name is ambiguous: the options to choose from
    ambiguous: str = ""  # the name that is ambiguous


@dataclass(frozen=True)
class Entry:
    key: str
    kind: str  # org | country | industry | level
    value: str  # org: the full path


def _initials(name: str) -> str | None:
    words = [w for w in key(name).split() if w not in STOP]
    return "".join(w[0] for w in words) if len(words) >= 3 else None


def vocabulary(load: StoredLoad) -> list[Entry]:
    f = load.fact
    hidden = views.hidden_units()
    entries: set[Entry] = set()
    paths: set[str] = set()
    for p in f["node_path"].dropna().unique():
        parts = str(p).split(SEP)
        if parts[0] in hidden:
            continue
        paths.update(SEP.join(parts[: i + 1]) for i in range(len(parts)))
    for path in paths:
        entries.add(Entry(key(path.split(SEP)[-1]), "org", path))
    for col, kind in (("country", "country"), ("industry", "industry"), ("level", "level")):
        for v in f[col].dropna().unique():
            entries.add(Entry(key(str(v)), kind, str(v)))
    for alias, value in COUNTRY_ALIASES.items():
        if any(e.kind == "country" and e.value == value for e in entries):
            entries.add(Entry(alias, "country", value))
    real = {e.key for e in entries}
    for e in list(entries):  # initials («HPS»), unless they are already somebody's real name
        if e.kind in ("org", "industry"):
            ini = _initials(e.value.split(SEP)[-1])
            if ini and ini not in real:
                entries.add(Entry(ini, e.kind, e.value))
    return sorted(entries, key=lambda e: (-len(e.key), e.key, e.kind, e.value))


def _spans(qk: str, vocab: list[Entry]) -> list[tuple[int, int, list[Entry]]]:
    """Non-overlapping mentions in the question (longest name wins), each with every entry that name can mean."""
    by_key: dict[str, list[Entry]] = {}
    for e in vocab:
        by_key.setdefault(e.key, []).append(e)
    padded = f" {qk} "
    found: list[tuple[int, int, str]] = []
    for k in by_key:
        if len(k) < 2:
            continue
        start = padded.find(f" {k} ")
        while start != -1:
            found.append((start + 1, start + 1 + len(k), k))  # the name itself, not the spaces around it (two names may be adjacent)
            start = padded.find(f" {k} ", start + 1)
    found.sort(key=lambda s: (-(s[1] - s[0]), s[0]))
    taken: list[tuple[int, int, str]] = []
    for s in found:
        if all(s[1] <= t[0] or s[0] >= t[1] for t in taken):
            taken.append(s)
    return [(a, b, by_key[k]) for a, b, k in sorted(taken)]


def _org_path(spans: list[list[Entry]]) -> tuple[str | None, list[str]]:
    """The organisation node every mentioned unit fits in (the deepest). Returns (path, []) or (None, candidates) if it is ambiguous."""
    required = [{key(e.value.split(SEP)[-1]) for e in s} for s in spans]  # the real name, so «HPS» counts as Health & Public Service
    candidates = {e.value for s in spans for e in s}
    valid = []
    for path in candidates:
        seg_keys = {key(seg) for seg in path.split(SEP)}
        if all(any(k in seg_keys for k in req) for req in required):
            valid.append(path)
    if not valid:
        return None, []
    # one name: the highest unit that bears it («Finance» is the service, not a sub-unit called Finance); several names: the
    # chain they form, down to its deepest unit
    depth = (min if len(required) == 1 else max)(p.count(SEP) for p in valid)
    chosen = sorted(p for p in valid if p.count(SEP) == depth)
    return (chosen[0], []) if len(chosen) == 1 else (None, chosen)


@dataclass
class Reading:
    """What a question names, read on its own: the slice, or the options when a name means more than one thing."""

    scope: Scope | None = None
    clarify: list[dict[str, str]] = field(default_factory=list)
    ambiguous: str = ""


def intent_of(question: str) -> str | None:
    return next((name for name, pat in INTENTS if re.search(pat, norm(question))), None)


def dimension_of(question: str) -> str | None:
    return next((name for name, pat in DIMENSIONS if re.search(pat, norm(question))), None)


def parse(question: str, load: StoredLoad) -> Plan | None:
    """The plan for a question, or ``None`` when the keyword intents should answer it (no named thing, or nothing asked of it)."""
    intent = intent_of(question)
    dim = dimension_of(question)
    if intent is None and dim is None:
        return None
    reading = read_scope(question, load)
    yes_no = bool(re.search(r"^\W*(tengo|tenemos|hay|existe|existen)\b|\balgun(a|os|as)? problema", norm(question)))
    if reading.clarify:
        return Plan(intent, Scope(), dim, yes_no, reading.clarify, reading.ambiguous)
    if reading.scope is None:
        return None  # nothing named: «¿Qué servicios van peor?» is the keyword intents' job
    return Plan(intent, reading.scope, dim, yes_no)


def read_scope(question: str, load: StoredLoad) -> Reading:
    """The slice a question names, WITHOUT requiring it to ask anything of it.

    ``parse`` refuses to look until it sees an intent or a dimension. A follow-up like «solo España» has neither, yet it
    does name a slice: this is that half on its own, so a follow-up can be narrowed onto the previous scope instead of
    falling through to the keyword rules and answering about something else.
    """
    qn = norm(question)
    qk = key(question)
    spans = _spans(qk, vocabulary(load))
    if not spans:
        return Reading()
    hint_industry = bool(re.search(r"\bindustria\b|\bindustry\b(?! and enterprise)", qn)) and not re.search(r"\bpor industria", qn)
    hint_org = bool(re.search(r"\b(unidad|servicio|org unit|area|equipo)\b", qn))

    scope = Scope()
    org_spans: list[list[Entry]] = []
    ambiguous_name = ""
    ambiguous_entries: list[Entry] = []
    for start, end, entries in spans:
        kinds = {e.kind for e in entries}
        name = qk[start - 1 : end - 1]  # spans are in the padded string: one character ahead of qk
        if "org" in kinds and ("industry" in kinds):
            if hint_industry and not hint_org:
                kinds.discard("org")
            elif hint_org and not hint_industry:
                kinds.discard("industry")
            else:
                ambiguous_name, ambiguous_entries = name, entries
                continue
        for kind in sorted(kinds):
            these = [e for e in entries if e.kind == kind]
            if kind == "org":
                org_spans.append(these)
            elif kind == "country":
                scope.country = these[0].value
            elif kind == "industry":
                scope.industry = these[0].value
            elif kind == "level":
                scope.level = these[0].value
    if ambiguous_name:
        orgs = sorted({e.value for e in ambiguous_entries if e.kind == "org"})
        inds = sorted({e.value for e in ambiguous_entries if e.kind == "industry"})
        opts = [{"id": f"i{i}", "label": f"{v} (industria)", "question": f"{question.rstrip(' ?')} (como industria: {v})?"} for i, v in enumerate(inds)]
        opts += [{"id": f"o{i}", "label": f"{v} (unidad organizativa)", "question": f"{question.rstrip(' ?')} (en la unidad {v})?"} for i, v in enumerate(orgs)]
        return Reading(None, opts, ambiguous_name)
    if org_spans:
        path, options = _org_path(org_spans)
        if path is None and options:
            opts = [{"id": f"p{i}", "label": p, "question": f"{question.rstrip(' ?')} (en {p})?"} for i, p in enumerate(options[:6])]
            return Reading(None, opts, org_spans[0][0].value.split(SEP)[-1])
        if path is None:
            return Reading()
        scope.path = path
    return Reading(scope if scope.filtered else None)
