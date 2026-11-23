---
type: decision
title: "ADR-0038 Consulta v3: planes de consulta componibles, estado de conversación y verificador semántico"
slug: adr-0038-consulta-v3-composable-query-plans
status: accepted
last_updated: 2026-10-30
tags: [decision, consulta, architecture]
---

# ADR-0038 Consulta v3: planes de consulta componibles, estado de conversación y verificador semántico

## Contexto
- **Test independiente del 2026-10-28** sobre Consulta v2, con 37 turnos escritos por personas y sin ver el golden set:
  - 25 correctas, 6 parciales, 5 erróneas y 1 "no lo sé" honesto.
  - El ejemplo de la reunión del 26/10 ("los tres clientes con más desviación respecto al año pasado") sale mal: métrica equivocada y cifras absurdas en pp.
  - Las 37 respuestas salieron "Verificada", también las erróneas.
- **Las causas son de arquitectura, no de casos sueltos:**
  1. El planner elige entre una lista cerrada de intenciones (`valor`, `ranking_desviacion`, `puente_desviacion`…). Cada forma nueva de pregunta (comparación con el año pasado, umbrales, "qué hago esta semana", "por qué") necesita código o cae en `sin_fuente`.
  2. No hay estado explícito de conversación. Los seguimientos dependen de que el LLM recuerde sujeto, métrica y comparación.
  3. El verificador comprueba que cada cifra sale del motor, pero no que responda a lo preguntado ni que sea plausible.
  4. Solo se mide sobre unas 28 preguntas escritas por el propio equipo.
- **Historial de evaluación de v2 (2026-10-29, tras cinco rondas de arreglos):**
  - Banco ajustado de 198 casos: 92,9 % pass, 1 WRONG-VERIFIED, p95 15,0 s.
  - Set independiente 1 (500 turnos), ajustado en las rondas 2-5: 85 %, 16 WRONG-VERIFIED.
  - **Set ciego 2 (317 turnos), con el historial llevando el plan como hace `POST /ask`: 72 % pass, 32 WRONG-VERIFIED, 0 cifras inventadas, 11/25 conversaciones totalmente correctas, p95 19,8 s.**
  - La diferencia entre lo ajustado y lo ciego es la evidencia de que los arreglos por formulación en v2 no generalizan: subir lo visto no sube lo no visto.
- **Reparto de los errores de v2 según el triaje del set ciego:** unos 35 % arreglos pequeños (calibración, glosario, rutas, avisos), 45 % "una plantilla cada vez" (arreglables en v2 solo una a una, la cinta de correr que describe este ADR) y 20 % limitados por diseño (recuentos con condiciones, medidas derivadas, unión y complemento de perímetros, contribución). El ADR tal como estaba cubría bien el diagnóstico (intenciones cerradas, sin estado, verificador débil) pero no cubría o cubría solo en parte cerca de la mitad de los fallos: perímetros, propiedad del "no hay dato", ambigüedad, fuentes meta y calibración del verificador.
- **Petición del usuario (2026-10-28):** "we need to have a really powerful engine, it is key".

## Decisión
Consulta v3 se construye junto a v2, sin sustituirla, y mantiene el principio de siempre: **el LLM nunca calcula**.

**Diseño construible:** [`docs/design/18-CONSULTA-V3-DESIGN.md`](../../docs/design/18-CONSULTA-V3-DESIGN.md) (2026-10-29). Contiene el esquema QPL completo (pydantic), las reglas QV-01…QV-30, los ejemplos trabajados, el compilador con el álgebra de perímetros, el estado con parches, el verificador VC-01…VC-13, las políticas HN/CL/RF, la puerta, el rollout y las fases P0–P7. Este ADR fija el qué y el porqué; el documento fija el cómo. Un cambio del diseño que contradiga este ADR exige enmendarlo.

