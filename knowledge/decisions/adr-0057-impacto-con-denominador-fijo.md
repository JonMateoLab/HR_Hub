---
type: decision
title: "ADR-0057 El impacto se mide contra el corte entero, y lo que no cuadra se publica"
slug: adr-0057-impacto-con-denominador-fijo
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, cargable, kpis, metodologia, aditividad]
---
# ADR-0057 El impacto se mide contra el corte entero, y lo que no cuadra se publica

## Contexto

Hasta ahora la única medida de desvío que el portal enseñaba por fila era `var_goal_pp`: la chargeability de la fila
menos su objetivo, en puntos porcentuales. Es la cifra correcta para preguntar «¿cumple esta unidad lo suyo?», y es la
que imprime el informe oficial. Pero **no se puede sumar**, porque cada fila divide por sus propias horas disponibles.

En una reunión eso se nota enseguida. Client Groups sale a −12,65 pp y Supply Chain and Engineering a −3,14 pp, así que
Client Groups parece cuatro veces peor; pero Client Groups son 98 FTE y Supply Chain 915, y sobre Iberia pesan −0,125 pp
y −0,311 pp respectivamente: el orden se da la vuelta. Y si alguien suma la columna de una tabla, el resultado no se
parece a la cabecera, porque sumar porcentajes de bases distintas no significa nada. La especificación ya lo tenía
anotado como problema abierto (`00-DOMAIN-SPEC.md` §2.3).

La herramienta EMEA de seguimiento por empleado (ver `docs/design-cargable/01-BENCHMARK-EMEA-FOLLOWUP.md`) resuelve esto
con una regla de una línea: su `Impact On MU Chg %` divide **siempre** por las horas disponibles de toda la población
activa del fichero, nunca por la selección.

## Decisión

| Qué | Cómo |
|---|---|
| Una cifra por fila que sí se suma | **`impact_pp`** = déficit de horas ÷ horas disponibles del corte entero × 100. Convive con `var_goal_pp`, no la sustituye: responden a preguntas distintas y las dos se etiquetan |
| El patrón de medida no se mueve | `kpis.base_hours(fact, period)` lee el fact **sin filtrar**. Filtrar estrecha el numerador y deja el denominador quieto, así que una unidad vale lo mismo mirada desde la tabla de Iberia que entrando en ella con el filtro puesto (comprobado en los tests y en el corte real) |
| Un solo punto de cálculo | `kpis.deficit_hours` y `kpis.impact_pp` las aplica **`views._row`**, que es por donde pasa toda fila de toda tabla. Ninguna pantalla las recalcula; `report._with_deficit` y `report.deficit_hours`, que duplicaban el cálculo para Foco, se han borrado |
| Lo que no cuadra se publica | `report._adds_up` anota cada tabla con `rows_sum_pp`, `total_pp` y **`residual_pp`**, y la pantalla lo dice en una línea bajo la tabla |

## El resto no es un error de redondeo

Con el denominador fijo las filas suman su cabecera **siempre que midan contra el mismo objetivo**. No siempre lo hacen:
un servicio lleva su objetivo **oficial** e Iberia lleva el suyo, y no son el mismo número (§2.3). En el corte del
15/11 (PTD, Iberia −0,436 pp de impacto, 627.418 horas disponibles):

| Tabla | Suma de filas | Resto | Total |
|---|---|---|---|
| Servicios (Org Unit L3) | −0,609 pp | +0,173 pp | −0,436 pp |
| Management Level Group | −0,546 pp | +0,110 pp | −0,436 pp |
| País | −0,644 pp | +0,207 pp | −0,436 pp |

El resto es grande (entre el 25 % y el 47 % del total) y **es información, no ruido**: dice cuánto del desvío de Iberia
depende de que los objetivos de abajo sean más exigentes que el de arriba. Por eso `mixed_goals` compara el **número**
del objetivo de cada fila con el de su cabecera, no su `goal_source`: dos filas «official» pueden llevar objetivos
distintos, y en el corte real los llevan.

Se descartó la alternativa de medir todas las filas contra el objetivo de la cabecera para que cuadraran: daría una
tabla que suma y un dato falso en cada fila, porque el compromiso de un servicio es el suyo, no el de Iberia.

## Consecuencias

- Las tablas de Resumen y Foco llevan una columna **Impact**, a dos decimales, al lado de «vs target».
- Las filas sin objetivo («Sin objetivo») llevan `deficit_h` e `impact_pp` a `None`, nunca un cero.
- `impact_base_hrs` viaja en la respuesta del informe, así que la pantalla puede decir cuánto vale un punto en horas.
- La métrica está descrita en `config/hr_semantic/chargeability/metrics.yaml`, de donde la página de metodología se
  escribe sola.
- Tests: `test_cargable_report.py` (la suma, el patrón que no se mueve, el objetivo ausente).

## Up

[[00-decisions-MOC]]
