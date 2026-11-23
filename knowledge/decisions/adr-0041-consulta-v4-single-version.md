---
type: decision
title: "ADR-0041 Consulta v4: un solo motor fusionado (núcleo v3 + los mejores rasgos de v2), sin ejecutar dos motores"
slug: adr-0041-consulta-v4-single-version
status: accepted (enmendada 2026-11-03)
last_updated: 2026-11-03
tags: [decision, consulta, architecture]
---

# ADR-0041 Consulta v4: una sola versión en producción, con el núcleo v3 y v2 congelado como respaldo hasta absorberlo

## Enmienda 2026-11-03 (tarde): un motor fusionado, no dos en paralelo

**Decisión del usuario:** «v4 must merge both, not call both»; «que tengan un hijo con los mejores rasgos genéticos de los dos»; «no vale la pena mantenerlo» (el doble motor hasta terminar la fusión).

**Por qué se retira el doble motor:**
- Cada motor guarda su propio contexto, así que un seguimiento tiene que quedarse con el motor que contestó. Con v3 en la primera pregunta, v3 se quedaba casi todos los seguimientos y la fuerza de v2 en seguimientos (107 de 119) no se usaba.
- Gate `v4s-cset` (git `4938cac`, 1 pasada en frío): 82,2 %, 9 «Verificada» incorrectas. Si se suman los 12 turnos sin respuesta de ningún motor, sale 89,3 %, lo que había simulado `3441504`.
- El doble de llamadas al LLM por turno y el doble de procesos `claude`, con la máquina saturada.

**Lo que queda decidido:**
1. `v4` es **un solo motor**. `runner.run_v4` llama solo al núcleo v3 y nunca a v2. Se retiran `v4_select`, `v4_prefer`, `v4_outcome`, `_alt_view`, `V4_PREV_KEY`, `meta.v4.alt`, la fila `v4` de `PASS_RATE` y el estado pegajoso de `V4GateEngine`. Bajo v4, las sugerencias de seguimiento usan la fila v3 hasta volver a medir.
2. **Herencia rasgo a rasgo**, del padre que mide mejor (1 pasada, cset-design, evaluación sin conexión de `meta.v4.alt`):

   | Rasgo | Se hereda de | Evidencia |
   |---|---|---|
   | Plan tipado y compilador | v3 | Determinista; v2 no tiene estado tipado. |
   | Contexto «lo que el usuario vio» | v3 (`ShownResult`) | Evita sumar filas no mostradas. |
   | Resolución de seguimientos (listas, pronombres, hermanos, métricas, exclusiones) | v2, portado a reconocedores v3 | v2 102 de 113 frente a v3 85 de 113. |
   | Verificación | VC de v3, más los controles de seguimiento de `semcheck` | Incorrectas «Verificada»: v3 9, v2 3. |
   | Formato | plantillas v3 | `format`: v3 5 de 6, v2 2 de 6. |
   | Contexto «vs plan» en la respuesta | costumbre de v2, como frase de plantilla | Sin escritor LLM. |
   | Aclarar y «no» honesto | v2 | Aclarar: v2 7 de 7, v3 4 de 7. |
   | Unidades y variantes | regla v3 de no convertir, más base k€ de año anterior | Los dos flojos. |

3. **Orden de portado**, una unidad por commit con Prove-It y un gate en serie por `heavy-run`:
   1. Operaciones de lista sobre las filas mostradas.
   2. Cambio de métrica que conserva plan y perímetro, y VC que detecta la deriva.
   3. Hermanos.
   4. Pronombres y top N.
   5. Aclarar referentes inexistentes o ambiguos.
   6. Comparaciones y exclusión por umbral.
   7. Borrar el código v2 portado.
4. **Hecho cuando:** el motor fusionado iguala o supera lo mejor medido hoy. cset-design ≥ 91 % con ≤ 3 «Verificada» incorrectas; qset2 ≥ 89 %. 3 pasadas, en serie, con la máquina tranquila.

