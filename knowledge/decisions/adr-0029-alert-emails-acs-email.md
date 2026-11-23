---
type: decision
title: "ADR-0029 Correo de alertas: Azure Communication Services Email, solo alertas, solo enlace por defecto"
slug: adr-0029-alert-emails-acs-email
status: accepted
last_updated: 2026-10-27
tags: [decision, azure, notifications, security, data-protection]
---

# ADR-0029 Correo de alertas: Azure Communication Services Email, solo alertas, solo enlace por defecto

## Context
El usuario pidió "un sistema de correo para cuando pasemos a Azure". Primero se diseñó un sistema amplio (cierre cargado, recordatorio de Missing Rev, auditoría de configuración, preferencias en la UI, bandeja de salida). El usuario recortó el alcance: **solo alertas, y solo diseño: nada se ejecuta hasta la migración a Azure**. El correo cruza una frontera que el resto del producto no cruza: asunto y cuerpo salen de la red privada hacia un servicio de correo y de ahí a Internet hasta el buzón del destinatario. La no negociable 5 (datos confidenciales solo en el tenant de Accenture, con private endpoints) no se puede cumplir por completo en ese tramo, y por eso el contenido es la decisión de fondo, más que el transporte.

## Decision
1. **Evento único: "Nueva alerta ALERTA en mi perímetro".** Perímetro = bloque de Responsable, cluster o cliente (el mismo de las lentes, ADR-0026/0028). Frecuencia por usuario: **inmediata**, **resumen diario** (opcional) o **ninguna**; por defecto **ninguna** (nadie recibe correo sin pedirlo). Solo severidad `ALERTA`; las `REVISAR` se ven en el portal. "Nueva" = una alerta que ese usuario no ha recibido ya (clave de idempotencia `alert_new:<login>:<load_id>:<immediate|fecha>`).
2. **Transporte en Azure: Azure Communication Services Email** (dato fijado por el usuario, no Microsoft Graph). Autenticación con la identidad administrada de la app (`DefaultAzureCredential`), sin claves ni cadenas de conexión en Key Vault. `dataLocation: Europe`. Remitente: dominio gestionado por Azure (`<guid>.azurecomm.net`) **solo en dev**; en prod, un dominio verificado de Accenture (TXT de propiedad, SPF, DKIM), lo que requiere a Accenture IT y su aprobación para enviar desde un dominio de Accenture.
3. **Destinatarios: `config/users.yaml`, no el proveedor de identidad.** Con GitHub SSO (ADR-0030) el login de GitHub es la clave; el correo, el rol y el perímetro por defecto salen del fichero (`users.<login>.email`, `.role`, `.lens`, `.block`). Nunca se usa el correo del perfil de GitHub (puede ser personal). El correo debe ser **exactamente `@accenture.com`** (lista de permitidos en `config/notify.yaml`, aplicada en código antes de construir cada mensaje: sin subdominios, listas ni saltos de línea). Quien no está en el fichero no recibe nada.
4. **Contenido: "solo enlace" por defecto.** Asunto + cuerpo con "hay alertas ALERTA nuevas en <lente/bloque>, cierre <periodo>" + botón al portal. **Sin cifras, sin nombres de cuenta, sin filas de Book1.** El modo "resumen" (reglas, ubicación y la acción del motor con sus unidades, p. ej. `1.234,50 k$`) existe en código pero solo se activa si `data_owner_approval.figures_by_email` es `true` Y el evento lo pide. Las cifras, si viajan, son las que ya muestra el motor (`Alert.action`); la plantilla solo las imprime. Nunca filas crudas.
5. **Entrega (la implementa el job de Azure, no este diseño en código).** Tabla `outbox` en Postgres (`dedupe_key` único), reintentos con espera exponencial (60, 120, 240 s…, 5 intentos), límite de envío por minuto, estados `queued|sent|failed|suppressed`. Un job de Container Apps (cron) evalúa alertas nuevas tras cada carga y envía; el resumen diario es otro cron. Detalle en `09-AZURE-ARCHITECTURE.md` §14.
6. **Código hoy (mínimo, sin cablear):** `backend/app/notify/` con el protocolo `Notifier`, el modelo `AlertEmail`, la plantilla Jinja2 (HTML + texto, español, accesible), `AlertMailer` (lista de permitidos + modo efectivo + plantilla), `LocalFileProvider` (escribe `.eml`, solo pruebas) y `AcsEmailProvider` (stub: `send` lanza `NotImplementedError("solo en Azure")`). **Ni endpoints, ni UI, ni ganchos en la carga o en la configuración, ni planificador.** Un test comprueba que nada fuera de `app/notify` lo importa.
7. **Eventos futuros, no construidos:** "Cierre cargado" (resumen por lente), recordatorio de Missing Rev sin estado a los N días (por defecto 5), auditoría de cambios de configuración a administradores, preferencias en la UI y bandeja de salida para administradores. Se retoman con este mismo diseño (el `AlertEmail` pasa a un `Event` genérico); cada uno se decide aparte.

