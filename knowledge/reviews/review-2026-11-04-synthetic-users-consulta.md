---
type: review
title: "Usuarios sintéticos sobre Consulta v4 (2026-11-04)"
slug: review-2026-11-04-synthetic-users-consulta
status: open
last_updated: 2026-11-04
tags: [review, personas, consulta, v4]
---
# Usuarios sintéticos sobre Consulta v4 (2026-11-04)

**Qué se probó:** Consulta v4, el motor único tras la fusión de v2 y v3 (ADR-0041), en `main` `c1af066`.
- **Entorno:** backend de prueba en `127.0.0.1:8020` con datos reales de Sep FY27, usuario propio `spp-synth` y base de conversaciones aparte.
- **Probadores:** 4 usuarios sintéticos (Sonnet), uno por persona de `knowledge/product/`. Cada uno mantuvo conversaciones de unos 8 turnos por `/api/ask` y contrastó cada cifra con la API de datos del propio portal.
- **Fin de la prueba:** el guardia del servidor la cortó a las 09:35 tras 4 incidentes «Not logged in» del CLI (3 de ellos en ráfaga al final), y el tercero de P3 no llegó a hacerse.
- **Detalle por turno:** `evals-local/synth/p{1,2,3,4}-*.md`, fuera de git.

**Veredicto:** las 4 personas dicen «con fricción». Ninguna encontró una cifra fabricada ni una mezcla o conversión k$/k€.
- **Cifras contrastadas:** 48 de 48 cuadran con la API. Otras 7 no tenían endpoint con el que compararlas.
- **Rechazos correctos:** euros, inyección de instrucciones, plantilla, agosto no cargado.
- **Año pasado:** sale en k€ con la nota «sin convertir».
- **Valorado:** el «por qué» desglosado por Sub-CG (P2).
- **Lo que falla:** la comprensión de la conversación. Hay respuestas engañosas marcadas «Verificada» y seguimientos naturales que acaban en «Reformular» o en un 503 con jerga interna.

| Persona | Preguntas | Verificadas | Sin respuesta / fallo | Cifras que cuadran |
|---|--:|--:|--:|--:|
| P1 CG Lead | 29 | 22 | 7 | 17/17 |
| P2 Responsable (NS) | 25 | 18 | 5 | 12/12 (+1 sin endpoint) |
| P3 Líder cluster / MM | 17 | 11 | 6 | 9/9 (+4 sin endpoint) |
| P4 Controller | 24 (+4 de 429) | 18 | 5 | 10/10 (+1 sin endpoint; «4 de 15» frente a 14, ver A7) |

## A. Respuestas incorrectas o engañosas marcadas «Verificada» (arreglar ya)

