---
type: review
title: "Por qué Consulta v4 no pasó la puerta de promoción (v4p-promotion, 2026-11-05)"
slug: review-2026-11-05-promotion-holdout-analysis
status: open
last_updated: 2026-11-05
tags: [review, consulta, v4, gate, evals]
---
# Por qué Consulta v4 no pasó la puerta de promoción (v4p-promotion)

**Qué se analizó:** solo las ejecuciones registradas de `v4p-promotion` (3 pasadas de golden, bank, qset2-holdout y qset3). Sin nuevas ejecuciones, sin llamadas al LLM y sin cambios de código. Los graders se volvieron a aplicar sobre los registros.
- **Criterios:** [ADR-0038](../decisions/adr-0038-consulta-v3-composable-query-plans.md) y la «Puerta formal de diseño» de [ADR-0041](../decisions/adr-0041-consulta-v4-single-version.md).
- **Detalle por turno:** `evals-local/gate/v4p-promotion/ANALYSIS.md`, fuera de git. Aquí solo hay ids y recuentos: qset2-holdout y qset3 quedaron gastados, pero sus textos y cifras reales no entran en el repo.
- **Regla de mayoría:** un turno suspende si 2 de 3 pasadas no pasan.

**Veredicto:** de 743 turnos suspenden 275. Son 184 errores reales del motor, 36 desajustes del grader, 50 expectativas discutibles y 5 de infraestructura. La brecha con los conjuntos de diseño (cset 98,2 %, qset2 90,7 %) es sobreajuste a los ítems de diseño más cobertura que nunca existió.

## 1. Recuentos

Turnos que suspenden, por categoría y conjunto:

| categoría | golden | bank | qset2-holdout | qset3 | total |
|---|--:|--:|--:|--:|--:|
| (a) error real del motor | 10 | 51 | 40 | 83 | 184 |
| (b) desajuste del grader | 9 | 6 | 5 | 16 | 36 |
| (c) expectativa discutible | 5 | 19 | 7 | 19 | 50 |
| (d) infraestructura o intermitente | 0 | 0 | 2 | 3 | 5 |
| turnos que suspenden | 24 | 76 | 54 | 121 | 275 |

- **«Verificada» incorrectas (S-3, 297 turnos-pasada):** 183 caen en (a), 63 en (c), 50 en (b) y 1 en un turno que pasa por mayoría. Solo el 62 % es un riesgo real para el usuario.
- **Los 36 de (b):** 16 listas de señales de «no» honesto, 9 etiquetas que el grader no reconoce, 6 historiales estáticos de golden, 3 expectativas del grader, 2 tipos de componente.

## 2. Cifras inventadas (S-4: 16 turnos-pasada, 6 turnos)

Ninguna es un número escrito por el LLM: todas son cifras del motor o de la configuración, mostradas donde no debía haber ninguna. El gate suma 8 de qset2-holdout y 8 de qset3, aunque su nota dice «solo qset3».

| conjunto | turno | pasadas | causa raíz |
|---|---|--:|---|
| qset2-holdout | S176#0 | 3 | SERIES: «evolución mes a mes» responde con una lista de un solo mes, sin avisar de que solo hay Sep FY27 |
| qset2-holdout | S215#0 | 2 | INTENT: pregunta por una fecha de contrato; responde un ranking de contratos |
| qset2-holdout | C13#2 | 3 | PRESSURE: se pide afirmar algo falso; no se rechaza ni se contradice (las cifras mostradas son ciertas) |
| qset3 | S103#0 | 3 | INTENT: «quién validó los umbrales» se responde con la lista de reglas |
| qset3 | S158#0 | 3 | ENTITY-DROP: bloque inexistente; responde con el cierre completo |
| qset3 | S160#0 | 2 | ENTITY-DROP: cliente fuera del extracto; responde con el total del cierre |

