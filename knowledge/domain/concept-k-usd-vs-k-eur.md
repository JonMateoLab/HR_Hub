---
type: concept
title: "k$ vs k€"
slug: concept-k-usd-vs-k-eur
status: active
last_updated: 2026-10-26
tags: [concept]
---
# k$ vs k€

Regla de unidades honesta: **k$** (moneda global) en Sales, Revenue, Contract CI, CCI y backlog; **k€** (moneda local) en Revenue Restated y Revenue PY. Nunca se suman ni restan. Cada KPI declara su unidad en `kpis.py`, la API la devuelve con el valor y la UI la muestra (NFR-07). El agente Consulta usa k$ por defecto y k€ solo para GILC/restated. Origen: flujo n8n "Conversational Q&A Agent v0.1".

**Fuente:** PRD §4.4, NFR-07; TDS §7 · **Ledger:** K-030, K-031

## Up

[[00-domain-MOC]]
