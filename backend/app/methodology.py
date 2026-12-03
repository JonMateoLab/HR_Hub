"""Data quality of every area, calculated live from the files that are loaded now (``GET /api/methodology/quality``).

The written methodology (definitions, sources, limits) lives in the portal, in ``frontend/src/lib/methodology.ts``; this module
supplies the part that changes with the data: which files are loaded, and whether the figures they produce hold together.
Every area adds its own checks here. **Each new area needs an entry in both places** (a test fails if one is missing).

A check is ``{id, label, status, detail}``; ``status`` is ``ok``, ``warn``, ``fail`` or ``info`` (a fact worth knowing that is
neither good nor bad). A check that cannot run reports the reason as ``fail`` instead of disappearing.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request

log = logging.getLogger(__name__)

TOLERANCE = 0.5  # people: a headcount or a count that differs by less than this is the same figure


def check(cid: str, label: str, status: str, detail: str) -> dict[str, str]:
    return {"id": cid, "label": label, "status": status, "detail": detail}


def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def _pct(x: float) -> str:
    return f"{x * 100:.1f} %".replace(".", ",")


def _area(
    area_id: str,
    name: str,
    status: str,
    sources: list[dict[str, Any]],
    checks: list[dict[str, str]],
    reconciliation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by = {s: sum(1 for c in checks if c["status"] == s) for s in ("ok", "warn", "fail", "info")}
    return {
        "id": area_id,
        "name": name,
        "status": status,
        "sources": sources,
        "checks": checks,
        "summary": by,
        "reconciliation": reconciliation,
    }


def _unavailable(area_id: str, name: str, why: str) -> dict[str, Any]:
    return _area(area_id, name, "live", [], [check("available", "The area's data can be read", "fail", why)])


# ------------------------------------------------------------------------------------------------------- Chargeability
CHG_LABELS = {
    "category-overflow": "Chargeable + non-chargeable categories fit in the available hours",
    "detail-coverage": "Detail fields filled in (country, level, job family, industry)",
    "no-goal": "Leaves with chargeability and a target",
    "qtd-hours-without-fte": "Leaves with hours and FTE",
    "chg-matches-source": "Chargeability recalculated equals the source's",
    "duplicate-keys": "No duplicate rows",
    "leaf-sum-equals-root": "The leaves add up to the root total",
    "single-date": "One snapshot date per file",
    "unit-with-people": "Units that must have no people",
}


def _chg_label(cid: str) -> str:
    base, _, period = cid.partition(":")
    return CHG_LABELS.get(base, base.replace("-", " ").capitalize()) + (f" ({period})" if period else "")


def _fte(x: float) -> str:
    return f"{x:,.1f}".replace(",", "@").replace(".", ",").replace("@", ".")


def _recon_check(recon: dict[str, Any]) -> dict[str, str]:
    """The last line of the funnel against the sheet's own total row: the engine never reads that row as a figure."""
    steps = recon.get("steps") or []
    bad = [p for p in recon.get("periods", []) if abs(p["diff_fte"]) > TOLERANCE]
    said = "; ".join(f"{p['period']} {_fte(p['published_fte'])} against {_fte(p['source_total_fte'])}" for p in recon.get("periods", []))
    start = steps[0]["rows"] if steps else 0
    return check(
        "reconciliation",
        "The published population is reachable from the raw file",
        "fail" if bad else "ok",
        f"{_n(start)} rows in the sheet to {_n(recon.get('leaves', 0))} published leaves; FTE published against the "
        f"sheet's own total row: {said}.",
    )


def chargeability(request: Request) -> dict[str, Any]:
    try:
        repo = request.app.state.repo
        from app.cargable import views

        load = repo.get(None, None)
        q = views.quality(load)
        man = q["manifest"]
        sources = [
            {
                "label": "Detalle Cargable (latest cut)",
                "file": man.get("source_file"),
                "as_of": (man.get("as_of") or [None])[0],
                "rows": man.get("rows_fact"),
                "note": f"{man.get('rows_source')} source rows; {len(repo.cuts())} cuts published",
            }
        ]
        checks = [
            check(c["id"], _chg_label(c["id"]), c["status"], c.get("detail", "")) for c in q["dq"]["checks"]
        ]
        recon = man.get("reconciliation")
        if recon:
            checks.append(_recon_check(recon))
        return _area("chargeability", "Chargeability", "live", sources, checks, recon)
    except Exception as e:  # noqa: BLE001 - the page must still show the other areas
        log.warning("Methodology: Chargeability checks failed", exc_info=True)
        return _unavailable("chargeability", "Chargeability", str(e))


