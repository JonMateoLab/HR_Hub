---
type: architecture
title: "Stack tecnológico"
slug: stack
status: active
last_updated: 2026-10-26
tags: [stack]
---
# Stack tecnológico

**Fuente:** TDS §2, §3 · K-043.

## Frontend
Next.js 15 (App Router) + React 19 + TypeScript + Tailwind 4, como BigDealHunter. `lib/api.ts` con `apiFetch`, sin `fetch` directo. Estado en la URL (lente, filtros, ruta de desglose). UI en español, números `es-ES` con unidad (k$, k€, %, pp); negativos en rojo **más** signo (NFR-09).

Pantallas: `/` · `/quality` · `/lens/[cg-lead|top-clients|clusters|mid-market|responsable]` · `/alerts` · `/explore/[view]?path=…` · `/missing-rev` · `/ask` · `/reconciliation`.

Estética: la de la maqueta "Centro de Gobierno Agéntico" (morado Accenture sobre fondo oscuro, tarjetas ALERTA/REVISAR/OK).

## Backend
Python 3.12 + FastAPI + pandas + pyarrow + openpyxl + pydantic; `uv` o venv con versiones fijadas. No se usa el Python 3.14 del sistema.

Capas: `app/ingest/` · `app/repo/` (`FinancialsRepository` + `ParquetRepository`) · `app/engine/` (kpis, views, pivot_extract, reconcile, export) · `app/agents/diagnostico/` · `app/agents/consulta/` · `app/api/routers/`.

Configuración sobre código: `config/columns.yaml`, `normalisation.yaml`, `views/*.yaml` (generado), `lenses.yaml`, `alerts.yaml`.

## Tooling
`make setup` (uv + npm ci) · `make dev` (uvicorn :8000 + next dev :3000) · `make verify`. Docker opcional. Tests: pytest con carriles `not data` / `data` / `evals`, hypothesis para invariantes, Playwright smoke de las 5 lentes.

## Up

[[00-architecture-MOC]]