**Consecuencia aceptada:** hasta completar el portado, v4 puntúa como v3 solo (aprox. 76-81 % en cset-design). El usuario prefiere eso a mantener dos motores.

**Medido tras la fusión (2026-11-03, gate cset-design, 1 pasada en frío):**

| Ejecución | Pasa | «Verificada» incorrectas | p95 latencia | Coste p95 |
|---|--:|--:|--:|--:|
| Doble motor, mañana (`v4-cset`) | 91,1 % | 3 | 17,4 s | 0,0175 $ |
| Fusión, ronda 1 (`v4m-cset`, rasgos 1-7) | 82,8 % | 9 | 11,3 s | 0,0174 $ |
| Fusión, ronda 2 (`v4r2-cset`, correcciones con datos reales, `e7e6b97`) | **94,7 %** | **2** | **9,7 s** | **0,0126 $** |

- Las 2 incorrectas que quedan (K26#1, K41#3) son decisiones de producto pendientes:
  - el pie de perímetro nombra la base de la que se filtró;
  - una exclusión por umbral acumula las exclusiones previas.
- Por debajo del doble motor quedan pronombres (66,7 % frente a 88,9 %), aclarar (85,7 % frente a 100 %) y desglose (85,7 % frente a 100 %).
- La puerta de promoción formal (0 incorrectas, 3 pasadas, qset2) aún no se ha corrido.

**Puerta formal de diseño (2026-11-04, `v4g-gate`, `be3c4fb`, 3 pasadas en frío):**
- `cset-design`: 98,2 %, 0 «Verificada» incorrectas (0/0/0).
- `qset2-design`: 90,7 %, 0 «Verificada» incorrectas (0/0/0).
- 0 cifras inventadas y 0 «Not logged in».
- Cómo se llegó aquí: 2 rondas de usuarios sintéticos ([ronda 1](../reviews/review-2026-11-04-synthetic-users-consulta.md), [ronda 2](../reviews/review-2026-11-04-synthetic-users-consulta-r2.md)) y ISSUE-059…090.
- Los tiempos de espera siguen contando como ENGINE-FAIL (regla DS F9, confirmada por el controller).
- El veredicto ADR-0038 queda pendiente del hold-out sellado (`promotion`: golden, bank, qset2-holdout, qset3).

**Descartado:** reclasificar «Consulta no disponible» como infraestructura en el gate. H4 / DS F9 cuentan el timeout como fallo a propósito.

---

*Texto original (contexto histórico; los puntos 3 y 4 de la Decisión quedan sustituidos por la enmienda):*

## Contexto
- **El problema:** el 2026-11-03 había dos motores que evolucionaban en paralelo:
  - **v2** (en producción): planificador, analizador y verificador `semcheck`.
  - **v3** (ADR-0038): planes QPL tipados, compilación determinista, estado por turno y verificador VC.
  Mejorar los dos duplicaba el esfuerzo y retrasaba la decisión.
- **La petición del usuario (2026-11-03):** «una sola versión, que use lo mejor de las dos, probada y desplegada antes de las 16:00». Y después: «trabajar en una sola versión y seguir evolucionando esa, no tener dos versiones separadas».
- **Lo medido** (en frío, mitades de diseño):
  - v3 tiene menos respuestas incorrectas marcadas «Verificada» en primeras preguntas (qset2).
  - El v2 endurecido acierta más en seguimientos (cset).
  - Ninguno gana en todos los tipos.

## Decisión
1. **Una sola versión, `v4`, que es la que se evoluciona.**
   - `SPP_CONSULTA_VERSION=v4` es el valor por defecto del despliegue.
   - v1, v2, v3 y shadow quedan solo como opciones de diagnóstico de administrador.
2. **El núcleo de v4 es v3.** Toda capacidad nueva se construye ahí: plan tipado, compilador, estado, verificador VC y plantillas.
3. **v2 queda congelado dentro de v4 como respaldo.** No recibe funciones nuevas, solo correcciones de corrección. Se usa:
   - cuando la política medida lo prefiere, que hoy es en los seguimientos;
   - cuando v3 falla, se oculta o no está disponible y v2 lo hace mejor.

   Los dos motores corren en paralelo en cada turno, cada uno con su contexto: el estado de v3 y los planes de v2 se guardan en todos los turnos.
4. **La política es medida y pegajosa.**
   - La primera pregunta la contesta v3 (`SPP_CONSULTA_V4_PREFER`, por defecto `first=v3`).
   - Un seguimiento se queda con el motor que contestó el turno anterior, porque cada motor tiene su propio contexto y «¿cuánto suman?» tiene que sumar la lista que el usuario VIO. Prueba en producción, 2026-11-03: v3 listó 5 clientes, v2 sumó sus propios 8.
   - El otro motor solo contesta si el preferido falló, se ocultó o no estuvo disponible y él lo hizo mejor.
   - Política elegida con la ejecución de v4 del gate, que guarda en cada turno la respuesta no servida (`meta.v4.alt`). Una ejecución puntúa v2, v3 y cualquier política; nunca se devuelve al usuario.
   - Resultado medido (1 pasada en frío):

     | Política | cset-design | qset2-design |
     |---|---|---|
     | Pegajosa con v3 primero (la elegida) | 89,3 %, 8 «Verificada» incorrectas | 87,9 %, 5 |
     | Seguimientos siempre a v2 | 91,1 %, 3 | 89,2 %, 2 |
     | v2 solo | 88,8 %, 3 | 82,8 %, 11 |
     | v3 solo | 79,3 %, 10 | 82,8 %, 5 |

     «Seguimientos siempre a v2» cambia de motor en todos los turnos 2, y su puntuación no ve la incoherencia con lo mostrado, así que se descarta.
   - Un desacuerdo entre dos respuestas verificadas se registra.
5. **Absorción de v2 en el núcleo, en este orden.** Por cada capacidad: se mueve a v3 con Prove-It, se mide con el gate (v3 ≥ v2 en ese tipo, cset y qset2, 3 pasadas), se cambia la política para ese tipo y se borra el código v2 correspondiente.
   1. Operaciones de lista sobre las filas mostradas (`v2/convops.py`).
   2. Pronombres y posesivos.
   3. Exclusiones de cliente o valor.
   4. Subtotal y reinicio.
   5. Referentes inexistentes que piden aclaración.

   Cuando v3 iguale o supere a v2 en todos los tipos, v2 se retira y v4 queda con un solo motor.

## Alternativas
| Opción | Por qué no |
|---|---|
| Seguir con v2 y v3 como versiones separadas | Duplica el esfuerzo; es lo que el usuario descarta. |
| Promocionar v3 solo, hoy | En los seguimientos medidos aún pierde frente al v2 endurecido; los usuarios verían una regresión conversacional. |
| Quedarse solo con v2 | Es la arquitectura que motivó v3: reglas acumuladas, sin plan tipado ni estado. Tiene más respuestas incorrectas marcadas «Verificada» en primeras preguntas. |

## Consecuencias
- **Más fácil:** una sola versión, un punto de entrada y una medición; la política se ajusta con datos.
- **Más difícil:**
  - El doble de llamadas al LLM por turno (aceptado: «acertar antes que el coste»).
  - La latencia es la del motor más lento del turno.
  - v2 sigue existiendo hasta completar la absorción.
- **Seguimiento:** cada absorción cierra una fila de `knowledge/reviews/known-issues.md` y actualiza `PASS_RATE` de `app/consulta/next_steps.py`.

## Evidencias
- `app/consulta/runner.py::run_v4`, `v4_select`; `tests/consulta/test_v4.py`; `tests/api/test_consulta_v4_http.py`.
- Gate: motor `v4` (`evals/consulta/gate/runner.py::V4GateEngine`). Ejecuciones `evals-local/gate/v4-cset`, `v4-q2` (fuera de git).
- [ADR-0038](adr-0038-consulta-v3-composable-query-plans.md), [design 20](../../docs/design/20-CONVERSATIONAL-LAYER.md).

## Up

[[00-decisions-MOC]]
