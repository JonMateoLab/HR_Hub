---
type: decision
title: "ADR-0033 Buzón de avisos en el portal como canal principal; correo opt-in, desactivado por defecto (enmienda ADR-0029)"
slug: adr-0033-inbox-primary-email-opt-in
status: accepted
last_updated: 2026-10-27
tags: [decision, notifications, ux, azure]
---

# ADR-0033 Buzón de avisos en el portal como canal principal; correo opt-in, desactivado por defecto

## Context
En la reunión del 2026-10-26 (`../sources/meetings/2026-10-26-modelo-agentico-comites-product.md`) los usuarios pidieron "cero emails" y "que no sea otro recordatorio más". ADR-0029 diseñó el correo como canal de alertas (solo diseño, sin ejecutar). Un correo por alerta, o un resumen diario, es justo el recordatorio que rechazan, y además cruza la frontera de confidencialidad (no negociable 5).

## Decision
1. **Canal principal: buzón dentro del portal.** Campana con contador de sin leer en la cabecera (junto al menú de usuario), desplegable con los últimos 10 avisos y página `/avisos` con filtros (estado, regla, bloque) y preferencias.
2. **Qué es un aviso:** una alerta `ALERTA` del motor dentro del perímetro del usuario. Se evalúa tras cada carga (al primer acceso del usuario a esa carga; sin planificador). **Una vez por usuario, carga y alerta** (`PK usuario + hash(carga, alerta)`): nunca se repite, no hay recordatorios ni resúmenes. Estado por usuario: sin leer, leído, descartado. `REVISAR` sigue solo en `/alerts`.
3. **Perímetro:** `config/users.yaml` -> `users.<login>.perimeter` (`all` o lista de `lens:`, `block:`, `cluster:`, `client:`, `path:`; sin `perimeter`, `lens`/`block` de ADR-0029). Quien no figura no recibe nada (denegar por defecto). El usuario puede acotar su suscripción, nunca ampliarla más allá de lo asignado. Si existe `app.users` (gestión de usuarios), el buzón lee de ahí (`perimeters_of`) y `users.yaml` queda como semilla.
4. **Silenciar esta regla** por usuario (oculta y no cuenta; reversible).
5. **API:** `GET /api/inbox`, `POST /api/inbox/{id}/read`, `POST /api/inbox/read-all`, `POST /api/inbox/{id}/dismiss`, `GET|PUT /api/inbox/preferences`. Estado en `data/inbox.sqlite` (local, fuera de git).
6. **Enmienda a ADR-0029:** el correo pasa a **opt-in por usuario, desactivado por defecto** y, cuando exista (solo Azure), enviará **únicamente un resumen de los avisos del buzón** de quien lo haya activado, en modo "solo enlace". El resto de ADR-0029 (ACS Email, lista de permitidos, aprobación del data owner, ISSUE-026) no cambia. La preferencia `email_digest` ya se guarda; hoy no envía nada.

## Alternatives
| Opción | Veredicto |
|---|---|
| Correo inmediato por alerta (ADR-0029 tal cual) | Es el ruido que rechazan los usuarios |
| Resumen diario por defecto | Un recordatorio más; solo opt-in |
| Notificaciones de Teams | Otro canal y otra revisión de seguridad |
| Marcar nuevas con una comparación entre cargas | Frágil; un id por carga y alerta es idempotente y simple |

## Consequences
- Más fácil: cero correo por defecto, sin job ni outbox para el caso principal; el dato no sale del portal.
- Más difícil: el aviso solo se ve al abrir el portal; el buzón se rellena al primer acceso tras una carga, no en el momento de la carga.
- Riesgos: umbrales aún provisionales (D5, ISSUE-002) -> avisos ruidosos al principio; mitigación: silenciar regla. Un id de alerta que cambie entre cargas crea otro aviso.
- Pendiente: decidir si el job de Azure debe poblar el buzón en la carga (en vez de al primer acceso); `notify.yaml` ya dice `default_frequency: "off"`.

## Evidence
`backend/app/inbox/` · `backend/app/api/routers/inbox.py` · `backend/tests/inbox/` · `backend/tests/api/test_inbox_api.py` · `frontend/src/components/inbox/` · `frontend/tests/inbox.spec.ts` · ADR-0029 · ADR-0030

## Up

[[00-decisions-MOC]]
