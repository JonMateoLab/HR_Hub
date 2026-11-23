---
type: decision
title: "ADR-0017 BD Plan y BD Actual restated se declaran en k€ (SUPUESTO)"
slug: adr-0017-bd-plan-restated-k-eur-assumption
status: accepted
last_updated: 2026-10-26
tags: [decision, engine]
---

# ADR-0017 BD Plan y BD Actual restated se declaran en k€ (SUPUESTO)

## Context
La fórmula literal del PRD es `BD B/(W) Plan = BD Plan − BD Actual restated` (K-012). El canon no declara su moneda. Hoy el motor las trata ambas como moneda local (k€) para no mezclar monedas en una resta, y el KPI sale con unidad k€. Esto no está confirmado por el usuario.

## Decision
`BD Plan` y `BD Actual restated` se declaran en k€; `BD B/(W) Plan` hereda k€; signo plan − actual (no actual − plan). **Estado: SUPUESTO A-005**, pendiente de confirmación del usuario/controller; registrado en el ledger y en ISSUE-012.

## Alternatives
| Opción | Por qué no |
|---|---|
| Declarar k$ (como BD) | BD Actual restated es por nombre moneda local; restar k$ de k€ es el error canónico |
| Ocultar el KPI hasta confirmar | El PRD lo muestra; ocultarlo rompe la reconciliación de columnas |

## Consequences
**Más fácil:** una resta con una sola moneda. **Más difícil:** si la hipótesis es falsa, todo BD B/(W) cambia de unidad y de magnitud. Además hoy el KPI vale 0,0 k€ en todos los nodos de ambas lentes (BD Plan ausente o igual al actual): un 0 limpio que oculta un dato faltante. Signo inverso al de Sales/Revenue, sin leyenda.

## Evidence
- `backend/app/engine/kpis.py:44-45`
- `backend/app/engine/kpis.py:219-224`
- `backend/config/columns.yaml:283`
- `GET /api/lenses/cg-lead (BD B/(W) Plan = 0.0 k€)`
- `docs/design/15-KNOWLEDGE-LEDGER.md (A-005)`
- Ledger: K-012, K-030, A-005, ISSUE-012

## Up
- [[00-decisions-MOC]]
