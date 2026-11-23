"""What a gate result needs in order to be reproduced or rejected (DS-REVIEW F12): the manifest fields and the cold-run audit.

Static fields come from the process (git, graders, set files); engine fields come from the traces the run wrote next to the
label (`traces.jsonl`: model ids, catalog and template versions, load id); the cache audit comes from every record
(`rec["cache"]`, written by the runner). Nothing here reads a sealed set's text: set files are only hashed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

from evals.consulta.gate.common import BACKEND, GATE_VERSION
from evals.consulta.gate.runner import load_records

log = logging.getLogger(__name__)


def git_sha(repo: Path = BACKEND) -> str:
    """`<sha12>` or `<sha12>+dirty`; `unknown` outside a repo (logged: a result without a sha cannot be reproduced)."""
    try:
        sha = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
        return sha[:12] + ("+dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("git sha unavailable: %s", e, exc_info=True)
        return "unknown"


def sha_of(paths: list[Path]) -> str | None:
    """sha256 (12 hex) over the existing files, in the order given; None when none exists."""
    h = hashlib.sha256()
    found = False
    for p in paths:
        if p.exists():
            h.update(p.name.encode())
            h.update(p.read_bytes())
            found = True
    return h.hexdigest()[:12] if found else None


def _module_of(es: Any) -> Any:
    """The set's grader module, loaded if need be: reading the lazy `_grader` attribute left every manifest `unversioned`
    (the sets are built fresh for the manifest and had loaded nothing). A grader that cannot be loaded stays unversioned."""
    try:
        return es.grader_module()
    except Exception:  # noqa: BLE001 - provenance must never stop a report
        return None


def grader_version(files: list[Path], module: Any = None) -> str | None:
    """`<GRADER_VERSION of the module, or 'unversioned'>@<sha12 of the grader file>`."""
    sha = sha_of(files)
    if sha is None:
        return None
    ver = getattr(module, "GRADER_VERSION", None) if module is not None else None
    return f"{ver or 'unversioned'}@{sha}"


def trace_summary(label_dir: Path) -> dict[str, Any]:
    """Models, versions and load ids the engine reported in its traces for this label."""
    p = label_dir / "traces.jsonl"
    out: dict[str, set[str]] = {
        "models": set(),
        "catalog": set(),
        "translator": set(),
        "templates": set(),
        "load_id": set(),
    }
    resolved: dict[str, int] = {}
    n = 0
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(ln)
            except json.JSONDecodeError:
                continue
            n += 1
            v = d.get("versions") or {}
            for k in ("catalog", "translator", "templates"):
                if v.get(k):
                    out[k].add(str(v[k]))
            if d.get("load_id"):
                out["load_id"].add(str(d["load_id"]))
            out["models"].update(str(c["model"]) for c in d.get("llm_calls") or [] if c.get("model"))
            for c in d.get("llm_calls") or []:
                if c.get("resolved_model"):
                    resolved[str(c["resolved_model"])] = resolved.get(str(c["resolved_model"]), 0) + 1
    return {
        "traces": n,
        **{k: sorted(v) for k, v in out.items()},
        "resolved_models": dict(sorted(resolved.items())),
    }


def cache_audit(label_dir: Path, set_names: list[str]) -> dict[str, Any]:
    """Counts over every record on disk: how many turn-runs a cache served, and how many carry cache evidence at all."""
    served = checked = total = 0
    for s in set_names:
        d = label_dir / "runs" / s
        for f in sorted(d.glob("run*.jsonl")) if d.exists() else []:
            for rec in load_records(f).values():
                total += 1
                c = (rec.get("cache") or {}).get("served")
                if c is not None:
                    checked += 1
                    served += bool(c)
    return {"served": served, "checked": checked, "turn_runs": total}


def refresh(
    label_dir: Path, set_names: list[str], engine: str | None, planner_model: str | None, sets: dict[str, Any]
) -> dict[str, Any]:
    """The manifest fields derivable from what is on disk. `sets` = {name: EvalSet} (only hashed / inspected for versions)."""
    is_v2 = (engine or "") == "v2"
    ts = trace_summary(label_dir)
    audit = cache_audit(label_dir, set_names)
    from evals.consulta.gate.sets import grader_files, source_files

    f: dict[str, Any] = {
        "gate_version": GATE_VERSION,
        "git_sha": git_sha(),
        "set_sha": {n: sha_of(source_files(es)) for n, es in sets.items()},
        "grader_version": {n: grader_version(grader_files(es), _module_of(es)) for n, es in sets.items()},
        "cache": {
            "state": "n/a (v2)"
            if is_v2
            else (
                "off"
                if audit["turn_runs"] and not audit["served"]
                else "unverified"
                if not audit["turn_runs"]
                else "SERVED"
            ),
            "env": "SPP_CONSULTA_V3_CACHE=off" if not is_v2 else None,
            "fresh_store_per_run": not is_v2,
            "violations": audit["served"],
            "evidence_turn_runs": audit["checked"],
            "turn_runs": audit["turn_runs"],
        },
    }
    if is_v2:
        f["model_id"] = f"v2 planner={planner_model or 'default'}"
        f["load_id"] = "n/a (v2)"
        f["catalog_version"] = "n/a (v2)"
        f["prompt_version"] = _v2_prompt_version(label_dir, set_names)
    else:
        f["model_id"] = ", ".join(ts["models"]) or None
        f["resolved_models"] = ts["resolved_models"] or None  # calls per full model id the CLI reported
        f["load_id"] = ", ".join(ts["load_id"]) or None
        f["catalog_version"] = ", ".join(ts["catalog"]) or None
        f["prompt_version"] = (
            "translator=" + ",".join(ts["translator"]) + " templates=" + ",".join(ts["templates"])
            if ts["translator"]
            else None
        )
    return f


def _v2_prompt_version(label_dir: Path, set_names: list[str]) -> str | None:
    for s in set_names:
        d = label_dir / "runs" / s
        for f in sorted(d.glob("run*.jsonl")) if d.exists() else []:
            for rec in load_records(f).values():
                v = (rec.get("meta") or {}).get("prompt_version")
                if v:
                    return str(v)
    return None