El reparto de responsabilidades que concreta el diseño:
- **Resolutor determinista antes del LLM.** Lee de la pregunta entidades, métricas, números con unidad, ordinales y referencias.
- **El LLM emite solo la estructura.** Usa ids de mención y nunca etiquetas ni cifras, con esquema JSON (`claude -p --json-schema` en local; *structured outputs* estrictos y temperatura 0 en Azure).
- **Ligado y forma canónica deterministas.** Producen un `plan_hash`.
- **Cachés.** Una canónica (T0) y una de plantillas deslexicalizadas (T1), solo con planes ya verificados.
- **Respuesta con plantillas deterministas.** La pasada de redacción LLM es opcional, va con tokens y está apagada por defecto.

1. **Plan de consulta componible (QPL) en lugar de intenciones fijas.**
   - El planner emite un plan tipado y validado con pydantic: uno o varios pasos `{measure(s), comparison: none|plan|lfy|plan+lfy, perimeter, group_by, condition (p. ej. "B2B < 0,5", "bajo plan"), sort, top_n, materiality, exclude_small_accounts, output: valor|ranking|conteo|composicion|puente|drivers|acciones}`.
   - Los pasos pueden referenciar resultados anteriores, como "el peor Sub-CG del paso 1".
   - El compilador semántico (ADR-0024) lo valida y lo ejecuta.
   - Las preguntas nuevas se resuelven **combinando piezas**, no añadiendo código.
2. **Glosario de negocio y ejemplos validados.**
   - `semantic_layer.yaml` incorpora un glosario: año pasado = LFY (Restated frente a Prior Year, k€); B2B es un ratio (0,5 = 50 %); meses de backlog; pequeñas cuentas = Sub-CG 0 / "Not Assigned"; "qué hago" = alertas + tareas del bloque.
   - El planner recibe los K ejemplos validados más parecidos (pregunta → plan) de una biblioteca. Cada fallo real corregido entra en esa biblioteca.
3. **Estado de conversación explícito.**
   - Se guarda `{subject, perimeter, metrics, comparison, last_result_refs}` y viaja con el turno.
   - Un seguimiento solo modifica la parte que cambia ("¿y el año pasado?" → comparison=lfy; "¿y ACCIONA?" → perimeter).
   - Las referencias como "el peor" o "ese" se resuelven contra el resultado anterior.
4. **Verificador semántico.** Además del origen de cada cifra, comprueba:
   - que la métrica y el perímetro del plan coinciden con los nombrados en la pregunta;
   - que los valores son plausibles para su unidad (pp, %, k$ frente al total del perímetro);
   - que los rankings y conteos están completos frente a la condición;
   - que no quedan restos internos (`<spp_data>`).
   - Si falla, la respuesta no sale como "Verificada" y se hace un único reintento de planificación.
   - **Riesgo del verificador (triaje del set ciego, P8):** las comprobaciones de plausibilidad de este punto ya rechazan respuestas verdaderas en v2 (Missing Rev de 20,00 k$ marcado "implausible"; un B2B real de Grifols de 22x rechazado). Por eso:
     - los rangos se toman **de los datos** (distribución de la medida en el perímetro y la carga), no de límites fijos;
     - las búsquedas a nivel de entidad quedan exentas de la comprobación de magnitud;
     - se mantiene un conjunto de prueba de "verdadero pero raro";
     - se añade el **KPI de falso rechazo**: UNVERIFIED sobre preguntas que tienen respuesta, junto a WRONG-VERIFIED (23 turnos en el set ciego de v2).
5. **"Por qué" y acciones como salidas de primera clase.**
   - `drivers`: descomposición determinista de la desviación en volumen (Revenue), margen (CCI% frente a plan), Sales/B2B y Missing Rev, más los clientes que más pesan.
   - `acciones`: alertas del perímetro, tareas de Missing Rev por perseguir y clientes con más gap.
