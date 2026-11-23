---
title: SPP Monitor — Viabilidad (léelo primero)
status: v1.0
date: 2026-10-26
---

# Viabilidad — léelo primero

Cada apuesta se mide sobre los datos reales (Book1 Sep FY27 y PRD Close desbloqueado), no se argumenta.

| # | Apuesta | Por qué podría ser falsa | Medición | Resultado | Veredicto |
|---|---|---|---|---|---|
| B1 | El PRD Close se reproduce de forma determinista desde Book1 | Ajustes manuales, filtros ocultos, fórmulas desconocidas | Extracción de las 21 dinámicas (K-011/012/014). Recalculo de Sub CG (12 Sub-CG + total × 17 KPIs) y de MM Transportation/AE | **Sub CG: 215/215 celdas exactas** (tolerancia 0,05 en importes, 0,005 en ratios). MM: celda de muestra exacta; diferencias conocidas de 174,8 por reclasificación (K-017) | **holds** |
| B2 | Book1 es el único input necesario para el cierre | El PRD podría mezclar otras fuentes | Las dos cachés apuntan a `database!A3:CQ` con las mismas 95 columnas que Book1 (K-002); los totales del Summary cuadran (K-005) | Mismo esquema y mismos totales | **holds** |
| B3 | Hay desviaciones reales que justifican alertas por excepción (no ruido) | Si todo está en plan, el Diagnóstico no aporta | Rev B/(W) Plan total −5.372 (−7,3 %); Sales B/(W) −40.354 (−56 %); 30.071 de Sales Plan sin Sub-CG (K-008); I&S CCI% −8 pp vs plan; LS Sales −5.678 vs plan | Señales materiales en varios niveles | **holds** |
| B4 | El agente Consulta responde con cifras correctas si solo usa herramientas del motor | Un LLM puede inventar o mezclar k$ con k€ | Patrón ya probado en n8n (K-032) con reglas de moneda (K-030); aquí el LLM no calcula, llama a herramientas deterministas | Sin medir aún sobre este dataset | **weak** → golden set de 10 preguntas (docs/design/06-EVALUATION.md), puerta S3 |
| B5 | Las 4 lentes de la presentación se pueden alimentar con Book1 | Pipeline y utilización: el extracto Book1 no los incluye | CG Lead = Summary/Sub CG; Top Clients = Sub-CG "Top Client" × Master Client; Clusters = hoja Cluster; Mid Market = hoja MM. Pipeline y utilización: no hay columna (K-042) | 4 de 4 lentes con datos; 2 de los 4 KPIs de la maqueta sin fuente | **holds** con recorte: pipeline y utilización fuera (PRD §5) |
| B6 | La Fase 1 aporta valor con un solo mes | Sin histórico no hay tendencia ni previsión | Book1 = solo Sep (K-003); el valor de v1 es el plan vs real, el LFY (columnas PY) y la calidad del dato | Comparativas vs plan y vs año anterior disponibles; tendencia no | **holds** para Diagnóstico; Evolution queda como vista de 1 mes |
| B7 | Ejecución 100 % local con datos confidenciales | El PRD está cifrado; Claude es un servicio externo | Book1 se lee en local; el PRD solo hace falta como referencia de reconciliación. El usuario aprueba enviar agregados a Claude (D3, 2026-10-26) | Viable con la regla "solo agregados al LLM" | **holds** |

## Qué recortamos o reformamos por estas mediciones
- **Pipeline y Utilización** (B5): fuera de v1. Las tarjetas aparecen como "Sin fuente: requiere MME / HR"; nunca con cifras de mock.
- **Agente Consulta** (B4): se construye después de que el motor pase la reconciliación y solo se promociona si supera el golden set.
- **Evolution** (B6): el modelo admite varios meses; la UI muestra uno hasta que haya más Book1.

## Qué nos haría parar
- Si la reconciliación de alguna hoja baja del 98 % y la diferencia no se explica con una regla (reclasificación o etiqueta), paramos y averiguamos qué hace el PRD, en lugar de ajustar tolerancias.
- Si el agente Consulta da una sola cifra distinta de la del motor en el golden set, no se promociona. Se arregla la herramienta o el prompt, nunca se "acepta un margen".
- Si el próximo Book1 cambia el esquema de columnas sin aviso de forma recurrente, la ingesta necesita un contrato con quien genera el extracto antes de seguir.
