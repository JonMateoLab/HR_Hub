---
type: decision
title: "ADR-0042 Mi panel: tarjetas ancladas como definición, recalculadas en cada carga, por usuario"
slug: adr-0042-mi-panel
status: accepted (backend 2026-11-16; la página y los botones esperan a los wireframes aprobados)
last_updated: 2026-11-16
tags: [decision, consulta, lenses, panel]
---

# ADR-0042 Mi panel: una tarjeta es una definición, nunca una foto

**Aprobada por controller (2026-11-16).** Mi panel es un cuadro personal donde cada usuario guarda los gráficos y tablas de Consulta y las vistas de lente (con sus filtros) que le importan.

## Decisión

1. **Una tarjeta es una definición**: `{kind: "consulta"|"lens", title, created_at, owner, source, definition}`.
   - `consulta`: el plan QPL **ejecutado** del turno (el estado de conversación guarda la consulta tal como corrió), el formato elegido (`all|chart|table|kpi`) y la pregunta original (título por defecto).
   - `lens`: id de la lente, filtros globales, filtros de la lente y la sección (por defecto la cabecera).
   No se guarda ninguna cifra, ni componente, ni texto de respuesta.
2. **Se recalcula en cada carga** con el motor determinista sobre el cierre actual, sin LLM:
   - Consulta: se revalida el plan (QV, nivel `bound`) y se ejecuta por el mismo camino que una opción de aclaración pulsada (`V3Engine.replay`, ruta `pending`: construir, ejecutar, renderizar, verificar; sin traductor y sin reintento).
   - Lente: se reconstruye la página de la lente con sus filtros (`build_page`) y se elige la sección.
3. **Fallo honesto**: si el plan ya no valida (cambio de catálogo o de cierre), el verificador no lo da por bueno, el filtro o la sección ya no existen o el motor falla, la tarjeta responde `status: "stale"` con «Esta tarjeta ya no se puede recalcular: …» y **sin cifras**. Una tarjeta rota no rompe el panel.
4. **Por usuario**: tabla hermana `panel_card` en la SQLite de conversaciones (`SPP_CONVERSATIONS_DB`, así `make api-test` también la aísla), clave `current_user`. La tarjeta ajena es un 404 (igual que una conversación ajena, ADR-0009). Límites: 50 tarjetas por usuario, definición ≤ 16 KB, título ≤ 120 caracteres, esquemas estrictos. Fijar la misma definición dos veces devuelve la tarjeta existente.
5. **Se valida al fijar**: el servidor lee el plan del turno guardado (nunca del cliente), exige respuesta verificada con gráfico, tabla o KPI y revalida el plan; una respuesta cuyo plan no se puede recalcular no se fija.
6. **Trazabilidad**: cada render lleva «Cómo se calculó» (entendido, supuestos, perímetro, medidas, filas, fuentes y llamadas al motor; notas y procedencia en una lente) y la línea de origen («De tu pregunta: …» / «Lente CG Lead · Responsable = NS») y el periodo.

## API

`GET /api/panel` · `POST /api/panel` · `PATCH /api/panel/{id}` (`title`, `order`) · `DELETE /api/panel/{id}` · `GET /api/panel/{id}/render`. `AskResponse` y `TurnOut` llevan `pin_formats` (qué se puede fijar de esa respuesta, o ausente).

## Por qué no una foto

Una foto de cifras envejece en silencio con el siguiente cierre y rompe el no negociable 1 (todo número sale del motor sobre las filas de Book1 vigentes). Una definición cuesta una ejecución por tarjeta y nunca miente: o se recalcula o lo dice.

## Consecuencias y límites

- Las respuestas cuyo plan depende de resultados de turnos anteriores (`ResultRef`/`PRef`) no se pueden fijar (ver known-issues).
- Cada carga del panel ejecuta una consulta por tarjeta (el panel pide el render tarjeta a tarjeta).

## Up

[[00-decisions-MOC]]