6. **Capacidades que el triaje del set ciego encontró sin cubrir o parciales** (cada una, un campo del QPL o una regla del verificador):
   - **Álgebra de perímetros.** `perimeter` pasa de un filtro a una expresión: `union(a,b)`, `intersect(a,b)`, `complement(a)` ("todos menos X", "y el resto") y conjuntos con nombre definidos en `semantic_layer` (el bloque de Responsable como nivel de `group_by`, "Fuera de portfolio"). Si un nombre tiene dos lecturas, la respuesta las explica (ver 15).
   - **Medidas como eje.** `group_by` acepta dimensiones que mapean una palabra a un conjunto de columnas de medida (p. ej. `backlog` por trimestre = Current FYQ1..Q4), definidas en `semantic_layer`.
   - **Medidas relativas y derivadas.** `comparison.form: abs|pct|pp|attainment|bps|months`, validado contra el tipo de la medida (un % de plan sobre un ratio, pp sobre un margen); las medidas derivadas (backlog tras el año siguiente = Total - CurFY - NextFY, ganancia de margen en pb, meses de backlog) se declaran en `semantic_layer` con su fórmula y unidad.
   - **Análisis de contribución.** `output: contribucion`: peso de cada elemento en la desviación total del perímetro (efecto de mezcla y de tasa), no su pp propio; con aviso obligatorio cuando un solo nodo no realizado (p. ej. plan de pequeñas cuentas) domina la cifra.
   - **Recuentos con condiciones compuestas.** `condition` pasa a lista booleana (Y/O/NO) con umbrales en dinero; `count.population` es un nivel de `group_by` (clientes, bloques de Responsable, cola larga) o `rows` (filas de origen con importe).
   - **`output: comparar`.** N perímetros x M medidas con la forma explícita (abs, %, pp, cumplimiento), delta y cuál gana; debe incluir todas las medidas pedidas ("revenue y vs plan").
   - **Fuentes meta.** Pasos tipados sobre el propio portal: alertas por severidad, lente y regla (en rojo = ALERTA), conciliación, resumen de calidad de datos, procedencia ("¿de dónde sale esta cifra?": filas de Book1, hoja, carga) e info de la carga. Se pueden usar como pasos de un plan.
   - **Resolución de entidades.** Resolutor exacto / cercano / ninguno con alias y similitud, con la lista curada en `semantic_layer`. Nunca sustituye en silencio ("Travel & Transportation" no pasa a Travel & Hospitality): si es cercano, lo dice; si es ninguno, lo dice con el nombre pedido.
   - **Política propia del "no hay dato" (honest-no).** El catálogo decide qué existe, nunca el escritor ni el fallback del planner. `no_source` es un resultado tipado del compilador con un motivo sacado de `semantic_layer`; "no hay" solo sale si el compilador lo ha probado (p. ej. 29.908,58 k$ sin asignar existen). Sustituye al genérico "No he entendido": se nombra el hueco concreto.
   - **Política de ambigüedad y aclaración.** Tabla de nombres con varias lecturas. Regla: si las lecturas dan resultados distintos y no hay valor por defecto, se pregunta (con una sola pregunta y el hueco concreto); si lo hay, se responde con la suposición etiquetada ("Asumo el criterio...").

7. **SLOs de producto** (detalle y medición en el diseño, §1.3 y §10):

| SLO | Objetivo |
|---|---|
| Correcta en lo no visto (hold-out de qset2 y qset3, mayoría de 3 ejecuciones) | ≥ 90 % en cada uno |
| Conversaciones totalmente correctas | ≥ 80 % |
| WRONG-VERIFIED | **0** en cualquier ejecución |
| Cifras inventadas | **0** |
| Falso rechazo | ≤ 5 % de los turnos con respuesta |
| Determinismo en caliente | 100 % (mismo plan canónico y mismo hash de respuesta) |
| Determinismo en frío | ≥ 97 % de los turnos con el mismo plan canónico en 3 ejecuciones |
| Turnos que cambian de nota entre ejecuciones | ≤ 2 % (v2: 11 %) |
| Latencia | p50 ≤ 6 s y p95 ≤ 15 s (objetivo de producto); p95 ≤ 20 s es el límite de la puerta; con caché, p95 ≤ 2 s |
| Coste por pregunta | mediana ≤ 0,03 € y p95 ≤ 0,10 € (NFR-06) |
| Disponibilidad | ≥ 99 % en horario laboral |
| Degradación | con el LLM caído, la caché, los reconocedores, el glosario y los rechazos siguen respondiendo; el resto da «Consulta no disponible», nunca una cifra |

