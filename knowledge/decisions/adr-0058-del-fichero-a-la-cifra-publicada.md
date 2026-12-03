---
type: decision
title: "ADR-0058 Del fichero a la cifra publicada: el recuento va antes de las exclusiones y cada exclusión dice qué quita"
slug: adr-0058-del-fichero-a-la-cifra-publicada
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, cargable, ingesta, metodologia, trazabilidad]
---
# ADR-0058 Del fichero a la cifra publicada: el recuento va antes de las exclusiones y cada exclusión dice qué quita

## Contexto

El no negociable número 1 dice que toda cifra es trazable hasta las filas de origen, y la ingesta lo cumple: cada hoja del
fact guarda su `src_row` y su `src_file`, y `leaf-sum-equals-root` comprueba que las hojas suman el total del fichero. Lo
que no había era **el camino escrito**. Quien abre la página de metodología ve el fichero cargado, ve sus filas y ve que
los controles están en verde, pero no ve **cuántas filas del Excel no llegan a la cifra publicada ni por qué**. Entre las
15.944 filas de la hoja y las 5.588 que el portal lee hay 10.356 filas que desaparecen sin dejar constancia.

La herramienta EMEA de seguimiento por empleado (`docs/design-cargable/01-BENCHMARK-EMEA-FOLLOWUP.md` §5.4) imprime el
headcount bruto y lo que resta cada exclusión en una línea, de modo que la cifra publicada se reconcilia con el extracto
crudo **a la vista**. Ese era el listón a igualar.

## Decisión

| Qué | Cómo |
|---|---|
| El recuento va **antes** de las exclusiones | `ingest.reconciliation(raw, wide, leaves)` arranca en `len(raw)`, las filas que tiene la hoja, no en las que el motor decide leer |
| Cada exclusión dice qué quita **y qué deja** | Una cadena de pasos (`removed`, `rows`): las dos filas de cabecera, las filas de pie sin fecha, las filas de subtotal del pivot (cualquier «Total») y las filas sin Org Unit L3 o sin management level. `rows` de un paso = `rows` del anterior − `removed`, y el test lo comprueba paso a paso |
| El final de la cadena es lo que publica el portal | El último paso son las hojas del fact: `leaves × periodos = rows_fact`. La cadena **termina donde empiezan las cifras** |
| Y se contrasta contra el propio fichero | El FTE publicado se compara con la fila de total **que trae la hoja**, una fila que el motor nunca lee como cifra (solo lee subtotales para los objetivos oficiales). Va en el manifiesto y en un control, `reconciliation`, que falla si se separan más de 0,5 personas |
| Se ve sin pedirlo | `GET /api/methodology/quality` lleva `reconciliation` en el área, y la página la pinta como tabla bajo «Sources» |

## Dónde para la cadena, y por qué

La cadena llega hasta la **población publicada** y ahí se detiene. Lo que viene después —las unidades ocultas
(`hidden_units.yaml`), `views.drop_empty` y los filtros de cada pantalla— recorta **sobre** esa población y no entra en la
tabla: mezclar «lo que el fichero no trae» con «lo que el usuario ha filtrado» convertiría una cadena de auditoría en una
explicación de la vista. Queda escrito como límite en `methodology.ts`.

## En el corte real (15/11/2026)

| Paso | Quita | Quedan |
|---|---|---|
| Filas de la hoja | — | 15.944 |
| Filas de cabecera | 2 | 15.942 |
| Filas de pie y vacías sin fecha | 4 | 15.938 |
| Filas de subtotal del pivot («Total») | 10.350 | 5.588 |
| Filas sin Org Unit L3 o sin management level | 0 | 5.588 |
| **Población publicada** | | **5.588** |

PTD y QTD: 9.826,97 FTE publicados frente a 9.826,97 en la fila de total de la propia hoja.

Que la cuarta línea se lleve dos de cada tres filas no es un problema: el Detalle es un pivot y repite cada nodo con sus
subtotales. Lo que importa es que ahora **está dicho**, y que la quinta línea, hoy en cero, avisaría el día que el extracto
llegue con filas sin unidad o sin nivel.

## Consecuencias

- El manifiesto de cada corte crece con `reconciliation`. **Los cortes guardados antes de este cambio no la traen**: la
  página la omite si falta, y se recuperan reingestando (`python -m app.cargable.ingest --save`, idempotente: el `load_id`
  es el sha del fichero y `CURRENT` se recalcula por fecha). Los cinco cortes reales se reingestaron el 3/12.
- Un área nueva puede pasar su propia cadena a `_area(..., reconciliation=...)`; hoy solo la tiene Chargeability.
- Tests: `test_cargable_ingest.py` (la cadena cuadra paso a paso, el final es el fact, el FTE cuadra con la fila de total
  del fichero y un total corrompido sale como diferencia, no como cadena limpia).

## Up

[[00-decisions-MOC]]
