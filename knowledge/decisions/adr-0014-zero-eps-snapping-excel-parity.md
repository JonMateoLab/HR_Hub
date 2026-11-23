---
type: decision
title: "ADR-0014 ZERO_EPS = 1e-9: suma flotante residual se trata como cero"
slug: adr-0014-zero-eps-snapping-excel-parity
status: accepted
last_updated: 2026-10-26
tags: [decision, engine]
---

# ADR-0014 ZERO_EPS = 1e-9: suma flotante residual se trata como cero

## Context
Filas que se cancelan dejan residuos de 1e-13 en sumas en coma flotante. Excel los muestra como 0 y las guardas `IF(PY=0,0,...)` se activan; en pandas la guarda `== 0` falla y aparecen GILC de millones por ciento (commit `e8e14d5`).

## Decision
`_s()` de `kpis.py` devuelve 0 para cualquier suma con |x| < `ZERO_EPS = 1e-9` antes de aplicar las guardas. `NaN` también es 0.

## Alternatives
| Opción | Por qué no |
|---|---|
| Comparar con tolerancia en cada fórmula | Duplica la lógica; una fórmula olvidada reintroduce el fallo |
| Redondear las sumas a 2 decimales | Redondear antes de agregar está prohibido (K-032); pierde precisión |

## Consequences
**Más fácil:** una sola guarda explica la paridad con Excel. **Más difícil:** un importe real menor que 1e-9 k$ (nunca en Book1) se descartaría; el residuo legítimo de 1e-6 no se absorbe y sigue produciendo GILC absurdos (ver revisión 2026-10-26: Sales GILC% = -1.095.597 en PRD-Portugal › Accenture Edge). El umbral es una constante en código, no config.

## Evidence
- `backend/app/engine/kpis.py:61`
- `backend/app/engine/kpis.py:64-70`
- `commit e8e14d5`
- Ledger: K-012, K-013

## Up
- [[00-decisions-MOC]]
