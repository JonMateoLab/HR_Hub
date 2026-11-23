---
type: engine
title: "Motor: Agente Diagnóstico (reglas)"
slug: engine-diagnostico
status: active
last_updated: 2026-10-26
tags: [engine]
build_status: built
---
# Motor: Agente Diagnóstico (reglas)

**Estado de build:** built · **Fuente:** TDS §6 · FR-09, FR-10 · D5

## Propósito
Generar alertas por excepción con causa (top contribuyentes) y acción sugerida de plantilla. Determinista, sin LLM en v1.

## Entradas
Vistas calculadas + `config/alerts.yaml`.

## Algoritmo
Para cada nivel y nodo: calcular la métrica, comparar con el umbral y `min_abs`. Si se dispara, la **causa** es el top 3 de hijos por contribución (delta hijo / delta padre; en pp: `CCI_hijo - CCIPlan% * Rev_hijo`). Acción desde plantilla. Severidad ALERTA / REVISAR / OK por nivel.

Reglas iniciales (D5, todas `provisional`): Rev B/(W) Plan % < -5 %; CCI% B/(W) Plan < -2 pp; Sales B/(W) Plan % < -25 %; CCI% B/(W) LFY; Missing Rev por cliente > 100 k$; DQ sin mapear > 0; coherencia B/(W) Operations vs estándar.

## Configuración
`config/alerts.yaml`: `id, metric, levels, threshold, severity_bands, min_abs, explain_by, action_template, status`. Regla nueva = una entrada YAML, cero código (NFR-08).

## Salidas
`Alert{id, rule, level, path, value, threshold, gap_abs, unit, severity, contributors[3], action, drill_link}`. Estado vacío legítimo: "Sin alertas" + umbrales activos (fixture F3).

## Invariantes
- Mismo input, mismas alertas.
- Alertas por lente en F1: 3-10 (S5).
- Cada alerta enlaza a su desglose.

## Anclas de ledger
K-040, K-015, K-008; viabilidad B3.

## Estado real (2026-10-26)
Decisiones: ADR-0018. Pendiente: alertas por lente 12 (CG Lead) y 11 (Clusters) sobre el techo de 10 (S5); ver revisión 2026-10-26.

Evidencia de build: commits `653a304` (reglas YAML), `a791879` (gap = desviación vs plan), `63e9ff9` (`/api/alerts/rules`), `fbd3b34` (iconos y titulares).

## Up

[[00-engines-MOC]]
