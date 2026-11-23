---
type: decision
title: "ADR-0027 Panel de configuración: overrides auditados sobre el YAML y rol de administrador"
slug: adr-0027-configuration-panel-overrides-and-roles
status: accepted
last_updated: 2026-10-27
tags: [decision, product, config, governance]
---

# ADR-0027 Panel de configuración: overrides auditados sobre el YAML y rol de administrador

## Context
Todos los umbrales de alerta, de señal y de significancia son provisionales (D5, ISSUE-002) y negocio quiere ajustarlos sin pasar por código ni por git ("i want a config panel for the stuff we can change, i.e. the levels of the alerts"). Hasta ahora vivían en `config/alerts.yaml`, `config/signals.yaml` y en constantes de código (`GILC_MAX_ABS`, `GILC_MIN_PY` en `api/nodes.py`, `LONG_TAIL_K` en `lenses/mid_market.py`). Un cambio de umbral cambia qué alertas ve un líder, así que debe ser trazable (quién, cuándo, qué, por qué) y reversible.

## Decision
1. **Alcance: solo parámetros de negocio.** Por regla de alerta: activa, umbral "Revisar", umbral "ALERTA", mínimo en k$ (`min_abs`) con su nota y niveles donde se evalúa. Por señal: los umbrales de sus condiciones. Generales: significancia del GILC (|GILC| > 10 o base PY < 50 k€) y umbral de cola larga de Mid Market (100 k$), movidos a `config/params.yaml`. Nunca fórmulas, unidades, mapeos ni datos. La tolerancia de coherencia y el 98 % de reconciliación no se editan (puertas de calidad, no umbrales de negocio).
2. **Almacenamiento.** El YAML sigue siendo el default versionado en git. Los cambios del usuario son *overrides* en `data/config.sqlite` (`config_change`, solo se añade): versión, usuario, fecha, campo, antes, después, motivo (mínimo 10 caracteres) y tipo (edit, revert, reset, validate, invalidate). Config efectiva = YAML + último override de cada campo. Los cargadores (`load_rulebook`, `load_signals`, `param()`) leen la config efectiva y la cachean por `config_version()`; con cero overrides el resultado es idéntico al YAML (test `-m data` byte a byte sobre las cinco lentes).
3. **Validación en servidor** (Spanish, por campo): ALERTA estrictamente más severa que Revisar y coherente con `lt`/`gt`; rangos (p. ej. % del plan entre −100 % y 0); `min_abs` ≥ 0; niveles ⊆ niveles de las partes evaluadas en `lenses.yaml`; una regla activa necesita umbral.
4. **Simulación antes de guardar.** `POST /api/config/preview` evalúa las alertas de cada lente con el cambio propuesto en un contexto aislado (sin tocar almacén ni cachés) y devuelve recuento ahora/propuesto y las alertas que aparecen o desaparecen. La referencia de 3-10 alertas por lente (06-EVALUATION S5) se muestra como contexto, no como regla.
5. **Estado de negocio por regla.** "Marcar como validado" (nombre + nota) pone la regla en `status: active`, y de ahí sale la insignia "provisional" de las alertas y lentes; si luego se cambia un valor de la regla, la validación se anula (queda en el historial). Los nombres de regla que citan el umbral ("< -5 % del plan") se regeneran con el valor vigente.
6. **Historial y reversión** por regla/señal/parámetro: línea de tiempo, "Volver a esta versión" y "Restaurar valores por defecto" (ambos añaden filas; nada se reescribe).
7. **Acceso.** Rol `admin` / `viewer` en `/api/me`. Todo `/api/config/*` es solo para administradores (403 "Solo los administradores pueden cambiar la configuración"); la página `/config` y la entrada del menú de usuario (arriba a la derecha) solo se muestran a administradores. **Local:** `config/users.yaml` (por defecto, `k.telleria.kennedy`), sustituible con `SPP_ADMINS=a,b`; cualquier otro usuario es viewer (incluido el `spp-e2e` de `make api-test`). **Azure:** el rol sale de un grupo de seguridad de Entra (p. ej. `SPP-Monitor-Admins`, Controller / CG Lead) vía los claims `groups` / `roles` del token de Easy Auth (`SPP_ADMIN_GROUP`), y el almacén pasa a Postgres con el mismo esquema (`config_change`). La identidad del usuario sigue saliendo de un único punto (`api/identity.py`, ADR-0009).

## Logout
- El menú de usuario (arriba a la derecha, accesible con teclado: foco en el primer elemento, flechas, Escape devuelve el foco al botón) muestra nombre, insignia de rol y "Configuración" (solo administradores).
- **Local: no hay login ni "Cerrar sesión".** La API escucha en 127.0.0.1 y la identidad es `SPP_USER`/usuario del SO; una pantalla de acceso local no aportaría seguridad. Se evaluó una compuerta de sesión por cookie y se descartó por decisión del usuario (no aplica en local).
- **Azure** ([[adr-0030-github-sso-authentication]]): solo cuando `/api/me` devuelve `source: "easy-auth"` aparece "Cerrar sesión" → `/.auth/logout?post_logout_redirect_uri=/logout`. `/logout` ("Has cerrado sesión", "Volver a entrar" → `/.auth/login/github?post_login_redirect_uri=/`) y `/no-access` (403 de `/api/me`) se muestran fuera del shell y solo se alcanzan en Azure; la seguridad real es Easy Auth con GitHub SSO. En §7 de esta ADR el rol en Azure sale ahora de `users.yaml`/GitHub, no de un grupo de Entra.

## Alternatives
| Opción | Por qué no |
|---|---|
| Editar `alerts.yaml` desde la UI | Pierde el historial por usuario y ensucia git con cambios de negocio; rompe el default versionado |
| Overrides sin historial (último valor) | No responde a "quién cambió este umbral y por qué" ante una auditoría |
| Todos los usuarios pueden editar | Un cambio de umbral cambia lo que ve todo el comité; debe ser un acto de quien responde de él |
| Solo ocultar el menú a los no administradores | La seguridad estaría en el navegador; el servidor devuelve 403 |

## Consequences
- **Más fácil:** negocio ajusta y valida umbrales con impacto visible; cada cambio es auditable y reversible; la insignia "provisional" refleja la validación real.
- **Más difícil:** hay dos fuentes (YAML + overrides) y una caché de lentes que invalidar al guardar; los snapshots de evaluación (06-EVALUATION) deben fijar la versión de config usada; la lista local de administradores es una convención, no seguridad (en local el usuario es el del SO).
- **Pendiente:** la clave de caché de `cached_lens` debería incluir `config_version()` (hoy el router vacía la caché al guardar); `GET /api/alerts/rules` debería exponer `validated_by/validated_at`.

## Evidence
- `backend/app/config_store/` · `backend/app/api/routers/config.py` · `backend/config/params.yaml` · `backend/config/users.yaml`
- `backend/tests/config/` (validación, config efectiva, historial, reversión, simulación, 403, idéntico a defaults sobre datos reales)
- ADR-0009 (identidad), ADR-0018 (reglas de Diagnóstico), ADR-0019/0022 (Entra en Azure), `docs/design/06-EVALUATION.md` S5

## Up
- [[00-decisions-MOC]]
