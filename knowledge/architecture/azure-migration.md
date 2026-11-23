---
type: architecture
title: "Migración a Azure"
slug: azure-migration
status: active
last_updated: 2026-10-26
tags: [azure, migration]
---
# Migración a Azure

**Fuente:** TDS §11 · K-043, K-044 · PRD §5 OUT.

Nota `docs/azure-migration.md` + `infra/azure/*.bicep` v0, **no se despliega** (módulos de BigDealHunter).

| Local | Azure |
|---|---|
| ParquetRepository | Postgres Flexible Server 16 + Blob (ingesta del Book1 a contenedor `confidential`) |
| uvicorn | Container App API |
| next | Container App frontend |
| ClaudeCodeCli | AzureOpenAI (`llm_client`) |
| sqlite tracking | Postgres |

Se añaden Key Vault (secretos), Easy Auth (SSO), App Insights e ingesta programada como Container Apps Job. **Preflight:** comparar la cabeza de migraciones con la imagen desplegada (K-044: la imagen quedó por detrás de main en BigDealHunter).

Fuera de v1: conectores MMS/MMB/MME, SSO, emails, despliegue cloud. La portabilidad descansa en `FinancialsRepository` y `ConsultaBackend`.

## Up

[[00-architecture-MOC]]
