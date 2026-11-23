---
type: decision
title: "ADR-0035 Coherencia de alertas: severidad por banda, dueños por bloque y reglas de cumplimiento"
slug: adr-0035-alert-coherence-owners-and-bands
status: accepted
last_updated: 2026-10-27
tags: [decision, alerts, diagnostico]
---

# ADR-0035 Coherencia de alertas: severidad por banda, dueños por bloque y reglas de cumplimiento

## Contexto
La revisión con personas sintéticas del 2026-10-27 (hallazgos A1, A4, B7) encontró alertas que no se sostienen ante un controller: "Reclamar a CON" en todas las lentes cuando CON es el 59 % del Missing Rev; la misma regla en ALERTA o REVISAR según la lente; Industrial Equipment al 13,88 % de cumplimiento como "OK"; ACCIONA a −23,72 % frente al plan como "Sin señales"; GILC de +640 % aceptado como significativo; peers de Responsable como media de ratios; acciones sin una persona o bloque al que pedir cuentas.

## Decision
1. **Missing Rev por Service Group.** La acción lleva el desglose del motor (top 3 + resto, que suman la cifra de la alerta) y nombra los grupos principales con su peso.
2. **Una regla, unas bandas.** `severity_bands` de `alerts.yaml` se evalúa igual en todas las lentes: la cifra del nodo decide, no la lente (Missing Rev: ALERTA desde 500 k$, REVISAR entre 100 y 500 k$). Cada alerta lleva `severity_reason` con la banda que la explica.
3. **Cumplimiento de Mid Market por banda**, sin `min_abs`: bloque `compliance` de `alerts.yaml` (provisional: < 80 % ALERTA, < 95 % REVISAR); por debajo de 50 % la fila lleva la nota "cumplimiento anómalo: revisar mapeo/plan".
4. **Señal "Revenue bajo plan"** con el mismo umbral que `rev-vs-plan` (−5 %), y `reason` en cada señal ("Revenue −23,72 % vs plan (umbral −5,00 %)").
5. **GILC:** `gilc_max_abs` por defecto = 1 (|GILC| > 100 % no es significativo); la base PY mínima sigue en 50 k€.
6. **Peers de Responsable = cociente de sumas** de los 7 bloques (desviación total / plan total; CCI total / Revenue total).
7. **Dueño de cada alerta y tema de la agenda:** el código del bloque Responsable (NS, JMP, AM, JC, BP, AG, MO). El mapa Sub-Ind → bloque se lee de las vistas `responsable-*` (los `Sub-Ind` de cada bloque), no está escrito en código. Si el nodo no nombra un Sub-Ind, el dueño son los bloques de los Sub-Ind que más aportan al gap (al menos 25 % del total, máximo dos). Un Sub-Ind que ningún bloque posee sale como "Sin bloque (TRV)", nunca se oculta. Los controles de todo el PRD (coherencia, reconciliación) no tienen dueño. Los nombres tras los códigos siguen pendientes (D6).
8. **Unidades de la alerta:** `value`, `threshold` y `gap_abs` van en la `unit` de la alerta (k$/k€ absolutos; ratio y pp como fracciones, como documenta `types.ts`); además `value_display` y `threshold_display` traen la cifra con unidad escrita por el motor.

## Alternatives
| Opción | Por qué no |
|---|---|
| Subir el umbral ALERTA de Missing Rev para que coincida entre lentes | La diferencia no es de la lente sino de la cifra (371 k$ frente a 667 k$); la banda es la regla |
| Mapa de dueños escrito en `alerts.yaml` | Duplicaría las vistas `responsable-*`, que ya son la fuente del perímetro de cada bloque |
| `min_abs` también en cumplimiento MM | Es lo que dejaba Industrial Equipment (13,88 %) en "OK" |

## Consequences
- **Más fácil:** cada alerta dice a quién pedir cuentas y por qué tiene esa severidad.
- **Más difícil:** Airbus, TRV, PORTUGAL, Amadeus y Sonae no pertenecen a ningún bloque (ISSUE abierta): sus alertas salen "Sin bloque" hasta que negocio los asigne.
- Todos los umbrales siguen provisionales (D5); el cambio de GILC mueve cifras visibles (GILC% > 100 % deja de mostrarse).

## Evidence
- Revisión `knowledge/reviews/review-2026-10-27-synthetic-personas.md` (A1, A4, B7).
- Tests: `backend/tests/api/test_g1_alerts_coherence.py` y `test_g1_alerts_real.py` (Missing Rev 1.253,61 = 739,70 + 215,85 + 201,15 + 96,91).

## Amendment 2026-10-27 (K-078, ISSUE-027)
Los Sub-Ind sin bloque (Airbus, TRV, PORTUGAL, Amadeus, Sonae...) son **cuentas paralelas a los portfolios**, no datos sin mapear. El dueño de la alerta pasa de «Sin bloque (TRV)» a «Fuera de portfolio · TRV» (neutro, sin color de aviso) en alertas, agenda del CG Lead, Missing Rev, buzón y borrador de cierre. El bucket «0» sigue siendo «Pequeñas cuentas (sin cliente)». El filtro `responsable` de Missing Rev acepta `fuera-portfolio` (preferido) y `sin-bloque` (valor antiguo, estable para enlaces). La consecuencia «sus alertas salen "Sin bloque" hasta que negocio los asigne» queda sustituida por esto.

## Up
- [[00-decisions-MOC]]
