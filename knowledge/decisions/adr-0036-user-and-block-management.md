---
type: decision
title: "ADR-0036 Gestión de usuarios y bloques"
slug: adr-0036-user-and-block-management
status: accepted
last_updated: 2026-10-27
tags: [decision, identity, governance]
---

# ADR-0036 Gestión de usuarios y bloques

## Contexto
Los roles vivían en `config/users.yaml` (ADR-0027) y el perímetro del buzón también (ADR-0033). Quien administra no podía asignar qué persona gestiona qué bloque de Responsable (NS, JMP, AM, JC, BP, AG, MO) sin editar un fichero. Los nombres reales detrás de los códigos siguen pendientes de negocio (D6).

## Decision
- Almacén SQLite local `data/users.sqlite` (ruta con `SPP_USERS_DB`): tablas `app_user` y `user_history`. En Azure, las mismas tablas en Postgres. La clave es el login de GitHub en minúsculas (ADR-0030).
- `config/users.yaml` es solo la semilla: se importa una vez, en el primer uso de una base vacía; después manda la base.
- Solo administradores (403 al lector, como `/api/config`). Endpoints: `/api/users` (GET, POST), `/api/users/{login}` (PUT), `.../deactivate|activate`, `.../history`, `/api/blocks`.
- Email solo `@accenture.com`. Un bloque puede tener varios responsables. Desactivar conserva el historial y quita el acceso y la condición de responsable.
- Guardarraíl: siempre queda al menos un administrador activo (no se puede quitar ni degradar al último).
- Auditoría: quién, cuándo, antes y después, motivo opcional.
- Rol: `SPP_ADMINS` (local, explícito) > almacén > `users.yaml` (si el login no está en el almacén). En Azure un usuario desactivado recibe 403.
- API Python para el resto: `get_user`, `role_of`, `blocks_of`, `perimeters_of` (bloques + perímetros en la gramática del buzón), `owners_of_block`, `owner_label` ("NS · María P.").
- `/api/me` añade `display_name` y `blocks`.

## Alternatives
| Opción | Por qué no |
|---|---|
| Seguir editando `users.yaml` | Sin auditoría, sin guardarraíles y requiere acceso al repo |
| Roles por grupos de GitHub | No cubre bloques ni perímetros; sigue como respaldo (ADR-0030) |

## Consequences
- **Más fácil:** asignar bloques desde el portal; alertas y Missing Rev pueden mostrar "NS · nombre".
- **Más difícil:** dos fuentes mientras exista el YAML; la base gana tras la primera importación. El YAML ya no se relee, así que añadir un login allí no lo da de alta.
- **D6 sigue pendiente:** el administrador introduce los datos en Usuarios y bloques, pero los nombres reales los confirma negocio.

## Amendment 2026-10-27 (K-078, ISSUE-027)
Un usuario puede gestionar **cuentas paralelas** (Sub-Ind fuera de los 7 portfolios), guardadas como perímetro `{key: "parallel", value: <Sub-Ind>}` en `app_user.perimeters` (sin cambio de esquema). La lista sale de los datos de la carga (Sub-Ind que ningún bloque incluye, sin el «0»), nunca se teclea: `GET /api/blocks` añade `parallel: [{value, label, managers[], has_manager}]`. API Python nueva: `parallel_of`, `owners_of_parallel`, `parallel_label`, `owner_label_for(código_o_cuenta)` («NS · María P.» o «Fuera de portfolio · Sonae»). `perimeters_of` emite `path:<valor>` para esas cuentas, así que el buzón (ADR-0033) les entrega sus alertas sin cambiar la gramática. En `/config/usuarios`, la pestaña «Bloques» gana la sección «Cuentas paralelas (fuera de los portfolios)» con el mismo cajón «Asignar», y el cajón de usuario un grupo «Cuentas paralelas».

## Up

[[00-decisions-MOC]]
