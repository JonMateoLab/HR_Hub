"""Attrition engine: headcount and attrition rates from the flat «HC & Attrition» export (see ``source``).

Deterministic, read-only. Every figure is a number of the file or the one ratio recalculated here (the rates), from the file's own
separations and average active headcount:

* ``rate = separations / average active headcount x (12 / months)``: the 1-month and 3-month rates are annualised, the 12-month one
  is as it stands (checked against the rates the file prints, to the sixth decimal);
* total = voluntary + involuntary; a blank measure is zero;
* a selection is a country (or all), a path Org 2 > Org 3 > Org 4 > Org 5 (each needs the one above) and a level group, and they
  cross freely. With no level the figures are the stored totals of the unit, summed over the countries (the average headcount of
  separate countries adds up). With a level the headcount and separations are the sum of the finest rows (exact); the file gives no
  average headcount per level inside a unit, so that one is the unit's own, shared out in proportion to the finest rows' - the
  rates by level are marked as estimates;
* units the portal does not show (hidden_units.yaml) are inside every total and are never listed.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from app.attrition.source import ORG, AttritionFile, Cube, month_label

LEVELS = ("Accenture Leadership", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate")
WINDOWS = (("1m", 1), ("3m", 3), ("12m", 12))
KINDS = ("voluntary", "involuntary", "total")
ROOT = "SPP"
ORG_LABELS = ("Org Unit 2", "Org Unit 3", "Org Unit 4", "Org Unit 5")
SUMS = ("beginning_fy_hc", "end_of_current_month_hc", "monthly_hc_growth", "in_quarter_hc_growth")
AVGS = tuple(f"active_average_headcount_{w}" for w, _ in WINDOWS)
SEPS = tuple(f"{k}_separations_{w}" for k in ("voluntary", "involuntary") for w, _ in WINDOWS)
RATES = tuple(f"{k}_attrition_{w}" for k in KINDS for w, _ in WINDOWS)


def _hidden() -> frozenset[str]:
    from app.cargable import views

    return views.hidden_units()


def _figures(sums: dict[str, float], estimated: bool = False) -> dict[str, Any]:
    """The figures of one aggregate: stock, growth and, per kind and window, the separations and the recalculated rate."""
    begin, end = sums["beginning_fy_hc"], sums["end_of_current_month_hc"]
    monthly, quarter = sums["monthly_hc_growth"], sums["in_quarter_hc_growth"]
    out: dict[str, Any] = {
        "hc_begin": begin,
        "hc_end": end,
        "monthly_growth": monthly,
        "monthly_growth_pct": monthly / (end - monthly) if end - monthly else None,
        "quarter_growth": quarter,
        "quarter_growth_pct": quarter / (end - quarter) if end - quarter else None,
        "year_growth": end - begin,  # the file has no «in year» column: the fiscal year so far
        "year_growth_pct": (end - begin) / begin if begin else None,
        "estimated": estimated,
    }
    for w, months in WINDOWS:
        avg = sums[f"active_average_headcount_{w}"]
        out[f"avg_hc_{w}"] = avg
        vol, inv = sums[f"voluntary_separations_{w}"], sums[f"involuntary_separations_{w}"]
        for kind, n in (("voluntary", vol), ("involuntary", inv), ("total", vol + inv)):
            out[f"{kind}_{w}"] = {"n": n, "rate": n / avg * 12 / months if avg else None}
    return out


class Attrition:
    def __init__(
        self,
        cube: Cube,
        as_of: date,
        files: list[AttritionFile] | None = None,
        problems: list[tuple[str, str]] | None = None,
    ):
        self.nodes, self.leaves = cube.nodes, cube.leaves
        self.cube = cube
        self.as_of = as_of
        self.month = f"{as_of.year}-{as_of.month:02d}"
        self.files = files or []
        self.problems = problems or []  # (file name, why it was not used)
        self.countries = sorted(self.nodes.loc[self.nodes["depth"] == 0, "country"].unique())

    # ---------------------------------------------------------------- selections
    def _nodes(self, country: str | None, path: tuple[str, ...]) -> pd.DataFrame:
        n = self.nodes[self.nodes["depth"] == len(path)]
        for key, name in zip(ORG, path, strict=False):
            n = n[n[key] == name]
        return n if country is None else n[n["country"] == country]

    def _leaves(self, country: str | None, path: tuple[str, ...], level: str | None) -> pd.DataFrame:
        g = self.leaves
        for key, name in zip(ORG, path, strict=False):
            g = g[g[key] == name]
        if country is not None:
            g = g[g["country"] == country]
        return g if level is None else g[g["level"] == level]

    def _sum(self, df: pd.DataFrame) -> dict[str, float]:
        cols = (*SUMS, *AVGS, *SEPS)
        return {c: float(df[c].sum()) if c in df else 0.0 for c in cols}

    def figures(self, country: str | None, path: tuple[str, ...], level: str | None) -> dict[str, Any] | None:
        """The figures of a selection; ``None`` if the file has nobody there."""
        nodes = self._nodes(country, path)
        if level is None:
            return _figures(self._sum(nodes)) if len(nodes) else None
        leaves = self._leaves(country, path, level)
        if not len(leaves):
            return None
        s = self._sum(leaves)
        every = self._sum(self._leaves(country, path, None))
        node = self._sum(nodes) if len(nodes) else every
        for a in AVGS:  # the unit's average headcount, shared out as the finest rows share theirs
            s[a] = node[a] * s[a] / every[a] if every[a] else 0.0
        return _figures(s, estimated=True)

    # ---------------------------------------------------------------- what the filters offer
    def _children(self, country: str | None, path: tuple[str, ...]) -> list[str]:
        n = self.nodes[self.nodes["depth"] == len(path) + 1]
        for key, name in zip(ORG, path, strict=False):
            n = n[n[key] == name]
        if country is not None:
            n = n[n["country"] == country]
        hidden = _hidden()
        names = n[ORG[len(path)]].dropna().unique() if len(path) < 4 else []
        return sorted(x for x in names if x not in hidden)

    def options(
        self,
        country: str | None = None,
        org2: str | None = None,
        org3: str | None = None,
        org4: str | None = None,
        org5: str | None = None,
    ) -> dict[str, Any]:
        """Each Org Unit level offers what lies inside the ones chosen above it (and inside the country, if any)."""
        out: dict[str, Any] = {"countries": self.countries, "levels": list(LEVELS)}
        path: tuple[str, ...] = ()
        for i, chosen in enumerate((org2, org3, org4, org5)):
            out[f"org{i + 2}"] = self._children(country, path)
            if not chosen:
                break
            path = (*path, chosen)
        for i in range(len(path) + 1, 4):
            out.setdefault(f"org{i + 2}", [])
        out.setdefault("org5", [])
        return out

    def units(self) -> dict[str, list[tuple[str, ...]]]:
        """Every unit name the portal shows and where it is (a name can sit under several parents): for Ask."""
        hidden, found = _hidden(), {}
        for _, r in self.nodes[self.nodes["depth"] > 0].drop_duplicates(subset=list(ORG)).iterrows():
            path = tuple(r[k] for k in ORG if isinstance(r[k], str) and r[k])
            if any(p in hidden for p in path):
                continue
            found.setdefault(path[-1], []).append(path)
        return found

    def meta_view(self) -> dict[str, Any]:
        return {
            "month": self.month,
            "month_label": month_label(self.month),
            "as_of": self.as_of.isoformat(),
            "countries": self.countries,
            "files": [
                {"name": f.path.name, "month": f.month, "as_of": f.as_of.isoformat(), "rows": f.rows}
                for f in self.files
            ],
            "problems": [{"name": n, "why": w} for n, w in self.problems],
        }

    # ---------------------------------------------------------------- the view
    def _check(self, country: str | None, path: tuple[str, ...], level: str | None) -> None:
        hidden = _hidden()
        for p in path:
            if p in hidden:
                raise LookupError(f"No data is shown for {p}")
        if country is not None and country not in self.countries:
            raise LookupError(f"«{country}» is not a country of the file")
        if level is not None and level not in LEVELS:
            raise LookupError(f"«{level}» is not a level group")
        if len(self._nodes(None, path)) == 0:
            raise LookupError(f"«{' › '.join(path)}» is not in the file")
        if len(self._nodes(country, path)) == 0:
            raise LookupError(f"{' › '.join(path) or 'The file'} has nobody in {country}")

    def attrition_view(
        self,
        country: str | None = None,
        org2: str | None = None,
        org3: str | None = None,
        org4: str | None = None,
        org5: str | None = None,
        level: str | None = None,
    ) -> dict[str, Any]:
        chosen = [org2, org3, org4, org5]
        path = tuple(x for x in chosen if x)
        if len(path) != next((i for i, x in enumerate(chosen) if not x), 4) or (
            path and chosen[: len(path)] != list(path)
        ):
            raise LookupError(
                "Each Org Unit level needs the one above it: Org 3 needs Org 2, Org 4 needs Org 3, Org 5 needs Org 4"
            )
        self._check(country, path, level)
        kpi = self.figures(country, path, level)
        if kpi is None:
            raise LookupError(
                f"{' › '.join(path) or 'The file'} has no {level} people"
                + (f" in {country}" if country else "")
            )
        hidden = _hidden()
        children = []
        for name in self._children(country, path):
            f = self.figures(country, (*path, name), level)
            if f is not None and (
                f["hc_end"] or f["hc_begin"] or f["total_12m"]["n"]
            ):  # a unit with nobody and nobody left is not listed
                children.append({"label": name, **f})
        children.sort(key=lambda r: -(r["hc_end"] or 0))
        countries = []
        if country is None:
            for c in self.countries:
                f = self.figures(c, path, level)
                if f is not None:
                    countries.append({"label": c, **f})
            countries.sort(key=lambda r: -(r["hc_end"] or 0))
        levels = [{"label": lv, **f} for lv in LEVELS if (f := self.figures(country, path, lv)) is not None]
        total = self.figures(country, path, None)
        if total is not None:
            levels.append({"label": "Total", **total})
        label = " › ".join(path) if path else "All Org Units"
        label += "".join(f" · {x}" for x in (country, level) if x)
        below = ORG_LABELS[len(path)] if len(path) < 4 else None
        return {
            "month": self.month,
            "month_label": month_label(self.month),
            "as_of": self.as_of.isoformat(),
            "label": label,
            "filters": {
                "country": country,
                "org2": org2,
                "org3": org3,
                "org4": org4,
                "org5": org5,
                "level": level,
            },
            "kpi": kpi,
            "levels": levels,
            "tables": {
                "children": {
                    "title": below,
                    "rows": children,
                    "hidden_inside": not hidden.isdisjoint(self._all_children(country, path)),
                },
                "country": {"rows": countries},
            },
        }

    def _all_children(self, country: str | None, path: tuple[str, ...]) -> set[str]:
        n = self.nodes[self.nodes["depth"] == len(path) + 1]
        for key, name in zip(ORG, path, strict=False):
            n = n[n[key] == name]
        if country is not None:
            n = n[n["country"] == country]
        return set(n[ORG[len(path)]].dropna()) if len(path) < 4 else set()
