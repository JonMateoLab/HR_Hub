---
type: reference
title: "Inventario de fuentes (../sources/)"
slug: source-inventory
status: active
last_updated: 2026-10-26
tags: [sources]
---
# Inventario de fuentes (../sources/)

Ruta: `~/Desktop/Song/Solutions/Internal Tools/SPPMonitor/sources/` (gitignored; nunca se commitea).

| Fichero | Qué es | Notas |
|---|---|---|
| `Book1.xlsx` | Extracto plano MMB+EAC, 13.026 x 95, Sep FY27 | Input real (K-001) |
| `PRD Iberia Sep FY27 Close (001).xlsx` | PRD original | **Cifrado** (CDFV2, etiqueta de sensibilidad); solo Excel con la cuenta del usuario lo abre (K-020). Nunca se procesa |
| `PRD Iberia Sep FY27 Close Unlocked.xlsx` | Copia desbloqueada por el usuario | Solo referencia de reconciliación y fuente del extractor |
| `prd_spec/pivot-definitions.txt` | Definiciones de las 21 dinámicas, generado en sesión | Prototipo del extractor (K-011) |
| `n8n/conversational-qa-agent-v0.1.json` | Flujo n8n Q&A (Song Semantic SQL Agent) | Origen de K-030..K-032 |
| `n8n/conversational-qa-agent-v0.1-prompts.txt` | Prompts del flujo | Semántica y sinónimos |
| `n8n/financial-data-uploader-v0.1.json` | Uploader xlsx a Supabase `song_sales_reporting` | K-033; el ledger cita `financial-data-uploader-v0.1.json` (nombre distinto del fichero presente) |
| `spp_presentation.html` / `spp_presentation_v0.html` | Presentación del Modelo de Gobierno Agéntico | K-040, maqueta con KPIs de mock (K-042) |

Pendiente: `FW_ PRD SPP Sep FY27 Close.eml` (ilegible, ISSUE-001). Documentos del proyecto: `docs/design/02-PRD.md`, `docs/design/03-TECHNICAL-DESIGN.md`, `docs/design/01-PRODUCT-STRATEGY.md`, `docs/design/15-KNOWLEDGE-LEDGER.md`, `docs/design/10-VIABILITY.md`.

## Up

[[00-reference-MOC]]
