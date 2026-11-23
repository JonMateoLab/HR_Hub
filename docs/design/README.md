# docs/design — SPP Monitor

Numeración alineada con BigDealHunter (`platform/docs/design/`). Los huecos (04, 05, 07) se llenan cuando el documento exista; no se renumera.

| Doc | Qué responde | Estado |
|---|---|---|
| [10-VIABILITY.md](10-VIABILITY.md) | **Léelo primero.** ¿Se sostiene cada apuesta? (medido sobre datos reales) | v1.0 |
| [01-PRODUCT-STRATEGY.md](01-PRODUCT-STRATEGY.md) | Frame aprobado: north star, alcance IN/OUT, no negociables | aprobado 2026-10-26 |
| [02-PRD.md](02-PRD.md) | Requisitos FR/NFR, personas, métricas, DoD | Draft v1.0 |
| [03-TECHNICAL-DESIGN.md](03-TECHNICAL-DESIGN.md) | Arquitectura, motores, API, tests, hitos | Draft v1.0 |
| 04-DATA-MODEL.md | Se extraerá de 02-PRD §8 + 03 §4-5 cuando exista el esquema Postgres (migración) | pendiente |
| [06-EVALUATION.md](06-EVALUATION.md) | Golden set de Consulta, backtest del Diagnóstico, criterios de parada | v1.0 |
| [08-DECISIONS.md](08-DECISIONS.md) | Índice de ADRs (los ADR viven en `knowledge/decisions/`) | vivo |
| [09-AZURE-ARCHITECTURE.md](09-AZURE-ARCHITECTURE.md) | Arquitectura Azure + Bicep v0 en `infra/azure/` (T5, solo diseño, nunca desplegado) | v0 (2026-10-26) |
| [15-KNOWLEDGE-LEDGER.md](15-KNOWLEDGE-LEDGER.md) | Procedencia de cada hecho (K-001…K-062, A-001…A-005) | v1.0 |
| [16-LENS-DESIGNS.md](16-LENS-DESIGNS.md) | Qué ve cada persona en su lente (secciones, señales, contrato) | v1.0 |
| [18-CONSULTA-V3-DESIGN.md](18-CONSULTA-V3-DESIGN.md) | Consulta v3: QPL, traducción determinista, compilador, estado, verificador, puerta y fases (ADR-0038) | Draft v1.0 (2026-10-29) |
| [19-SEMANTIC-LAYER-V2.md](19-SEMANTIC-LAYER-V2.md) | Capa semántica v2: negocio frente a vocabulario, registro de métricas, versión y aprobación, tiempo, entidades, API/MCP/diccionario, migración y fases (ADR-0040) | Draft v1.0 (2026-10-30) |
| [20-CONVERSATIONAL-LAYER.md](20-CONVERSATIONAL-LAYER.md) | Capa conversacional de Consulta: taxonomía de seguimientos, causas raíz, modelo de estado, contexto visible y plan de arreglo P0-P2 (ADR-0038) | Draft v1.0 (2026-11-03) |
