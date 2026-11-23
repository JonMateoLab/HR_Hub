"""Post-answer verification (TDS §7, ADR-0006/0007): the LLM never computes, so every figure it writes must be
a figure some tool returned in the same session.

Rules (any failure -> verified=False; the API hides the answer):
  1. every number in answer_md appears (after es-ES / en rounding normalisation, sign-insensitive) in some tool
     result of the session, or in the question / tool arguments (counts such as "top 3");
  2. every ```ui / ```chart id is a component registered by a tool in this session;
  3. no GFM table with digits (figures belong in engine-built `table` components, not typed by the LLM);
  4. no `<spp_data>` fence of the untrusted-label wrapper left in the visible text.

TRACE: REQ FR-11, FR-13 (TDS §7); NFR-07; ADR-0006, ADR-0007
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

_FENCE = re.compile(r"```[ \t]*(\w+)?[ \t]*\n?(.*?)```", re.S)
_UI_FENCE = re.compile(r"```[ \t]*(ui|chart)\s*(\{.*?\})\s*```", re.S)
_ANY_FENCE = re.compile(r"```[ \t]*(ui|chart)\b", re.I)
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_URL = re.compile(r"https?://\S+|/explore/\S+|/lens/\S+")
_LIST_MARK = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+", re.M)
_NUM = re.compile(r"(?<![\w.,/#-])[−–-]?\d[\d.,]*")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$", re.M)
_YEAR = re.compile(r"^(19|20)\d{2}$")


@dataclass
class Verification:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    unverified_numbers: list[str] = field(default_factory=list)
    unknown_ids: list[str] = field(default_factory=list)
    component_ids: list[str] = field(default_factory=list)


def candidates(token: str) -> list[tuple[float, int]]:
    """Numeric readings (value, decimals) of a token, covering es-ES ('5.372,28') and en ('5,372.28')."""
    s = token.lstrip("−–-+").rstrip(".,")
    if not s or not s[0].isdigit():
        return []
    out: list[tuple[float, int]] = []

    def add(txt: str) -> None:
        try:
            dec = len(txt.split(".")[1]) if "." in txt else 0
            out.append((float(txt), dec))
        except ValueError:
            pass

    if "," in s and "." in s:
        dec_sep = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec_sep == "," else ","
        add(s.replace(thou, "").replace(dec_sep, "."))
    elif "," in s:
        add(s.replace(",", "."))  # es-ES decimal
        if re.fullmatch(r"\d{1,3}(,\d{3})+", s):
            add(s.replace(",", ""))  # en thousands
    elif "." in s:
        add(s)  # en decimal
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            add(s.replace(".", ""))  # es thousands
    else:
        add(s)
    return out


def numbers_in(text: str) -> list[str]:
    return [m.group(0).rstrip(".,") for m in _NUM.finditer(text)]


def _walk_numbers(obj: Any, out: list[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, int | float):
        out.append(abs(float(obj)))
    elif isinstance(obj, str):
        for tok in numbers_in(obj):
            out.extend(abs(v) for v, _ in candidates(tok))
    elif isinstance(obj, dict):
        for v in obj.values():
            _walk_numbers(v, out)
    elif isinstance(obj, list | tuple):
        for v in obj:
            _walk_numbers(v, out)


def corpus(tool_calls: list[dict[str, Any]], question: str = "") -> list[float]:
    """Every number the model was legitimately given: tool results + tool arguments + the question itself."""
    out: list[float] = []
    for c in tool_calls:
        _walk_numbers(c.get("result"), out)
        _walk_numbers(c.get("args"), out)
    _walk_numbers(question, out)
    return sorted(set(out))


def _matches(cands: list[tuple[float, int]], pool: list[float]) -> bool:
    for val, dec in cands:
        tol = 0.5 * 10**-dec + 1e-9
        if any(abs(p - val) <= tol for p in pool):
            return True
    return False


def prose_for_numbers(answer_md: str) -> str:
    """answer_md minus code fences, link targets, URLs and list markers: what is left is prose with figures."""
    t = _FENCE.sub(" ", answer_md)
    t = _LINK_TARGET.sub("]", t)
    t = _URL.sub(" ", t)
    return _LIST_MARK.sub("", t)


def tables_with_digits(answer_md: str) -> bool:
    t = _FENCE.sub(" ", answer_md)
    lines = t.splitlines()
    for i, ln in enumerate(lines):
        if _TABLE_SEP.match(ln) and i > 0:
            block = [lines[i - 1]]
            j = i + 1
            while j < len(lines) and "|" in lines[j]:
                block.append(lines[j])
                j += 1
            if any(ch.isdigit() for ch in " ".join(block)):
                return True
    return False


def referenced_ids(answer_md: str) -> tuple[list[str], list[str]]:
    """(ids referenced by ```ui/chart fences, malformed fences)."""
    ids: list[str] = []
    for m in _UI_FENCE.finditer(answer_md):
        try:
            ids.append(str(json.loads(m.group(2))["id"]))
        except (ValueError, KeyError, TypeError):
            ids.append("<malformed>")
    n_all = len(_ANY_FENCE.findall(answer_md))
    bad = ["<malformed>"] * max(0, n_all - len(ids))
    return ids, bad


def verify(
    answer_md: str, tool_calls: list[dict[str, Any]], registry: dict[str, Any], question: str = ""
) -> Verification:
    reasons: list[str] = []
    ids, bad = referenced_ids(answer_md)
    unknown = [i for i in ids if i not in registry] + bad
    if unknown:
        reasons.append(f"componente desconocido: {', '.join(unknown)}")
    if re.search(r"</?spp_data", answer_md, re.I):
        reasons.append("etiqueta <spp_data> del vallado de datos en la respuesta visible")
    if tables_with_digits(answer_md):
        reasons.append("tabla Markdown con cifras escritas por el LLM (usar make_table)")
    pool = corpus(tool_calls, question)
    missing: list[str] = []
    for tok in numbers_in(prose_for_numbers(answer_md)):
        cands = candidates(tok)
        if not cands:
            continue
        if _YEAR.match(tok.lstrip("−–-")):
            continue
        if not _matches(cands, pool):
            missing.append(tok)
    if missing:
        reasons.append(f"cifras sin respaldo en ninguna herramienta: {', '.join(missing[:8])}")
    seen: list[str] = []
    for i in ids:
        if i in registry and i not in seen:
            seen.append(i)
    return Verification(not reasons, reasons, missing, unknown, seen)
