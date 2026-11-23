---
type: decision
title: "ADR-0001 Stack local-first alineado con BigDealHunter"
slug: adr-0001-local-first-stack-bigdealhunter
status: active
last_updated: 2026-10-26
tags: [adr]
---
# ADR-0001 Stack local-first alineado con BigDealHunter

## Contexto
Los datos son confidenciales y el MVP debe correr en un portátil, pero el destino es Azure (K-043).

## Decisión
Stack FastAPI + pandas + Next.js 15 con acceso a datos tras `FinancialsRepository` (Parquet local, Postgres en Azure), alineado con BigDealHunter. Sin Docker obligatorio.

## Alternativas
| Alternativa | Por qué no / veredicto |
|---|---|
| Excel/VBA o Power BI | No da trazabilidad ni agentes; no migra a Azure |
| Streamlit/Notebook | Rápido pero sin la estética ni el contrato API; reescritura en la migración |
| Cloud desde el día 1 | Rompe el no negociable de datos locales y requiere conectores fuera de alcance |
| FastAPI + Next.js local (elegida) | Reutiliza módulos y convenciones de BigDealHunter |

## Consecuencias
Migración = cambiar implementaciones (ParquetRepository a Postgres, ClaudeCodeCli a AzureOpenAI), no reescribir. Convenciones heredadas (`apiFetch`, Python 3.12).

**Qué se vuelve más difícil:** Hay que mantener dos implementaciones de repositorio y vigilar la paridad; el stack es más pesado que un script.

## Evidencia
docs/design/01-PRODUCT-STRATEGY.md:69-72 · docs/design/02-PRD.md:51 (no negociable 7, portabilidad) · docs/design/03-TECHNICAL-DESIGN.md:44,60,221 · docs/design/15-KNOWLEDGE-LEDGER.md:59-60 (K-043, K-044)

## Up

[[00-decisions-MOC]]