8. **Rollout**, detrás de flags y sin impacto en los usuarios hasta pasar la puerta (diseño §12):

| Etapa | Qué pasa | Condición para salir |
|---|---|---|
| R0 | Construcción; v2 sigue siendo el default (`SPP_CONSULTA_VERSION=v2`) | Fin de la construcción |
| R1 · Shadow | Con `SPP_CONSULTA_SHADOW=v3`, v3 corre después de que v2 haya respondido. Registra plan, outcome y diff en `shadow_turn`, nunca en el turno del usuario | 2 semanas o ≥ 300 preguntas reales |
| R2 · Opt-in | v3 por usuario (admin y controller piloto) | Puerta preparada |
| R3 · Default | `SPP_CONSULTA_VERSION=v3`, cuando pasa la puerta de este ADR; v2 accesible para admin durante 2 semanas | 2 semanas sin WRONG-VERIFIED |
| R4 · Retirada | Se borran v1 y v2 (con su propio ADR) | — |

El contrato `/api/ask` no cambia:
- Se añaden campos opcionales: `outcome`, `understood`, `assumptions`, `clarify_options`, `trace_id` y `engine`; la petición admite `choice`.
- Los componentes del frontend siguen siendo los mismos.
- Ninguna cifra sin verificar llega a la UI. Si v3 no puede confirmar una respuesta, muestra lo que entendió y las lecturas posibles en un clic.

## Decisiones del usuario (2026-10-29)
Aceptado por el usuario el 2026-10-29 («go ahead with your recommendations»): v3 se construye como producto, no como demo. Resuelve las decisiones abiertas de `docs/design/18-CONSULTA-V3-DESIGN.md` §14.1 con la recomendación del diseño:
- **D-V3-1** translator local: `sonnet` por defecto; P2 mide `haiku`, `sonnet` y `opus` en el hold-out (≥ 3 ejecuciones) y se queda con el más barato que cumpla S-1/S-7.
- **D-V3-2** modelo en Azure: el que ofrezca *structured outputs* estrictos en DataZoneStandard West Europe; se decide antes de M0 y requiere la aprobación del data owner de SPP.
- **D-V3-3** techo de coste: p95 ≤ 0,10 € por pregunta, mediana ≤ 0,03 €.
- **D-V3-4** pasada de redacción LLM: **no** por defecto; las plantillas son el producto.
- **D-V3-5** caché de planes: global por instalación.
- **D-V3-6** qset3: escrito por un agente aislado (2026-10-29, `evals-local/qset3/`); se pedirá además un set escrito por el controller piloto antes de la promoción.
- **D-V3-7** pregunta vaga con lente abierta: resumen de la lente con el supuesto declarado (CL-2).
- **D-V3-8** cartera: lectura del bloque de la lente, con la línea de la otra lectura cuando difieren > 1 % (CL-5), hasta que decida negocio (D6).
- **D-V3-9** fallback: muestra «He entendido» y opciones, sin cifras.
- **D-V3-10** retención de trazas y feedback: como el historial (ADR-0023); en Azure, solo hashes en telemetría.
- **D-V3-11** el documento es `18-CONSULTA-V3-DESIGN.md`.

**Prioridad del usuario (2026-10-30): acertar antes que el coste.** «I'm not worried with cost, I'm more worried with being right». En consecuencia:
- **D-V3-1:** el translator por defecto es el modelo que más acierte en la mitad de diseño, con ≥ 3 ejecuciones (se mide `opus` junto a `sonnet` y `haiku`). El coste no desempata salvo con un empate en acierto.
- **D-V3-3:** el techo de coste deja de ser una restricción. Se vigila y se informa, pero no bloquea.
  - Se permiten llamadas extra que compren acierto: dos traducciones en frío y aceptar solo un plan canónico coincidente (RV-1, plan B), una segunda traducción ante una duda del verificador, y más ejemplos en el prompt.