1. **«Total de los N» suma Revenue en una lista ordenada por desviación** (P1 conv3 #1; P2 conv2 #2/#5). Un ejemplo: «Total de los 5: 2.354,72 k$» cuando la suma del gap es −2.793,97 k$. Es la clase de fallo de [[known-issues]] ISSUE-055, que no estaba cerrada para el total que se pinta bajo la lista. → ISSUE-059
2. **«Los 5 Sub-CG peores frente al plan» deja fuera las pequeñas cuentas (Sub-CG «0»)** (P1 conv1 #4). Esas cuentas son −5.072,19 k$ del −5.372,28 k$ del gap (94 %). El pie solo muestra su Revenue (737,13 k$), no su gap. → ISSUE-060
3. **Exclusión tras una lista o un perímetro acotado: el alcance cambia en silencio** (P1 conv1 #7–8; P3 conv1 #4).
   - «¿y sin Top Client?» después de los 5 Sub-CG se queda dentro de esos 5 (18.682,98 k$ / −10,93 %).
   - «Pharma sin Sanofi» con foco en Sub-CG LS amplía a Cluster Pharma en todos los Sub-CG.

   Es el mismo tipo de duda que K41/K52: según el principio de controller ([[known-issues]] ISSUE-057), la herramienta debe preguntar. → ISSUE-061
4. **«¿quién cumple mejor?» elige por tamaño y no por % frente al plan** (P3 conv2 #4). Entre ELE (−51,79 %) y Accenture Edge (−52,59 %) responde «Va mejor Accenture Edge». El rasgo 6 corrigió esto en `_r_compare_with` y `_r_which_of_two`, pero este camino aún falla. → ISSUE-062
5. **«quita el último» responde «no tiene filas» con 12 filas mostradas** (P2 conv2 #6), y sale como no-honesto, no como fallo. → ISSUE-063
6. **−0,0005 k$ (se muestra «0,00») cuenta como negativo** (P2 conv2 #3). Sale «13 de 40» en vez de 12, con una línea «n/s» duplicada. El recuento por signo debe usar la cifra redondeada que se muestra, o declarar el umbral. → ISSUE-064
7. **«mis clientes» / «mi bloque» no se atan al bloque del usuario** (P2).
   - «mis tres mayores clientes» responde con el cierre entero, marcado «Verificada».
   - «missing rev de mis clientes» responde 1.253,61 k$ del cierre en vez de NS (0).
   - El perímetro solo aparece en el pie.

   También: «4 de 15 clientes» frente a los 14 con Missing Rev de `/api/missing-rev`, sin explicar el denominador (P4). → ISSUE-065

## B. Bloqueos de trabajo

1. **«¿y por qué?» / «¿de dónde viene el gap?» tras «¿cómo vamos?» devuelve HTTP 503 con jerga** (P1): «Consulta no disponible: puente: solo importes en k$ frente a plan en abs, con un eje de agrupación». Es el primer seguimiento natural del CG Lead.
2. **«¿cuadra con el Summary?» → «No encuentro una entidad Summary»** (P4). El cuadre es el trabajo principal del Controller.
3. **«quitando los de menos de 100 k$» → 503 por tiempo agotado o «servicio de IA no respondió»**, tres veces (P3). Coincide con la ráfaga de autenticación del final.
4. **Correcciones de perímetro y seguimientos que acaban en «Reformular»** (P2: «sin AMGEN», «ese cliente en total»; P3: «¿comparado con Top Client?»; P4: «¿book to bill es lo mismo que B2B?» como seguimiento).
5. **No hay nombres de responsables, solo códigos de bloque** (P1), así que «¿a quién pido cuentas?» no tiene respuesta. Ya aparecía en la revisión del 27/10 (B7).

## C. Fricción y mejoras

- **«¿Cómo vamos?»** asume Revenue. Debería dar Revenue, Sales, CCI% y Missing Rev con su severidad, y nombrar el driver principal (P1).
- **«Mi mayor cliente»** debería preguntar si por Revenue o por Sales, porque el orden cambia (P2).
- **«¿cuántos son?»** vuelve a listar en vez de dar el número (P2).
- **Aclaraciones con jerga de catálogo** («Client Designation H1 Official…»). Una pregunta nueva escrita mientras hay una aclaración pendiente no se toma como respuesta y acaba en «failed» (P3).
- **«No tengo el dato» sale marcado «Verificada»** (P4: C1-T2, C2-T5). «¿y en %?» asume «% frente al plan» sin declararlo (P4).
- **Nada explica por qué ELE + Edge (7.268,92 k$) no suma Mid Market (6.207,78 k$)**. Probablemente se solapan (P3).
- **Un cliente distinto en el bloque y en el total** (Sanofi −41 % en NS, +7,7 % en total) merece un aviso (P2).

## D. Infraestructura

- El guardia paró el servidor tras 4 incidentes «Not logged in» del `claude` CLI, 3 de ellos seguidos al final (unas 127 preguntas en ~75 min). Es el fallo de autenticación intermitente con carga ya conocido (commit `4938cac`). No se perdió ninguna cifra: los turnos afectados salen como «no disponible».
- El servidor se paró por PID y `:8020` quedó libre.

## Siguiente

1. Corregir A1–A7 con Prove-It. A3 y A7 son decisiones de producto: confirmar con controller.
2. B1 y B2.
3. Volver a medir en `cset-design` y `qset2-design`: cada ronda de correcciones se mide en los dos sets antes de cualquier puerta.
4. Repetir la prueba con usuarios sintéticos.

## Up

- [[00-reviews-MOC]]