## Decisión pendiente del data owner de SPP (bloqueante para "resumen")
**¿Pueden viajar cifras de Book1 (aunque agregadas) por correo?** Mientras no responda, el sistema envía "solo enlace". Preguntas concretas: (a) ¿cifras agregadas por bloque/cliente en el cuerpo, sí o no?; (b) ¿nombres de cliente en el cuerpo?; (c) ¿el tramo ACS → Internet → buzón de Accenture es aceptable para ese nivel de clasificación?; (d) ¿retención del outbox (el cuerpo queda guardado en Postgres)? Registrado como ISSUE-026.

## Alternatives
| Opción | Por qué no / veredicto |
|---|---|
| Microsoft Graph `sendMail` desde un buzón compartido | Documentada como alternativa: no necesita dominio propio (envía como un buzón existente de Accenture) pero exige un permiso de aplicación `Mail.Send` (con `ApplicationAccessPolicy`) que el tenant puede no conceder; el usuario eligió ACS |
| SMTP relay del tenant de Accenture | Depende de un relé corporativo y de credenciales; peor trazabilidad que el SDK con identidad administrada |
| Enviar solo notificaciones dentro de la app (sin correo) | No alcanza al líder que no abre el portal; sigue disponible como complemento, no como sustituto |
| Teams / webhook | Otro canal y otra revisión de seguridad; fuera de alcance |
| Cifras en el cuerpo desde el primer día | Sin aprobación del data owner incumple la no negociable 5; por eso "solo enlace" es el default y el cambio es una decisión explícita y reversible |
| Construirlo ahora con endpoints y UI | El usuario lo descartó: no se ejecuta hasta Azure; la superficie sin uso sería deuda y riesgo |

## Consequences
- **Más fácil:** el día de la migración solo hay que conectar el job y el SDK; el contrato (`AlertEmail`, plantilla, guardas) ya está probado con datos sintéticos; el default es seguro (sin cifras, sin envío si no hay correo `@accenture.com`).
- **Más difícil:** el dominio de envío depende de Accenture IT (DNS, SPF, DKIM, aprobación); ACS Email no tiene private endpoint de envío, así que el contenido sale de la VNet; el outbox guarda cuerpos de correo (retención por definir); `userEngagementTracking` queda desactivado.
- **Riesgos:** dominio gestionado por Azure con límites bajos y reputación compartida (solo dev); un correo con enlace al portal sigue siendo un vector de phishing si el dominio no está verificado (SPF/DKIM/DMARC); alertas `ALERTA` con el umbral aún provisional (D5) producirán correo ruidoso: por eso el default es "ninguna" y la validación de negocio de los umbrales (ADR-0027) precede a activar el correo.
- **Pendiente:** respuesta del data owner (ISSUE-026); dominio y buzón de envío; retención del outbox; si el correo del destinatario debe validarse contra el directorio de Accenture además de la lista de `users.yaml`.

## Evidence
- `backend/app/notify/` · `backend/config/notify.yaml` · `backend/tests/notify/` (lista de permitidos, "solo enlace" sin cifras, plantilla con unidades y escapado, `.eml` válido, stub de ACS, paquete sin cablear)
- Muestras renderizadas con datos sintéticos: `docs/design/assets/alert-email-sample.html` (resumen) y `alert-email-sample-solo-enlace.html` (`backend/scripts/render_alert_email_sample.py`)
- `infra/azure/modules/acs-email.bicep` + parámetros `deployNotifications` / `emailDomainMode` en `main.bicep` (v0, nunca desplegado; compila con `az bicep build`)
- `docs/design/09-AZURE-ARCHITECTURE.md` §14 · ADR-0030 (identidad GitHub SSO, `users.yaml`) · ADR-0027 (umbrales provisionales y roles) · ADR-0026/0028 (perímetros)

## Up

[[00-decisions-MOC]]
