"""Entities and exclusions a question names, recognised with the resolvers v2 already has (ISSUE-035).

`semcheck.perimeter_reasons` proved that every filter of the plan comes from the question; this is the reverse: what
the question names must reach the plan. Two reproduced wrong-verified answers: «SPP sin Portugal (país)» planned
without the exclusion (the answer listed Portugal and totalled it) and «revenue de Sanofy y de Novatis» planned
without the two clients (the answer was the top 20). No second recogniser: clients go through the same resolver the
engine uses for filter values (`DataAccess.canonical_filters`: curated alias, simplified name, one clear near match),
countries through `followup.countries_in`.

The engine has no negative filter (like «sin pequeñas cuentas»): an excluded country is every other value of the
dimension, and the verifier reads that back as «filter on the dimension that does not hold the value».

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0025; ISSUE-035
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold
from app.analysis.contracts import Filters
from app.analysis.data_access import DataError

CLIENT_DIM = "Master Client Level 1 Name"
COUNTRY_DIM = "Country/ Location"

_TOKEN = re.compile(r"[\wÁÉÍÓÚÜÑáéíóúüñ&.'\-]+")
# the cues that remove a value from a perimeter. «sin contar pequeñas cuentas» (the small-accounts rule), «sin Missing
# Rev» (a metric) and «menos de 0,5» (a threshold) name no entity after the cue, so they find nothing here.
_EXCLUDE_CUE = re.compile(
    r"(?<![\w/])(?:sin(?:\s+(?:contar|incluir|considerar|tener\s+en\s+cuenta))?|excepto|exceptuando|salvo|menos|"
    r"excluyendo|quitando|descontando|aparte\s+de)\s+(?:(?:a|de)\s+)?(?:(?:el|la|los|las)\s+)?",
    re.I,
)
# words that are never the start of a client name; keeps the n-gram scan from resolving «revenue» or «cliente»
_SKIP = {fold(w) for w in (
    "revenue", "sales", "cci", "margen", "backlog", "plan", "mes", "año", "cliente", "clientes", "cuenta",
    "cuentas", "pais", "país", "paises", "países", "spp", "total", "por", "para", "como", "cual", "cuál", "cuanto",
    "cuánto", "ranking", "top", "mejor", "peor", "detalle", "desglose", "frente", "entre", "desde", "sobre",
    "client", "clients", "account", "accounts", "al", "del", "de", "la", "el", "los", "las", "un", "una", "con",
    "sin", "en", "y", "o", "e", "que", "se", "su", "sus", "es", "no", "si", "mm", "ptf", "grupo", "group", "mes",
    "meses", "cierre", "este", "esta", "todo", "todos", "toda", "todas", "hay", "tiene", "tienen", "llegan",
)}  # fmt: skip
_RANKING = re.compile(
    r"\b(?:top|ranking|mayor(?:es)?|menor(?:es)?|mejor(?:es)?|peor(?:es)?|lidera|posici[oó]n|lugar|ordena\w*|"
    r"cu[aá]l(?:es)?|qui[eé]n(?:es)?|primer\w*|[uú]ltim\w*)\b",
    re.I,
)


def _tokens(text: str) -> list[str]:
    return [t.strip(".'-") for t in _TOKEN.findall(text or "") if t.strip(".'-")]


def _resolve_client(phrase: str, data: Any) -> str | None:
    """The client of the close a phrase names (alias, simplified name or one clear near match), else None."""
    canonical = getattr(data, "canonical_filters", None)
    if canonical is None or len(phrase) < (3 if phrase.isupper() else 4):
        return None
    try:
        got = canonical({CLIENT_DIM: phrase}).get(CLIENT_DIM)
    except (DataError, C.ToolError):
        return None
    except Exception:  # noqa: BLE001  (an exotic data access must never break a question)
        return None
    if not got:
        return None
    return got if isinstance(got, str) else got[0]


def clients_at(tokens: list[str], data: Any, *, max_words: int = 3) -> tuple[str, int] | None:
    """The client named by the longest phrase that STARTS at tokens[0] -> (canonical name, words used)."""
    if not tokens or fold(tokens[0]) in _SKIP:
        return None
    for n in range(min(max_words, len(tokens)), 0, -1):
        if fold(tokens[n - 1]) in _SKIP:
            continue  # «al plan» is no client even if it is a near match of one
        hit = _resolve_client(" ".join(tokens[:n]), data)
        if hit is not None:
            return hit, n
    return None


def named_clients(question: str, data: Any) -> list[str]:
    """Every client the question names, in order («Sanofy y Novatis» -> [SANOFI, NOVARTIS])."""
    toks = _tokens(question)
    out: list[str] = []
    i = 0
    while i < len(toks):
        got = clients_at(toks[i:], data)
        if got is None:
            i += 1
            continue
        if got[0] not in out:
            out.append(got[0])
        i += got[1]
    return out


def excluded(question: str, data: Any) -> tuple[list[str], list[str]]:
    """(countries, clients) the question removes: «sin Portugal», «excepto Airbus». The entity must be the very word(s)
    after the cue («sin Sonae Portugal» excludes a client, not a country)."""
    from app.agents.consulta.v2 import followup as FU

    countries: list[str] = []
    clients: list[str] = []
    for m in _EXCLUDE_CUE.finditer(question or ""):
        toks = _tokens(question[m.end() : m.end() + 60])
        if not toks:
            continue
        if c := FU.countries_in(toks[0]):
            countries += [x for x in c if x not in countries]
        elif (got := clients_at(toks, data)) is not None:
            clients.append(got[0])
    return countries, list(dict.fromkeys(clients))


def _span_excluded(question: str) -> str:
    """The question with every «sin X» tail blanked, so the positive scan never counts an excluded entity."""
    out = question or ""
    for m in reversed(list(_EXCLUDE_CUE.finditer(out))):
        toks = list(_TOKEN.finditer(out[m.end() :]))
        if toks:
            out = out[: m.end()] + " " * (toks[0].end()) + out[m.end() + toks[0].end() :]
    return out


def named_positive(question: str, data: Any) -> tuple[list[str], list[str]]:
    """(countries, clients) the question asks FOR, i.e. named and not excluded."""
    from app.agents.consulta.v2 import followup as FU

    blanked = _span_excluded(question)
    return FU.countries_in(blanked), named_clients(blanked, data)


def asks_ranking(question: str) -> bool:
    return bool(_RANKING.search(question or ""))


def other_values(dim: str, value: str, data: Any) -> list[str]:
    """Every label of `dim` but `value` (the engine has no negative filter)."""
    fn = getattr(data, "dimension_values", None)
    if fn is None:
        return []
    try:
        vals = list(fn(dim, 200))
    except Exception:  # noqa: BLE001
        return []
    return [v for v in vals if fold(v) != fold(value)]


def repair_filters(filters: Filters, question: str, carried: Filters | None, data: Any) -> Filters:
    """The deterministic half of ISSUE-035, before the filter values are canonicalised:
    · «sin Portugal»: the Country/ Location filter holds every other country (the planner dropped the exclusion);
    · «Sanofy y Novatis» planned with no client: the named clients become the client filter (not for a ranking, where
      a named client may be a row of the answer).
    What cannot be repaired here (an excluded client, a client next to another client filter) stays for the verifier."""
    from app.agents.consulta.v2 import perimeter as P

    out: Filters = dict(filters or {})
    ex_countries, _ = excluded(question, data)
    for country in ex_countries:
        key = next((k for k in out if P._dim_of(k) == COUNTRY_DIM), COUNTRY_DIM)
        have = P._vals(out[key]) if key in out else []
        if have and not any(fold(x) == fold(country) for x in have):
            continue  # already a country filter that leaves it out
        rest = [v for v in (have or other_values(COUNTRY_DIM, country, data)) if fold(v) != fold(country)]
        if rest:
            out[key] = rest
    if not any(P._dim_of(k) == CLIENT_DIM for k in out) and not asks_ranking(question):
        _, clients = named_positive(question, data)
        clients = [c for c in clients if not P.carries(carried, CLIENT_DIM, c)]
        if clients and len(clients) == len(named_positive(question, data)[1]):
            out[CLIENT_DIM] = clients if len(clients) > 1 else clients[0]
    return out
