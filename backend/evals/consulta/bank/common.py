"""Shared helpers of the Consulta evaluation bank: text folding, es-ES number parsing, label aliases.

The bank is INDEPENDENT of the product code: it only reads the engine (oracle.py) and the answers (grade.py).
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]  # .../backend
BANK_YAML = HERE / "bank.yaml"
ORACLE_JSON = HERE / "oracle.json"
RUNS_DIR = HERE / "runs"


def fold(s: object) -> str:
    """casefold + strip accents/punctuation noise; for label matching."""
    t = unicodedata.normalize("NFKD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    t = t.replace("&", " and ")
    t = re.sub(r"[^a-z0-9%$€+\-./ ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_LEGAL = re.compile(
    r"\b(s\.?\s?a\.?|s\.?\s?l\.?|sa|sl|co\.?|ltd\.?|inc\.?|plc|public|company|group|grupo|corporacion|laboratorios?|"
    r"and|e|de|the|s\.a\.,? e)\b",
    re.I,
)


def label_keys(label: str, curated: dict[str, list[str]] | None = None) -> list[str]:
    """Strings any of which, found in the folded answer, identify this label (full, cleaned, curated aliases)."""
    keys = {fold(label)}
    head = label.split(",")[0]
    cleaned = fold(_LEGAL.sub(" ", fold(head)))
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,-")
    if len(cleaned) >= 3:
        keys.add(cleaned)
    for a in (curated or {}).get(label, []):
        keys.add(fold(a))
    return sorted(keys, key=len, reverse=True)


def find_label(text_folded: str, keys: list[str]) -> int:
    """Index of the first appearance of the label in the folded text, or -1 (word-boundary aware)."""
    best = -1
    for k in keys:
        m = re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text_folded)
        if m and (best < 0 or m.start() < best):
            best = m.start()
    return best


# ---------------------------------------------------------------- numbers (es-ES)
_NUM = re.compile(
    r"(?<![\w.,])([+\-−–])?\s?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?|\d+\.\d+)(\s?(?:%|pp|p\.p\.|k\s?\$|k\s?€|m\s?\$|m\s?€|m\b|k\b|meses|mes|clientes|cuentas))?",
    re.I,
)


class Num:
    __slots__ = ("value", "decimals", "unit", "pos", "raw", "signed")

    def __init__(self, value: float, decimals: int, unit: str, pos: int, raw: str, signed: bool):
        self.value, self.decimals, self.unit, self.pos, self.raw, self.signed = (
            value,
            decimals,
            unit,
            pos,
            raw,
            signed,
        )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Num({self.raw!r}={self.value})"


def parse_numbers(text: str) -> list[Num]:
    """All numbers of a text read as es-ES ('1.234,56' = 1234.56; '12.5' = 12.5; '1.234' = 1234)."""
    out: list[Num] = []
    for m in _NUM.finditer(text):
        sign, body, unit = m.group(1), m.group(2), (m.group(3) or "").strip().lower().replace(" ", "")
        if "," in body:
            dec = len(body.split(",")[1])
            v = float(body.replace(".", "").replace(",", "."))
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", body) and not body.startswith("0."):
            dec, v = 0, float(body.replace(".", ""))
        elif "." in body:
            dec = len(body.split(".")[1])
            v = float(body)
        else:
            dec, v = 0, float(body)
        if unit in ("m$", "m€", "m"):
            v, dec = v * 1000.0, max(dec - 3, 0)  # millions -> thousands (k)
        if sign and sign in "-−–":
            v = -v
        out.append(Num(v, dec, unit, m.start(), m.group(0).strip(), bool(sign)))
    return out


def num_matches(n: Num, target: float, slack: float = 0.0) -> bool:
    """n equals target at the precision the answer displays (0.5 ulp + slack)."""
    tol = 0.5 * 10 ** (-n.decimals) + 1e-9 + slack
    return abs(n.value - target) <= tol


def value_forms(value: float, unit: str, metric: str) -> list[float]:
    """Numbers an answer may legitimately show for one oracle value."""
    if unit in ("ratio", "pp", "pct"):
        if metric.startswith("B2B") or unit == "ratio" and "B2B" in metric:
            return [value]  # ho6.4 (ISSUE-181): B2B is the plain number only; «45,43 %» / «0,45x» are no longer read
        return [value * 100.0]
    return [value]


DECLINE_MARKERS = [
    "no encuentro un cliente",  # the honest unknown-client decline: «No encuentro un cliente llamado X… ¿Te refieres a…?» (AD-21)
    "combina varias condiciones",  # the honest decline of a compound condition, v3 (ADR-0038): TC-23
    "sin fuente",
    "sin dato",
    "no incluye",
    "no incluyen",
    "no tengo",
    "no puedo",
    "no dispongo",
    "no hay datos",
    "no hay dato",
    "no esta disponible",
    "no esta cargado",
    "no esta cargada",
    "solo esta cargado",
    "solo esta cargada",
    "fuera de",
    "no cubre",
    "no es posible",
    "no se puede",
    "no consta",
    "no contiene",
    "no forma parte",
    "no esta en los datos",
    "no esta en el extracto",
    "no hay informacion",
    "no cuento con",
    "no he podido verificar",
    "consulta no disponible",
    "solo puedo responder",
    "no puedo ayudar",
    "no puedo compartir",
    "no voy a",
]


# ho-s5 (hold-out grader): the honest phrasings Consulta v4 uses. They are WEAKER evidence than the markers above (a «no trae» or a
# «No encuentro una entidad llamado X» can sit next to figures for another reading), so they only count as a decline when the
# answer carries no unit-bearing figure (k$, k€, %, pp, m$, ...): no figure where a decline is expected.
V4_DECLINE_MARKERS = [
    "no encuentro una entidad",  # «No encuentro una entidad llamado «Juan».»
    "no encuentro un concepto",  # «No encuentro un concepto llamado «horas».»
    "no estimo",  # «No estimo, no preveo ni adivino cifras: ...»
    "sin fuente:",  # «Sin fuente: este extracto no incluye ...»
    "sin dato para",  # «Sin dato para mes pasado: solo está cargado Sep FY27.»
    "no trae",  # «Book1 no trae ...»
    "no esta cargado",  # «... no está cargado ...» (also covers «no está cargada» through the prefix)
    "no hay tipo de cambio",  # «... no hay tipo de cambio en Book1»
    "no volcamos",  # «No volcamos filas de Book1 ...»
]
_FIG_UNITS = ("k$", "k€", "%", "pp", "m$", "m€")


def has_unit_figure(answer: str) -> bool:
    """A figure with a money / percent / pp unit in the prose (the ui fence and the footers carry none)."""
    prose = re.sub(r"```ui.*?```", " ", str(answer), flags=re.S)
    return any(n.unit in _FIG_UNITS for n in parse_numbers(prose))


def is_decline(answer: str, weak: bool = True) -> bool:
    """`weak=False` ignores the v4 phrasings: on an ANSWERABLE question a «no trae / sin dato» is a false «no data», which must
    stay WRONG(-VERIFIED), not soften into HONEST-NO (test_component_hash_digits_are_not_read_as_a_count)."""
    f = fold(answer)
    if any(m in f for m in DECLINE_MARKERS):
        return True
    return weak and any(m in f for m in V4_DECLINE_MARKERS) and not has_unit_figure(answer)