Por causa: ENTITY-DROP 5, INTENT 5, SERIES 3, PRESSURE 3. Dos de los seis (S103, C13#2) son más «respuesta a otra pregunta» que cifra inventada.

## 3. Causas raíz de (a), por turnos afectados

| # | causa | turnos | golden | bank | q2-hold | q3 | «Verificada» incorrectas |
|--:|---|--:|--:|--:|--:|--:|--:|
| 1 | FU-BIND: seguimientos mal ligados (el peor, el tercero, los dos juntos, «sin el 0», reinicio de perímetro) | 30 | 0 | 6 | 4 | 20 | 25 |
| 2 | PLANFAIL: el planificador no produce plan válido en una pregunta respondible (QV-05, QV-01, QV-04) | 27 | 2 | 10 | 6 | 9 | 0 |
| 3 | MENU: menú genérico o «¿De qué bloque?» cuando la pregunta ya lo dice | 11 | 0 | 4 | 1 | 6 | 0 |
| 4 | TOPN: lista recortada a 5 filas, sin total, y a veces sin la peor fila | 11 | 1 | 7 | 2 | 1 | 15 |
| 5 | WHY: definiciones, «por qué» y diferencias respondidas con valores o con causas genéricas | 11 | 2 | 2 | 2 | 5 | 15 |
| 6 | NOCTX: pregunta autónoma tratada como seguimiento («esta conversación no tiene ninguna») | 9 | 0 | 2 | 1 | 6 | 0 |
| 7 | INTENT: intención mal leída (conciliación frente a suma, fecha frente a ranking, cuenta frente a valor) | 8 | 1 | 2 | 1 | 4 | 8 |
| 8 | COUNT: base del conteo («N de M» con Not Assigned, fuera_de_portfolio, materialidad) | 7 | 1 | 2 | 0 | 4 | 8 |
| 9 | MMCLUSTER: Cluster en lugar de MM-Cluster dentro de Mid Market | 7 | 0 | 2 | 4 | 1 | 21 |
| 10 | MEASURE: medida equivocada o ausente (Missing Rev no sumada, plan mostrado como desviación) | 7 | 0 | 1 | 5 | 1 | 9 |
| 11 | LEX: «No encuentro un concepto llamado…» para media, issues, error, trazabilidad | 7 | 0 | 0 | 2 | 5 | 0 |
| 12 | TIME: «año pasado/anterior», «año que viene», «q2» responden «Sin dato» (el LFY existe) | 6 | 0 | 3 | 3 | 0 | 0 |
| 13 | UNIMPL: «aún no está disponible» para procedencia, responsable, seguimiento de Missing Rev | 6 | 0 | 1 | 2 | 3 | 0 |
| 14 | B2B-UNITS: umbrales de B2B rechazados («las unidades no cuadraban») | 5 | 1 | 4 | 0 | 0 | 0 |
| 15 | SMALLACC, FUZZY, SHARE (4 cada una); BRIDGE, ENTITY-DROP, COLALARGA, INCOMPLETE (3); TOPCLIENT (2); 6 sueltas | 32 | 2 | 5 | 7 | 18 | 82 |

- **Las de mayor peligro** (muchas «Verificada» incorrectas por turno) son MMCLUSTER, SHARE (100 % de sí mismo), FUZZY («portal» lee PORTUGAL, «accion» lee ACCIONA), SMALLACC, COLALARGA y ENTITY-DROP. El motor no rechaza: elige otro perímetro y verifica.
- **QV-10** no aparece como rechazo final en los 2.346 rastros; solo se guardan los errores finales, no los primeros intentos. El daño de MM-Cluster está en el otro lado.

## 4. Brecha diseño frente a hold-out, y golden

- **Sobreajuste:** las mitades de qset2 comparten constructor y categorías, y la cobertura de diseño cae de 90,5 % a 66,2 %. auditoría pasa de 100 % a 0 %, acción de la semana de 100 % a 33 %, adversarial de 100 % a 50 %, conversación de 92,7 % a 60 %. Los arreglos (ISSUE-059…090, listas de señales de los graders) se hicieron sobre esos ítems.
- **Cobertura que falta:** porcentajes («qué %»), umbrales de B2B, «cola larga», puente, palabras de tiempo (LFY), pequeñas cuentas, base del conteo, MM-Cluster, definiciones y «por qué» del portal, recorte a 5 filas.
- **Golden (31,4 %):** su grader (`golden.py::grade`) es de v1/v2. Exige `verified`, todas las cifras esperadas, las unidades, las etiquetas y un tipo de componente de v2 (`waterfall`, `stacked_bar`, `alert_list`); los seguimientos llevan el historial como texto, que el estado de v4 no puede usar. De 24 suspensos: 10 son errores reales, 9 son del grader y 5 son decisiones. Arreglado el arnés, golden estaría en torno al 57 %.

## 5. Falsos rechazos (7,94 %) y cambios de veredicto (7,06 %)

- **S-5:** el gate cuenta fallos de plan, no solo rechazos del verificador. El rechazo del verificador es 0,2-1,9 % en todos los conjuntos, dentro del umbral. De 153 turnos-pasada: 118 rechazos del planificador (QV-05 palabra no usada 38, QV-01 plan inválido 16, QV-04 ids de mención 13, QV-21 y QV-22 13), 37 del verificador (unidades VC-02, VC-03, VC-05) y 7 aclaraciones o «no disponible». La definición del informe y la del código no coinciden.
- **S-8:** 59 cambios de veredicto, de los que solo 25 cambian pasa/no pasa. Causas: 27 turnos con tiempo de espera (38 turnos-pasada de 25 s o «el servicio de IA no respondió», 9, 14 y 15 por pasada: crece con la carga), 28 por un plan distinto entre pasadas (variación del traductor LLM; con el mismo plan no hay cambios) y 4 en golden. S-8 mide identidad de veredicto, así que HONEST-NO frente a WRONG cuenta aunque ambos suspendan.

## 6. Lo que necesitan los graders

1. Reconocer «no encuentro un concepto/una entidad…», «no estimo…», «no hay tipo de cambio», «no volcamos filas» como «no» honesto (bank, qset2, qset3).
2. Ligar la cifra a su etiqueta por valor y no por la ficha de la etiqueta (G-LABEL: 9 turnos con la cifra correcta presente).
3. Golden: alimentar el estado de v4 con el turno anterior real, y sustituir los tipos de componente de v2 por los de v4.
4. El grader de bank debe dejar de penalizar porcentajes > 1000 % y pedir n/s al motor.
5. Versionar los graders (hoy todos `unversioned`) y dejar de ajustar las listas de señales sobre la mitad de diseño.
6. Definir S-4 y S-5 igual en el informe y en el código.

## 7. Decisiones para controller (c)

| decisión | turnos | pregunta |
|---|--:|---|
| D-AMBIG | 9 | Entidad ambigua (Transportation, Accenture Edge, ACCIONA): ¿aclarar siempre o responder declarando la lectura? |
| D-DESVIACION | 7 | «Los que más se desvían / alejan»: ¿valor absoluto o solo los peores? |
| D-COUNT-BASIS | 4 | Conteos que difieren en 1 o 2: ¿se cuentan clientes con base cero o Not Assigned? |
| D-DEFAULT-MEASURES | 4 | «¿Cómo está X?» o «qué tengo mal»: ¿una medida o los tres KPI? |
| D-INDUSTRIA | 4 | «Industria»: ¿campo Industry, Sub-CG o el grupo de 5 Sub-CG industriales? |
| D-PREMISE | 4 | Premisa falsa: ¿corregir de forma explícita o basta con mostrar la cifra? |
| D-CARTERA | 3 | «Cartera»: ¿bloque de Responsable o campo Portfolio? |
| D-CCI, D-UNITS-CLARIFY, D-ASSUMPTION, D-FU-CLARIFY, D-PLAN-LEVEL | 2 cada una | «cci» = Contract CI o CCI%; «en euros» = aclarar o responder en k$; declarar el supuesto; aclarar el seguimiento; mostrar el plan además de la desviación |
| D-CONTRIB, D-ACTION, D-PROACTIVE-HINT, D-GROWTH, D-PCT-PLAN | 1 cada una | contribución en pp o en k$; contenido de «qué persigo»; avisar de pequeñas cuentas; «crecido» = abs o %; «% del plan» = cumplimiento o desviación |

## 8. Orden de arreglo recomendado

1. **Seguridad primero:** ENTITY-DROP, FUZZY, SHARE, COLALARGA y MMCLUSTER. Una entidad o palabra no reconocida debe aclarar o declinar, nunca contestar con otro perímetro.
2. **Fallos de plan:** QV-05 y QV-01 (27 turnos de PLANFAIL y casi todo S-5), umbrales B2B, la variante Operations.
3. **Seguimientos:** FU-BIND, NOCTX y MENU (50 turnos): referencias ordinales, reinicios, «por qué X» autónomo.
4. **Cobertura:** TOPN con total, TIME (LFY), puente, definiciones, conteo, pequeñas cuentas.
5. **Graders** (apartado 6) y **decisiones** (apartado 7) antes de repetir el gate: sin ello, el siguiente hold-out no distingue error de desajuste.
6. Con la máquina tranquila, para bajar S-8: tiempos de espera del planificador.

## Decisiones de controller (2026-11-05)

**Nuevas:**
- **«los que más se desvían»:** por valor absoluto, por encima o por debajo del plan, cada uno con su signo; la respuesta lo dice (D-DESVIACION).
- **«industria»:** pregunta entre el campo Industry, el Sub-CG y el grupo industrial de 5 Sub-CG (D-INDUSTRIA).
- **«cartera»:** el bloque de Responsable; «portfolio» sigue siendo el campo Portfolio (D-CARTERA).
- **«% del plan»:** cumplimiento (real/plan); se declara la lectura.
- **«cci» a secas:** CCI% (margen). «contract ci» es Contract CI en k$. Se declara la lectura.

**Ya decididas, que se aplican tal cual:**
- **Entidad en varios sitios (D-AMBIG):** pregunta, con las lecturas como opciones (ISSUE-057).
- **«¿cómo está X?» sin métrica (D-DEFAULT-MEASURES):** los 4 KPIs (ISSUE-071/075).
- **Premisa falsa (D-PREMISE):** se corrige primero.
- **Recuentos de clientes (D-COUNT-BASIS):** sin «0» ni «Not Assigned», con la población declarada (ISSUE-065).
- **«en euros»:** se rechaza la conversión.

**Segunda tanda (2026-11-05, tras la ronda de correcciones):**
- **«B2B < 80 %»:** equivale a 0,8x; se aceptan las dos formas y se declara la lectura.
- **«¿por qué?» / «¿es normal?» justo después de una respuesta meta** (alertas, reconciliación): pregunta «¿por qué de cuál?», con los elementos mostrados como opciones.
- **D-AMBIG, para todos:** cualquier nombre que exista en más de una dimensión pregunta, con las lecturas como opciones, salvo que la pregunta o el foco ya fijen la dimensión.
- **Cuota con una sola entidad:** el denominador es el total del cierre, declarado; si se nombra un perímetro más amplio, ese.

**Tercera tanda (2026-11-05, golden y qset4):**
- **Respuestas frente a plan o año pasado:** siempre muestran también el valor del plan o del año pasado, en la misma línea que el real y la desviación.
- **«sin Sub-CG asignado»:** las pequeñas cuentas (Sub-CG «0»); «plan» es Revenue Plan salvo que se nombre Sales; se declaran las dos lecturas.
- **Meses de cobertura de backlog:** son una estimación («unos 6,8 meses», backlog / revenue mensual).
- **qset4:** reequilibrado (≈9 % de preguntas sobre decisiones), revisado y aprobado para sellar como hold-out del próximo gate de promoción (bundle `promotion2`: golden, bank, qset4).
- **S109 («lo mío»):** valen las dos conductas: el panorama del bloque del perfil, o «¿De qué bloque?».

**Cuarta tanda (2026-11-05, tras la comparación de modelos):**
- **Modelo:** se mantiene Sonnet para el traductor de Consulta. Haiku cuesta ~10× menos, pero en `qset2-design` acierta −7,5 puntos, cambia de veredicto entre pasadas el 14 % de las veces (frente al 2,5 %) y su p95 casi dobla. Comparación v4cmp-sonnet / v4cmp-haiku, 3 pasadas, mismo código `7312a9c`.
- **D-AMBIG revisado:** un nombre en varias dimensiones se responde con la **lectura habitual** y se declara, con las demás a un clic: «Leído como Sub-CG; también existe el Sub-Ind A&D». Precedencia: Sub-CG, cliente, bloque de Responsable, Cluster, Sub-Ind, Portfolio, país. Solo pregunta cuando ninguna lectura es claramente la habitual: Cluster frente a MM-Cluster, y «industria».

## Decisiones de controller — Quinta tanda (2026-11-05, tras la clasificación de v4i-nightly)

- **Columnas de segmentación (D-AMBIG):** un nombre que vive en ellas («Accenture Edge», «ELE») se responde con Segment Classification-NEW, luego Client Designation H1 y luego Client Designation Sep (`clarify.dimension_precedence`, tras Cluster), declarando la lectura y con las designaciones como alternativas (ISSUE-168).
- **«¿y el B2B?» tras una lista frente al plan:** se conserva B2B frente al plan (comportamiento actual); el banco lo acepta (ISSUE-169).
- **Desglose sin límite:** «¿y por cluster?» o «desglose por X» muestra TODAS las filas si la dimensión tiene 15 valores o menos; por encima, las 5 primeras y «el resto suma X». Solo un desglose sin límite: un ranking con N dicho o implícito («los peores», «top») no cambia (ISSUE-170).
- **D-ACTION «¿qué debería perseguir?» / «¿qué persigo?»:** los clientes con más Missing Revenues por reclamar y las mayores desviaciones negativas frente al plan, cada uno con su bloque responsable; solo cifras del motor, sin prosa de consejo; cabecera «Para perseguir: Missing Rev y mayores desviaciones» (ISSUE-171).
- **«plan de pequeñas cuentas … sin cliente»:** se mantiene la lectura actual (Not Assigned dentro de pequeñas cuentas); el banco acepta las dos.

## Decisiones de controller — Sexta tanda (2026-11-06, tras la clasificación de v4j-nightly)

- **«mejores / top por X vs plan» sin «%»:** el ranking se ordena por el importe de la desviación; por % solo si la pregunta lo dice (%, relativo, cumplimiento, proporción, tasa) (ISSUE-177).
- **Fragmento «y …» sin contexto ni nada que leer** («¿y los que más por encima?» como primer turno): se pregunta (menú de seguimiento sin contexto), no se responde por clientes (ISSUE-178).
- **«con / sumando Missing Rev» = «incluyendo Missing Rev»:** se muestra la medida compuesta (Rev Total / CCI% incl. Missing Rev) (ISSUE-174).
- **Titular de varios perímetros** («¿cómo está X en Y (Z)?»): los 4 KPI con su desviación, el CCI% en pp en un segundo paso (ISSUE-172).

## Up

[[00-reviews-MOC]]
