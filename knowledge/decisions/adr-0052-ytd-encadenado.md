---
type: decision
title: "ADR-0052 El ejercicio (YTD) no viene en el extracto: se encadena con los cortes guardados, y cada pantalla dice que la cifra es nuestra"
slug: adr-0052-ytd-encadenado
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, cargable, periodos, ytd, trazabilidad]
---
# ADR-0052 El YTD se encadena, y se dice

## Contexto

`Detalle_Cargable` trae **dos bloques de columnas y solo dos**: PTD (el periodo en curso) y QTD (el trimestre
acumulado). El ejercicio no está en el fichero por ninguna parte, y es la lectura que se pide en cuanto alguien mira
más allá del mes: «cómo vamos en el año».

Dos cosas del calendario importan aquí. El ejercicio de Accenture **empieza en septiembre**, así que FY27 va de
sep-2026 a ago-2027 y su Q1 es sep-nov. Y los cinco cortes que hay guardados (15-sep, 30-sep, 15-oct, 31-oct, 15-nov
de 2026) **están todos dentro de ese primer trimestre**: hoy el año y el trimestre son el mismo periodo.

## Decisión

**El YTD se calcula aquí, encadenando horas de los cortes que ya están guardados**: el QTD del *último* corte de cada
trimestre ya cerrado del ejercicio, más el QTD del corte que se está mirando. Sumar horas y volver a dividir
(`chg = sum(chg_hrs) / sum(std_hrs)`) es exactamente lo que el motor hace con cualquier agregado, así que el YTD no
estrena aritmética: estrena perímetro temporal.

Tres reglas lo acotan:

1. **El FTE no se acumula.** Es la foto de personas del corte, no una cantidad de periodo: manda el del corte que se
   mira. Una hoja que solo existía en un trimestre anterior aporta sus horas y cero personas.
2. **El periodo anterior se queda vacío.** Sería el YTD del ejercicio pasado y no está en ningún corte; inventarlo
   sería peor que no darlo.
3. **El objetivo sí se encadena**, ponderado por horas disponibles, que es como se pondera todo lo demás.

Y una obligación: **la cifra viaja con su origen**. `ytd.chain` devuelve un `basis` —de qué cortes sale, si está
completo y una frase que lo explica— que la API adjunta como `period_basis` y que las cuatro pantallas con periodo
pintan arriba (`PeriodNote`). Si a un trimestre cerrado le falta su cierre guardado, el aviso cambia de tono y dice
que el año **va corto por esas horas**. Mientras solo haya cortes del primer trimestre, el aviso dice lo que pasa: el
YTD es el QTD, y sale idéntico.

El YTD es un **periodo de pantalla, no del extracto**: `views.PERIODS` sigue siendo `("PTD", "QTD")` —alertas,
calidad y Consulta leen solo esos— y `views.VIEW_PERIODS` añade el tercero para Resumen, Foco, Horas y Análisis.

## Alternativas
| Alternativa | Por qué no |
|---|---|
| Esperar a que el extracto traiga un bloque YTD | Depende de otro equipo y de otro calendario; las horas para calcularlo ya están guardadas aquí |
| Enseñar «YTD» mostrando el QTD con una nota | Hoy acierta por accidente (Q1), y en diciembre empieza a mentir sin que nada en el código cambie |
| Guardar el YTD como un bloque más al ingerir | Haría que el valor de un corte dependiera de los otros cortes guardados: un corte dejaría de ser un hecho cerrado |
| Encadenar también PTD por meses | El PTD de cortes consecutivos solapa (dos cortes del mismo mes), así que sumarlos contaría horas dos veces |

## Consecuencias

* Resumen, Foco, Horas y Análisis se leen en YTD, y la tendencia también: `ytd.prepare` encadena **toda la serie**,
  no solo el corte actual.
* Nadie puede confundir una cifra calculada aquí con una reportada: el aviso está en pantalla siempre que el periodo
  sea YTD, y es más visible cuando falta un cierre.
* El Resumen pasa de dos tarjetas de cabecera a tres cuando se lee el ejercicio, y el desglose por país se enseña
  **solo en la tarjeta del periodo activo** (antes se pedía a la API el otro periodo entero para rellenar la segunda:
  una llamada menos y ninguna ambigüedad sobre a qué periodo pertenece ese desglose).

**Qué se vuelve más difícil:** a partir de diciembre (Q2 de FY27) el YTD deja de coincidir con el QTD y empieza a
depender de que el **cierre de cada trimestre esté ingerido**. Si falta, la cifra sale corta; lo dice, pero sale
corta. Conviene guardar siempre el corte del último día de cada trimestre.

## Evidencia

* `backend/app/cargable/ytd.py` — el encadenado entero, con `parts`, `chain` y `prepare`.
* `backend/tests/cargable/test_cargable_ytd.py` — 13 tests: el calendario fiscal, que en Q1 el YTD sale idéntico al
  QTD tabla por tabla, que con dos trimestres las horas se suman y el FTE no, y que una falta se avisa.
* Corte del 15/11/2026: YTD = QTD = 84,5 % sobre objetivo 86,1 %, 9.827 FTE, −3.022 $K; `period_basis.complete` a
  `true` con un solo corte encadenado.
* `backend/app/cargable/api.py` — `ViewPeriod` y `_with_basis`, los dos únicos puntos donde el tercer periodo entra.

## Up

[[00-decisions-MOC]]
