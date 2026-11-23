---
title: 20 — Capa conversacional de Consulta (revisión de arquitectura y plan de arreglo)
status: Draft v1.0 · 2026-11-03 · revisión, sin código
---

# 20 — Capa conversacional: seguimientos, estado y contexto visible

**Decisiones que lo gobiernan:** [ADR-0038](../../knowledge/decisions/adr-0038-consulta-v3-composable-query-plans.md) (QPL, estado y parches; aceptada) y [18-CONSULTA-V3](18-CONSULTA-V3-DESIGN.md) §6 y §8. Tiene en cuenta [ADR-0040](../../knowledge/decisions/adr-0040-semantic-layer-v2.md) y [19-SEMANTIC-LAYER-V2](19-SEMANTIC-LAYER-V2.md) (propuestas): la capa semántica v2 no cambia el estado ni los parches. **Owner:** el equipo del proyecto. **Autor de la revisión:** Paulo (arquitectura).

**Para quién:** los agentes que implementan el plan de §5 en paralelo. Cada paquete de trabajo (WP) dice qué ficheros posee y qué tests lo prueban. Si un WP necesita tocar un fichero que no es suyo, para y lo pide.

**Precondición dura:** hay otra rama abierta que edita los ficheros de estado, resolutor y traductor de v3 (C04, C06 y C20). Los WP que tocan `state/patches.py`, `qpl/patch.py`, `resolve/*`, `translate/*` o `pipeline.py` arrancan **después** de fusionar esa rama en `main` (§5.4).

**Disciplina del hold-out:** este documento solo usa la mitad de diseño de qset2 (`split_design.txt`) y el agregado de qset3 que dio el usuario. No se abrió `TRIAGE-appendix-all-turns.md`, ningún ítem de `split_holdout.txt` ni nada de `evals-local/qset3/`. Ninguna cifra del cierre aparece aquí.

## 0 · Resumen

| Medida | Valor | Fuente |
|---|---|---|
| v3 (traductor Sonnet), qset2 diseño, 3 ejecuciones en frío: preguntas sueltas | 77,6 % | `evals-local/gate/v3-h-sonnet/report.md` |
| … primer turno de conversación | 91,7 % | ídem |
| … turnos de seguimiento | **69,0 %** (20/29) | ídem |
| … conversaciones enteras correctas | **5/12** | ídem (`conversations.full_majority`) |
| v2 sobre qset3 (intacto): conversaciones enteras correctas | 8/30 | agregado del usuario |
| v2 qset3: primer turno que falla | {1: 8, 2: 4, 3: 5, 4: 3, 5: 1, 6: 1} | ídem: 14 de 22 fallos ocurren en un seguimiento y 10 en el turno 3 o después |
| v3 en producción (traza `consulta-v3.jsonl`): `failed` | 4,4 % en el turno 1, 6,1 % en seguimientos | `data/logs/consulta-v3.jsonl` (1.045 trazas) |
| … `clarify` | 4 % en el turno 1, **12 %** en seguimientos | ídem |

**Diagnóstico en una frase.** El modelo de estado de v3 (foco inmutable por turno, parches tipados, pila, `state_json` por turno) es correcto y mejor que el de v2. Los fallos no vienen del modelo, vienen de **cómo se enruta un seguimiento hacia él**:
1. Los reconocedores de primer turno, que no miran el estado, se adelantan al reconocedor de seguimientos (RC-1).
2. Los ayudantes no entienden un foco `comparar` ni un foco meta (RC-2).
3. Tres parches dejan huecos incoherentes (RC-3).
4. El traductor recibe muy poco contexto conversacional (RC-4).
5. Ninguna comprobación detecta un arrastre equivocado que pasa como «Verificada» (RC-5).

**Qué hay que arreglar primero (P0, §5):**
- el orden y la conciencia de estado del enrutado determinista (WP-A);
- la coherencia de los parches (WP-B);
- el contexto del traductor y los ejemplos de seguimiento (WP-C);
- dos comprobaciones nuevas de fidelidad conversacional (WP-D).

La línea de contexto visible en la UI (WP-F) es P1, pero es barata y es la que deja al usuario detectar un arrastre equivocado.

## 1 · Taxonomía de seguimientos

**Leyenda.**
- Estado: ✅ soportado · 🟡 parcial · ❌ falta · 🐞 con bug.
- Prefijos de ruta: v3 = `backend/app/agents/consulta/v4/`, v2 = `backend/app/agents/consulta/v2/`.
- «Reconocedor» = `state/patches.py::_RECOGNISERS` (v3:856), que se ejecuta desde `recognize_followup` (v3 `state/patches.py:863`). Solo entra con foco de datos, como mucho `MAX_TOKENS` tokens (`patches.py:72`) y sin menciones de tipo no-parche (`_NOT_PATCH_TYPES`, `:79`). Si dos reconocedores aciertan, devuelve None y la pregunta va al LLM.
- v2: el enrutado es `followup.py::resolve_follow_up` (F:951) y el plan previo sale de `history[-1]` (`prev_plan_of`, F:133-142). Si no hay plan, `recover` re-planifica la pregunta anterior con el LLM, sin guarda (`pipeline.py:358-362`).

