---
type: architecture
title: "Seguridad y privacidad"
slug: security-privacy
status: active
last_updated: 2026-10-26
tags: [security]
---
# Seguridad y privacidad

**Fuente:** TDS §10 · PRD §4.5 · K-020.

- Datos financieros confidenciales de Accenture: solo local. `../sources/`, `data/`, `reports/*.json`, `exports/` en `.gitignore` (NFR-05, con test que falla si hay `.xlsx` versionado).
- API solo en `127.0.0.1`; CORS restringido a `localhost:3000`.
- El LLM recibe **solo agregados** (D3, ADR-0004); herramientas MCP limitan filas (max 200) y columnas; log de cada llamada en `logs/consulta.jsonl`.
- Fencing: nombres de cliente/contrato son contenido no confiable, delimitado, nunca instrucción.
- El PRD original cifrado nunca se procesa (K-020); la copia desbloqueada es solo referencia de reconciliación.
- Proyecto en `~/Desktop/Song/Solutions/Internal Tools/SPPMonitor` (ADR-0031; sustituye a ADR-0005).

## Up

[[00-architecture-MOC]]
