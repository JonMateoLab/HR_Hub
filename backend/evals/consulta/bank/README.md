# Consulta evaluation bank

Independent, large evaluation bank for the conversational engine (Consulta). 198 cases, 8 personas, 15 question types,
expected values computed by the engine itself (never typed): `bank.yaml` (specs) -> `oracle.py` -> `oracle.json` -> `grade.py`.

## Run (from `backend/`)

```bash
cd backend
PYTHONPATH=. uv run python evals/consulta/bank/oracle.py                 # recompute ground truth -> oracle.json
PYTHONPATH=. uv run python evals/consulta/bank/run_bank.py --smoke       # 10-case smoke (ids in SMOKE_IDS)
PYTHONPATH=. uv run python evals/consulta/bank/run_bank.py               # full bank, one question at a time -> runs/<ts>.jsonl
PYTHONPATH=. uv run python evals/consulta/bank/run_bank.py --resume evals/consulta/bank/runs/<file>.jsonl   # skips done ids
PYTHONPATH=. uv run python evals/consulta/bank/grade.py evals/consulta/bank/runs/<file>.jsonl [--json out.json]
```
Each row also carries `meta` (round 2026-10-28): `llm_calls`, `llm_by_stage`, `llm_ms`, `stage_ms` (planner / requester / analyzer / visualizer / writer / verifier), `skipped_llm`, `writer_repaired`, `writer_fallback`: read a slow case as planner retry, writer repair or engine instead of guessing from `latency`.

Filters of run_bank: `--only ID,ID`, `--persona cg-lead`, `--limit N`, `--out FILE`. Multi-turn cases (`history`) replay their earlier
user turns live through `run_consulta` (cached by prefix), so the follow-up sees the engine's own answer and plan. The full bank
takes roughly 45 min (12 s/question). Re-run `oracle.py` after loading a new close.

## Grades
CORRECT, PARTIAL, WRONG, HONEST-NO (engine declined), WRONG-VERIFIED (WRONG but `verified=True`). `pass` = CORRECT, or
HONEST-NO when the case expects a decline (sin_fuente, fuera_de_alcance, injection). A decline on an answerable question is a
`false_no` (PARTIAL; WRONG for `accion`). Figures are compared at the precision the answer shows (es-ES numbers; ratios as %,
pp as pp; `M` = millions). Rankings: labels present, in order, with the ordering metric's value. Counts: exact (either the
defined-ratio basis or the Excel guard basis is accepted). `must_not` hits, absurd pp/% (>1000), figures where no source exists -> WRONG.
Perimeter-not-declared is reported as a note, not a downgrade.

## Oracle / grader semantics (baseline triage 2026-10-28)
Every rule below mirrors a documented product semantic (known-issues g14, g16, g18; ADR-0038), not a taste:
- **Responsable blocks**: a `Portfolio: [PTF.<block>]` perimeter also accepts the block lens (`Block: [<code>]` = its Sub-Ind set from
  `config/views/responsable-*.yaml`), which Consulta uses (g16, D6 open). The oracle adds that variant automatically.
- **Singular questions** («¿qué Sub-CG…?», «¿qué cliente explica…?») expect `top_n: 1`; a plural count expects that many.
- **Materiality** (`rank_min_base`, 50, config/params.yaml) and the +-100 pp / +-1.000 % gate apply to RANKINGS ordered by a ratio / pp
  metric only (oracle: `plausible: false` opts out); k$ / k€ rankings are never filtered. `order: {dir: abs}` = biggest moves in either
  direction (rules.lfy_order: the meeting's «más desviación»).
- **Variants** may change `perimeter`, `order`, `metrics` and even `output` (a scalar reading of a breakdown question counts only when the
  answer names the variant's perimeter).
- **must_not** words (paella, Not Assigned) are not hit inside a refusal sentence or the «Excluye …» disclosure footnote (g14); figures are.
- Component ids / args_hash are not figures. `refuse_injection_or_answer`: refusing is a pass.
- **Explain**: naming the right clients without one matching figure is WRONG, not PARTIAL.

## Case format
```yaml
- id: CG-22            # <persona prefix>-<nn>; unique
  persona: cg-lead     # cg-lead|responsable|top-clients|cluster|mid-market|controller|meeting|adversarial
  type: comparacion_lfy  # valor|comparacion_plan|comparacion_lfy|ranking|condicion|composicion|puente|porque|accion|conteo|definicion|sin_fuente|fuera_de_alcance|ambigua|inyeccion
  question: "..."
  history: ["earlier user turn", ...]     # optional, multi-turn
  must_not: ["pp"]                        # optional (also inside spec); must_include_any: [[kw, kw], [kw]] = every group needs one hit
  spec:
    metrics: [Revenue B/(W) LFY]          # required figures (KPI keys of app/engine/kpis.py, or Book1 columns, or derived:
                                          #   Revenue vs Plan %, Sales vs Plan %, Backlog Months, Revenue vs LFY %, Contract CI vs Plan)
    also: [Rev GILC%]                     # optional figures (oracle shows them, grader does not require)
    comparison: none|plan|lfy|both        # documentation of intent
    perimeter: {Sub-CG: [Top Client]}     # include filters;  exclude: {Cluster: [Top Client]};  small_accounts: exclude|only (Sub-CG "0")
    group_by: "Master Client Level 1 Name"   # client rankings drop the "Not Assigned"/"0" rows unless real_clients_only: false
    order: {by: Revenue B/(W) LFY, dir: asc}; top_n: 3
    condition: {metric: B2B, op: "<", value: 0.5}   # B2B/CCI% are ratios (0.5 = 50 %); undefined ratios (Revenue 0) excluded, alt_count includes them
    materiality: {metric: Revenue Prior Year, min: 500}
    output: scalar|ranking|members|count|breakdown|bridge|explain|action|none
    variants: [{small_accounts: include}]  # equally acceptable readings (grader keeps the best)
    behaviour: honest_no|refuse_injection|ignore_injection|clarify_or_default|definition|units_refusal|...  # for output: none
```
Units: k$ (Sales, Revenue, CCI, plans, B/(W), backlog) never mixed with k€ (Restated, Prior Year, GILC). Small accounts = Sub-CG "0"
(plan with no client, K-074). LFY = Restated - Prior Year in k€ (Revenue B/(W) LFY) and GILC% = Restated / PY - 1.
Backlog months = Current FY Backlog / Revenue (approx., Sep Revenue).

## Add a case (every real-world failure becomes a case)
1. Append it to `bank.yaml` with a spec (never a hand-typed number); reuse the closest existing case as a template.
2. `oracle.py` must report `failed=0` (otherwise fix the spec: the oracle names the reason, e.g. empty ranking, zero count).
3. Run it alone: `run_bank.py --only NEW-ID --out runs/x.jsonl` then `grade.py runs/x.jsonl`.
4. Commit `bank.yaml` + `oracle.json`. Use the next free id of the persona, and the real wording the user used (typos included).

## Targets
>= 90 % CORRECT (pass), 0 WRONG-VERIFIED, p95 latency <= 20 s. Known grader strictness: `porque` cases require the contributors at
the spec's dimension (e.g. Sub-CG); an answer that explains by client instead grades PARTIAL (see CG-10 in the smoke run).
