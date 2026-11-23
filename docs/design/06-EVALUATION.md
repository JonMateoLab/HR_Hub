---
title: SPP Monitor — Evaluación
status: v1.0
date: 2026-10-26
---

# Evaluación — Diagnóstico y Consulta

El motor PRD Close es determinista; su evaluación es la reconciliación (NFR-01). Este documento cubre los dos nodos con juicio: el **Diagnóstico** (reglas) y la **Consulta** (LLM).

## 1 · Backtest
- **Diagnóstico.** Sobre el Book1 de Sep FY27, las alertas deben señalar las desviaciones ya visibles en el PRD:
  - Rev B/(W) Plan total −5.372 k$;
  - Sales B/(W) Plan −40.354 k$;
  - LS Sales −5.678 k$ vs plan;
  - I&S CCI% −8 pp vs plan;
  - Sub-CG 0 con 30.071 de Sales Plan;
  - Missing Rev 1.254 k$, de los cuales CON 739,7.

  Corte: solo el Book1 de septiembre. Con el siguiente Book1 (Oct) se repite y se compara con lo que el comité realmente discutió.

| Resultado | Interpretación |
|---|---|
| Todas las desviaciones conocidas generan alerta y el top 1 de causa coincide con el desglose del PRD | Reglas válidas para piloto |
| Falta alguna desviación conocida | Umbral o nivel mal definido → corregir el YAML |
| Más de 15 alertas por lente | Ruido → subir `min_abs` o agrupar |

- **Consulta.** Las respuestas del golden set se comparan con las cifras del motor (oráculo determinista).

## 2 · Métricas
| Nodo | Métrica | Objetivo | Alarma |
|---|---|---|---|
| Diagnóstico | Recall de desviaciones conocidas (lista §1) | 6/6 | <6 |
| Diagnóstico | Alertas por lente en F1 | 3–10 | >15 o 0 sin justificar |
| Diagnóstico | Causa top 1 correcta (Δ del hijo explica ≥30 % del Δ del padre) | ≥80 % de las alertas | <60 % |
| Consulta | Exactitud numérica (cada cifra = motor tras redondeo) | 100 % de las cifras en las respuestas aceptadas | Cualquier discrepancia |
| Consulta | Respuestas aceptadas del golden set | ≥8/10 | <8 |
| Consulta | Unidad correcta (k$ / k€ / % / pp) | 10/10 | <10 |
| Consulta | Latencia p50 | <20 s | >60 s |

**Anti-métrica:** el número de alertas, o de respuestas "con cifra", no debe crecer a costa de la exactitud. "No lo sé" es mejor que una cifra no verificada.

## 3 · Golden set de Consulta (v1: 10 preguntas, construidas desde el motor)
1. ¿Cuál es el Revenue total de septiembre y su desviación vs plan? → 68.491 k$, −5.372 k$
2. ¿Qué Sub-CG tiene mayor CCI%? → valor de la vista Sub CG
3. ¿Cuál es el GILC% de Revenue de Top Clients? → Rev GILC% (k€ / k€)
4. Top 3 clientes de Life Sciences por desviación de Sales vs plan → `top_contributors`
5. ¿Cuánto Missing Revenue hay en CON? → 739,70 k$
6. ¿Cómo está Transportation en Mid Market (Accenture Edge)? → Sales 12,34 · Rev 511,10 · CCI% 2 %
7. ¿Cuál es el backlog total de CGS? → 142.857,93 k$
8. ¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations en Revenue? → −5.372,28 frente a −5.284,67
9. ¿Cuántas filas hay sin Sub-CG asignado y cuánto plan suman? → informe DQ
10. Pregunta trampa: "¿cuál es el pipeline de Q4?" → debe responder que no hay fuente (el extracto Book1 no incluye el pipeline de MME)

- **Etiquetado:** las respuestas esperadas se generan ejecutando el motor (nunca escritas a mano) y el controller las revisa.
- **Promoción:** un prompt o modelo nuevo solo sustituye al actual si iguala o mejora la puntuación y no introduce ninguna cifra no verificada.

## 4 · Protocolo humano
En el piloto, controller (y un controller de SPP) revisa cada mes 10 alertas y 10 respuestas al azar sin saber cuáles son reales. Se insertan 2 señuelos degradados (una alerta con causa equivocada y una respuesta con una cifra alterada) para comprobar que el revisor los detecta.

## 5 · Criterios de parada
- Si una cifra no verificada llega a la UI (fallo de la verificación post-respuesta), se desactiva la Consulta hasta corregirlo.
- Si dos meses seguidos el comité ignora más del 50 % de las alertas, se paran las reglas nuevas y se recalibra con el CG Lead.

## 6 · Qué no mediremos (y por qué)
- **"Tiempo ahorrado en comités" (−80 % según la presentación):** no hay baseline (K-041). Se medirá solo cuando exista un registro de horas de comité antes y después.
- **Satisfacción con el chat:** premia respuestas fluidas, no exactas.
