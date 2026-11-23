---
type: decision
title: "ADR-0022 Clave de usuario del historial: oid de Entra, UPN para mostrar"
slug: adr-0022-user-key-upn-vs-entra-oid
status: superseded
last_updated: 2026-10-26
tags: [decision, azure, identity, history]
---

# ADR-0022 Clave de usuario del historial: oid de Entra, UPN para mostrar

> **Sustituida por [[adr-0030-github-sso-authentication]] (2026-10-27):** la clave estable pasa a ser el id numérico de GitHub y la etiqueta el login. Se conserva como histórico.

## Context
ADR-0009 filtra toda lectura y escritura del historial por usuario. Con Easy Auth (ADR-0019) hay dos candidatos: `X-MS-CLIENT-PRINCIPAL-NAME` (UPN/correo, legible) y `X-MS-CLIENT-PRINCIPAL-ID` (`oid`, identificador estable del objeto). El UPN puede cambiar (renombrado, invitados `#EXT#`).

## Decision
Recomendado: **`oid` como clave** (`conversation.user_id`) y UPN en minúsculas como etiqueta de visualización y auditoría (`created_by`, `author`). Justificación: la clave de un historial confidencial no puede cambiar ni reasignarse; un renombrado con clave UPN dejaría huérfano el historial, y un UPN reciclado podría exponer el historial de otra persona. Sigue siendo un solo punto (`identity.py`), que devolvería el `oid` como `user` y el UPN como `display`. Estado `proposed`: v1 podría arrancar con UPN normalizado a minúsculas si no hay `oid` disponible en local; en local la clave sigue siendo `SPP_USER`.

## Alternatives
| Opción | Por qué no / veredicto |
|---|---|
| UPN normalizado a minúsculas | Legible y ya implementado; frágil ante renombrado y reciclaje de UPN |
| `oid` + UPN para mostrar (recomendada) | Estable e inmutable; algo menos legible en SQL, se resuelve guardando el UPN aparte |
| `sub` del token | Es por aplicación, no entre aplicaciones; sin ventaja sobre `oid` aquí |

## Consequences
- **Más fácil:** el historial sobrevive a renombrados y no se hereda por reciclaje de UPN.
- **Más difícil:** el esquema necesita una columna de etiqueta (UPN) además de la clave; los registros de auditoría y SQL ad-hoc hay que cruzarlos con el UPN; en local no hay `oid`, así que dev y Azure difieren en el tipo de clave; el historial local no se migra (ya fijado en ADR-0019).

## Evidence
- `docs/design/09-AZURE-ARCHITECTURE.md:251` (§6, UPN cambiante) · `:276` (identidad) · `:392` (§13)
- `backend/app/api/identity.py` · `backend/app/consulta/store.py:40-52` · [[adr-0009-consulta-history-per-user]]

## Up
- [[00-decisions-MOC]]
