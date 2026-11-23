---
type: plan
title: "Master plan"
slug: master-plan
status: active
last_updated: 2026-10-26
tags: [plan]
---
# Master plan

## North Star
El cierre PRD de SPP sin Excel manual: cargar Book1, ver el cierre reconciliado, alertas con causa y preguntar en lenguaje natural (Fase 1 del Modelo de Gobierno Agéntico, K-040).

## Thrusts (TDS §13)
| Thrust | Día | Contenido | Puerta | Estado |
|---|---|---|---|---|
| T1 Motor | 1 | Ingesta + DQ + kpis + extractor + vistas + reconciliación de las 12 hojas | S1 y S4 | **hecho con brecha:** 10/12 hojas al 100 %, Cluster 98,36 %, MM 90,41 % (ADR-0015) |
| T2 API + exportación + Diagnóstico | 2 | FastAPI, exportador xlsx, reglas YAML | alertas F1 entre 3 y 10 por lente | **API hecha** (`7d48e6c`, `653a304`, `63e9ff9`); exportador xlsx **hecho** (`62089a3`); 12 y 11 alertas en 2 lentes |
| T3 Portal | 3 | 5 lentes, desglose, calidad, Missing Rev, reconciliación | guion de la demo | **en curso** (shell, brand kit, lentes, `/alerts/rules`) |
| T4 Consulta | 4 | MCP + CLI + verificación + golden set | S3 | **en curso** (chat rediseñado `8a90b11`..`2deba54`, historial FR-14 `3fffcad`, capa semántica ADR-0010, Consulta cableada a `/api/ask` `0014a79`); golden set sin medir |
| T5 Endurecer | 5 | Gates persona/adversarial, nota de migración + Bicep v0, vault auditado, ensayo | DoD PRD §16 | **en curso:** diseño Azure hecho (`09-AZURE-ARCHITECTURE.md`; Bicep v0 validado con `az bicep build`, nunca desplegado); falta ensayo y gates; revisión experta 2026-10-26 |

Camino mínimo: [[plan-first-output]]. Lo que no se hace ahora: [[plan-not-now]].

## Changelog
- **2026-10-26** Spec completa: PRD v1.0, TDS v1.0, frame aprobado, ledger K-001..K-045, viabilidad B1-B7 (6 holds, B4 weak). Decididos D2 (ADR-0003), D3 (ADR-0004), D4 (ADR-0005). Vault bootstrap creado y auditado. Build no iniciado.

- **2026-10-26 (build)** T1 motor construido: ingesta (`06e2e2a`), KPIs (`04bcd39`), extractor y 21 vistas (`d8da7c9`), reconciliación 12 hojas (`e9f3aa6`). T2: API FastAPI (`7d48e6c`), Diagnóstico (`653a304`, `a791879`), `/api/alerts/rules` (`63e9ff9`). T3: portal (`f974c26`), sistema de diseño de la casa (ADR-0008), brand kit "Perfect Reconciliation" (`dbb8913`), rediseño de Consulta como chat (`8a90b11`), iconos de severidad no direccionales (`fbd3b34`). Decisiones nuevas: ADR-0007 (Markdown + gráficos del motor), ADR-0008, ADR-0009 (historial por usuario), ADR-0010 (capa semántica + componentes), ADR-0011..0018 (decisiones del motor T1/T2). Revisión experta y adversarial: `../reviews/review-2026-10-26-expert-and-adversarial.md`. Cambios de DoD: ver PRD §16.

- **2026-10-26 (docs Azure)** T5 diseño hecho: `docs/design/09-AZURE-ARCHITECTURE.md` + `infra/azure/` (Bicep v0, `az bicep build`, nunca desplegado). Exportación Excel (`62089a3`), historial (`3fffcad`), rediseño del chat (`8a90b11`..`2deba54`), Consulta cableada (`0014a79`). Email del controller leído (`206b264`; K-070..K-077; Sub-CG 0 = cartera de pequeñas cuentas). ADR-0019..0023 propuestos; ISSUE-020..022 (riesgos Azure R3, R7, R8).

## Up

[[00-plans-MOC]]