| # | Tipo | Frase típica | v3: representación | v3: estado y evidencia | v2: tratamiento | v2 |
|---|---|---|---|---|---|---|
| T1 | Cambio de hermano (entidad) | «¿y en Portugal?», «¿y JMP?» | `swap(new=mX)` · `_r_swap` (`patches.py:418`) | ✅ Sustituye un átomo y conserva los demás. 🟡 Con cambio de eje a la vez («y por cuenta en Portugal») va al LLM, que no tiene ejemplo | `_swap` / `_sibling_swap` (F:177-209). `_swap` reemplaza el perímetro entero | 🟡 (ISSUE-034 y 035 resueltos) |
| T2 | Cambio de métrica | «¿y el B2B?», «y en margen?» | `replace_measure` / `set_measures` · `_r_metric` (`patches.py:787`) | 🐞 `set_measures` y `replace_measure` no re-apuntan `order.by` ni `condition` (`qpl/patch.py:466-469`): el ranking sigue ordenado por la medida vieja (C06). `_r_metric` se niega con `sides` (`:802`), así que tras un `comparar` decide el LLM | `_metric_swap` (F:736-777), con un mapeo implícito a B/(W) Plan | 🟡 |
| T3 | Cambio de base o forma | «¿y vs plan?», «en %», «cumplimiento» | `set_vs` · `_r_vs` (`:513`), `_r_form` (`:527`) | ✅ | Solo LFY: `_lfy` (F:522-566), que pierde `period` y `condition` | 🟡 |
| T4 | Bajar de nivel | «¿y por cliente?», «qué clientes lo explican» | `set_group_by` + `set_output(ranking)` · `_r_regroup` (`:460`), `_r_subject_drill` (`:487`) | ✅ Nunca toma una fila como perímetro. 🟡 El eje por defecto de un superlativo (regla 17 de `translate/prompt.py`) es Sub-CG aunque el foco ya esté por debajo de Sub-CG (C04#1) | `_drill` (F:257-303), `_regroup` (F:689-712) | 🟡 |
| T5 | Subir de nivel | «¿y en total?», «¿y en todo SPP?» | `set_perimeter` existe en el esquema | ❌ Ningún reconocedor, ningún ejemplo | Ninguno | ❌ |
| T6 | Operar sobre la lista mostrada | «solo los negativos», «los 3 mayores de esos», «el segundo», «suma?», «dame solo el top 3» | `add_condition`, `set_order`, `focus(ResultRef)` y `PRef` · `_r_sign` (`:552`), `_r_topn` (`:586`), `_r_ordinal` (`:656`), `_r_named` (`:694`), `_r_order_them` (`:635`) | 🐞 «top N» suelto lo captura antes `recognize_superlative` y pregunta la métrica (C19). `_r_topn` exige «de esos». «suma?» (agregar las filas mostradas) no tiene reconocedor, aunque `PRef(select=all)` lo representa (C20) | `_of_those`, `_sign_filter`, `_order_them`, `_ordinal` (F:428-631) | 🟡 |
| T7 | Pronombre o elipsis | «qué alertas tiene», «alertas de cada uno» | `_FOCUS_REF` (`resolve/recognizers.py:240`) → `slot="focus"` (`:336-338`) | 🐞 «cada uno», «ambos», «los dos» no están en `_FOCUS_REF`. Con un foco `comparar`, `_focus_perimeter` (`pipeline.py:1476`) devuelve `all`: los lados viven en `sides` (C24) | `_scope_follow_up` (F:851-864) | 🟡 |
| T8 | Comparar con la respuesta anterior | «compáralo con LS», «¿cuál de los dos va peor?» | `set_output(comparar)` · `_r_compare_with` (`:811`), `_r_which_of_two` (`:831`) | ✅ | `_compare_with` (F:659-686) | 🟡 |
| T9 | Exclusión | «sin pequeñas cuentas», «sin Portugal» | `exclude` · `_r_exclude` (`:713`): solo pequeñas cuentas y Not Assigned | 🟡 «sin <entidad>» va al LLM | `_small_accounts` (F:318-356). `entity_reasons` (S:983) solo verifica | 🟡 |
| T10 | Cambio de formato | «en meses», «en tabla», «en español» | `_r_months` (`:769`), `_r_form` | 🟡 Una petición de idioma o formato sin datos («en español pls») no se elimina como ruido. Mezclada con un parche, rompe el reconocedor (C19) | `_months` (F:634-656) | 🟡 |
| T11 | Por qué | «¿por qué?», «el que gana, ¿por qué?» | `set_output(puente|drivers)` (+ `set_vs(plan)` con supuesto) · `_r_why` (`:724`) | 🐞 `RX_WHY` está anclado al inicio (`:203`), así que un referente delante («el que gana, …») no casa. `comparar` queda excluido (`:733`). No hay forma QPL de «el lado ganador de un comparar» (C08) | `_why` (F:715-733) | 🟡 |
| T12 | Corrección | «no, quería Sales», «me refería a Mid Market» | `replace_measure(old=…)` / `swap(reading=…)` · `_r_correction` (`:389`). `is_correction` (`state/model.py:316`) sustituye el foco y no apila | ✅ en código. Sin caso de evaluación que lo pruebe | Ninguno | ❌ |
| T13 | Cambio de tema | pregunta completa nueva | Una `Query` de datos empuja el foco a la pila (`state/model.py:235`) | 🟡 Nada comprueba si una `Query` emitida con foco vigente soltó un perímetro heredado a propósito o por error. VC-10 solo mira parches | El planner recibe siempre la historia. `perimeter_reasons` ve un filtro viejo como «explicado» (S:886-904) | 🟡 |
| T14 | Responder a una aclaración | «la segunda», clic en una opción | `pending` + `match_pending` (`state/model.py:330`), CL-8 (`pipeline.py:502`) | ✅ Riesgo: tras un `failed`, `pending=fallback` (`pipeline.py:1274-1283`) puede casar texto libre del turno siguiente | Ninguno: la aclaración no guarda plan y `recover` re-planifica | ❌ |
| T15 | Seguimiento tras un honest-no o un meta | «¿y el B2B?» tras «¿qué alertas?» | `after_meta` no desplaza el foco de datos (`state/model.py:252`) | ✅ | `_back_to_topic` (F:929) solo con «volviendo a…» | 🟡 |
| T16 | Seguimiento **de** un meta | «y lo del cluster al 98?» tras «¿cuadra con el PRD?» | Ninguna: los parches solo se aplican al foco de datos (`focus_for`), y `meta_focus` no llega al prompt (`pipeline.py:620-630`) | ❌ (C12) | Ninguno | ❌ |
| T17 | Arrastre largo (turnos 4-6) | cuarta pregunta, aún en el perímetro del turno 1 | Pila ≤ 8, `readings` fusionadas, `base_assumptions` (`state/model.py:266-313`) | 🟡 Bien en estructura. Sin caso de diseño de más de 4 turnos. Los supuestos se repiten mientras haya parches, pero una `Query` los resetea | Un salto cada vez (`history[-1]`) | 🟡 (10 de 22 fallos de qset3 en el turno 3 o después) |

**Lectura de la tabla:**
- v3 tiene una operación para casi todo (§6.3 de 18). Lo que falta es: subir de nivel, agregar la lista, seguimiento de un meta, «por qué» sobre un `comparar` y la detección de cambio de tema.
- Lo que falla en la práctica es el **enrutado**. Los casos se pierden antes de llegar al reconocedor (RC-1), o llegan con una forma de foco que el reconocedor no entiende (RC-2).

## 2 · Causas raíz de las conversaciones que fallan

Evidencia: `runs/qset2-design/run{1,2,3}.jsonl` (plan, `state_json` y respuesta) y `traces.jsonl` (`path`, `qv_errors`, veredicto). Los tres runs dan el mismo comportamiento salvo donde se indica.

### 2.1 Casos en profundidad

**C08 · «compara LS y CGS en revenue» → «y en margen?» → «el que gana, por que?»** (falla T2 en los 3 runs, `failed`)
- T0 y T1 están bien. T1 es un parche del LLM (`replace_measure`/`set_measures`), porque `_r_metric` se niega con `sides` (`patches.py:802`).
- T2 va a `path=llm` y el traductor devuelve un plan no válido: QV-01 (esquema) en r1 y r3, QV-18 (`select=named` sin `mention`) en r2. La reparación tampoco lo arregla y queda el fallback «no he podido convertirla».
- Causas:
  - (a) `RX_WHY` está anclado en `^` y la frase empieza por el referente: el reconocedor no la ve (RC-6).
  - (b) `_r_why` excluye `comparar` (`:733`) (RC-2).
  - (c) QPL no tiene forma de decir «el lado ganador de este `comparar`». `ResultRef.select ∈ {best, worst}` está pensado para filas de un ranking, y el traductor no tiene ningún ejemplo (RC-4).
  - (d) El margen no lleva `vs`, así que «por qué» exige un supuesto (`set_vs(plan)`) que el LLM no sabe que debe emitir.
- Respuesta esperada: «gana CGS; así se reparte la diferencia» o los drivers del ganador frente a plan, sin inventar causa. Hace falta una decisión de producto (§6, D-1).

**C12 · «revenue total» → «de donde sale» → «cuadra con el PRD?» → «y lo del cluster al 98?»** (falla T3: `failed` en r1 y r2, `clarify` irrelevante en r3)
- T1 y T2 son meta (`provenance`, `reconciliation`) y mueven `meta_focus`. El foco de datos sigue siendo «Revenue total».
- T3 no la toma `recognize_meta`: no hay señal léxica de cuadre en la frase. Va al LLM, y el resumen de estado que recibe dice solo `Foco: Revenue de todo el cierre` (`pipeline.py:620-630`): el cuadre que el usuario acaba de ver no aparece.
- El LLM intenta un parche sobre un foco que no es el de la pregunta y produce QV-01 dos veces. En r3 sale una aclaración de «comparación» sin sentido.
- Causas:
  - (a) no existe un seguimiento de un meta (T16): ni operación de parche sobre `meta_focus` ni reconocedor «y lo de <hoja>»;
  - (b) `meta_focus` es invisible para el traductor (RC-4).
- Lo correcto: `meta(source=reconciliation, sheet=Cluster)`, la misma salida que T2 filtrada a la hoja que nombra.

**C19 · «show me revenue vs plan por sub-cg» → «only the negatives» → «en español pls, y dame solo el top 3»** (falla T2: `clarify` en los 3 runs, `path=recognizer`)
- T1 es correcto: `_r_sign` reconoce «only the negatives», porque `RX_SIGN` ya acepta inglés.
- T2 la captura `recognize_superlative` (`resolve/recognizers.py:440`), que es CL-3 de primer turno: «top» sin medida en la pregunta → «¿por qué métrica quieres ordenarlos?».
- Ese reconocedor no mira el foco, que ya tiene medida, orden y condición. Se ejecuta en `_direct` **antes** que `recognize_followup` (`pipeline.py:474-488` frente a `:523-536`).
- Aunque llegara al reconocedor de seguimiento, `_r_topn` exige «de esos» (`RX_OF_THOSE`), y «en español pls» no se elimina como ruido.
- Causas: RC-1 (precedencia) + RC-6 (ruido, regex estrecha).
- Lo correcto: `set_order(limit=3)`, conservando la condición y el orden `asc`.

**C24 · «top clients vs mid market, revenue» → «cual tiene mas missing rev» → «y alertas de cada uno»** (falla T2: `verified` con el perímetro equivocado en los 3 runs, `path=recognizer`)
- T1 es correcto: un parche `replace_measure` sobre el `comparar`.
- T2 la toma `recognize_meta` (alertas). «cada uno» no está en `_FOCUS_REF` (`recognizers.py:240`), así que `slot=None` y el perímetro es `all`. Resultado: las alertas de **todo el cierre**, verificadas.
- Aunque `slot` fuera `focus`, `_focus_perimeter` (`pipeline.py:1476-1478`) devolvería `shown_step(...).perimeter`, que en un `comparar` es `all`, porque los lados están en `sides`.
- Además, «de cada uno» pide alertas **por lado**, y un paso meta tiene un solo perímetro: hacen falta dos pasos o un `comparar` de alertas.
- Ninguna comprobación lo detecta: VC-03 y VC-04 miran menciones de la pregunta (no hay ninguna) y VC-10 solo mira parches.
- Causas: RC-1 + RC-2 + RC-5. Es el caso más peligroso de los cuatro: un arrastre perdido que se presenta como «Verificada».

### 2.2 Casos que arregla otra rama (diagnóstico breve)
- **C04#1 · «quien tira mas para abajo?»** (foco: Pharma frente a plan; WRONG-VERIFIED)
  - El LLM aplica la regla 17 (superlativo sin eje → Sub-CG) y agrupa por Sub-CG **dentro** de un cluster. El usuario pedía los clientes.
  - Clase: eje por defecto ciego al nivel del foco (RC-4), sin comprobación (RC-5).
- **C04#2 · «y en sales?»**
  - `set_measures` conserva el ranking por Sub-CG del turno anterior, y la nota esperada es el total de Pharma.
  - Es ambiguo («quién» frente al total). Mientras no haya una política, debería declarar el supuesto.
  - Clase: RC-3 + falta de supuesto declarado.
- **C06#2 · «y missing rev?»** (foco: ranking de clientes por Revenue frente a plan; WRONG-VERIFIED)
  - `set_measures(Missing Revenues)` deja `order.by = Revenue vs plan`. La respuesta dice «los 5 clientes con menor Revenue vs plan» y muestra Missing Rev de clientes con cero.
  - Clase: RC-3 (`qpl/patch.py:466-469`). VC-10 lo deja pasar porque `order` no cambió, que es justo el problema.
  - Producción v2 tiene el mismo síntoma: «y missing rev?» oculto dos veces, «ranking muestra 5 filas a cero» (§3.5).
- **C20#2 · «cuantos clientes con missing rev >100» → «cuales?» → «suma?»** (WRONG-VERIFIED)
  - `path=recognizer`: la pregunta vaga con foco termina en el resumen del cierre (`overview_query`), con un supuesto.
  - Lo correcto: un `valor` sobre `PRef(turn=-1, select=all)`, es decir, las filas mostradas.
  - Clase: RC-1 (las políticas de pregunta vaga se aplican antes que el seguimiento) + T6 sin agregado de lista.

### 2.3 Clases de causa raíz

| Clase | Qué pasa | Casos | Dónde |
|---|---|---|---|
| **RC-1 · Precedencia ciega al estado** | Los reconocedores de primer turno y las políticas de pregunta vaga (superlativo CL-3, meta, CL-8, overview) corren antes que `recognize_followup` y no consultan el foco | C19, C24, C20 | `pipeline.py::_direct` (465-537); `resolve/recognizers.py::recognize_superlative` (440), `recognize_meta` (277-343) |
| **RC-2 · Formas de foco que los ayudantes no entienden** | Un `comparar` guarda los perímetros en `sides` y tiene `perimeter=all`. Un foco meta no admite parches | C08, C24, C12 | `pipeline.py::_focus_perimeter` (1476); `patches.py:733`, `:802`; `state/model.py::focus_for` |
| **RC-3 · Parches que dejan huecos incoherentes** | Cambiar la medida no re-apunta `order.by` ni `condition`. No hay operación para agregar la lista, subir de nivel o parchear un meta | C06, C04#2, C20, C12 | `qpl/patch.py::_apply_op` (463-), `_replace_measure` |
| **RC-4 · Traductor con poco contexto conversacional** | El resumen de estado es solo `describe(focus)` + 10 filas: sin `meta_focus`, sin supuestos vigentes, sin número de turno y sin decir que los lados son el sujeto. Hay 6 ejemplos de parche de 50, y la recuperación (BM25 sobre la forma deslexicalizada) ignora el estado. Las reglas tienen una sola línea sobre parches (regla 5) | C08, C12, C04#1 | `pipeline.py::_prompt` (620-630); `translate/prompt.py` (`RULES`); `translate/examples.py::retrieve` (103); `config/consulta_v3/examples/*.yaml` |
| **RC-5 · Sin fidelidad conversacional en el verificador** | VC-10 solo comprueba que un hueco **no tocado** se conserve. No comprueba que los huecos tocados sean coherentes y se salta los parches con `focus`. Una `Query` emitida con foco vigente no se compara con el foco. Un meta sobre `all` tras un foco con perímetro tampoco | C04, C06, C20, C24 (4 de los 5 seguimientos «Verificada» incorrectos) | `verify/checks.py::vc10` (805-833) |
| **RC-6 · Reconocedores frágiles** | Regex ancladas (`^por qué`), referente delante del verbo, ruido de idioma o formato, tope de tokens | C08, C19 | `state/patches.py` (`RX_*`, `MAX_TOKENS`); `ingress/normalize.py` |

**Lo que no es causa raíz:** el modelo de estado y su persistencia (§3). No hay pérdida de estado entre turnos en ninguna de las conversaciones analizadas: en todos los fallos, `state_json` del turno anterior llevaba el foco correcto.

## 3 · Modelo de estado

### 3.1 Qué se arrastra hoy (`state/model.py`)

| Campo | Contenido | Comentario |
|---|---|---|
| `focus` | `Focus{turn_seq, query (ligada y canónica), kind="data", readings}` | La «pregunta vigente». Con él se arrastran el perímetro, las medidas, el eje, la condición, el orden y la materialidad |
| `stack` | ≤ 8 focos de datos anteriores | «Volviendo a lo de antes» (`pop`) |
| `meta_focus` | último meta, definición o sin-fuente | **No se usa** como base de un parche ni en el prompt (RC-2, RC-4) |
| `results` | ≤ 8 `ShownResult{rows (≤50 claves mostradas), group_dims, perimeter, measures, load_id}` | Sostiene ordinales, «ese» y `PRef` |
| `pending` | aclaración abierta con las opciones como planes | Un clic es esa consulta, sin LLM |
| `assumptions` | supuestos vigentes | Se repiten mientras haya parches (`base_assumptions`). Una `Query` nueva los borra |
| `lens_context` | lente del portal | |
| `load_id` | carga | Si cambia, `LC.rebase` re-ejecuta el foco sobre la carga nueva (`state/load_change.py:49`) |

### 3.2 Qué falta
- **Entidades nombradas por turno**: los últimos N átomos de perímetro con el turno en que se nombraron. Hoy `entities()` (`state/model.py:203`) las deriva del foco y de la pila. Basta con exponerlas en el resumen del traductor (WP-C). No hace falta un campo nuevo.
- **Sujeto de un `comparar`**: `_focus_perimeter` debe devolver los lados (`PUnion(sides)` para una lista, o los dos lados por separado para «de cada uno»). Es una función, no un campo (WP-A).
- **`meta_focus` como base de parche** para el seguimiento de un meta (T16). Opción mínima (P0): un reconocedor determinista «y lo de <hoja/regla>» que re-emite el meta con `sheet` o `rule` (WP-A). Opción completa (P1): `Patch.target ∈ {data, meta}` y una operación `set_meta` (WP-B, cambio de esquema → `turnplan.schema.json` + test de deriva).
- **Marca de tema**: `Focus.topic_seq`, que se incrementa con cada `Query` y se conserva en los parches. Permite decir en la UI «contexto de la pregunta 2» y que la fidelidad (VC-15) distinga entre continuar y empezar de nuevo (P1).

### 3.3 Cuándo se suelta el estado
- **Cambio de tema explícito** («otra cosa», «olvida lo anterior», «empecemos de cero», o el control de la UI de §4.3): estado nuevo, conservando `lens_context`. Hoy no existe (P1, WP-A + WP-F).
- **Cambio de tema implícito**: una `Query` completa emitida con foco vigente. Se acepta, pero se **declara** cuando suelta átomos del perímetro del foco (VC-15, §3.4). No se rechaza: una pregunta nueva legítima no puede salir como `failed`.
- **Turno fallido, rechazado o no disponible**: `after_refusal` (`state/model.py:262`) conserva el foco anterior. Es correcto: el plan rechazado no se adopta (`pipeline.py:1270-1283`).
  - **Riesgo:** `pending=fallback` queda abierto y `match_pending` puede casar el texto libre del turno siguiente.
  - **Regla nueva:** un `pending` con `slot=fallback` solo acepta un clic (`context.choice`), nunca texto (WP-A).
- **Cambio de motor** (v2 ↔ v3 a mitad de conversación):
  - El router carga el último `state_json` con `engine='v3'` (`consulta/store.py:490-500`) sin mirar si el último turno es de v2 (`api/routers/consulta.py:248-254`). Se carga un estado **rancio**.
  - `state/from_v2.py`, prometido en 18 §6.5, no existe.
  - Regla nueva (P1, WP-E): si el último turno respondido no es v3, estado nuevo con la nota «Empiezo sin el contexto de la respuesta anterior (otro motor)». Se borra `from_v2` del diseño (§6, D-4).

### 3.4 Cómo se verifica

| Comprobación | v3 hoy | v2 hoy | Propuesta |
|---|---|---|---|
| Hueco no tocado se conserva | VC-10 (`verify/checks.py:805`), solo en parches y sin parches `focus` | — | Igual, y con `focus`: el resto de huecos también se conserva |
| Hueco tocado es coherente | — | — | **VC-10b** (P0, WP-D): `order.by` y `condition.measure` existen entre las medidas del paso o comparten clave con la principal. Si no, es una falta de plan → reintento (18 §8.4). La reparación determinista va en WP-B |
| Una `Query` con foco vigente suelta contexto | — | `perimeter_reasons` / `entity_reasons` (S:907, S:983), solo para filtros sin origen | **VC-15** (P0, WP-D, anota): si hay foco de datos, la salida es de datos o un meta con perímetro, la pregunta no nombra perímetro y el plan ejecutado tiene `perimeter=all` mientras el foco tenía átomos, el resultado es `outcome=verified_with_assumption` con la nota «Pregunta sin perímetro: respondo sobre todo el cierre, no sobre <perímetro del foco>». Si la pregunta tiene una señal de referencia (`su`, `sus`, `de cada uno`, `ese`, `ambos`), es una falta de plan |
| Un seguimiento que nombra una métrica pierde lo que la respuesta anterior tenía (K50, K60, K67, K71) | `followups` (semcheck ~:556: restricción perdida o métrica pedida ausente) | solo se vigilaba el perímetro entero (VC-15) | **VC-16** (trait 2, `verify/conversation.py`, dura, reintento): si la pregunta es un seguimiento y nombra UNA métrica, (a) esa métrica está en la respuesta (`follow_up_metric_missing`); (b) la base del `vs` y su forma se conservan salvo que la pregunta nombre otra (`follow_up_vs_dropped` / `follow_up_vs_changed` / `follow_up_form_dropped`); (c) ningún átomo del perímetro anterior se pierde sin palabra que lo pida (`follow_up_perimeter_dropped`; el perímetro entero sigue siendo de VC-15). Una medida que el catálogo no compara con esa base se muestra sin ella y la respuesta lo dice (**anota** `follow_up_vs_unavailable`: «Current FY Backlog no se compara con el plan…»), nunca en silencio |
| Cambio de métrica silencioso | — (VC-03 mira las menciones) | `followup_reasons` (c) (S:594-600) | Lo cubre VC-03 en v3, porque la medida tiene que salir de una mención o del foco. No hace falta nada nuevo |
| Desglose pedido y no hecho | VC-03 (señales de salida) | `followup_reasons` (d) (S:601-605) | Igual |
| Hermano soltado | VC-10 | `_sibling_drop_reasons` (S:614-633) | Igual |

**Principio** (heredado de 18 §8.1): una comprobación de fidelidad **rechaza** solo lo que es estructuralmente incoherente: un hueco tocado que no tiene sentido, o un pronombre sin referente aplicado. **Anota** lo que puede ser legítimo: un cambio de tema implícito. Así el KPI de falso rechazo no sube.

### 3.5 Persistencia, repetición y ediciones
- **Por turno y repetible:**
  - Cada turno v3 guarda `state_json` (el estado **después** del turno), `plan_json`, `outcome`, `trace_id` y `view_json` (`consulta/store.py:55-93`).
  - El turno siguiente deserializa y re-basa: el estado se repite, no se reconstruye desde el texto.
  - Un estado corrupto o de otra versión → estado nuevo, con `trace.state_reset` y una nota (`pipeline.py:397-406`).
  - Un fallo de motor (503) no guarda estado (`fail_turn`). El turno siguiente hereda el último bueno.
- **Ediciones y borrados:** hoy no hay edición, borrado ni regeneración de un turno: solo de la conversación entera (`api/routers/consulta.py:136-200`). El modelo es robusto por construcción: los turnos solo se añaden.
  - «Reformular» copia la pregunta al compositor y crea un turno **nuevo** que hereda el estado ya avanzado (`AskPage.tsx:240-244`). No rebobina.
  - Si un día se añade «editar el turno N» o «regenerar», el diseño ya lo permite: cargar `state_json` del turno N−1 y marcar como `superseded` los turnos ≥ N. Nunca re-planificar desde el texto. Es P2 y lo decide el usuario (§6, D-3).
- **Brecha de observabilidad:** `consulta.jsonl` (`_log_unverified`, `consulta/runner.py:76-90`) no tiene número de turno, conversación ni pregunta anterior. `consulta-v3.jsonl` tiene `turn_seq`, pero `conversation_id` y `question_text` siempre llegan nulos. Sin eso, los fallos de seguimiento en producción no se pueden reconstruir (P1, WP-E).
- **Producción v2** (`unverified_hidden`, 2026-10-26 → 11-03):
  - 316 eventos. 171 son fixtures de test (`reasons=["x"]`, sin `question_id`), así que quedan 145 reales.
  - Unos 17 tienen forma de seguimiento. Solo 3 los marca `followup_reasons` («el seguimiento cambia de métrica»).
  - Ejemplos: «¿y frente al año pasado?» (métrica de la familia CCI% en lugar de Revenue), «y missing rev?» ×2 (ranking con 5 filas a cero: el mismo patrón que C06 en v3), «ahora en tabla» ×2 (tabla con N de M grupos), «¿y sin contar pequeñas cuentas?», «y vs plan?» y «y en k$?» (cambio de métrica), «y el peor?».
  - El caso de ISSUE-034 («¿y en Portugal?» → «y por cuenta en Portugal?») está resuelto en v2. En v3 es T1+T4 combinado y va al LLM sin ejemplo (WP-C).

## 4 · Contrato de visibilidad del contexto (UI)

**Hoy:**
- El perímetro heredado solo se ve dentro de «He entendido…», un `<details>` plegado (`AskPage.tsx:56-68`, `:82`).
- Los supuestos solo se muestran con `outcome=verified_with_assumption` (`:84-90`).
- No hay control para ver, corregir o soltar el contexto: no aparece «heredad» ni «empezar de cero». Solo existe «Nueva conversación» (`ConversationsPanel.tsx:110`).
- v1 y v2 no muestran nada de esto.

### 4.1 Qué debe decir toda respuesta de seguimiento (v3)
Una línea **siempre visible**, encima de la cifra, en cuanto `turn_seq > 1` y el plan ejecutado hereda algo del foco (parche, o `Query` con átomos del foco):
- **«Contexto heredado: <describe(perímetro)> · <medida principal> · <eje> (de tu pregunta N)»**, con los huecos que el turno **no** tocó.
  - Ejemplo de redacción (sin datos): «Contexto heredado: Cluster = Pharma · Revenue frente a plan (de tu pregunta 1)».
  - Para un `comparar`: «Contexto heredado: Top Client frente a Mid Market (cada lado por separado)».
- **«He cambiado: <hueco> → <valor>»** con lo que tocó el parche. Ejemplos: «He cambiado: medida Revenue → Missing Rev; orden por Missing Rev».
  - Se deriva de `patch.ops` y de `describe`, sin LLM.
  - Hace visible C06 en un segundo: «orden por Revenue vs plan» no cuadraría con lo pedido.
- **«Contexto soltado: …»** cuando VC-15 anota. Ejemplo: «Pregunta sin perímetro: respondo sobre todo el cierre, no sobre Top Client frente a Mid Market». Así C24 deja de ser una respuesta «Verificada» silenciosa.
- **Supuestos** («Asumo la comparación frente al plan.»): visibles en todos los turnos en que siguen vigentes, no solo en el primero.

Contrato de datos:
- El backend añade `view.context = {inherited: [..], changed: [..], dropped: [..], from_turn: N}`.
- El frontend lo pinta con su componente. El texto va también en `answer_md` (pie de perímetro ampliado) para v1/v2, para el export y para las herramientas MCP.
- VC-01 y VC-09 ya cubren que no haya cifras nuevas ni etiquetas internas en esas líneas.

### 4.2 Corrección
- Cada línea de «Contexto heredado» lleva un **«×»** por hueco: «quitar Pharma», «sin el eje».
  - Un clic envía `context.patch = {op: set_perimeter|set_group_by, …}` como un parche determinista, sin LLM. Es el mismo canal que `context.choice`.
- Las correcciones en texto («no, me refería a Mid Market») siguen por `_r_correction` y **sustituyen** el foco: no lo apilan (ya implementado).

### 4.3 Reinicio
- Un control **«Empezar de cero aquí»** junto a la línea de contexto envía `context.reset=true`. El turno se responde con estado nuevo, se conserva `lens_context` y la respuesta dice «Sin contexto anterior».
- Las frases de reinicio (§3.3) hacen lo mismo de forma determinista.
- «Nueva conversación» se queda como está.

## 5 · Plan de arreglo priorizado

Convenciones de todos los WP:
- **Prove-It:** el test se ve fallar en `main` antes del arreglo.
- `make verify` en verde.
- Cada conversación de §2 (C04, C06, C08, C12, C19, C20, C24) tiene un test de pipeline determinista (sin LLM cuando la ruta es el reconocedor; con el traductor *replay* cuando es el LLM), en el fichero del WP que la arregla.
- Puerta final: qset2 **diseño**, 3 ejecuciones en frío. Objetivos: seguimientos ≥ 85 %, conversaciones ≥ 9/12 y **0 WRONG-VERIFIED en turnos de seguimiento**.
- El hold-out solo lo ejecuta el coordinador, y una vez.

### 5.1 P0 (antes de cualquier ampliación del producto)

| WP | Qué | Ficheros (posesión exclusiva) | Tests (Prove-It) | Esfuerzo |
|---|---|---|---|---|
| **WP-A · Enrutado consciente del estado** | (1) En `_direct`, con foco de datos, `recognize_followup` va **antes** que `recognize_superlative` y las políticas de pregunta vaga (CL-8, overview). Un reconocedor de primer turno solo gana si el de seguimiento devuelve None **y** la pregunta trae perímetro o medida propios. (2) `recognize_superlative` no pregunta la métrica cuando el foco tiene medida principal (C19). (3) `_FOCUS_REF` + «cada uno», «de cada», «ambos», «los dos», «de ellos» (C24). (4) `_focus_perimeter` entiende `comparar`: «de cada uno» → un paso meta por lado, y si no, `PUnion(sides)` (C24). (5) Reconocedor meta «y lo de <hoja/regla>» con `meta_focus` vigente (C12, opción mínima). (6) `pending.slot=fallback` solo acepta un clic. (7) Frases de reinicio explícito → estado nuevo | `v3/pipeline.py` (solo `_direct`, `_bind_recognition`, `_focus_perimeter`, y conectar `_prompt` a la función de WP-C); `v3/resolve/recognizers.py`; `v3/state/model.py` (`match_pending`) | `tests/consulta/v4/state/test_followup_routing.py`: C19#2 → `set_order(limit=3)`; C24#2 → alertas por lado; C12#3 → `meta(reconciliation, sheet=Cluster)`; C20#2 deja de ir a overview; texto libre no casa `fallback` | M (2-3 días) |
| **WP-B · Semántica de parches coherente** | (1) `set_measures` / `replace_measure` re-apuntan `order.by` y `condition.measure` a la nueva medida principal **si** apuntaban a la vieja (misma forma `vs` si la admite) (C06). (2) `_r_topn`: «(solo) (el) top N» / «los N primeros» sobre un listado conserva la dirección y la condición (C19). (3) `_r_why`: acepta un referente antes del verbo (`RX_WHY` sin `^` estricto, con tope de tokens) y foco `comparar` según D-1 (C08). (4) `_r_sum`: «suma?», «total de esos», «cuánto suman» → `valor` sobre `PRef(turn=-1, select=all)` (C20). (5) Ruido de idioma y formato («en español», «pls», «en tabla») se ignora en `norm()` de patches | `v3/qpl/patch.py`; `v3/state/patches.py` | `tests/consulta/v4/state/test_patch_semantics.py` (unitarios por operación, con `_STEP_SLOTS` como oráculo) + C06#2 y C08#2 en pipeline | M (2-3 días) |
| **WP-C · Contexto del traductor para seguimientos** | (1) `render_state_summary(state, cat) -> str` en `translate/prompt.py`: foco (describe), **sujeto** (lados de un `comparar`), `meta_focus` (describe), últimas entidades por turno, supuestos vigentes, `turn_seq` y las filas mostradas. (2) Tabla §6.3 de 18 resumida como reglas de parche en `RULES` (por qué sobre `comparar`, eje por defecto = el nivel inmediatamente inferior al perímetro del foco, «cada uno» = por lado). (3) ≥ 1 ejemplo de parche por tipo T1-T16 en `config/consulta_v3/examples/design.yaml`, comprobados con `check_library` (contaminación frente al hold-out). (4) `retrieve` añade un bonus a los ejemplos de parche cuando hay foco. Se sube `PROMPT_VERSION` | `v3/translate/prompt.py`; `v3/translate/examples.py`; `backend/config/consulta_v3/examples/*.yaml` | `tests/consulta/v4/translate/test_state_summary.py` (bytes deterministas DT-3, saneado L1, `meta_focus` y lados presentes); `test_examples_coverage.py` (un ejemplo por tipo; ninguno demasiado cercano al hold-out) | M (2 días) |
| **WP-D · Fidelidad conversacional en el verificador** | (1) **VC-10b**: los huecos tocados son coherentes (`order.by` / `condition` en las medidas del paso); se aplica también a parches con `focus`. (2) **VC-15** (§3.4): `Query` o meta con foco vigente que suelta el perímetro del foco → anota; con señal de referencia → falta de plan → reintento. (3) Los dos códigos se añaden al motivo legible del fallback (18 §8.6) | `v3/verify/checks.py`; `v3/verify/verdict.py`; `v3/verify/_contract.py` | `tests/consulta/v4/verify/test_vc_followup.py`: el plan de C06#2 falla VC-10b; el de C24#2 da `verified_with_assumption` con la nota; el de C20#2 falla VC-15 («suma» es referencia); el conjunto «verdadero pero raro» sigue `verified` | S-M (1-2 días) |

### 5.2 P1

| WP | Qué | Ficheros | Tests | Esfuerzo |
|---|---|---|---|---|
| **WP-E · Fontanería del estado y observabilidad** | Estado nuevo con nota si el último turno respondido no es v3 (no se implementa `from_v2`). `context.reset` y `context.patch` en `/api/ask`. `conversation_id`, `turn_seq` y el hash de la pregunta anterior en `consulta-v3.jsonl`, y `turn_seq` en `consulta.jsonl` (`_log_unverified`). Se filtran los eventos de fixtures (`reasons=["x"]`) | `backend/app/api/routers/consulta.py`; `backend/app/consulta/store.py`; `backend/app/consulta/runner.py`; `v3/trace.py` | `tests/consulta/v4/test_plumbing_state.py`: un turno v2 intermedio → estado nuevo y nota; `reset` → estado nuevo con la lente; la traza lleva `conversation_id` | S (1 día) |
| **WP-F · Contexto visible en la UI** | §4.1-4.3: `view.context` (heredado, cambiado, soltado) construido en `answer/render.py` desde `patch.ops` + `describe`; línea siempre visible; «×» por hueco; «Empezar de cero aquí» | `v3/answer/render.py`; `v3/qpl/describe.py` (solo funciones nuevas); `frontend/src/components/pages/AskPage.tsx`; `frontend/src/components/consulta/*` (componente nuevo `InheritedContext.tsx`); `frontend/src/lib/api.ts` (tipos) | `tests/consulta/v4/answer/test_view_context.py`; test de componente (vitest) | M (2 días) |
| **WP-G · Banco de conversaciones de diseño** | `tests/consulta/v4/fixtures/conversations_design.yaml`: 3-6 turnos por tipo T1-T17, con etiquetas inventadas o la carga sintética, que se ejecutan por la ruta determinista y por el traductor *replay*. Las preguntas pasan por `contamination()` frente al hold-out | Solo ficheros nuevos bajo `tests/consulta/v4/fixtures/` y `tests/consulta/v4/test_conversations_bank.py` | Es el propio banco; entra en `make verify` (sin `-m evals`) | M (2 días) |
| **WP-H · Seguimiento de un meta (completo)** | `Patch.target ∈ {data, meta}` + operación `set_meta(sheet|rule|severity)`; `turnplan.schema.json` + test de deriva; transición en `after_patch` | `v3/qpl/schema.py`, `turnplan.schema.json`, `v3/qpl/validate.py`, `v3/state/model.py` | Test de deriva del esquema; C12#3 por la ruta LLM | M (después de WP-A/B) |

### 5.3 P2
- **Subir de nivel (T5):** reconocedor «¿y en total?», «¿y en todo SPP?» → `set_perimeter` hacia el ancestro.
- **Exclusión de entidades (T9):** «sin <entidad>» → `exclude(mX)` determinista.
- **Rebobinar o editar un turno** (§3.5): cargar `state_json` del turno N−1 y marcar `superseded`. Depende de D-3.
- **`Focus.topic_seq`** y la etiqueta «de tu pregunta N» exacta en las cadenas largas (T17).

### 5.4 Secuencia y paralelismo

```
ahora ──► rama del otro agente (C04/C06/C20: state/resolver/translator) ──► merge a main
  │                                                                            │
  ├─ WP-D (verify/*) ─────────────── puede empezar YA (no comparte ficheros)   │
  ├─ WP-E (router/store/runner) ──── puede empezar YA                          │
  ├─ WP-G (fixtures nuevos) ──────── puede empezar YA                          │
  │                                                                            ▼
  │                              WP-A (pipeline._direct, recognizers, model.match_pending)
  │                              WP-B (qpl/patch.py, state/patches.py)        ← en paralelo entre sí
  │                              WP-C (translate/*, examples)                 ←
  │                                                                            │
  └──────────────────────────────── WP-F (después de WP-B y WP-D: necesita patch.ops coherentes y VC-15)
                                   WP-H (después de WP-A y WP-B)
                                   puerta qset2-diseño ×3 → hold-out (coordinador)
```

- **Contrato entre WP-A y WP-C:** WP-C publica `render_state_summary(state: ConversationState, cat: Catalog) -> str` en `translate/prompt.py`. WP-A cambia una línea de `pipeline._prompt` para llamarla. Si WP-A acaba primero, deja la llamada detrás de `getattr` con caída al resumen actual.
- **Contrato entre WP-B y WP-D:** VC-10b detecta y WP-B repara. Los tests de WP-D usan planes construidos a mano, así que no dependen de WP-B.
- **Superposición conocida:** el otro agente toca hoy `state/`, `resolve/` y `translate/`. Antes de que arranquen WP-A, WP-B y WP-C, el coordinador comprueba en `main` si C06 (re-apuntar `order.by`) o C20 (suma de la lista) ya están arreglados, y quita esa parte del WP.

## 6 · Decisiones que necesita el usuario

| Id | Pregunta | Opciones | Recomendación |
|---|---|---|---|
| D-1 | «¿Por qué gana A?» sobre un `comparar` (C08) | (a) Drivers del ganador frente a plan (supuesto declarado). (b) Contribución por cliente o Sub-Ind de **cada lado**, lado a lado. (c) Salida nueva «puente entre lados» (A − B descompuesto por cliente) | (b) en P0: no necesita una salida nueva y no inventa causa; (c) en P2 si el controller lo pide |
| D-2 | Cambio de tema implícito que suelta el perímetro heredado (VC-15) | Anotar y mostrar «Contexto soltado» / rechazar / preguntar | Anotar (no rechazar), salvo con un pronombre de referencia. Preguntar en cada caso cansa y sube el falso rechazo |
| D-3 | ¿Editar, regenerar o borrar un turno? | No / rebobinar el estado al turno N−1 | No en esta fase (P2). El modelo ya lo permite sin rediseño |
| D-4 | Cambio de motor a mitad de conversación | Implementar `from_v2` / estado nuevo con nota | Estado nuevo con nota. Se borra `from_v2` de 18 §6.5 (no existe y v2 se retira) |
| D-5 | Línea «Contexto heredado» siempre visible | Siempre en seguimientos / solo cuando cambia algo / plegada como hoy | Siempre en seguimientos: es la única defensa del usuario contra un arrastre equivocado que sale «Verificada» |
| D-6 | Eje por defecto de un superlativo dentro de un perímetro ya por debajo de Sub-CG (C04#1) | Sub-CG (regla 17 actual) / nivel inmediatamente inferior al foco / preguntar | Nivel inmediatamente inferior (en un cluster: cliente), con el supuesto declarado. Lo confirma el controller (`accenture-mgmt-reporting-expert`, ADVISE) |

## 7 · Trazabilidad
- Evidencia de evaluación: `evals-local/gate/v3-h-sonnet/{report.md, report.json, traces.jsonl, TRIAGE-wv.md, runs/qset2-design/run*.jsonl}`. Son locales y nunca van a git.
- Producción: `data/logs/consulta.jsonl` (`unverified_hidden`) y `data/logs/consulta-v3.jsonl`. Son locales; aquí solo aparecen agregados y textos de pregunta sin cifras.
- Issues relacionadas: ISSUE-034 y ISSUE-035 (`knowledge/reviews/known-issues.md`). Las conversaciones de §2 entran como issues nuevas cuando las asigne el coordinador (una por clase RC, no una por caso).
- Diseños relacionados: 18 §6 (estado), §6.3 (parches), §8 (verificador), §9.2 (aclaración); 19 (capa semántica v2: sin impacto en el estado).
