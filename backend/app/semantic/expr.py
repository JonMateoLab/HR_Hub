"""Mini-language of the v3 catalog's derived measures: ``sum``, ``sub``, ``div``, ``const`` over measure names.

Why a language and not Python: the catalog (YAML) decides what a derived measure is, the formulas run on the
SUMS of a group (K-013) and the unit of every formula is checked when the catalog loads, so a formula that
mixes k$ with k€ breaks start-up and its test (non-negotiable 4) instead of producing a wrong figure later.

Grammar (leaf names may contain spaces and balanced parentheses, e.g. ``Revenue B/(W) Plan``)::

    expr := fn '(' expr (',' expr)* ')' | const '(' number ')' | NAME
    fn   := sum | sub | div

``div`` follows the Excel guard of kpis.py: ``den == 0 -> 0`` plus a ``ns`` (not significant) flag.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.2; K-013, K-030
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

FUNCS = ("sum", "sub", "div", "const")
MONEY = ("k$", "k€")


class ExprError(ValueError):
    """Malformed formula or unit error (raised at catalog load, never at question time)."""


@dataclass(frozen=True)
class Leaf:
    name: str


@dataclass(frozen=True)
class Const:
    value: float


@dataclass(frozen=True)
class Call:
    fn: str  # sum | sub | div
    args: tuple[Node, ...]


Node = Leaf | Const | Call


# ---------------------------------------------------------------- parsing
def parse(text: str) -> Node:
    node, pos = _parse(text, 0, top=True)
    if text[pos:].strip():
        raise ExprError(f"unexpected trailing text in {text!r}: {text[pos:]!r}")
    return node


def _skip(s: str, i: int) -> int:
    while i < len(s) and s[i] == " ":
        i += 1
    return i


def _parse(s: str, i: int, *, top: bool = False) -> tuple[Node, int]:
    i = _skip(s, i)
    for fn in FUNCS:
        if s.startswith(fn + "(", i):
            i += len(fn) + 1
            if fn == "const":
                j = s.index(")", i)
                try:
                    return Const(float(s[i:j])), j + 1
                except ValueError as e:
                    raise ExprError(f"bad const in {s!r}") from e
            args: list[Node] = []
            while True:
                a, i = _parse(s, i)
                args.append(a)
                i = _skip(s, i)
                if i >= len(s):
                    raise ExprError(f"unclosed call in {s!r}")
                if s[i] == ",":
                    i += 1
                    continue
                if s[i] == ")":
                    i += 1
                    break
                raise ExprError(f"unexpected {s[i]!r} in {s!r}")
            if fn in ("sub", "div") and len(args) != 2:
                raise ExprError(f"{fn} takes exactly 2 arguments in {s!r}")
            if fn == "sum" and len(args) < 2:
                raise ExprError(f"sum takes 2+ arguments in {s!r}")
            return Call(fn, tuple(args)), i
    # leaf: up to the next top-level ',' or unmatched ')'
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c == "(":
            depth += 1
        elif c == ")":
            if depth == 0:
                break
            depth -= 1
        elif c == "," and depth == 0:
            break
        j += 1
    name = s[i:j].strip()
    if depth != 0:
        raise ExprError(f"unbalanced parentheses in {s!r}")
    if not name:
        raise ExprError(f"empty operand in {s!r}")
    return Leaf(name), j


def leaves(node: Node) -> list[str]:
    """Names referenced by the formula, in order of appearance (with repeats removed)."""
    if isinstance(node, Leaf):
        return [node.name]
    if isinstance(node, Const):
        return []
    out: list[str] = []
    for a in node.args:
        for n in leaves(a):
            if n not in out:
                out.append(n)
    return out


# ---------------------------------------------------------------- evaluation
def evaluate(node: Node, value_of: Callable[[str], float]) -> tuple[float, bool]:
    """(value, ns). ``value_of`` returns the group SUM of a base measure (derived names are expanded by the caller)."""
    if isinstance(node, Leaf):
        return float(value_of(node.name)), False
    if isinstance(node, Const):
        return node.value, False
    vals = [evaluate(a, value_of) for a in node.args]
    ns = any(v[1] for v in vals)
    xs = [v[0] for v in vals]
    if node.fn == "sum":
        return sum(xs), ns
    if node.fn == "sub":
        return xs[0] - xs[1], ns
    if xs[1] == 0:  # div: the literal Excel guard IF(den=0, 0, num/den) + the n/s flag
        return 0.0, True
    return xs[0] / xs[1], ns


# ---------------------------------------------------------------- unit check
def unit_of(node: Node, unit_of_name: Callable[[str], str | None], declared: str | None = None) -> str | None:
    """Unit of a formula, or None for a pure constant. Raises ExprError on k$/k€ mixing or unit mismatch.

    sum/sub need equal units. ``div``: same currency over same currency is a pure ratio (declared ``ratio`` or
    ``months``); other equal units give ``ratio``; anything else is a mismatch.
    """
    if isinstance(node, Leaf):
        u = unit_of_name(node.name)
        if u is None:
            raise ExprError(f"unknown measure {node.name!r}")
        return u
    if isinstance(node, Const):
        return None
    us = [unit_of(a, unit_of_name) for a in node.args]
    known = [u for u in us if u is not None]
    if node.fn in ("sum", "sub"):
        if len(set(known)) > 1:
            raise ExprError(f"{node.fn} mixes units {sorted(set(known))}")
        return known[0] if known else None
    a, b = us
    if a in MONEY and b in MONEY and a != b:
        raise ExprError(f"div mixes {a} with {b}")
    if a is not None and b is not None and a != b:
        raise ExprError(f"div of {a} by {b} has no defined unit")
    if a in MONEY:
        return declared if declared in ("ratio", "months") else "ratio"
    return "ratio"


def check_unit(text: str, unit_of_name: Callable[[str], str | None], declared: str | None) -> str | None:
    """Parse + unit-check ``text``; with ``declared`` the result must agree (money/money may declare ratio|months)."""
    node = parse(text)
    u = unit_of(node, unit_of_name, declared)
    if declared is not None and u is not None and u != declared:
        raise ExprError(f"{text!r} has unit {u} but declares {declared}")
    return u


def as_sums(sums: Mapping[str, float]) -> Callable[[str], float]:
    return lambda n: float(sums.get(n, 0.0))
