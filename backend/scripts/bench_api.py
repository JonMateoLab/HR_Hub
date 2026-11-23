"""Benchmark the API: startup time, p50 latency of /api/lenses/* (cold = new filter combo, warm = cached), RSS.

Spawns its own uvicorn on a spare port (never touches :8000).
Usage: python scripts/bench_api.py [--repo sqlite|parquet] [--port 8011]

TRACE: ADR-0024 (measurement of the SQLite switch)
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]
FILTER_COMBOS = [{}, {"country": "Spain"}, {"country": "Portugal"}, {"gbucket": "G2K Nat"}, {"group": "SI"}]


def get(port: int, path: str, filters: dict | None = None) -> float:
    q = "?" + urllib.parse.urlencode({"filters": json.dumps(filters)}) if filters else ""
    t = time.perf_counter()
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}{q}", timeout=300) as r:
        r.read()
    return time.perf_counter() - t


def rss_mb(pid: int) -> float:
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout
    return int(out.strip() or 0) / 1024


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="sqlite")
    ap.add_argument("--port", type=int, default=8011)
    a = ap.parse_args()
    env = {**os.environ, "SPP_REPO": a.repo}
    cmd = [sys.executable, "-m", "uvicorn", "app.api.main:app", "--host", "127.0.0.1", "--port", str(a.port)]
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while True:  # ready = lifespan finished (autoload done): any HTTP answer
            try:
                get(a.port, "/api/filters")
                break
            except Exception:
                if p.poll() is not None:
                    raise SystemExit("server died") from None
                time.sleep(0.05)
        startup = time.perf_counter() - t0
        rss_ready = rss_mb(p.pid)
        cold, warm, per = [], [], {}
        for lens in LENSES:
            for fl in FILTER_COMBOS:
                try:
                    c = get(a.port, f"/api/lenses/{lens}", fl)
                except Exception:
                    continue
                cold.append(c)
                per.setdefault(lens, []).append(c)
                warm += [get(a.port, f"/api/lenses/{lens}", fl) for _ in range(5)]
        res = {
            "repo": a.repo,
            "startup_ready_s": round(startup, 3),
            "rss_after_startup_mb": round(rss_ready, 1),
            "rss_after_lenses_mb": round(rss_mb(p.pid), 1),
            "lens_cold_p50_ms": round(statistics.median(cold) * 1000, 1),
            "lens_cold_mean_ms": round(statistics.mean(cold) * 1000, 1),
            "lens_warm_p50_ms": round(statistics.median(warm) * 1000, 2),
            "n_cold": len(cold),
            "cold_p50_by_lens_ms": {k: round(statistics.median(v) * 1000, 1) for k, v in per.items()},
        }
        print(json.dumps(res, indent=2))
    finally:
        p.terminate()
        p.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
