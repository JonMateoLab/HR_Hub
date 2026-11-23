#!/usr/bin/env python3
"""Structural audit for the SPP Monitor knowledge vault (python3 stdlib only).

Run after ANY vault edit:  python3 knowledge/_meta/audit.py   (from the project root)

Checks:
  FRONTMATTER  every note has type/title/slug/status/last_updated/tags; slug == filename
  UP           exactly one "## Up" section with exactly one wikilink (00-index.md exempt);
               leaf -> its branch MOC, MOC -> 00-index
  BROKEN_LINK  every wikilink resolves to a note
  MOC_SCOPE    a MOC links only to its own branch children (+ its Up)
  STAGGER      no leaf-to-leaf wikilink across branches (use relative markdown paths)
  COLLISION    no two notes share a basename
  ORPHAN       every note is listed in its branch MOC
  MOC_MISSING  every branch has 00-<branch>-MOC.md
  INDEX        00-index.md links every branch MOC

Wikilinks inside fenced code and inline code are ignored (illustrative examples).
Exit code = number of violations.
"""
from __future__ import annotations
import re, sys
from collections import defaultdict
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
BRANCHES = ("product", "architecture", "engines", "domain", "plans", "decisions", "reviews", "reference")
REQUIRED = ("type", "title", "slug", "status", "last_updated", "tags")
ROOT_INDEX = "00-index"
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
FENCE = re.compile(r"^```.*?^```", re.S | re.M)
INLINE = re.compile(r"`[^`\n]*`")
UP_SECTION = re.compile(r"^##\s+Up\s*$", re.M)


def strip_code(t: str) -> str:
    return INLINE.sub("", FENCE.sub("", t))


def links_in(t: str) -> list[str]:
    return [m.strip() for m in WIKILINK.findall(strip_code(t))]


def notes() -> list[Path]:
    out = []
    for p in sorted(VAULT.rglob("*.md")):
        rel = p.relative_to(VAULT).parts
        if "templates" in rel or "books" in rel:
            continue
        out.append(p)
    return out


def frontmatter(t: str) -> dict[str, str]:
    if not t.startswith("---"):
        return {}
    end = t.find("\n---", 3)
    if end == -1:
        return {}
    fm = {}
    for line in t[3:end].splitlines():
        if ":" in line and not line.startswith((" ", "-", "\t")):
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    return fm


def branch_of(p: Path):
    rel = p.relative_to(VAULT).parts
    return rel[0] if len(rel) > 1 and rel[0] in BRANCHES else None


def up_links(t: str) -> tuple[int, list[str]]:
    """(number of '## Up' headings, wikilinks inside the Up section)."""
    body = strip_code(t)
    heads = list(UP_SECTION.finditer(body))
    if not heads:
        return 0, []
    start = heads[0].end()
    nxt = re.search(r"^##\s", body[start:], re.M)
    section = body[start:start + nxt.start()] if nxt else body[start:]
    return len(heads), WIKILINK.findall(section)


def main() -> int:
    all_notes = notes()
    v: list[tuple[str, str, str]] = []

    def bad(kind, p, msg):
        v.append((kind, str(p.relative_to(VAULT)), msg))

    by_name = defaultdict(list)
    for p in all_notes:
        by_name[p.stem].append(p)
    for name, ps in by_name.items():
        if len(ps) > 1:
            for p in ps:
                bad("COLLISION", p, f"basename '{name}' used by {len(ps)} notes")
    by_slug = {n: ps[0] for n, ps in by_name.items()}

    moc_children: dict[str, set[str]] = {}
    for b in BRANCHES:
        moc = VAULT / b / f"00-{b}-MOC.md"
        if not moc.exists():
            v.append(("MOC_MISSING", f"{b}/", f"no 00-{b}-MOC.md"))
            moc_children[b] = set()
        else:
            moc_children[b] = set(links_in(moc.read_text(encoding="utf-8")))

    idx = VAULT / f"{ROOT_INDEX}.md"
    if idx.exists():
        il = set(links_in(idx.read_text(encoding="utf-8")))
        for b in BRANCHES:
            if f"00-{b}-MOC" not in il:
                bad("INDEX", idx, f"does not link 00-{b}-MOC")
    else:
        v.append(("INDEX", "00-index.md", "missing"))

    for p in all_notes:
        text = p.read_text(encoding="utf-8")
        stem, br = p.stem, branch_of(p)
        is_moc = stem.startswith("00-") and stem.endswith("-MOC")
        is_index = stem == ROOT_INDEX

        fm = frontmatter(text)
        if not fm:
            bad("FRONTMATTER", p, "no frontmatter block")
        else:
            for k in REQUIRED:
                if k not in fm:
                    bad("FRONTMATTER", p, f"missing key: {k}")
            if fm.get("slug") and fm["slug"] != stem:
                bad("FRONTMATTER", p, f"slug {fm['slug']!r} != filename {stem!r}")

        links = links_in(text)

        if not is_index:
            n_up, ups = up_links(text)
            expected = ROOT_INDEX if (is_moc or br is None) else f"00-{br}-MOC"
            if n_up != 1:
                bad("UP", p, f"{n_up} '## Up' sections (need exactly 1)")
            elif len(ups) != 1:
                bad("UP", p, f"Up section has {len(ups)} wikilinks (need exactly 1)")
            elif ups[0].strip() != expected:
                bad("UP", p, f"Up points to [[{ups[0]}]], expected [[{expected}]]")

        for t in links:
            if t not in by_slug:
                bad("BROKEN_LINK", p, f"[[{t}]] does not resolve")
                continue
            tp = by_slug[t]
            if is_moc:
                allowed = (t == ROOT_INDEX) or (branch_of(tp) == br and t != f"00-{br}-MOC")
                if not allowed:
                    bad("MOC_SCOPE", p, f"MOC links [[{t}]] outside its branch children + Up")
            elif br and not is_index:
                tb = branch_of(tp)
                if tb and tb != br and not tp.stem.endswith("-MOC"):
                    bad("STAGGER", p, f"cross-branch wikilink [[{t}]] ({br} -> {tb}); use a relative markdown path")
                elif tb and tb != br:
                    bad("STAGGER", p, f"leaf links another branch MOC [[{t}]]; only the Up link may leave the branch")

        if br and not is_moc and stem not in moc_children.get(br, set()):
            bad("ORPHAN", p, f"not listed in 00-{br}-MOC.md")

    if v:
        w = max(len(k) for k, _, _ in v)
        print(f"{'CHECK':<{w}}  {'NOTE':<55}  DETAIL")
        print("-" * (w + 70))
        for k, n, m in v:
            print(f"{k:<{w}}  {n:<55}  {m}")
        print(f"\n{len(v)} violation(s).")
    else:
        print(f"OK: {len(all_notes)} notes, 0 violations.")
    return len(v)


if __name__ == "__main__":
    sys.exit(min(main(), 255))