# ---------------------------------------------------------------------------------------------------------- HC Plan
def hcplan_checks(plan: Any) -> list[dict[str, str]]:
    from app.hcplan.engine import TOTAL_KEY

    seg = plan.segments()["rows"]
    total = next(r for r in seg if r["key"] == TOTAL_KEY)
    five = [r for r in seg if r["key"] != TOTAL_KEY and not r["memo"]]  # the Boslan line lives inside the MU
    out = []
    for fy_key, fy_name in (("cur", "plan year"), ("prior", "year before")):
        bad = []
        for metric in ("beg", "end", "tot_j", "tot_a"):
            s = sum(r[fy_key][metric] for r in five)
            if abs(s - total[fy_key][metric]) > TOLERANCE:
                bad.append(f"{metric}: total {_n(total[fy_key][metric])} against {_n(s)}")
        out.append(
            check(
                f"total-is-the-five-segments-{fy_key}",
                f"Total is the sum of the five segments ({fy_name})",
                "fail" if bad else "ok",
                "; ".join(bad)
                or f"start, end, joiners and exits of the total equal the five segments added ({_n(total[fy_key]['end'])} people at the end).",
            )
        )
    meta = plan.meta_view()
    periods = meta["periods"]
    actual = [p for p in periods if p["actual"]]
    out.append(
        check(
            "actuals",
            "Actuals followed by plan",
            "ok" if actual and len(actual) < len(periods) else "warn",
            f"{len(actual)} of {len(periods)} periods are actuals (through {meta['actuals_through']}); the rest is plan.",
        )
    )
    gaps = [p["label"] for p in periods if p["kind"] == "quarter"]
    out.append(
        check(
            "quarters",
            "Quarters without months",
            "info",
            f"{', '.join(gaps) or 'none'} come as quarter totals in the export, so they are periods of their own.",
        )
    )
    out.append(
        check(
            "units",
            "Org Unit L3 listed",
            "info",
            f"{len(plan.units())} units of the MU can be listed; hidden units are inside the totals only.",
        )
    )
    out.append(_full_year_check())
    return out


def _full_year_check() -> dict[str, str]:
    """The ATP variations table comes from the team's dashboard file, not from the ATP export: its totals must equal the sum of their rows."""
    from app.hcplan import variations
    from app.hcplan.source import SourceError

    title = "ATP variations table (dashboard file)"
    try:
        fy = variations.load()
    except (SourceError, FileNotFoundError) as e:
        return check("full-year", title, "warn", f"The ATP variations table has no data: {e}")
    bad = [c["id"] for c in fy.checks if not c["ok"]]
    if bad:
        return check("full-year", title, "fail", f"{fy.file}: the total does not equal the sum of its rows for {', '.join(bad)}.")
    return check("full-year", title, "ok", f"{fy.file} (ATP export of {fy.stamp or 'unknown date'}): commitment and current totals equal the sum of their rows.")


def hcplan(request: Request) -> dict[str, Any]:
    try:
        plan = request.app.state.hcplan.get()
        meta = plan.meta_view()
        sources = [
            {
                "label": "ATP Data Export",
                "file": meta["file"],
                "as_of": meta["as_of"],
                "rows": int(len(plan.f)),
                "note": f"{meta['fy_label']} against {meta['prior_label']}; actuals through {meta['actuals_through']}",
            }
        ]
        return _area("hc-plan", "HC Plan", "live", sources, hcplan_checks(plan))
    except Exception as e:  # noqa: BLE001
        log.warning("Methodology: HC Plan checks failed", exc_info=True)
        return _unavailable("hc-plan", "HC Plan", str(e))


