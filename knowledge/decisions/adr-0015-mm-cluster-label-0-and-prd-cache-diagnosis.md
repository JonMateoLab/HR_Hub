---
type: decision
title: "ADR-0015 Etiqueta "0" → "Consumer " en MM y diagnóstico con la caché del PRD"
slug: adr-0015-mm-cluster-label-0-and-prd-cache-diagnosis
status: accepted
last_updated: 2026-10-26
tags: [decision, engine]
---

# ADR-0015 Etiqueta "0" → "Consumer " en MM y diagnóstico con la caché del PRD

## Context
MM reconcilia al 90,41 % y Cluster al 98,36 %. El PRD muestra "0" donde Book1 tiene "Consumer " (330 filas) y difiere en otras 25 filas de MM-Cluster y 10 de Cluster (K-061, ISSUE-004/005). Había que separar error de lógica de diferencia de versión del dato.

## Decision
1) `config/reconcile.yaml` declara `label_equivalences: mm: "0" → "Consumer "` para que esa fila empareje y se informe como diferencia de etiqueta. 2) `engine/prd_cache.py` lee los registros de la caché del PRD y, solo como diagnóstico (nunca en las cifras del portal), sustituye MM-Cluster y Cluster por los del PRD: con ellos MM y Cluster reconcilian al 100 % (K-061). 3) MM queda como brecha documentada con suelo del 90 % en `KNOWN_BELOW_TARGET`; el resto de hojas exige ≥ 98 %.

## Alternatives
| Opción | Por qué no |
|---|---|
| Sobrescribir las etiquetas de Book1 con las del PRD | Las cifras del portal dependerían de un fichero de referencia; el PRD re-etiqueta a mano (K-061) |
| Subir tolerancias o bajar el umbral global | Prohibido ajustar para pasar (NFR-01); oculta la causa |
| Aceptar MM sin diagnóstico | El controller preguntaría de dónde salen los 174,8 k$ (K-017) |

## Consequences
**Más fácil:** la causa de la brecha está medida (re-etiquetado manual, no lógica del motor). **Más difícil:** NFR-01 (≥ 98 % en las 12 hojas) no se cumple en MM hasta que negocio decida qué fuente de etiquetas es oficial (ISSUE-004); el suelo del 90 % puede esconder un empeoramiento de hasta ocho puntos. La alerta `reconciliation-gap` seguirá abierta en el lente Mid Market.

## Evidence
- `backend/config/reconcile.yaml:1-6`
- `backend/app/engine/prd_cache.py:1-9`
- `backend/tests/test_data_reconciliation.py:19-21`
- `backend/tests/test_data_reconciliation.py:100-108`
- `backend/tests/test_data_reconciliation.py:128-139`
- `GET /api/reconciliation (MM 905/1001 = 0,9041)`
- Ledger: K-016, K-017, K-061, ISSUE-004, ISSUE-005

## Up
- [[00-decisions-MOC]]
