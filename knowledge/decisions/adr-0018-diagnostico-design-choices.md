---
type: decision
title: "ADR-0018 Agente Diagnóstico: reglas, supresiones y unidades"
slug: adr-0018-diagnostico-design-choices
status: accepted
last_updated: 2026-10-26
tags: [decision, agents]
---

# ADR-0018 Agente Diagnóstico: reglas, supresiones y unidades

## Context
El agente de API implementó el Diagnóstico (commits `653a304`, `a791879`, `fbd3b34`) con decisiones no recogidas en el TDS §6: ruido controlado con `min_abs`, reglas deshabilitadas, niveles excluidos y reglas de presentación. Se registran porque un controller preguntará por qué falta una alerta.

## Decision
1) **`min_abs` por regla** (k$) con nota: Rev 500, Sales 2.500, CCI 200 (equivalente pp × Revenue), unmapped 100, Missing Rev 0; no se ajusta para pasar el backtest. 2) **Reglas deshabilitadas con motivo:** `cci-vs-lfy` (D5 no define umbral) y `missing-rev-client` (duplica las filas ya contribuyentes de `missing-rev`, rompe S5). 3) **Niveles excluidos:** `sub_ind` y `client` no se evalúan (duplican el padre); se ven en el desglose. 4) **`suppress_unmapped`:** no se alerta en un nodo "Sin asignar (0)" para Rev/Sales/CCI; lo cubre la regla `unmapped`. 5) **Tarjetas** de lente usan B/(W) estándar, mientras la parte Summary del PRD muestra Operations; la discrepancia se alerta (`bw-coherence`, ADR-0003). 6) **Unidades de alerta:** `value`, `threshold` y `gap_abs` comparten la unidad de `unit`; `gap_abs` es la desviación frente a plan (p. ej. −5.372 k$), no la distancia al umbral; en pp y ratio los valores son fracciones (−0,0203 = −2,03 pp).

## Alternatives
| Opción | Por qué no |
|---|---|
| Alertar en todos los niveles | Ruido: > 15 alertas por lente (S5) |
| Inventar umbral para CCI% LFY | D5 no lo define; sería política inventada (A-002) |
| Tarjetas con B/(W) Operations | El PRD las usa solo en Summary/SG; las otras hojas usan estándar (K-015) |

## Consequences
**Más fácil:** reglas en YAML sin código (NFR-08), cada supresión justificada y visible en `/api/alerts/rules`. **Más difícil:** el umbral `min_abs` es una segunda política no validada por negocio; las tarjetas pueden mostrar −5.372 k$ mientras el PRD Summary muestra −5.285 k$; las unidades `pp` en fracción exigen que el cliente multiplique por 100 (riesgo medido en la revisión 2026-10-26). Hoy cg-lead emite 12 y clusters 11 alertas, sobre el techo de 10 del DoD.

## Evidence
- `backend/config/alerts.yaml:21-107`
- `backend/app/agents/diagnostico/engine.py:155-168`
- `backend/app/agents/diagnostico/metrics.py:20-30`
- `backend/app/agents/diagnostico/metrics.py:165-167`
- `backend/app/api/lenses.py:6`
- `GET /api/alerts/rules`
- Ledger: K-015, A-002, ISSUE-002, ISSUE-007

## Amendment 2026-10-26 (revisión de controller, commits 4cadd55 · f4d3571)
- Las reglas de Revenue, Sales y CCI% miden B/(W) sobre el **perímetro de rendimiento**: las sumas del nodo sin los descendientes "0", que son la cartera de pequeñas cuentas (K-074).
- Los contribuyentes y responsables de esas reglas excluyen el bucket "0"; ese bucket solo lo alerta `unmapped`, que ahora se llama "Plan de pequeñas cuentas sin realizar".
- La severidad de la tarjeta de Revenue sigue el % de la desviación de rendimiento; el titular del PRD sigue visible con su desglose. **Pendiente de que negocio confirme esta semántica.**
- Efecto en Sep FY27: la tarjeta de Revenue de CG Lead pasa a OK (rendimiento −0,44 % del plan asignado) y Sales a REVISAR (−27,4 %).

## Up
- [[00-decisions-MOC]]
