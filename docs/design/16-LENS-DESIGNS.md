---
title: 16 — Diseño por lente (cada persona, su página)
status: v1.0 · 2026-10-26
---

# 16 — Diseño por lente

**Por qué:** las 5 lentes de Resumen compartían plantilla (4 tarjetas + alertas + tabla) y solo cambiaba el dato. El usuario (2026-10-26): *"cada persona necesita algo distinto; para eso eran las personas sintéticas"*. La presentación (K-040) ya distinguía foco y tipo de acción por nivel. Decisión: ADR-0026.

**Reglas comunes:**
- Todo dato sale del motor (Analyzer/visual policy cuando existan, `FinancialsRepository.aggregate` mientras tanto). Nada se calcula en el frontend.
- Unidades explícitas en cada cifra; split rendimiento / pequeñas cuentas donde haya un gap vs plan (ADR-0018 amendment).
- Las métricas sin fuente (pipeline, utilización, churn real, tendencia) se muestran como **"Sin fuente"** con la fuente necesaria: nunca se aproximan en silencio.
- Las **señales** (salud de cuenta, riesgo de cartera) son reglas deterministas en YAML, etiquetadas **"señal, no predicción"** y `provisional`.
- Máximo una cifra protagonista por página; el resto es cuerpo de texto o pie.

## Las 5 páginas

| Lente | Persona · momento | Pregunta que contesta | Secciones (en orden) | Lo que NO lleva |
|---|---|---|---|---|
| **CG Lead** · "Briefing de comité" | P1 · 2 min antes del Comité Ejecutivo | ¿Dónde estamos frente al plan, qué se tuerce y qué llevo al comité? | ① `headline` 4 KPIs con split · ② `bridge` waterfall Revenue Plan → pequeñas cuentas → aportación por Sub-CG (top 5 + resto) → Real · ③ `agenda` "3 temas para el comité" (los 3 hallazgos de mayor impacto, una línea + desglose) · ④ `heatmap` Sub-CG × [Rev vs plan %, CCI% vs plan pp, B2B, cobertura de backlog] · ⑤ `forward` señal adelantada: B2B y meses de cobertura de backlog | Tablas largas, detalle por cliente |
| **Top Clients** · "Salud de cuentas" | P2 (cuenta) · revisión semanal de sus cuentas | ¿Qué cuenta necesita atención y por qué? | ① `headline` total Top Clients · ② `accounts` una fila o tarjeta por Master Client: Revenue vs plan, CCI% vs plan, B2B, meses de backlog, GILC, Missing Rev y **señales** (margen ↓, cartera débil, facturación pendiente, sin crecimiento) · ③ `signals_summary` recuento por señal · ④ `concentration` peso de las 5 primeras cuentas | Waterfall global, mix de servicio |
| **Clusters** · "Posición por industria" | P3 (cluster) · preparación del comité táctico | ¿Dónde gana y dónde pierde cada industria, y de qué depende? | ① `headline` · ② `contribution` barras: aportación de cada cluster al gap total (peores primero) · ③ `matrix` Sub-Ind × Cluster (Revenue y gap; celdas vacías = sin actividad) · ④ `concentration` por cluster: % de las 3 primeras cuentas · ⑤ `service_mix` barras apiladas Revenue por Service Dimension/SG por cluster · ⑥ `no_source` Pipeline (MME) | Lista de clientes completa |
| **Mid Market** · "Cumplimiento y eficiencia" | P3 (MM) · seguimiento operativo | ¿Cumplimos plan en la cola larga, dónde se escapa y qué hay que perseguir? | ① `headline` · ② `compliance` barras: % de cumplimiento del plan por MM-Cluster · ③ `segments` Accenture Edge frente a ELE (Revenue, CCI%, cumplimiento) · ④ `distribution` nº de clientes, Revenue medio por cliente, % de clientes bajo plan, cola larga (< 100 k$) · ⑤ `small_accounts` conversión del plan de pequeñas cuentas (K-074) · ⑥ `chase_list` Missing Rev por perseguir con estado de seguimiento · ⑦ `no_source` Utilización (HR) | Waterfall por Sub-CG |
| **Responsable** · "Mi cartera" | P2 (portfolio NS, JMP…) · su revisión y su parte del comité | ¿Cómo va mi cartera, qué clientes la explican y qué tengo que hacer esta semana? | Selector de bloque (recordado en la URL) · ① `headline` de mi bloque · ② `my_clients` mis clientes ordenados por gap vs plan, con su contribución · ③ `my_alerts` · ④ `my_actions` lista de tareas: Missing Rev por perseguir con su estado (¿recuperable?, fecha) + acciones de las alertas · ⑤ `my_vs_peers` mi bloque frente a la media de los 7 bloques (Revenue vs plan %, CCI%) | Vista de toda SPP |

**P4 (Controller)** conserva sus superficies propias: Calidad, Reconciliación, Missing Rev y Exportación.

## Señales (YAML `config/signals.yaml`, deterministas, provisionales)

| id | Señal | Regla v1 (provisional) | Aplica a |
|---|---|---|---|
| margin-down | Margen bajo plan | CCI% B/(W) Plan < −2 pp | cuenta, cluster |
| weak-book | Cartera débil | B2B < 0,5 **y** meses de backlog (Current FY Backlog / Revenue del mes) < 6 | cuenta |
| unbilled | Facturación pendiente | Missing Rev > 100 k$ | cuenta, bloque |
| no-growth | Sin crecimiento | Rev GILC% < 0 con GILC significativo | cuenta |
| concentration | Concentración | 3 primeras cuentas > 60 % del Revenue del cluster | cluster |

**Meses de backlog** = Current FY Backlog / Revenue del mes. Book1 trae un solo mes, así que es una aproximación: se etiqueta *"aprox., con el Revenue de Sep"*.

## Contrato API (nuevo)

`GET /api/lenses/{lens}?filters=…&block=…` mantiene `{cards, view, alerts, thresholds, provisional}` por compatibilidad y añade:

```json
{
  "layout": "cg-lead | top-clients | clusters | mid-market | responsable",
  "title": "Briefing de comité", "question": "¿Dónde estamos frente al plan…?",
  "sections": [ { "id": "bridge", "kind": "bridge|agenda|heatmap|forward|accounts|signals_summary|concentration|contribution|matrix|service_mix|compliance|segments|distribution|small_accounts|chase_list|my_clients|my_alerts|my_actions|my_vs_peers|headline|no_source",
                  "title": "…", "subtitle": "…", "data": { … }, "components": [ /* same shapes as Consulta components: chart | table | kpi | alert_list */ ],
                  "provenance": {"load_id": "…", "request_hash": "…"}, "notes": ["aprox., con el Revenue de Sep"] } ]
}
```

- Las secciones que son gráficos o tablas reutilizan **los mismos componentes que Consulta** (chart/table/kpi/alert_list con objetos V `{value, unit, display}`), de modo que el frontend usa un solo renderer.
- `data` lleva solo lo propio de cada tipo de sección: el `heatmap` lleva una severidad por celda; `accounts`, sus señales; `my_actions`, sus tareas con estado.
