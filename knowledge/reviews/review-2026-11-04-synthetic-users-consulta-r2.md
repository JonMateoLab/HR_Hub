---
type: review
title: "Usuarios sintéticos sobre Consulta v4, ronda 2 (2026-11-04)"
slug: review-2026-11-04-synthetic-users-consulta-r2
status: open
last_updated: 2026-11-04
tags: [review, personas, consulta, v4]
---
# Usuarios sintéticos sobre Consulta v4, ronda 2 (2026-11-04)

**Qué se probó:** `main` `fe93a0c`, después de las correcciones de la ronda 1 ([[review-2026-11-04-synthetic-users-consulta]], ISSUE-059…080).
- **Entorno:** el mismo que en la ronda 1. Backend de prueba en `127.0.0.1:8020` con datos reales de Sep FY27, usuario `spp-synth` (sin bloque) y 4 personas Sonnet.
- **Método:** cada persona volvió a probar primero sus hallazgos de la ronda 1 y después tuvo dos conversaciones libres.
- **Volumen:** 148 preguntas y 0 «Not logged in». La ronda se completó; el servidor se paró por PID.
- **Detalle:** `evals-local/synth/r2/*.md`, fuera de git.

**Veredicto:** todas las personas ven mejora. P4 Controller ya lo usaría para reconciliación y Missing Rev. P1, P2 y P3 siguen en «con fricción», y P3 tira a «no» en rankings y exclusiones.
- **Cifras:** ninguna inventada y ninguna conversión k$/k€. Cuadran 73 de 76 contrastadas: dos son errores de interpretación de P2 y la otra es A3 de P3.
- **Dos alertas graves:** una cifra errónea marcada «Verificada» (ISSUE-082), y una cifra del año pasado en k€ en la misma frase que importes en k$ sin la nota «sin convertir» (ISSUE-087).

| Persona | Hallazgos de la ronda 1 | Arreglados | A medias | Siguen rotos | Nuevos | Cifras que cuadran |
|---|--:|--:|--:|--:|--:|--:|
| P1 CG Lead | 12 | 6 | 0 | 6 | 4 | 26/26 |
| P2 Responsable (NS) | 13 | 8 | 2 | 3 | 4 | 10/12 |
| P3 Líder cluster / MM | 8 | 5 | 0 | 3 | 5 | 20/21 |
| P4 Controller | 11 | 8 | 1 | 3* | 5 | 17/17 |

\* Uno de los «siguen rotos» de P4 («no tengo el dato» sale verificado) no es un fallo: es la decisión del controller de revertir ISSUE-073.

**Lo que funciona ya** (comprobado por las personas):
- «¿cómo vamos?»: 4 KPIs con severidad y el plan sin mapear desglosado.
- «¿y por qué?» desglosa por Sub-CG, sin la jerga del 503.
- La nota de pequeñas cuentas muestra su gap.
- «Total de los N» suma la desviación.
- «0,00» no cuenta como negativo.
- «quita el último».
- «¿De qué bloque?», y lo recuerda.
- «Pharma sin Sanofi» pregunta si dentro de LS o en todo el cluster.
- «¿cuadra con el Summary?» da la reconciliación hoja por hoja.
- «4 de 14» → la lista → «Suma de … de los 4 clientes mostrados».
- «¿cómo va <cluster>?» da los 4 KPIs sin semáforo.

## A. Respuestas incorrectas o engañosas marcadas «Verificada»

