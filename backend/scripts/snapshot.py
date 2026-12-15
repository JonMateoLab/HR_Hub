"""Freeze the engine's answers into static files, so the portal can be served without the engine.

Tile hosts files, not programs: there is no Python there and no FastAPI. A tile that showed our screens would
show them empty, because every figure on every screen is asked of the engine at the moment it is drawn. This
script asks instead, once, here, and writes each answer to disk. The portal built with NEXT_PUBLIC_SNAPSHOT=1
reads those files in place of the network (see `frontend/src/lib/api.ts`).

What is frozen, and what therefore is NOT:

- One cut, the current one. The cut selector of a snapshot build is locked, because recording the five cuts
  would multiply every sheet by five for no added argument.
- Every period (PTD, QTD, YTD), because the period switch sits at the top of every sheet.
- No filter, and each filter value ON ITS OWN: country, Org Unit L3, Org Unit L4, Management Level Group and
  Management Level. The career level goes in TWICE, once alone and once with its group, because picking «Manager»
  and then «7-Manager» leaves both in the URL and is one choice to the eye. Nothing else: the combinations are the
  product of the columns and do not fit in a file.
- Whatever the home page asks, written exactly as it asks it. Its cards never touch the filter column — they ask
  fixed questions of their own — and a card whose question is missing draws nothing at all.

A screen asked for a selection that is not here says so, instead of inventing it or showing an empty table.

The key of an answer is its path and its query, written exactly as the browser writes them, so that the portal
can look up what it is about to ask for. `canonical()` here and `canonical()` in `api.ts` MUST agree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

Query = dict[str, Any]


def canonical(path: str, query: Query) -> str:
    """The identity of a request: its path and the query the browser would actually send.

    `apiFetch` drops undefined, null and the empty string before building the URL, so the key drops them too;
    anything else becomes a string. Sorted by name, because the order the caller wrote them in is not meaningful.
    """
    pairs = sorted((k, str(v)) for k, v in query.items() if v is not None and v != "")
    return path + "|" + json.dumps(pairs, ensure_ascii=False, separators=(",", ":"))


# Non-chargeable categories, as the Hours sheet offers them.
CATS = ["BD", "MD&I", "M&O", "S&U", "PD&R", "Absence"]
# What Focus can group by.
BYS = ["org", "level", "country", "mgmt_level", "job_family", "industry"]
PERIODS = ["PTD", "QTD", "YTD"]
# evolution and summary only take the two the engine reads straight from a cut.
SHORT_PERIODS = ["PTD", "QTD"]


def selections(opts: dict[str, list[str]], keys: tuple[str, ...]) -> list[Query]:
    """No filter, then each value of each listed filter on its own."""
    out: list[Query] = [{}]
    for key in keys:
        for value in opts.get(key, []):
            out.append({key: value})
    return out


def plan(client: Any) -> list[tuple[str, Query]]:
    """Every request the portal can make that this snapshot answers."""
    jobs: list[tuple[str, Query]] = []

    def add(path: str, query: Query | None = None) -> None:
        jobs.append((path, query or {}))

    # --- Chargeability -------------------------------------------------------
    # The left column offers the country, the Org Unit L3 and L4, and the level group, each selectable on its own.
    cg = client.get("/api/cargable/filter-options").json()
    cg_sel = selections(
        {
            "l3": cg.get("l3", []),
            "l4": cg.get("l4", []),
            "country": cg.get("countries", []),
            "level": cg.get("levels", []),
            "mgmt_level": cg.get("mgmt_levels", []),
        },
        ("l3", "l4", "country", "level", "mgmt_level"),
    )
    # The career level lives INSIDE its group: the column narrows `mgmt_levels` to the chosen group, so «Manager»
    # then «7-Manager» leaves both in the URL. That pair is one choice on screen and must not read as a combination.
    for lvl in cg.get("levels", []):
        inside = client.get("/api/cargable/filter-options", params={"level": lvl}).json()
        for cl in inside.get("mgmt_levels", []):
            cg_sel.append({"level": lvl, "mgmt_level": cl})
    add("/api/cargable/cuts")
    add("/api/cargable/quality")
    for period in SHORT_PERIODS:
        add("/api/cargable/summary", {"period": period})
    for sel in cg_sel:
        add("/api/cargable/filter-options", sel)
        for period in SHORT_PERIODS:
            add("/api/cargable/evolution", {"period": period, **sel})
        for period in PERIODS:
            add("/api/cargable/report", {"period": period, **sel})
            add("/api/cargable/analysis", {"period": period, **sel})
            for by in BYS:
                add("/api/cargable/focus", {"period": period, "by": by, **sel})
            for cat in CATS:
                add("/api/cargable/hours", {"period": period, "cat": cat, **sel})

    # --- HC Plan -------------------------------------------------------------
    # Its query is not the shape of the others: the segment is ALWAYS sent (Total when nothing is chosen) and the
    # level group travels as `mlg`. `useHcFilters` in the portal is the authority; these names must match it.
    org = client.get("/api/hcplan/org-options").json()
    hc_sel: list[Query] = [{"segment": "Total"}]
    for segment in org.get("segments", {}):
        hc_sel.append({"segment": segment})
    for l2 in org.get("l2", []):
        hc_sel.append({"segment": "Total", "l2": l2})
    for level in org.get("levels", []):
        hc_sel.append({"segment": "Total", "mlg": level})
    for country in ("Spain", "Portugal", "Andorra"):
        hc_sel.append({"segment": "Total", "country": country})
    add("/api/hcplan/org-options")
    add("/api/hcplan/involuntary")
    add("/api/hcplan/full-year")
    for dim in ("unit", "level", "country"):
        add("/api/hcplan/dimension", {"dim": dim})
    for sel in hc_sel:
        add("/api/hcplan/segments", sel)
        add("/api/hcplan/evolution", sel)

    # --- Talent Acquisition --------------------------------------------------
    # `useTaFilters` sends the chosen unit as `l3`, so the recorded name is `l3` and not `unit`.
    ta = client.get("/api/talent/options").json()
    ta_sel = selections(
        {
            "l1": ta.get("l1", []),
            "l2": ta.get("l2", []),
            "l3": ta.get("units", []),
            "country": ta.get("countries", []),
            "level": ta.get("levels", []),
        },
        ("l1", "l2", "l3", "country", "level"),
    )
    for sel in ta_sel:
        add("/api/talent/options", {k: v for k, v in sel.items() if k in ("l1", "l2")})
        add("/api/talent/recruiting", sel)
        add("/api/talent/partners", sel)

    # --- Attrition -----------------------------------------------------------
    at = client.get("/api/attrition/options").json()
    at_sel = selections(
        {"country": at.get("countries", []), "org2": at.get("org2", []), "level": at.get("levels", [])},
        ("country", "org2", "level"),
    )
    for sel in at_sel:
        add("/api/attrition/options", sel)
        add("/api/attrition/overview", sel)

    # --- Methodology ---------------------------------------------------------
    add("/api/methodology/quality")
    for area in ("chargeability", "hc-plan", "talent-acquisition", "attrition"):
        add(f"/api/semantic/hr/{area}")

    # --- The home page -------------------------------------------------------
    # The cards ask fixed questions of their own, so «each filter on its own» does not reach them. A card is
    # all-or-nothing: HC Plan reads its year label and its headcount from `/api/hcplan/segments` with NO query at
    # all, and without that one answer the whole card stays blank. `HubPage.tsx` is the authority for this list.
    add("/api/hcplan/segments")
    for home_country in ("Spain", "Portugal"):
        add("/api/hcplan/evolution", {"segment": "MU", "country": home_country})
        add("/api/talent/recruiting", {"l2": "SPP", "country": home_country})
        add("/api/attrition/overview", {"org2": "SPP", "country": home_country})

    seen: set[str] = set()
    unique: list[tuple[str, Query]] = []
    for path, query in jobs:
        key = canonical(path, query)
        if key not in seen:
            seen.add(key)
            unique.append((path, query))
    return unique


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="directory to write (emptied first)")
    ap.add_argument("--limit", type=int, default=0, help="stop after N requests (a dry run)")
    args = ap.parse_args()

    if not os.environ.get("CARGABLE_DATA_DIR"):
        print(
            "CARGABLE_DATA_DIR is not set: point it at the folder that holds the saved cuts", file=sys.stderr
        )
        return 2

    from fastapi.testclient import TestClient

    from app.cargable.api import app

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    with TestClient(app) as client:
        jobs = plan(client)
        if args.limit:
            jobs = jobs[: args.limit]
        print(f"{len(jobs)} requests to record into {out}", flush=True)

        index: dict[str, str] = {}
        files: dict[str, str] = {}  # answer digest -> file name
        refusals = 0
        broken: list[dict[str, Any]] = []
        started = time.monotonic()
        for i, (path, query) in enumerate(jobs, 1):
            key = canonical(path, query)
            res = client.get(path, params={k: str(v) for k, v in query.items() if v is not None and v != ""})
            if res.status_code == 200:
                body: Any = res.json()
            else:
                # A refusal is an answer too. The engine says 404 for a selection with nobody in it, and the Report
                # sheet turns that into «no data for this combination»; dropping it here would make the frozen copy
                # claim it never heard the question. So the refusal is recorded and replayed exactly.
                refusals += 1
                try:
                    detail = res.json().get("detail")
                except ValueError:
                    detail = res.text[:300]
                body = {"__error": {"status": res.status_code, "detail": detail}}
                if res.status_code >= 500:
                    broken.append(
                        {"path": path, "query": query, "status": res.status_code, "body": res.text[:300]}
                    )
            # Two selections with the same answer share one file. Not thrift for its own sake: a tile is a ZIP and
            # a ZIP has a ceiling on how many files it may hold, and a career level answers the same alone as it
            # does inside its group, so without this the copy would carry every one of those answers twice.
            payload = json.dumps(body, ensure_ascii=False)
            digest = hashlib.blake2b(payload.encode("utf8"), digest_size=16).hexdigest()
            name = files.get(digest)
            if name is None:
                name = f"{len(files):05d}"
                files[digest] = name
                (out / f"{name}.json").write_text(payload, encoding="utf8")
            index[key] = name
            if i % 100 == 0 or i == len(jobs):
                rate = i / max(time.monotonic() - started, 0.001)
                print(
                    f"  {i}/{len(jobs)}  {rate:.1f}/s  {refusals} refusals  {len(broken)} broken", flush=True
                )

        cuts = client.get("/api/cargable/cuts").json()

    meta = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "cut": cuts.get("current"),
        "as_of": next(
            (c["as_of"] for c in cuts.get("cuts", []) if c["load_id"] == cuts.get("current")), None
        ),
        "requests": len(index),
        "entries": index,
    }
    (out / "index.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf8")

    size = sum(f.stat().st_size for f in out.glob("*.json"))
    print(
        f"\nwrote {len(index)} answers ({refusals} of them a refusal the engine itself gave) "
        f"into {len(files)} files, {size / 1_048_576:.1f} MiB, cut {meta['as_of']}"
    )
    if broken:
        print(f"{len(broken)} requests failed with a server error — the engine, not the selection:")
        for f in broken[:10]:
            print(f"  {f['status']} {f['path']} {f['query']}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
