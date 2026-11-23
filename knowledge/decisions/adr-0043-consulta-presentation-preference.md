---
type: decision
title: "ADR-0043 Consulta: la forma del gráfico que pide el usuario es una preferencia de presentación; el motor decide si es honesta"
slug: adr-0043-consulta-presentation-preference
status: accepted (controller 2026-11-16, «Construirlo de verdad»)
last_updated: 2026-11-16
tags: [decision, consulta, charts, panel]
---

# ADR-0043 La forma del gráfico es una preferencia de presentación

**Aprobada por controller (2026-11-16).** Hasta ahora el tipo de gráfico lo decidía solo el tipo de salida (puente → cascada, ranking → barras). «En barras», «en tabla» o «en tarta» eran un parche vacío: el mismo gráfico con una nota, y «tarta» ni se reconocía.

## Decisión

1. **Preferencia `auto | bar | pie | line | table`** en el estado de la conversación (`ConversationState.presentation`), nunca en el plan. `auto` es la política visual de siempre (la cascada sigue siendo el defecto del puente).
2. **Reconocedor determinista** (`answer/presentation.py`, sin LLM): «en barras», «en tarta», «en un gráfico de tarta / quesitos», «como gráfico de barras», «en tabla», «dame una tabla con…», «en línea» en la primera pregunta; «ahora en tarta», «ponlo en tabla», «¿y en barras?», «pásalo a línea», «mejor en tabla» como seguimiento (con o sin tildes). «En línea con el plan» no es un gráfico.
3. **Un cambio de forma no replanifica ni cambia cifras**: el seguimiento es el parche vacío de siempre (`_r_format`, ruta `recognizer`, 0 llamadas al LLM); el plan determinista se reejecuta y las cifras son idénticas (test). La forma se mantiene en los seguimientos siguientes («Sigo en tarta.») hasta que se cambie; una pregunta nueva desde cero vuelve a `auto`.
4. **Reglas de validez (las decide el motor)**:
   - barras: ranking, composición, contribución, drivers, comparación y puente (el puente en barras: una barra por contribución, con signo, incluidas «Pequeñas cuentas (sin cliente)» y el resto; sin Plan ni Real).
   - tabla: cualquier salida de datos, con las mismas filas que el gráfico (el puente con Plan y Real; la composición con su «Resto»).
   - línea: solo con eje temporal (Month / Quarter); si no, «Una línea necesita una serie en el tiempo; lo dejo en barras.».
   - tarta: solo composición o ranking de un importe aditivo (k$ / k€, sin comparación) con todas las partes del mismo signo y el total completo (el resto queda como porción; un ranking recortado sin resto no vale). Nunca ratios (CCI%, GILC%, B2B) ni desviaciones con signo; si no: «Una tarta no sirve para desviaciones con signo: lo dejo en barras.» / «Una tarta no sirve para un ratio…».
   - Lo que tampoco cabe en barras (un valor, un único grupo) lo dice sin prometer barras y deja su componente.
5. **Cifras**: el «% del total» de cada porción es un hecho derivado (`valor de la parte / Σ partes`) con la procedencia de su parte; el verificador (VC-01) lo lee como cualquier otra cifra. El texto solo añade una frase («Te lo pongo en tarta.»); «He entendido» no cambia.
6. **Caché de respuestas**: la forma entra en la clave (la misma consulta en tarta y en barras son dos respuestas).
7. **Mi panel** (ADR-0042): la definición de la tarjeta guarda `presentation.view`; `V3Engine.replay(plan, presentation=…)` la aplica, así una tarta fijada sigue siendo una tarta. La misma consulta en otra forma es otra tarjeta.

## Consecuencias

- El portal dibuja la tarta (`ChartBlock` → `PieCanvas`, leyenda con valor y % para no depender del color) y usa la línea existente.
- Una preferencia guardada que no sirve para el siguiente seguimiento se dice cada vez (honesto, aunque repetitivo).

## Up

[[00-decisions-MOC]]
