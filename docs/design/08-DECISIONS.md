# 08 — Decisiones (índice)

Cada decisión es un ADR propio en `knowledge/decisions/` (Context · Decision · Alternatives · Consequences · Evidence). Este índice no duplica el contenido.

| ADR | Decisión | Fecha | Origen |
|---|---|---|---|
| ADR-0001 | Stack local-first alineado con BigDealHunter (FastAPI + Next.js; Postgres/Container Apps en la migración) | 2026-10-26 | Usuario: "local con Claude Code, luego Azure con la arquitectura de BigDealHunter" |
| ADR-0002 | Vistas generadas desde las definiciones de dinámicas del PRD | 2026-10-26 | Diseño (K-011) |
| ADR-0003 | B/(W): replicar cada hoja tal cual y alertar la incoherencia | 2026-10-26 | Usuario (D2) |
| ADR-0004 | Consulta vía Claude Code CLI, solo agregados | 2026-10-26 | Usuario (D3) |
| ADR-0005 | Proyecto en `~/Documents/SPPMonitor`, no en Desktop | 2026-10-26 | Usuario (D4), bloqueo de macOS |
| ADR-0006 | El LLM nunca calcula cifras | 2026-10-26 | No negociable 2 |
| ADR-0007 | Consulta: Markdown renderizado (sin HTML crudo) y gráficos solo desde `make_chart` del motor | 2026-10-26 | Usuario (petición de gráficos + Markdown) |
| ADR-0008 | Portal con el sistema de diseño de la casa (light, acento desaturado), no la estética oscura/morada de la maqueta | 2026-10-26 | Usuario |
| ADR-0009 | Historial de Consulta por usuario (SQLite local → Postgres), identidad en un único punto (login local → Easy Auth) | 2026-10-26 | Usuario |
| ADR-0010 | Consulta: capa semántica única (`semantic_layer.yaml`) y componentes UI generados por el motor (estilo A2UI) | 2026-10-26 | Usuario (ontología + A2UI) |
| ADR-0011 | Ingesta conserva `N/A` como etiqueta | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0012 | Vistas: coincidencia raw como Excel (case-insensitive, espacios finales) | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0013 | Orden de filas = sortType de la dinámica o primera aparición | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0014 | ZERO_EPS = 1e-9 (paridad con Excel) | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0015 | MM: "0"→"Consumer ", diagnóstico con caché del PRD, brecha documentada (suelo 90 %) | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0016 | Summary = alias de sg-ytd | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0017 | BD Plan/Actual restated en k€ (SUPUESTO A-005) | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0018 | Diagnóstico: min_abs, reglas deshabilitadas, niveles excluidos, unidades | 2026-10-26 | Build T1/T2 (agentes de motor y API) |
| ADR-0019 | Identidad en Azure: Entra ID (Easy Auth, grupo), no GitHub OAuth; **superseded por ADR-0030** | 2026-10-26 | Diseño Azure (`09-AZURE-ARCHITECTURE.md` §13) |
| ADR-0020 | Tabla `fact` ancha en Postgres frente a Parquet en Blob; proposed, decide el test de paridad de M2 | 2026-10-26 | Diseño Azure (`09-AZURE-ARCHITECTURE.md` §13) |
| ADR-0021 | Consulta en Azure con Azure OpenAI y Entra (solo identidad de servicio, ver ADR-0030); amplía ADR-0004; proposed, requiere aprobación del data owner | 2026-10-26 | Diseño Azure (`09-AZURE-ARCHITECTURE.md` §13) |
| ADR-0022 | Clave de usuario del historial: `oid` de Entra, UPN para mostrar; **superseded por ADR-0030** | 2026-10-26 | Diseño Azure (`09-AZURE-ARCHITECTURE.md` §13) |
| ADR-0023 | Política de retención del historial (90 días / fin de FY / manual); proposed, cierra ADR-0009 | 2026-10-26 | Diseño Azure (`09-AZURE-ARCHITECTURE.md` §13) |
| ADR-0024 | Almacén local SQLite y compilador de la capa semántica a SQL | 2026-10-26 | Usuario |
| ADR-0025 | Consulta v2: pipeline orquestado por código (Planner, Data, Analyzer, Visualizer, Writer, Verifier) | 2026-10-26 | Usuario |
| ADR-0026 | Una página distinta por lente/persona (layout + sections; señales deterministas) | 2026-10-26 | Usuario |
| ADR-0027 | Panel de configuración: overrides auditados sobre el YAML (umbrales de alerta, señales, GILC, cola larga), validación, simulación, historial y rol admin | 2026-10-27 | Usuario |
| ADR-0029 | Correo de alertas: Azure Communication Services Email (solo alertas, inmediata o resumen diario, destinatarios de `users.yaml`, lista `@accenture.com`, "solo enlace" hasta que el data owner apruebe cifras); solo diseño, sin cablear hasta Azure | 2026-10-27 | Usuario |
| ADR-0030 | Autenticación en Azure con GitHub SSO (Accenture GitHub Enterprise EMU), denegar por defecto, roles en `users.yaml`; accepted | 2026-10-27 | Usuario |
| ADR-0031 | Proyecto de vuelta en `~/Desktop/Song/Solutions/SPPMonitor` (sustituye a ADR-0005) | 2026-10-27 | Usuario |
| ADR-0033 | Buzón de avisos en el portal como canal principal; correo opt-in y desactivado por defecto (enmienda ADR-0029); accepted | 2026-10-27 | Usuarios (reunión 2026-10-26) |
| ADR-0032 | Borrador del comentario de cierre: generador determinista en el orden del controller, huecos `[requiere dato externo]` / `[causa: completar]`, prosa opcional verificada, API admin/controller, solo local | 2026-10-27 | Usuario (aprobado; pedido por la persona controller y la reunión 2026-10-26) |
| ADR-0035 | Coherencia de alertas: Missing Rev por Service Group, severidad por banda con motivo, dueño = código de bloque Responsable, cumplimiento MM por banda (provisional), señal "Revenue bajo plan", GILC por defecto \|100 %\|, peers como cociente de sumas | 2026-10-27 | Revisión sintética 2026-10-27 |
| ADR-0036 | Gestión de usuarios y bloques: SQLite local (Postgres en Azure), login de GitHub como clave, solo admin, siempre un admin activo, auditoría; `users.yaml` queda como semilla | 2026-10-27 | Usuario |
| ADR-0037 | Portal como escaparate de capacidades; las ideas van en pizarra y se retira `/ideas` (frontend y API); la demo termina en el menú Agentes (Fase 1 viva, Fases 2-3 "a lo que podemos llegar") | 2026-10-27 | Usuario |
| ADR-0038 | Consulta v3: planes de consulta componibles, estado de conversación, verificador semántico, banco de 160–200 casos; aceptado 2026-10-29 con las decisiones D-V3-1…11 y el diseño `18-CONSULTA-V3-DESIGN.md` | 2026-10-28 | Usuario |
| ADR-0039 | API primero y operable por agentes (OpenAPI + herramientas MCP con procedencia, solo agregados) sobre un monolito modular; el cierre como máquina de estados; motor de orquestación (Durable Functions / Temporal) solo cuando un proceso espere a personas o al tiempo. Responde a la propuesta de copiar el modelo MásStack | 2026-10-29 | Usuario |
| ADR-0040 | Capa semántica v2 (proposed): `config/semantic/business/` aprobado por el controller con versión semántica y `approvals.yaml`, separado de `vocabulary/` (Consulta); registro completo por métrica con fórmula probada contra `kpis.py`; reconciliación por métrica; jerarquías, semántica de tiempo (MTD/QTD/YTD, flujo frente a saldo, perfil de carga) y maestro de clientes en la ingesta; API, MCP y página «Diccionario de métricas»; propia con forma exportable frente a MetricFlow, Cube y Fabric. Diseño: `19-SEMANTIC-LAYER-V2.md` | 2026-10-30 | Usuario |
| ADR-0041 | Consulta v4: una sola versión en producción (`SPP_CONSULTA_VERSION=v4`). Núcleo v3; v2 congelado como respaldo, en paralelo en cada turno y con su contexto; primera pregunta a v3 y seguimientos pegajosos al motor del turno anterior (política medida, `SPP_CONSULTA_V4_PREFER`); la respuesta no servida solo en `meta.v4.alt`. Absorción de v2 en v3 por capacidad, medida con el gate, hasta retirar v2 | 2026-11-03 | Usuario |