- **Orden de los arreglos:**
  1. 0 WRONG-VERIFIED.
  2. Menos respuestas verdaderas ocultas (falso rechazo ≤ 5 %).
  3. Acierto en preguntas nuevas.
  4. Latencia.
  5. Coste.

## Medición y puerta de promoción
- **Banco:** `backend/evals/consulta/bank/` con 160–200 casos de las 6 personas, de la reunión y casos adversarios, multiturno incluido.
  - La verdad la calcula un oráculo ejecutando el spec esperado contra el motor; nada se escribe a mano.
  - Calificación: CORRECT, PARTIAL, WRONG, HONEST-NO y **WRONG-VERIFIED** (errónea pero marcada como verificada).
- **Puerta de promoción de v3 a default** (sustituye a la anterior, que se medía sobre un banco que el equipo ya conocía):
  - ≥ 90 % pass en la mitad **hold-out** de qset2 (`split_holdout.txt`);
  - ≥ 90 % pass en un **tercer set nuevo**, escrito por alguien que no haya visto ni el banco ni qset ni qset2;
  - **0 WRONG-VERIFIED** y **0 cifras inventadas**;
  - **≥ 80 % de las conversaciones totalmente correctas**;
  - p95 ≤ 20 s;
  - **KPI de falso rechazo ≤ 5 %** de los turnos con respuesta;
  - el banco y el golden son **solo guardias de regresión**, no la medida de calidad (v2 sacó 92,9 % en el banco y 72 % en lo ciego).
- **Disciplina del hold-out:** quienes construyan v3 (personas y agentes) no leen los ítems del hold-out ni el apéndice de triaje `TRIAGE-appendix-all-turns.md`; trabajan con la mitad de diseño (`split_design.txt`) y con capacidades, no con ids. El hold-out se gasta una vez tras ajustar v3 sobre la mitad de diseño; el tercer set sigue siendo necesario. Antes de sacar conclusiones sobre el estado de conversación, hay que medir con el arnés corregido (`run_qset2.fixed.py`).
- **Regla de mejora continua:** cada fallo real se convierte en un caso del banco y en un ejemplo validado.

## Alternativas
| Opción | Por qué no |
|---|---|
| Seguir parcheando intenciones en v2 | Cada forma nueva de pregunta es código nuevo y no escala a lo que pide el negocio |
| Dejar que el LLM escriba SQL | Rompe la regla de que el LLM no calcula, pierde los guardarraíles semánticos y repite el diseño del agente n8n original |
| Agente libre con herramientas (estilo v1) | Las herramientas no se pueden validar ni explicar, y es menos estable |

## Consecuencias
- **Más fácil:** cubrir preguntas nuevas sin código, explicar qué entendió el sistema (el plan se puede inspeccionar), seguimientos robustos y una marca "Verificada" fiable.
- **Más difícil:** diseñar bien el lenguaje del plan y su validación, mantener el glosario y la biblioteca de ejemplos, y la latencia de los planes de varios pasos (el objetivo es p95 ≤ 20 s).

## Evidencias
- Diseño: `docs/design/18-CONSULTA-V3-DESIGN.md` (2026-10-29). Decisiones abiertas para el usuario en su §14: modelo local y de Azure, techo de coste, si se permite la redacción LLM, quién escribe qset3, política de la pregunta vaga y D6.
- `evals-local/` (solo local, con cifras reales de Book1, nunca a git): `README.md`, `qset2/TRIAGE.md` (triaje del set ciego, secciones 4-6), `bank-baseline/TRIAGE.md`; en `knowledge/reviews/known-issues.md`: g18, g-r4 y g-r5
- `$CLAUDE_JOB_DIR/tmp/consulta-indep/REPORT.md` (test independiente del 2026-10-28)
- ADR-0024 (compilador semántico)
- ADR-0025 (pipeline de Consulta v2)
- `../sources/meetings/2026-10-26-modelo-agentico-comites-product.md`

## Up
- [[00-decisions-MOC]]
