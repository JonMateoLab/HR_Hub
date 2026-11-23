---
type: decision
title: "ADR-0030 Autenticación en Azure con GitHub SSO (Accenture GitHub Enterprise, EMU)"
slug: adr-0030-github-sso-authentication
status: accepted
last_updated: 2026-10-27
tags: [decision, azure, identity, security]
---

# ADR-0030 Autenticación en Azure con GitHub SSO (Accenture GitHub Enterprise, EMU)

## Context
ADR-0019 propuso Microsoft Entra ID como proveedor de identidad en Azure; ADR-0022 fijó la clave de historial en el `oid` de Entra; ADR-0027 sacó el rol de administrador de un grupo de Entra. El usuario ha decidido otra cosa: el acceso a SPP Monitor en Azure se hace con **GitHub SSO**. La no negociable 5 (`CLAUDE.md`) exige que los datos confidenciales de SPP estén solo dentro del tenant de Accenture. Una cuenta personal de GitHub queda fuera del control de identidad de Accenture (altas, bajas, MFA, acceso condicional), así que la decisión solo es aceptable con cuentas gestionadas por Accenture.

## Decision
1. **Proveedor:** GitHub como proveedor de identidad de Easy Auth (Container Apps / App Service), **restringido a la empresa/organización de Accenture en GitHub Enterprise con Enterprise Managed Users (EMU)**: las cuentas EMU se aprovisionan desde el directorio de Accenture (Entra) y las gestiona la empresa; no se aceptan cuentas personales.
2. **Denegar por defecto.** `api/identity.py` lee `X-MS-CLIENT-PRINCIPAL-IDP: github`. Un login que no figura en `config/users.yaml` ni es miembro de la organización recibe **403 "No tienes acceso a SPP Monitor"** y el frontend muestra `/no-access`.
3. **Identidad:** `user` = login de GitHub en minúsculas (cabecera `X-MS-CLIENT-PRINCIPAL-NAME`); **clave estable** = id numérico de GitHub (`X-MS-CLIENT-PRINCIPAL-ID` / claim `nameidentifier`), expuesta como `User.key`; nombre para mostrar = claim `urn:github:name` si existe. Sustituye al `oid` de ADR-0022 (el login de GitHub puede renombrarse y reutilizarse; el id numérico no). La clave del historial sigue siendo hoy `user` (login); migrar a `key` queda como seguimiento antes de M0.
4. **Roles:** `config/users.yaml`, clave = login de GitHub: `users.<login>.role` (`admin` | `viewer`, por defecto `viewer`), más `email` y perímetro para notificaciones. Opcional: pertenencia a equipo/organización con variables `SPP_GITHUB_ORG`, `SPP_GITHUB_ADMIN_TEAM`, `SPP_GITHUB_MEMBER_TEAM`, comprobada con el token de acceso que Easy Auth entrega (`X-MS-TOKEN-GITHUB-ACCESS-TOKEN`) contra `GET /orgs/{org}/teams/{team}/memberships/{login}` (y `/orgs/{org}/members/{login}`); caché de 5 minutos, sin token = denegar, sin red en tests. El mapeo `users.yaml` tiene prioridad.
5. **Frontend:** `Cerrar sesión` → `/.auth/logout?post_logout_redirect_uri=/logout`; `Volver a entrar` / login → `/.auth/login/github?post_login_redirect_uri=/` ("Entrar con GitHub"). `/logout` y `/no-access` deben quedar en `excludedPaths` de Easy Auth.
6. **Solo Azure; no aplica en local.** Localmente no hay login: la identidad es `SPP_USER` / usuario del SO y la app carga como siempre (sin "Cerrar sesión"). Los caminos de GitHub en `identity.py` y las páginas `/logout` y `/no-access` solo se activan detrás de Easy Auth (`source: "easy-auth"`, idp `github`). Como el resto de Azure, no se ejecuta hasta la migración (M0-M4); no hay nada desplegado.

## Alternatives
| Opción | Por qué no / veredicto |
|---|---|
| Entra ID + grupo (ADR-0019) | Mejor encaje corporativo, pero el usuario ha elegido GitHub SSO; sustituida |
| GitHub con cuentas personales | Fuera del control de identidad de Accenture; incumple la no negociable 5. Descartada |
| GitHub Enterprise EMU + organización (elegida) | Identidades provisionadas desde el directorio de Accenture, MFA/SSO de la empresa, baja automática |

## Consequences
- **Más fácil:** sin app registration de Entra ni grupo; el acceso se concede con una línea en `users.yaml` o con un equipo de GitHub.
- **Más difícil:** el control depende de que la organización/empresa de GitHub sea realmente EMU y de que Easy Auth la restrinja (si no, cualquier cuenta de GitHub autenticaría y solo `users.yaml` la frenaría: de ahí denegar por defecto); los usuarios de SPP deben tener cuenta EMU; el token de GitHub de Easy Auth hay que habilitarlo (token store) para la comprobación de equipo.
- **Pendiente (no es una decisión de identidad):** la aprobación general del data owner de SPP antes de M0 (no negociable 5), que sigue siendo necesaria para cualquier dato en Azure.
- Supersede la parte de usuario/Entra de [[adr-0019-entra-id-vs-github-oauth]], [[adr-0022-user-key-upn-vs-entra-oid]] y [[adr-0027-configuration-panel-overrides-and-roles]] §7; [[adr-0021-consulta-on-azure-openai]] conserva Entra solo como identidad gestionada de servicio hacia Azure OpenAI.

## Evidence
- `backend/app/api/identity.py` · `backend/tests/api/test_identity_github.py` · `backend/config/users.yaml`
- `frontend/src/lib/session.ts` · `frontend/src/components/shell/UserMenu.tsx` · `frontend/tests/session.spec.ts`
- `docs/design/09-AZURE-ARCHITECTURE.md` §6

## Up
- [[00-decisions-MOC]]