1. **«las 3 alertas de Revenue más grandes» → «La mayor es −513,77 k$»** (P1 conv4 #12). La API da −1.893,47 k$ (Pharma, NS). Es una cifra errónea. → ISSUE-082
2. **«¿quién cumple mejor?» sigue eligiendo por tamaño** (P3 conv2 t4/t6, conv1 t9):
   - ELE frente a Edge en Sales sale Edge, con −52,59 % frente a −51,79 %.
   - En Revenue sale ELE, con −4,62 % frente a +5,36 %.
   - MedTech (+12,58 %) frente a Pharma (−79,01 %) sale Pharma.

   La comprobación de ISSUE-062 no cubre estos caminos. → ISSUE-081
3. **El alcance cambia sin preguntar**:
   - «¿y sin Top Client?» después de una lista de Sub-CG (P1 conv1 #6). Solo pregunta justo tras «¿cómo vamos?».
   - El segundo «Pharma sin Sanofi» suelta el foco LS (P3 conv1 t4).
   - La métrica pasa de Sales a Revenue sin avisar (P3).

   ISSUE-061 está solo a medias. → ISSUE-083
4. **Umbrales mal leídos o perdidos**:
   - «por debajo del plan en más de 100k» se lee como «<0 y <100» y salen 10 clientes en vez de 7 (P2 conv6 t3).
   - «clientes con Sales peor de −100k» pierde NS y el umbral, aunque lo avisa en una nota (P2 conv5 t5).
   - Mid Market «sin los de <100 k$» da −1.809,48 k$ frente a plan, cuando la lista de los 12 clientes ≥100 k$ de la misma conversación suma +3.195,17 k$ (P3 conv3 t5/t6).

   → ISSUE-084
5. **La referencia arrastra el contexto equivocado**:
   - «ese cliente en total, su sales y backlog» después de Sanofi devuelve el top-5 de la compañía por Sales (P2 conv4 t2).
   - «compara mi bloque con JC» después de una lista toma las filas anteriores (−5.372,28 k$) en vez de NS (−1.438,61 k$) (P2 conv5 t4).

   → ISSUE-085
6. **«¿a quién le pido cuentas?» vuelve a pintar el ranking de Sub-CG** (P1 conv1 #9). Sigue sin haber nombres de responsables (revisión del 27/10, B7). → ISSUE-086
7. **El año pasado en k€ aparece en la misma frase que importes en k$, sin la nota «sin convertir»** (P3). No hay conversión, pero es el no negociable #4: las unidades nunca se mezclan sin aviso. → ISSUE-087

## B/C. Bloqueos y fricción (no registrados como issue; candidatos a la siguiente ronda)

- **«las 3 alertas más gordas»** da recuentos en vez de 3 alertas (P1).
- **Preguntas que fallan:**
  - «¿en qué 3 temas me centro?» y «¿qué hago esta semana?» (P1).
  - «¿cuál es el cliente con más revenue?» falla, y «¿qué cliente tiene más…?» da 5 (P4).
- **Respuestas equivocadas sin fallo:**
  - «¿y el missing rev total?» responde el total de los mostrados (926,70 k$) en vez del cierre (1.253,61 k$) (P4).
  - «¿cuántos son?» vuelve a listar (P2).
- **Supuestos y redacción:**
  - «mi mayor cliente» asume Revenue y lo dice; no pregunta si Revenue o Sales (P2).
  - Hay redacciones como «Los 1 clientes» y «11 de 11 cumplen» (P2).
- **Seguimientos:**
  - «¿y el año pasado?» como seguimiento acaba en no-honesto, aunque «frente al año pasado» funciona (P4).
  - «¿y en %?» no declara su supuesto (P4).
  - «GILC%» pasa a «Sales GILC%» sin decirlo (P4).
- **Errores sin explicación útil:** CCI% «en k€» se rechaza en vez de explicar que un ratio no tiene moneda (P4).
- **«mi cluster»** pregunta «¿De qué bloque?» y se pierde la pregunta (P3).
- **«¿y Pharma cómo va?»** como seguimiento da una sola cifra (P3).
- **Denominadores de clientes** que no cuadran con el recuento del usuario (39 frente a 43, 196 frente a 208) (P3).
- **Aclaración con jerga de catálogo** en ELE (P3).
- **Rendimiento:** la latencia mediana es de 5–6 s, y los turnos que pasan por el LLM tardan 4–22 s.

## Siguiente

1. Corregir ISSUE-081…087 con Prove-It. Empezar por ISSUE-082 (cifra errónea) e ISSUE-087 (unidades).
2. Para ISSUE-081 y 083, buscar por qué la corrección de ISSUE-062/061 no cubre todos los caminos: probablemente el traductor, más una comprobación del verificador que haga de red.
3. Medir de nuevo en `cset-design` y `qset2-design`, y después la puerta formal de 3 pasadas.

## Up

- [[00-reviews-MOC]]
