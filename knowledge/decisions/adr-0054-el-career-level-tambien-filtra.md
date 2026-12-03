---
type: decision
title: "ADR-0054 El career level también filtra: dos escalafones, uno dentro del otro"
slug: adr-0054-el-career-level-tambien-filtra
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, cargable, filtros, escalafon]
---
# ADR-0054 El career level también filtra

## Contexto

La ADR-0053 hizo que las filas de Management Level Group del Resumen llevaran a **Foco con ese nivel puesto**, donde ya
existe el desglose por **Management Level** (el CL del propio dato: `7-Manager`, `11-Analyst`…). Pero ahí se acababa el
camino: esa tabla se podía mirar y no se podía pulsar. En la fuente son **dos campos distintos** —«Management Level
Group», seis grupos, y «Management Level», el detalle fino— y solo el primero era filtro, así que pulsar `7-Manager`
no llevaba a ninguna parte y la columna izquierda no lo ofrecía.

## Decisión

**El Management Level es un filtro más** (`?mgmt_level=`), al lado del grupo, en las cuatro pantallas que siguen los
filtros (Resumen, Foco, Horas y Análisis).

| Qué | Cómo |
|---|---|
| Los dos escalafones, juntos | `report._lev(level, mgmt_level)` arma **un solo diccionario** con los escalafones puestos, en el orden en que se leen, y `_select` / `_scope` / `_label` lo recorren. No hay un décimo parámetro posicional en quince funciones |
| La tabla donde se escoge | `report._but(lev, key)` quita **uno** de los dos: la tabla de grupos del Resumen ignora el filtro de grupo (es donde se elige) pero **conserva** el career level, que es un corte más fino dentro de ella, así que sus filas siguen sumando el total de la cabecera |
| Las opciones, dentro del grupo | `report.options(load, org, level)` devuelve `mgmt_levels` **ya recortado al grupo elegido**: con «Manager» puesto el único CL que queda es `7-Manager`. Un CL que existe pero no dentro del grupo elegido se rechaza (404), no se ignora |
| El orden | El de siempre: `ingest.value_rank("mgmt_level", n)` (ADR-0045). El número del valor **es** el CL; no hay ninguna tabla CL↔grupo escrita a mano |
| Lo que arrastra | Cambiar o quitar el **grupo** quita también el career level: sus opciones solo existen dentro de un grupo. Una sola regla en el front, `filters.clearedBy`, que usan el desplegable, el clic en una fila y el aspa de la píldora del perímetro |
| Las filas se pueden pulsar | `rowFilterHref` ya no enumera los `kind` que son filtro: pregunta a `FILTER_KEYS`. Las filas de Management Level de Foco y de Horas se convierten en filtro como cualquier otra |

## Alternativas
| Alternativa | Por qué no |
|---|---|
| Un parámetro `mgmt_level` más, posicional, en cada función | Son quince funciones y ya llevaban nueve argumentos; el décimo se habría colado mal en alguna llamada. El diccionario se pasa entero y el que necesita quitar uno lo dice (`_but`) |
| Deducir el grupo del CL (`7-Manager` → «Manager») | Sería una clasificación inventada: el extracto no trae esa tabla y los dos campos vienen por separado (ADR-0045) |
| Ofrecer todos los CL siempre | Con un grupo puesto, los CL de otros grupos dan cero filas: un desplegable lleno de opciones vacías |
| Que la tabla de grupos ignore también el career level | Entonces sus filas sumarían más que la cabecera y la pantalla se contradiría a sí misma |

## Consecuencias

* El extracto **deja el Management Level vacío para parte de la población** (`detail_only` en la capa semántica), así
  que un corte por career level tiene menos horas que su grupo. Como cualquier recorte, usa el objetivo **dinámico**
  («~»): por debajo de un L3 y fuera del total no hay objetivo oficial.
* `GET /api/cargable/filter-options` acepta ahora `level` y devuelve `mgmt_levels`; el contrato crece en una clave.
* Las filas de Management Level de Foco y de Horas llevan a esa misma selección, así que la pantalla termina donde
  empieza: grupo → Foco → CL → Foco del CL.

**Qué se vuelve más difícil:** con grupo **y** career level puestos la selección puede quedarse en unas pocas decenas
de FTE, donde una variación de un punto no significa gran cosa; el perímetro de la ADR-0053 lo dice en palabras arriba,
pero el umbral de ≥30 FTE de Análisis sigue siendo el único aviso automático.

## Evidencia

* `backend/app/cargable/report.py` — `_lev`, `_but`, `LEVEL_FILTERS` y `options`.
* `frontend/src/lib/filters.ts` — `clearedBy`, la regla única que comparten el desplegable, la fila y la píldora.
* `backend/tests/cargable/test_cargable_report.py` — las seis pruebas de «Management Level (CL) filter».
* Corte del 15/11/2026: `mgmt_level=7-Manager` da 1.118,5 FTE y 81,1 % de chargeability; con el grupo «Manager» puesto
  el desplegable de CL ofrece exactamente `7-Manager`.

## Up

[[00-decisions-MOC]]
