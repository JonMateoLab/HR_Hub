---
type: reference
title: "Datos sintéticos de demostración (vídeo de SPP Monitor)"
slug: ref-synthetic-demo-data
status: active
last_updated: 2026-11-16
tags: [demo, synthetic]
---
# Datos sintéticos de demostración

**Qué es.** Un Book1 inventado, con la misma hoja y las 95 columnas que espera la ingesta, para que el vídeo de demostración (`demo-video/v2-panel/script_es.md`) no muestre ninguna cifra real. Lo escribe `backend/scripts/make_synthetic_book1.py` en `SPPMonitor/demo-sources/data/FY27-09-Sep/Book1.xlsx` (fuera de git).

**Qué conserva de la realidad.** Solo el vocabulario organizativo, porque las lentes y los bloques de Responsable se definen sobre él: Sub-CG, bloques (NS, JMP, AM, JC, BP, AG, MO por Sub-Ind), clusters, MM-Cluster, segmentos y grupos de servicio. Los clientes son inventados («Grupo Alameda», «Nortia Farma»…); los bloques solo contienen los Sub-Ind de organización (LS, CGS, RTL, I&S, IE, MOBILITY, A&D, AUTO SUPP), nunca un Sub-Ind que sea un cliente real. Todos los identificadores llevan el prefijo `SYN-`.

**Qué no hace.** Ninguna cifra se deriva de la real ni se escala a partir de ella: los objetivos por Sub-CG (plan, cumplimiento, B2B, CCI%, GILC) están escritos a mano en `SUBCG` del script; las filas salen de un RNG con semilla (`20261116`) y se reescalan a esos objetivos. Un test (`tests/test_synthetic_book1.py`) comprueba que pasa la ingesta, que es determinista y que no contiene nombres de una lista de empresas reales.

**La historia que cuenta.** Revenue por debajo del plan; parte rendimiento y parte plan de pequeñas cuentas (Sub-CG «0») sin cliente; severidades mezcladas (Revenue y Sales REVISAR, CCI% OK, Missing Rev ALERTA); alertas con bloque responsable; NS con cartera propia (Sub-Ind LS); B2B entre 0,3 y 1,2; magnitudes en k$ y columnas del año anterior en k€ (tipo fijo inventado 1,085).

## Regenerar y arrancar la instancia de demo
```
cd backend
.venv/bin/python scripts/make_synthetic_book1.py            # --seed N / --scale 0.2 / --out PATH
export SPP_SOURCES_DIR=<SPPMonitor>/demo-sources SPP_DATA_DIR=<SPPMonitor>/demo-data \
       SPP_REPORTS_DIR=<SPPMonitor>/demo-reports SPP_CONVERSATIONS_DB=<SPPMonitor>/demo-data/consulta.sqlite \
       SPP_USER=demo SPP_ADMINS=demo SPP_DEMO_SYNTHETIC=1 SPP_CORS_EXTRA_ORIGINS=http://localhost:3031 \
       SPP_USERS_DB=<SPPMonitor>/demo-data/users.sqlite SPP_INBOX_DB=<SPPMonitor>/demo-data/inbox.sqlite \
       SPP_CONFIG_DB=<SPPMonitor>/demo-data/config.sqlite
.venv/bin/python -m app.ingest.pipeline
.venv/bin/python -m uvicorn app.api.main:app --port 8030
# portal: cd frontend && NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8030 npm run dev -- -p 3031
```
`SPP_DEMO_SYNTHETIC=1` hace que `/api/loads/current` devuelva `synthetic: true` y el portal muestre «Datos sintéticos de demostración» en la barra superior.

**Referencia PRD.** El portal no necesita el libro PRD en ejecución (solo `reconcile`, `pivot_extract` y los tests `-m data`). Sin él no existe `reports/reconciliation.json`: la página de reconciliación dice que no hay ninguna ejecución y nada se muestra como 100 %.

## Up
[[00-reference-MOC]]
