# SPP Monitor — Centro de Gobierno Agéntico (Fase 1)

Carga el extracto mensual MMB/EAC (Book1) de SPP Products y reproduce el **PRD Close** de forma determinista: 12 vistas reconciliadas contra el oficial, alertas por excepción con su causa (agente Diagnóstico) y preguntas en lenguaje natural (agente Consulta vía Claude Code CLI). Local-first; migración posterior a Azure con la arquitectura de BigDealHunter.

- Empieza por `CLAUDE.md` (tabla read-first) y `docs/design/10-VIABILITY.md`.
- Las fuentes confidenciales viven **fuera del repo**, en `../sources/` (ver `../sources/README.md`).
- Vault del proyecto: abre `knowledge/` como vault de Obsidian.

```
make setup   # uv (Python 3.12) + npm ci
make verify  # tests + reconciliación + lint
make dev     # API 127.0.0.1:8000 + portal localhost:3000
```