# ------------------------------------------------------------------------------------------------- Talent Acquisition
def talent_checks(eng: Any, month: str | None = None, hc: Any = None) -> list[dict[str, str]]:
    m = eng._pick(month)  # noqa: SLF001
    f = eng.frames[m]
    v = eng.recruiting_view(m)
    out = []
    total = v["kpi"]["total_positions"]
    bad = [d["title"] for d in v["dims"] if d["total"]["total"] != total]
    out.append(
        check(
            "positions-reconcile",
            "Positions tables add up",
            "fail" if bad else "ok",
            (
                f"these tables differ from {_n(total)}: {', '.join(bad)}"
                if bad
                else f"the four tables (Org Unit L3, skill, level, city) total {_n(total)} positions, the same as the KPIs."
            ),
        )
    )
    cand = v["pipeline"]["kpi"]["total"]
    bad = [t["title"] for t in v["cand_tables"] if t["total"]["total"] != cand]
    out.append(
        check(
            "candidates-reconcile",
            "Candidate tables add up",
            "fail" if bad else "ok",
            (
                f"these tables differ from {_n(cand)}: {', '.join(bad)}"
                if bad
                else f"both candidate tables total {_n(cand)}, the same as the pipeline."
            ),
        )
    )
    d, c = f[f["kind"] == "D"], f[f["kind"] == "C"]
    no_l3_d = int(d["l3"].isna().sum())
    no_l3_c = int(c["l3"].isna().sum())
    share = no_l3_c / len(c) if len(c) else 0
    out.append(
        check(
            "org-unit-coverage",
            "Rows with an Org Unit L3",
            "ok" if share < 0.01 and no_l3_d == 0 else "warn",
            f"{_n(no_l3_d)} of {_n(len(d))} requisitions and {_n(no_l3_c)} of {_n(len(c))} candidates ({_pct(share)}) have no Org Unit L3; they show as «—» in the tables.",
        )
    )
    st = c["status"].astype("string")
    hires = c[st.isin(["Joiners", "Committed Accept"])]
    no_sd = int(hires["sd"].isna().sum())
    out.append(
        check(
            "start-dates",
            "Joiners and committed accepts with a start date",
            "ok" if no_sd == 0 else "warn",
            f"{_n(len(hires) - no_sd)} of {_n(len(hires))} have a start date; {_n(no_sd)} are left out of «demand filled by month».",
        )
    )
    op = d[d["status"].astype("string") == "Open"]
    no_rd = int(op["rd"].isna().sum())
    out.append(
        check(
            "status-dates",
            "Open requisitions with a status date",
            "ok" if no_rd == 0 else "warn",
            f"{_n(len(op) - no_rd)} of {_n(len(op))} have one; {_n(no_rd)} are left out of the ageing chart.",
        )
    )
    zero = int((op["pos"] == 0).sum())
    out.append(
        check(
            "zero-positions",
            "Open requisitions with no positions",
            "info",
            f"{_n(zero)} of {_n(len(op))} open requisitions carry no positions: they count as requisitions (ageing) but not as positions.",
        )
    )
    as_of = eng.dates[m]
    last = c["changed"].max()
    out.append(
        check(
            "report-date",
            "Report date",
            "info",
            f"{as_of.isoformat()}: the last day of the month of the latest candidate status change ({last.date().isoformat()}).",
        )
    )
    out.append(
        check(
            "months",
            "Monthly files",
            "info",
            f"{len(eng.months())} month(s) loaded; the trend needs at least two.",
        )
    )
    try:
        try:
            plan = hc.get().partners_plan() if hc is not None else None
        except Exception:  # noqa: BLE001 - no export is a warning below, not a failure
            plan = None
        pv = eng.partners_view(m, plan)
        qs = sum(r["o"] + r["j"] + r["c"] for r in pv["by_quarter"]["rows"])
        t = pv["by_unit"]["total"]
        off = qs != t["o"] + t["j"] + t["c"]
        out.append(
            check(
                "partners-reconcile",
                "Partners sheet adds up",
                "fail" if off else "ok",
                f"the four quarters ({_n(qs)} positions) differ from the total by unit ({_n(t['o'] + t['j'] + t['c'])})" if off else f"the four quarters and the units give the same {_n(qs)} positions (open demand + joiners + committed accepts).",
            )
        )
        c = pv["checks"]
        out.append(
            check(
                "partners-left-out",
                "Rows left out of the Partners sheet",
                "ok" if not (c["open_no_date"] or c["open_before_year"]) else "warn",
                f"{_n(c['hired_outside_year'])} joiners or committed accepts start outside FY27; {_n(c['open_no_date'])} open requisitions have no start date and {_n(c['open_before_year'])} start before FY27.",
            )
        )
        out.append(
            check(
                "partners-atp",
                "ATP of the Partners sheet",
                "ok" if pv["plan_available"] else "warn",
                "ATP, attrition and last year's hires read from the ATP export of the HC Plan." if pv["plan_available"] else "The ATP export of the HC Plan is not available: the ATP, the attrition and last year's hires show «—».",
            )
        )
    except LookupError:
        pass
    return out


def talent(request: Request) -> dict[str, Any]:
    try:
        eng = request.app.state.talent.get()
        sources = [
            {
                "label": "Datos Dashboard",
                "file": f.path.name,
                "as_of": f.as_of.isoformat(),
                "rows": f.rows,
                "note": "requisitions and candidates; names of people are not kept",
            }
            for f in eng.files
        ] or [{"label": "Datos Dashboard", "file": "(injected)", "as_of": None, "rows": None, "note": ""}]
        return _area("talent-acquisition", "Talent Acquisition", "live", sources, talent_checks(eng, None, request.app.state.hcplan))
    except Exception as e:  # noqa: BLE001
        log.warning("Methodology: Talent Acquisition checks failed", exc_info=True)
        return _unavailable("talent-acquisition", "Talent Acquisition", str(e))


