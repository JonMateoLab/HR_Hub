---
type: decision
title: "ADR-0019 Identidad en Azure: Microsoft Entra ID, no GitHub OAuth"
slug: adr-0019-entra-id-vs-github-oauth
status: superseded
last_updated: 2026-10-26
tags: [decision, azure, identity]
---

# ADR-0019 Identidad en Azure: Microsoft Entra ID, no GitHub OAuth

> **Sustituida por [[adr-0030-github-sso-authentication]] (2026-10-27):** el acceso en Azure usa GitHub SSO (Accenture GitHub Enterprise, EMU). Se conserva como histórico.

## Context
La migración a Azure (T5, `09-AZURE-ARCHITECTURE.md`) necesita autenticación y autorización. BigDealHunter usa un OAuth App de GitHub y compensa con una lista de usuarios en la API, porque Easy Auth solo garantiza que hay un usuario autenticado, no cuál. Los usuarios de SPP Monitor son empleados Accenture con identidad corporativa. ADR-0009 fija la identidad en un único punto (`identity.py`).

## Decision
Microsoft Entra ID, tenant único, Easy Auth en el frontend y acceso por grupo de seguridad (`allowedPrincipals.groups`). `identity.py` ya implementa el modo `easy-auth` (cabecera `X-MS-CLIENT-PRINCIPAL-NAME`), sin cambio de forma. Estado `proposed` hasta que cloud governance conceda la *app registration* y el grupo (M0).

## Alternatives
| Opción | Por qué no / veredicto |
|---|---|
| GitHub OAuth (como BDH) | Exige cuenta GitHub a gente que no la necesita; cualquier cuenta GitHub puede autorizar la app y hay que filtrar por lista en Bicep; sin MFA ni acceso condicional corporativos; el OAuth App se registra a nombre de una persona |
| Entra ID + Easy Auth + grupo (elegida) | Altas y bajas las gestiona el directorio; MFA y acceso condicional heredados; clave de historial = identidad corporativa |
| Entra External ID / B2B | Fuera de alcance: no hay usuarios externos en Fase 1 |

## Consequences
- **Más fácil:** la autorización vive en la plataforma, no en un parámetro de despliegue; sin cambio de código en `identity.py`.
- **Más difícil:** crear la *app registration* y el grupo requiere permisos en el tenant de Accenture y probablemente gobierno (camino crítico, riesgo R2 de 09); el secreto de cliente caduca (máx. 24 meses) y hay que rotarlo (credencial federada como endurecimiento); posible *overage* de grupos (mitigar con "Assignment required" o *app roles*); el historial local (usuario = login del SO) no se migra.

## Evidence
- `docs/design/09-AZURE-ARCHITECTURE.md:14` (D3) · `:234-254` (§6) · `:355` (R2)
- `backend/app/api/identity.py` (modo `easy-auth`) · [[adr-0009-consulta-history-per-user]]

## Up
- [[00-decisions-MOC]]
