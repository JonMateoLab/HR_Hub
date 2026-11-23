---
type: decision
title: "ADR-0039 API primero y operable por agentes, sobre un monolito modular; orquestación de flujos solo cuando un proceso la exija"
slug: adr-0039-api-first-agent-operable-modular-monolith
status: accepted
last_updated: 2026-10-29
tags: [decision, architecture, agents, azure]
---

# ADR-0039 API primero y operable por agentes, sobre un monolito modular; orquestación de flujos solo cuando un proceso la exija

## Contexto
- **La pregunta (usuario, 2026-10-29):** ¿tiene sentido migrar SPP Monitor a una arquitectura de APIs orquestadas, como el core MásStack de MásMóvil/Orange? Ese core son microservicios que cubren BSS y OSS, orquestados con Cadence, y está preparado para que lo operen agentes.
- **MásStack resuelve otro problema:**
  - Decenas de dominios transaccionales (clientes, catálogo, facturación, aprovisionamiento, citas), cada uno con su equipo, sus datos y su ciclo de vida.
  - Procesos que duran días y necesitan reintentos, compensación y estado por paso, que es para lo que existe un motor de flujos duraderos.
- **SPP Monitor tiene otro perfil:**
  - Es casi de solo lectura sobre un cierre mensual: una escritura pesada al mes (la carga de Book1), y después consultas, alertas y borradores.
  - Tiene un único dominio acotado (el reporting de gestión de P&L) y un solo equipo.
  - Sus no negociables premian la superficie pequeña: datos en local o dentro del tenant con *private endpoints*, y al LLM solo le llegan agregados (CLAUDE.md, punto 5). Cada servicio adicional es otro borde de red que asegurar y que aprobar con el data owner.
- **El diseño de Azure ya lo decidió con motivos** ([09-AZURE-ARCHITECTURE](../../docs/design/09-AZURE-ARCHITECTURE.md) D8): «no hay cola», la ingesta es un Container Apps Job, y Redis, Celery y el worker quedaron descartados.
- **El problema real reciente fue la calidad de Consulta**, que no es de arquitectura y se resuelve con [ADR-0038](adr-0038-consulta-v3-composable-query-plans.md).

## Decisión
1. **Monolito modular, no microservicios.** Un solo backend (FastAPI) y un solo frontend, con fronteras de módulo firmes que ya existen: `engine`, `semantic`, `repo`, `lenses`, `agents` (Consulta, Diagnóstico), `notify`, `inbox`, `close_draft`, `ingest`, `users` y `config_store`.
   - Un módulo no importa los internos de otro: solo su interfaz pública.
   - Si algún día hay que separar algo (por ejemplo, las llamadas al LLM, por coste o escala), la costura ya está trazada.
2. **API primero.** Cada capacidad se expone como un contrato tipado y versionado antes de tener pantalla.
   - Ya existe: FastAPI con modelos pydantic y su espejo en `frontend/src/lib/types.ts`, protegido por un test de contrato.
   - Se añade un OpenAPI publicado por versión.
   - La consulta semántica se expone como una operación de primera clase:
     - la petición del compilador semántico ([ADR-0024](adr-0024-sqlite-local-store-semantic-compiler.md));
     - y, cuando v3 esté en producción, el plan QPL validado ([ADR-0038](adr-0038-consulta-v3-composable-query-plans.md)).
     - No hace falta pasar por el chat.
3. **Operable por agentes.** Las mismas operaciones se publican como herramientas con esquema: un servidor MCP local, y en Azure el mismo contrato detrás de la autenticación del portal. Las herramientas son:
   - consulta semántica (QPL o petición agregada);
   - alertas por perímetro;
   - lentes;
   - Missing Rev y su seguimiento;
   - reconciliación;
   - borrador de cierre;
   - procedencia de una cifra.

   Reglas:
   - Son deterministas, solo leen salvo los endpoints de escritura ya auditados, y devuelven cifras con su procedencia.
   - Los consumidores son Consulta, los agentes de fases 2-3 y, con aprobación del data owner, asistentes externos dentro del tenant.
   - Ninguna herramienta devuelve filas de Book1 a un LLM: solo agregados. Rige el no negociable 5.
4. **Los procesos largos se hacen explícitos.**
   - El cierre mensual se modela como una máquina de estados con pasos idempotentes y estado persistido: cargar Book1 → reconciliar → calcular alertas → notificar a dueños → borrador del comentario.
   - Al principio corre en el mismo proceso: CLI local y Container Apps Job en Azure.
   - Lo que se gana es reanudar tras un fallo, ver en qué paso está cada cierre y no repetir notificaciones.
5. **Motor de orquestación, solo con un disparador concreto.** Se adopta un motor de flujos duraderos (en Azure, Durable Functions o Temporal dentro del tenant) cuando aparezca el primer proceso que espere a personas o al tiempo. Ejemplos:
   - un agente de Seguimiento que vigila una acción durante semanas;
   - una aprobación de un responsable;
   - una re-comprobación al cierre siguiente.

   Hasta entonces no hay motor. Adoptarlo exige su propio ADR, con el proceso que lo justifica.

## Alternativas
| Opción | Por qué no ahora |
|---|---|
| Microservicios por dominio, con orquestador (modelo MásStack) | Multiplica despliegues, contratos, observabilidad y superficie de seguridad, para un dominio único y casi de solo lectura. Cada borde de red extra complica la aprobación del data owner. No resuelve ningún problema que tengamos. |
| Cola y workers (Redis/Celery, como BigDealHunter) | Descartado en 09-AZURE D8: Consulta es síncrona y la ingesta es un job. |
| Motor de flujos ya (Temporal o Durable Functions) | Ningún proceso actual espera a personas ni al tiempo. Sería infraestructura sin caso de uso. Queda con un disparador explícito (punto 5). |

## Consecuencias
- **Más fácil:**
  - Los agentes futuros y los asistentes externos llaman a operaciones deterministas con procedencia, en lugar de raspar pantallas o conversar.
  - El cierre gana trazabilidad y se puede reanudar.
  - La migración a Azure sigue siendo pequeña: API, frontend y jobs.
- **Más difícil:**
  - Hay que mantener el OpenAPI y el servidor MCP en paralelo a los modelos (se mitiga generándolos de los mismos pydantic).
  - Hay que vigilar que nadie salte las fronteras de módulo. Se añade un test de imports.
- **Siguientes pasos, sin fecha:**
  - Test de fronteras de módulo.
  - OpenAPI publicado.
  - Servidor MCP con la consulta semántica, alertas, lentes y procedencia; antes de QPL, sobre la petición agregada.
  - El cierre como máquina de estados, después de que Consulta v3 se promocione.

## Evidencias
- [09-AZURE-ARCHITECTURE](../../docs/design/09-AZURE-ARCHITECTURE.md) (D8, sin cola; ingesta como job).
- [ADR-0024](adr-0024-sqlite-local-store-semantic-compiler.md) (compilador semántico).
- [ADR-0038](adr-0038-consulta-v3-composable-query-plans.md) (QPL como contrato).
- Sesión del 2026-10-28 sobre reutilizar el core MásStack (stack de MásMóvil/Orange, microservicios orquestados con Cadence), traída por el usuario como referencia.

## Up

[[00-decisions-MOC]]
