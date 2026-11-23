---
title: SPP Monitor — Frame (Specsmith Step 2)
status: draft — pending approval
date: 2026-10-26
---

# SPP Monitor — Frame

## North Star
**El cierre PRD de SPP sin Excel manual:** se carga el `Book1.xlsx` del mes y en un minuto el líder tiene el *PRD Close* reconciliado, las alertas por excepción y un agente al que preguntar en lenguaje natural. Es la Fase 1 ("Fundamentos": Consulta + Diagnóstico) del *Modelo de Gobierno Agéntico* de `spp_presentation.html`, construida sobre los datos reales.

**Lema:** *superficie simple, motor potente.* Arriba: un portal con 4 lentes. Debajo: un motor determinista que reproduce el cierre celda a celda.

## Lo que ya sabemos (medido, no supuesto)
- `Book1.xlsx` es el extracto plano MMB + EAC del mes: 13.026 filas × 95 columnas, Sep FY27 (Q1), Client Group "SPP PRD", España + Portugal, unidades en miles.
- El `PRD Iberia Sep FY27 Close` está compuesto por **tablas dinámicas sobre esas filas**: Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, Evolution, SG, Client Detail PRD y Missing Rev. Tienen filtros de página (Month, Quarter, Country, Service Group, Service Dimension, Segment) y KPIs calculados.
- **Reconciliación de la hoja MM:**
  - Transportation / Accenture Edge desde Book1 coincide exactamente en Sales 12,3 · Revenue 511,1 · CCI 11,0 · B/(W) Plan −891,3 / −60,5 · BD 33,2 · Backlog 6.149,7 / 15.030,1.
  - Fórmulas deducidas: CCI% = CCI / Rev · B2B = Sales / Rev · GILC% = (Act − PY) / PY · CCI% B/(W) Plan = CCI% − CCI Plan / Rev Plan · CCI% B/(W) LFY = CCI% − CCI PY / Rev PY.
  - Diferencias conocidas:
    1. 174,8 de Sales (y 170,6 de backlog) clasificados en PRD-Portugal en Book1 y en Consumer en el PRD.
    2. La etiqueta "Consumer " (con espacio final) aparece en el PRD como "0".
- **Las 12 hojas leídas** (copia desbloqueada): Summary, Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, Evolution, SG, Client Detail PRD y Missing Rev.
  - **Totales:** el Summary cuadra con Book1 MMB (Sales 31.117 · Rev 68.491 · CCI 20.941 · Missing Rev 1.254).
  - **Variante de B/(W) incoherente:** Summary y SG usan *B/(W) Plan Operations* (Rev −5.285) y el resto de hojas *B/(W) Plan* (−5.372). Hay que decidir cuál es la oficial.
  - **Vista por líder:** *Responsable* tiene un bloque por responsable de portfolio (NS, JMP, AM, … desde `Portfolio` PTF.\*).
  - **Seguimiento manual:** *Missing Rev* incluye columnas que se rellenan a mano (¿Recuperable?, Fecha de recuperación, Comentarios). El MVP debe permitir rellenarlas.
