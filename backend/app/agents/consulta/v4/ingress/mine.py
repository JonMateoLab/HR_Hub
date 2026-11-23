"""«Mi bloque» / «mis clientes»: the possessive is the user's block (decisión del controller 2026-11-04, ISSUE-065).

The possessive is resolved BEFORE the question is read, against the block(s) the user store gives the request's user
(`context["_user_blocks"]`, set server-side from `blocks_of(current_user)`, ADR-0036): the question the engine reads
names the block («mis clientes» -> «los clientes del bloque NS»), so the whole pipeline (mentions, plan, verifier)
works on a perimeter the user can see. Pure text: no I/O here.

TRACE: ADR-0036; ADR-0029; docs/design/18-CONSULTA-V3-DESIGN.md §4.5
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_MINE = re.compile(r"(?<!\w)(?:mis?|m[ií]o|m[ií]os|m[ií]a|m[ií]as)(?!\w)", re.IGNORECASE)
_OWN_BLOCK = re.compile(r"(?<!\w)mi[s]?\s+(?:bloque|bloques|cartera|carteras)(?!\w)", re.IGNORECASE)
_NOUN = r"(?:clientes?|cuentas?|alertas?|acciones|top\s+clients?)"
_NP = re.compile(rf"(?<!\w)(mis?)\s+((?:[\w&]+\s+){{0,3}}?)({_NOUN})(?!\w)", re.IGNORECASE)


# «cuántos clientes tengo con …» / «qué alertas tengo»: the first person owns the thing, with no «mi» (ISSUE-084)
_HAVE = re.compile(rf"(?<!\w)(?P<noun>{_NOUN})\s+tengo(?!\w)", re.IGNORECASE)


def says_mine(text: str) -> bool:
    """The question uses «mi / mis / mío…», or «<clientes|cuentas|alertas> tengo»."""
    return _MINE.search(text) is not None or _HAVE.search(text) is not None


def owns_block(text: str, members: Iterable[str] = ()) -> bool:
    """«mi bloque» / «mi cartera» itself (ISSUE-085): another block named elsewhere («compara mi bloque con JC») is the OTHER
    side of the comparison, never a replacement of the user's own; «mi cartera JC» names the block right after the noun."""
    names = {m.casefold() for m in members}
    for m in _OWN_BLOCK.finditer(text):
        nxt = re.match(r"\s*([\w&]+)", text[m.end():])
        if not (nxt and nxt.group(1).casefold() in names):
            return True
    return False


_OTHER_SIDE = r"(?:compar\w*|vs\.?|versus|frente\s+a|contra|con|y|e|entre|respecto\s+a)"


def declared_block(text: str, members: Iterable[str]) -> str | None:
    """«NS: cómo va mi bloque», «mi bloque es MO»: the user says which block is theirs. The ONE block named in the question
    that is not the other side of a comparison («compara mi bloque con JC»: JC is the other side, not the user's). None when
    the question names none, several, or only other sides."""
    words = {m.casefold(): str(m) for m in members}
    named = {words[w.casefold()] for w in re.findall(r"[\w&]+", text) if w.casefold() in words}
    sides = {
        n
        for n in named
        if re.search(rf"(?<!\w){_OTHER_SIDE}\s+(?:(?:el|al|del)\s+)?(?:bloque\s+)?{re.escape(n)}(?!\w)", text, re.IGNORECASE)
    }
    own = named - sides
    return next(iter(own)).upper() if len(own) == 1 else None


_OWN_PHRASE = re.compile(r"(?:\bde\s+)?(?<!\w)mi[s]?\s+(?:bloque|bloques|cartera|carteras)(?!\w)(?:\s+(?:es|son|=)\b)?", re.IGNORECASE)


def drop_possessive(text: str) -> str:
    """The question with «mi bloque» left out when the block is named in it anyway: «mi bloque es MO, tengo X» -> «MO, tengo X»."""
    out = _OWN_PHRASE.sub(" ", text)
    return re.sub(r"\s+([,;:?!])", r"\1", re.sub(r"\s{2,}", " ", out)).strip()


def block_named(text: str, members: Iterable[str]) -> bool:
    """The user already names a block («mis clientes de NS»): what they say wins over the store."""
    words = {w.casefold() for w in re.findall(r"[\w&]+", text)}
    return any(m.casefold() in words for m in members)


def _article(noun: str, plural: bool) -> str:
    fem = noun.rstrip("s").lower().endswith(("a", "ción", "cion")) or noun.lower() == "acciones"
    return ("las" if plural else "la") if fem else ("los" if plural else "el")


def rewrite_mine(text: str, block: str) -> str:
    """The question with the possessive made explicit: «mi bloque» -> «el bloque NS»; «mis tres mayores clientes» ->
    «los tres mayores clientes del bloque NS»; anything else loses the possessive and gains «del bloque NS» at the end."""
    out = _OWN_BLOCK.sub(f"el bloque {block}", text)
    m = _NP.search(out)
    if m is not None:
        art = _article(m.group(3).split()[0], m.group(1).lower() == "mis")
        out = f"{out[: m.start()]}{art} {m.group(2)}{m.group(3)} del bloque {block}{out[m.end():]}"
    if _HAVE.search(out) and not _MINE.search(out):
        return _HAVE.sub(lambda m: f"{m.group('noun')} hay en el bloque {block}", out)
    if _MINE.search(out):
        tail = re.search(r"[?!.\s]*$", out)
        body = re.sub(r"\s{2,}", " ", _MINE.sub("", out[: tail.start()] if tail else out)).strip()
        out = f"{body} del bloque {block}{out[tail.start():] if tail else ''}"
    return out
