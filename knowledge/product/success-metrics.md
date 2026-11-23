---
type: product
title: "Métricas de éxito, anti-métrica y criterios de parada"
slug: success-metrics
status: active
last_updated: 2026-10-26
tags: [metrics]
---
# Métricas de éxito, anti-métrica y criterios de parada

**Fuente:** PRD §10, §10b · viability "Qué nos haría parar".

| id | Métrica | Objetivo | Alarma |
|---|---|---|---|
| S1 | Reconciliación por hoja (NFR-01) | >=98 % y 100 % explicadas | <98 % en cualquier hoja |
| S2 | Tiempo de carga a portal | <60 s | >120 s |
| S3 | Golden set de Consulta | >=8/10 exactas | Cualquier cifra distinta de la del motor |
| S4 | Problemas de calidad detectados en F1 | 4/4 conocidos | <4 |
| S5 | Alertas por perímetro en F1 | 3-10 por lente | >15 (ruido) o 0 sin justificación |

**Anti-métrica:** el total de alertas no debe subir mes a mes sin que suban las desviaciones reales. Más alertas no es más valor.

**Criterios de parada** (no se ajustan tolerancias para "pasar"):
- Hoja <98 % sin diferencia explicable por regla: parar y averiguar qué hace el PRD.
- Una sola cifra de Consulta distinta del motor en el golden set: no se promociona.
- Cambios recurrentes de esquema de Book1 sin aviso: hace falta contrato con quien genera el extracto.

**Salida por fase:** v1 local = S1-S5 en verde con F1 + demo ensayada + DoD; piloto = dos meses cargados, umbrales validados, 1 comité; Azure = fuera de este build.

## Up

[[00-product-MOC]]