- **El brain** (`solutions/spp-agentic-governance-model.md`) lo registra como propuesta *candidate*. Las cifras de impacto (−80 % de comités, ×10) son hipótesis sin baseline: no se usarán como hechos.
- **Calidad de datos que ya aparece:**
  - un bucket Sub-CG = 0 con 30.071 de Sales Plan sin asignar;
  - etiquetas incoherentes ("INDUSTRIALS" frente a "Industrials", "TECHNOLOGY SERVICES" frente a "Technology Services");
  - divisiones por cero (#DIV/0!) y GILC% absurdos (−636.621) cuando el año anterior es cercano a 0.

## Audiencias
- **Primaria:** los líderes de SPP Products por nivel de gestión: CG Lead, Top Clients, Clusters, Mid Market.
- **Secundaria:** el equipo de control/PMO que hoy convierte Book1 en el PRD Close y lo envía por email.
- **No leerá nunca la documentación:** el MD que solo quiere ver la alerta y la causa.

## No negociables
1. **Todo número tiene trazabilidad:** cualquier KPI permite bajar a las filas de Book1 que lo componen.
2. **Motor determinista:** el mismo Book1 produce el mismo cierre; el LLM nunca calcula cifras, solo consulta el motor y explica.
3. **Reconciliación como test:** la salida reproduce las hojas del PRD Close dentro de una tolerancia de ±0,1; cada diferencia queda explicada en un informe.
4. **Ejecución 100 % local**, sin servicios cloud. Los datos son confidenciales: no salen del portátil salvo lo que reciba el agente de Consulta (ver Decisión D3).
5. **Preparado para Azure:** capa de datos tras una interfaz (Excel local → Postgres/Blob), stack alineado con BigDealHunter.

## Alcance IN (MVP v1)
1. **Ingesta + calidad:** carga de Book1, normalización de etiquetas y un informe de calidad de datos (sin mapear, incoherencias, filas Missing Revenues).
2. **Motor PRD Close:** las vistas dinámicas del PRD con sus KPIs y filtros, más una exportación a `.xlsx` con el mismo layout.
3. **Portal "Centro de Gobierno Agéntico":** 4 lentes (+ una quinta, *Responsable*, añadida en el PRD FR-06 tras leer las 12 hojas) con tarjetas de Revenue vs plan, CCI% vs plan, Sales/B2B, Backlog y Missing Revenues, y navegación de cluster a cliente y a contrato.
4. **Agente Diagnóstico (por reglas):** umbrales configurables en YAML que generan alertas por excepción. Cada alerta indica qué se desvía, cuánto, la causa principal (top contribuyentes) y una acción sugerida.
5. **Agente Consulta:** preguntas en lenguaje natural respondidas mediante la CLI de Claude Code en modo headless, que llama a herramientas del motor y nunca recibe el Excel en bruto.

## Alcance OUT (y por qué)
- **Agentes Previsión, Simulación, Estrategia, Talento y Seguimiento:** son las Fases 2-3 del roadmap. Necesitan pipeline (MME) y utilización (HR), que este extracto (Book1, de MMS/MMB/MME) no incluye; habría que ampliarlo o conectar MME y RR. HH. (K-079).
- **Pipeline y Utilización en el portal:** la maqueta los muestra, pero no hay dato. Aparecerán como "sin fuente" y no se inventarán.
- **Vista "Evolution" multimes:** Book1 trae un solo mes. El modelo de datos admitirá varios meses, pero la v1 solo muestra septiembre.
- **Conectores en tiempo real a MMS/MMB/MME, autenticación, envío de emails y despliegue en Azure:** quedan para la migración. La v1 entrega una nota de migración y Bicep v0 que no se despliega.

## Qué NO construir
- Ningún chatbot que calcule cifras por su cuenta (rompería el no negociable 2).
- Ninguna réplica pixel a pixel del Excel: el valor está en las alertas y la trazabilidad, no en el formato.

## Criterios de éxito (falsables)
- **S1:** el motor reproduce las celdas numéricas de **cada una de las 12 hojas** con tolerancia 0,05 en importes y 0,005 en ratios, en al menos el 98 % de ellas; el resto queda explicado en el informe de reconciliación. *(Amended 2026-10-26: unificado con PRD NFR-01.)*
- **S2:** del Book1 cargado al portal con alertas en menos de 60 s en local.
- **S3:** el agente Consulta responde correctamente al menos 8 de 10 preguntas de oro, con cifras idénticas a las del motor.
- **S4:** el informe de calidad detecta los 4 problemas conocidos: (1) Sub-CG 0 sin asignar; (2) etiquetas incoherentes; (3) KPIs no significativos (#DIV/0! y GILC absurdo con PY≈0); (4) incoherencia B/(W) Operations vs estándar. *(Amended 2026-10-26: unificado con PRD §10.)*

## Stack propuesto (alineado con BigDealHunter)
- **Backend:** Python 3.12 + FastAPI + pandas. Repositorio `FinancialsRepository` con implementación Excel en local y Postgres en Azure.
- **Frontend:** Next.js 15 + Tailwind, con la estética de la maqueta del portal de la presentación.
- **Agentes:** Diagnóstico como motor de reglas en Python; Consulta con `claude -p` y un servidor MCP local que expone las consultas del motor. En Azure se sustituye por el `llm_client` de Azure OpenAI de BigDealHunter.
- **Tests:** pytest, con el test de reconciliación contra el PRD como puerta.

## Decisiones necesarias antes de construir
- **D1. Email `FW_ PRD SPP Sep FY27 Close.eml`:** es ilegible porque macOS bloquea la carpeta. Pégalo aquí o cópialo a `~/Documents/SPPMonitor/sources/`. Sirve para saber quién envía, a quién y qué se comenta: el flujo actual.
- **D2. B/(W) Plan oficial:** ¿"Operations" (Summary/SG) o la estándar (resto de hojas)? Propuesta: mostrar la estándar y marcar la diferencia como alerta de coherencia.
- **D3. Datos confidenciales y Claude:** el agente Consulta enviaría agregados (no filas en bruto) a Claude vía Claude Code CLI. ¿Es aceptable con la licencia corporativa? Alternativa: modo solo local con plantillas de preguntas.
- **D4. Ubicación del proyecto:** `~/Documents/SPPMonitor`. En `Desktop/Song/Solutions/SPPMonitor` esta sesión puede escribir pero no leer (bloqueo de macOS). Se moverá allí cuando se resuelva el permiso.
