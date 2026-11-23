# SPP Monitor — CLAUDE.md

Centro de Gobierno Agéntico SPP · Fase 1 (Consulta + Diagnóstico) sobre el cierre PRD real. Local-first; migración posterior a Azure con la arquitectura de BigDealHunter.

## Empieza aquí (read-first)
| Pregunta | Documento |
|---|---|
| ¿Por qué existe y qué entra / qué no? | `docs/design/01-PRODUCT-STRATEGY.md` → `docs/design/02-PRD.md` §0-5, §17 |
| ¿Se sostiene? | `docs/design/10-VIABILITY.md` (léelo primero) |
| ¿De dónde sale cada número o regla? | `docs/design/15-KNOWLEDGE-LEDGER.md` (K-001…K-045) |
| ¿Cómo se construye cada motor? | `docs/design/03-TECHNICAL-DESIGN.md` §4-7 |
| ¿Cómo sabemos que el LLM y las alertas funcionan? | `docs/design/06-EVALUATION.md` |
| ¿Qué hay que construir ahora? | `HANDOFF.md` + `knowledge/plans/master-plan.md` |
| ¿Qué está roto o abierto? | `knowledge/reviews/known-issues.md` |
| ¿Cómo eran las dinámicas del PRD? | `../sources/reference/prd-close/FY27-09-Sep/pivot-definitions.txt` |
| ¿Semántica k$/k€ y GILC? | `../sources/n8n/conversational-qa-agent-v0.1-prompts.txt` · brain `offerings/_reference/accenture-management-reporting-metrics.md` |

## No negociables (PRD §4)
1. Todo número es trazable hasta las filas de Book1.
2. Motor determinista; **el LLM nunca calcula cifras**.
3. Reconciliación contra el PRD de referencia ≥98 % por hoja, con las diferencias explicadas, como puerta.
4. Unidades: k$ (Sales/Revenue/CCI/backlog) frente a k€ (Restated/PY). Nunca se mezclan.
5. Datos confidenciales: solo local; excepción: en Azure, solo dentro del tenant Accenture con private endpoints, West Europe, conforme a `docs/design/09-AZURE-ARCHITECTURE.md` §3 — requiere aprobación del data owner de SPP antes de M0. `../sources/`, `data/`, `exports/` y `reports/*.json` nunca van a git. Al LLM solo le llegan agregados.
6. Ninguna cifra inventada: un KPI sin fuente se muestra como "Sin fuente".
7. Acceso a datos tras `FinancialsRepository`; ni la UI ni el motor conocen Excel.

## Comandos de verificación
- `make setup`: uv venv con Python 3.12 (no el 3.14 del sistema) + `npm ci` en `frontend/`.
- `make verify`: `pytest -m "not data and not evals"` + `pytest -m data` (reconciliación real; se salta con aviso si faltan `../sources/`) + lint (ruff, eslint `--max-warnings 0`).
- `make dev`: API en `127.0.0.1:8000` + portal en `localhost:3001` (el 3000 lo usa otra app local).
- `python3 knowledge/_meta/audit.py` tras cualquier edición del vault (exit 0).

## Riesgos conocidos del entorno
- Proyecto en `~/Desktop/Song/Solutions/Internal Tools/SPPMonitor` desde el 2026-10-27 (ADR-0031; lectura y escritura verificadas). `~/Documents/SPPMonitor` es un enlace simbólico a esa carpeta, solo por compatibilidad.
- El PRD original (`../sources/reference/prd-close/FY27-09-Sep/PRD … (001).xlsx`) está **cifrado** (etiqueta de sensibilidad). Úsese `../sources/reference/prd-close/FY27-09-Sep/PRD … Unlocked.xlsx` como referencia.
- Excel: no automatizar con AppleScript (dejó libros abiertos y cerró uno sin guardar el 2026-10-26).
- El vault global (brain) en el Escritorio solo es accesible mediante `obsidian` CLI.

## Convenciones (de BigDealHunter)
- Frontend: `lib/api.ts` → `apiFetch`, nunca `fetch` directo.
- Una función, un punto de cálculo por cantidad mostrada (`engine/kpis.py`).
- ADR por cada decisión (`knowledge/decisions/adr-NNNN-*.md`). Las issues viven en `knowledge/reviews/known-issues.md`.
- Al final de cada sesión: actualizar `.claude/sessions.md`.