# ------------------------------------------------------------------------------------------------------------ Attrition
def attrition_checks(eng: Any) -> list[dict[str, str]]:
    from app.attrition.engine import KINDS, ROOT, WINDOWS

    out = []
    n, lf = eng.nodes, eng.leaves
    out.append(
        check(
            "rows",
            "Rows read",
            "ok",
            f"{len(n):,} stored totals (country, Org Unit 2-5) and {len(lf):,} finest rows (unit × level group) from {eng.cube.rows:,} rows of the export; {len(eng.countries)} countries: {', '.join(eng.countries)}.",
        )
    )
    worst = 0.0
    for df in (n, lf):
        for kind in KINDS:
            for w, months in WINDOWS:
                avg = df[f"active_average_headcount_{w}"]
                ok = avg > 0
                if ok.any():
                    sep = (
                        df[f"{kind}_separations_{w}"]
                        if kind != "total"
                        else df[f"voluntary_separations_{w}"] + df[f"involuntary_separations_{w}"]
                    )
                    worst = max(
                        worst,
                        float(
                            (sep[ok] / avg[ok] * 12 / months - df[f"{kind}_attrition_{w}"][ok]).abs().max()
                        ),
                    )
    out.append(
        check(
            "rates-reproduce",
            "Attrition rates reproduce the file's",
            "ok" if worst < 1e-6 else "fail",
            f"separations over average headcount (annualised for 1 and 3 months) match the rates printed in the file; the largest difference is {worst:.2e}.",
        )
    )
    cols = (
        "beginning_fy_hc",
        "end_of_current_month_hc",
        "voluntary_separations_12m",
        "involuntary_separations_12m",
    )
    gap = 0.0
    for c in eng.countries:
        top = n[(n["depth"] == 0) & (n["country"] == c)][list(cols)].sum()
        low = lf[lf["country"] == c][list(cols)].sum()
        gap = max(gap, float((top - low).abs().max()))
    out.append(
        check(
            "levels-add-up",
            "Level groups add up to the totals",
            "ok" if gap < 0.5 else "warn",
            f"for every country, the finest rows (unit × level group) add up to its total row in headcount and separations; the largest difference is {_n(gap)} people.",
        )
    )
    v = eng.attrition_view(org2=ROOT) if ROOT in eng.options()["org2"] else eng.attrition_view()
    out.append(
        check(
            "units-listed",
            "Units listed against the total",
            "info",
            f"the Org Unit 3 rows of {v['label']} list {_n(sum(r['hc_end'] or 0 for r in v['tables']['children']['rows']))} of {_n(v['kpi']['hc_end'])} people; the rest are in units the portal does not show, which stay inside every total.",
        )
    )
    out.append(
        check(
            "level-rates",
            "Rates by level group",
            "info",
            "the file gives the average headcount of a unit, not of each of its level groups: counts by level are exact and the rate by level uses the unit's average shared out as the finest rows share theirs (marked as an estimate in the portal).",
        )
    )
    out.append(
        check(
            "file",
            "File in use",
            "info",
            f"{eng.files[0].path.name if eng.files else 'file'}, period {eng.month}; there is no history, so the portal shows no period filter or trend.",
        )
    )
    for name, why in getattr(eng, "problems", []):
        out.append(check("file-not-used", f"File not used: {name}", "warn", why))
    return out


def attrition(request: Request) -> dict[str, Any]:
    try:
        eng = request.app.state.attrition.get()
        sources = [
            {
                "label": "HC & Attrition",
                "file": f.path.name,
                "as_of": f.as_of.isoformat(),
                "rows": f.rows,
                "note": "organisation names by level group; no people",
            }
            for f in eng.files
        ] or [{"label": "HC & Attrition", "file": "(injected)", "as_of": None, "rows": None, "note": ""}]
        return _area("attrition", "Attrition", "live", sources, attrition_checks(eng))
    except Exception as e:  # noqa: BLE001
        log.warning("Methodology: Attrition checks failed", exc_info=True)
        return _unavailable("attrition", "Attrition", str(e))


# ------------------------------------------------------------------------------------------------ Supply & Demand
def supply_demand(request: Request) -> dict[str, Any]:
    """Not published yet: the files that would feed it are reported, nothing else."""
    from app.supply import source

    found = source.candidates()
    sources = [
        {
            "label": "Availability" if k == "supply" else "Demand",
            "file": p.name,
            "as_of": None,
            "rows": None,
            "note": "found in the folder; not read by the portal yet",
        }
        for k, ps in found.items()
        for p in ps
    ]
    return _area(
        "supply-demand",
        "Supply & Demand",
        "soon",
        sources,
        [
            check(
                "published",
                "Area published",
                "info",
                "Not published yet: no figure of this area is shown in the portal.",
            )
        ],
    )


def data_quality(request: Request) -> dict[str, Any]:
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "areas": [
            chargeability(request),
            hcplan(request),
            talent(request),
            attrition(request),
            supply_demand(request),
        ],
    }


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/methodology")

    @router.get("/quality")
    def quality(request: Request) -> dict:
        return data_quality(request)

    return router
