---
type: decision
title: "ADR-0051 La línea principal pasa a ser el paquete del equipo (HR Hub con cuatro áreas): no se funden las dos ramas, se adopta una y se porta encima lo que la otra tenía y esta no"
slug: adr-0051-integracion-paquete-hr-hub
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, hub, cargable, integracion, proceso]
---
# ADR-0051 Una base, no una fusión

## Contexto

El 3 de diciembre llegan en una carpeta (`Proyecto Forja/`) las actualizaciones que han estado trabajando otros
compañeros. Comparadas con la rama local `foco-deficit-evidencia`, las dos salen del **mismo baseline** (commit
`8d39de1`, ADRs hasta la 0043) y se habían separado en paralelo:

* **La rama local (23 nov + 82 ficheros sin commitear, hoy en el commit `897e29b`)** llevaba el núcleo de
  Chargeability más desarrollado (`views.py` 436 líneas frente a 318, `ask.py` 561 frente a 410, y también `kpis`,
  `alerts` y `api` mayores) y, además de Focus / Hours / Analysis, las pantallas Explore, Evolution, Alerts, Quality,
  **Cargar un corte**, **Mi panel**, el **perímetro compartido** (ADR-0050), la **Consulta con hilo**, el ruido del
  nodo en las alertas y `tools/revision` (ADR-0048).
* **El paquete del equipo (30 nov)** había rehecho Focus, Hours y Analysis dentro de `cargable/report.py` **a partir
  del HTML demo del 25 de noviembre** que salió de esa misma rama, y encima había construido cuatro áreas nuevas:
  **HC Plan** (1.727 líneas), **Talent Acquisition** (1.323), **Attrition** (935), **Supply & Demand** en pausa
  (1.124), la **capa semántica HR** y la página **Methodology & data quality**, más el hub con `lib/modules.ts`,
  `AreaShell` y los filtros y gráficas de cada área.

No es un merge trivial: las mismas pantallas están escritas dos veces de forma distinta, así que un `git merge` a tres
bandas chocaría en unos quince ficheros de backend y en todo el armazón del front, con contenido semánticamente
distinto a cada lado. El coste de resolver eso es mayor que el de rehacer lo poco que falta.

## Decisión

**La línea principal es el paquete del equipo** (rama `hub-hr`, commit `5bed27f`, con el baseline como padre). De la
rama anterior **solo se porta lo que el paquete no tiene y sigue teniendo sentido**; lo que el equipo retiró a
propósito **no se vuelve a meter**.

| De la rama anterior | Qué se hace |
|---|---|
| Orden por senioridad de los dos escalafones (ADR-0045) | **Portado.** `ingest.LEVEL_ORDER` + `value_rank` + `views.sort_rows`, y el front deja de reordenarlos (`isLadder`) |
| Cargar un corte (`upload.py`, subir ≠ publicar) | **Pendiente de portar:** el paquete no tiene ninguna ruta de carga |
| Mi panel (`panel.py`, `panel_store.py`, ADR-0042) | **Pendiente de portar** |
| Consulta con hilo (`followup.py`) | **Pendiente de portar** sobre el `understand.py` del paquete |
| `tools/revision` (ADR-0048) | **Pendiente:** el guion recorre rutas que ya no existen; hay que rehacer la lista para las cinco áreas |
| Ruido del nodo en las alertas (ADR-0044) | **No se porta de momento:** Alerts ya no es una pantalla del portal |
| Perímetro compartido (ADR-0050) | **No se porta:** lo cubre `ChargeabilityFilters` + `lib/filters.ts`, que hace lo mismo con otro vocabulario |
| Explore, Evolution, Alerts y Quality como pantallas | **No se portan:** el equipo las retiró a propósito; sus endpoints y motores siguen vivos |
| Marca y píldoras del armazón (ADR-0047) | **No se porta:** el armazón es ahora `AreaShell` y la paleta cambió a un solo tono el 30 de noviembre |

Nada se pierde: la rama anterior entera queda en el commit `897e29b`, y las ADR-0047, 0048 y 0050 viven ahí.

## Alternativas
| Alternativa | Por qué no |
|---|---|
| `git merge` a tres bandas de las dos ramas | Mismas pantallas escritas dos veces: conflictos semánticos en ~15 ficheros de backend y en todo el armazón; el resultado no lo entendería nadie |
| Quedarse con la rama local e injertar encima las cuatro áreas | Mantiene más código propio, pero separa nuestro Chargeability del que el equipo sigue tocando, y las áreas nuevas dependen del hub, de `AreaShell` y de los primitivos de UI del paquete |
| Tomar solo piezas sueltas (datos, capa semántica, documentación) | Deja fuera lo que más vale del paquete: cuatro áreas terminadas y la página de metodología |

## Consecuencias

* Volvemos a la misma base que el equipo: lo siguiente que hagan se integra sin esta operación.
* Se recuperan cuatro áreas de RR. HH. terminadas y la regla de mantenimiento de Methodology, que obliga a escribir
  cada definición, fuente, umbral o límite en el mismo cambio que lo introduce.
* Los ficheros fuente de las áreas nuevas (`All Iberia MU - ATP Data Export_FY27_as of 11-20.xlsb`,
  `Dashboard_SPP_Iberia_FY27_Nov_1.html`, `Datos Dashboard Octubre.xlsx`, `HC & Attrition.xlsx`) pasan a vivir junto al
  repo, con los cortes de `Detalle_Cargable_*.xlsx`.
* `python-calamine` entra como dependencia del backend (lo pide HC Plan y lo usa Attrition).

**Qué se vuelve más difícil:** cuatro piezas que funcionaban (Cargar, Mi panel, Consulta con hilo y la demo en un solo
HTML) hay que volver a escribirlas sobre el código del paquete, no basta con copiarlas: dependían de versiones de
`views`, `ask`, `understand` e `ingest` que ya no son las de aquí. Y el ruido del nodo en las alertas se queda sin
pantalla que lo enseñe hasta que Alerts vuelva, si vuelve.

## Evidencia

* `backend/app/cargable/report.py:39` — ya no hay lista de niveles escrita a mano: el orden sale de `ingest.value_rank`.
* `backend/app/cargable/views.py` — `sort_rows`, el único punto de orden de las filas de las vistas.
* `backend/tests/cargable/test_cargable_level_order.py` — 11 tests; antes del porte, Focus por Management Level salía
  `11-Analyst, 9-Team Lead/Consultant, 10-Senior Analyst, 8-Associate Manager…`
* Cifras de contraste tras el cambio de base, corte del 15/11: PTD 85,7 % contra objetivo 86,1 %, 9.827 FTE,
  −194,9 $K monetizados; las mismas del correo oficial.
* Commits: `8d39de1` (baseline común), `897e29b` (la rama anterior, completa), `5bed27f` (el paquete del equipo).

## Up

[[00-decisions-MOC]]
