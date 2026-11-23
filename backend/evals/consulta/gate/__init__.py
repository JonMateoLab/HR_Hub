"""Evaluation gate harness for Consulta (design 18 §10; ADR-0038 promotion gate).

One CLI (`python -m evals.consulta.gate`) runs any evaluation set against any engine version, grades it with that
set's own grader, aggregates the SLO metrics and writes one comparison report under `../evals-local/gate/<label>/`
(never git). Modules: `common` (types, stats), `sets` (one adapter per set), `runner` (engine calls, resumable),
`aggregate` (metrics), `thresholds` (the gate), `report` (md + json, compare), `determinism` (DT-1/DT-2),
`contamination` (§10.6), `cli`.
"""
