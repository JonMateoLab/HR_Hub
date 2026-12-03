---
type: decision
title: "ADR-0048 Para enseñar el portal fuera de esta máquina se monta un solo HTML con el DOM de verdad: una réplica navegable y un documento de cuatro páginas, los dos sin una sola petición a la red"
slug: adr-0048-cargable-portal-en-un-html
status: accepted (2026-11-25)
last_updated: 2026-11-25
tags: [decision, cargable, revision, confidencialidad, herramientas]
---

# ADR-0048 El portal en un fichero, para que lo revise alguien que no lo tiene instalado

Un compañero tenía que dar su opinión sobre el portal. Instalárselo son treinta minutos (uv, Node, el extracto) y no
se le puede pedir a quien solo va a mirarlo una tarde; abrirle el portal por la red queda descartado de salida (el API
escucha solo en `127.0.0.1` y los datos son cortes reales); y mandar capturas sueltas por correo pierde justo lo que
hay que revisar, que es el recorrido.

## Decisión

1. **Dos ficheros, un solo HTML cada uno, cero peticiones a la red. Uno enseña la herramienta y el otro la explica.**
   `tools/revision/` monta:
   - `demo.mjs` → **la réplica navegable** (~4 MB, 49 pantallas). Se abre con doble clic y se clica. Contesta «¿cómo
     es?» y nada más: **no lleva preguntas, ni dudas, ni «qué está mal»**. Un fichero que enseña el producto y a la vez
     pide opinión hace las dos cosas peor, y el que lo abre no sabe si está mirando una herramienta o un cuestionario.
   - `capturas.mjs` + `montar.py` → **el documento que explica** (~1 MB, 7 capturas), en **cuatro páginas**: qué es y
     el **alcance** (qué contesta y qué no permite el extracto); **lo que hemos cambiado y mejorado**, siete bloques
     con su *antes*, su *ahora* y por qué importa; **hasta dónde se puede llevar** —ordenado por lo que hace falta
     para hacerlo, no por lo que apetece construir—; y las decisiones que conviene no tomar por errores, con lo que
     sigue sin decidir. Contesta «¿hacia dónde va y qué falta?», y aquí sí vive todo el marco de la revisión.
   La separación es deliberada: una captura no deja opinar sobre el rumbo y una demo no explica por qué el detalle
   para en la industria. Cada fichero dice en su portada qué es el otro, porque viajan juntos.
   Autocontenidos de verdad: la hoja de estilos del portal va en línea, las fuentes y las capturas en `data:`. En una
   máquina sin internet se abren igual, y en un correo no sale el aviso de «contenido bloqueado».
2. **La demo es el DOM del portal, no una maqueta.** Playwright abre cada pantalla con el motor detrás, fija lo que
   React guarda como propiedad y no como atributo (el valor de cada `select`, de cada `input`), quita los guiones y se
   queda con el HTML. **No hay un segundo sitio donde se sumen horas**: las cifras son las que calculó el motor en ese
   corte, así que la demo no puede desviarse del portal. Un reimplementado a mano sí podría.
3. **«Ver cálculo» funciona, y eso no es casualidad.** Los 269 «Ver cálculo» y los 23 «Causa» son `<details>` nativos,
   así que se abren sin JavaScript. La decisión de usar HTML en vez de un desplegable con estado (ADR-0045) es lo que
   hace que la evidencia —fórmula, numerador, denominador, filas del Excel— sobreviva al congelado. Lo que de verdad
   hay que revisar es eso.
4. **Lo que no puede funcionar lo dice.** Sin servidor no hay filtros, ni escribir en Consulta, ni cargar un corte. Un
   único oyente en captura intercepta `button`, `select`, `input` y `textarea` y saca un aviso abajo explicando qué sí
   se puede hacer. Preferible a dejarlo mudo (parece roto) o a deshabilitarlo en gris (parece que no existe).
5. **El texto vive en `notas.json`, y lo leen los dos.** La fecha del corte, qué es el proyecto, el alcance, cada
   pantalla con su *antes* / *ahora* / pregunta, las decisiones, las mejoras y las dudas abiertas. Es lo único que se
   toca en un corte nuevo, y evita que el documento y la demo cuenten cosas distintas. La demo usa solo `corte` y
   `pantallas`; el documento lo usa entero.
6. **La salida nunca entra en el repositorio.** Los dos guiones comparan la ruta con la raíz y se niegan a escribir
   dentro; por defecto escriben en la carpeta de los extractos, que no es un repositorio git. `.gitignore` lleva
   además `tools/revision/*.html` y `revision-capturas/` por si alguien fuerza la ruta. Los generadores sí se
   versionan: son texto y no llevan ninguna cifra.
7. **Cuatro páginas, y el tope es parte del diseño.** La primera versión salió en 18 páginas, una por pantalla: 23.579
   píxeles de scroll partidos en dieciocho pasos, que es un manual y no un documento de decisión. Ahora son **cuatro**
   —qué es y el alcance, lo que hemos cambiado, hasta dónde se puede llevar, lo que conviene saber— y el tope es el
   invariante: cuando en un corte haya algo más que contar, **se resume dentro de las cuatro**, no se añade una quinta.
   El detalle pantalla a pantalla es el trabajo de la demo, que las lleva todas; un documento que lo repite compite con
   ella y no gana. `comprobar.mjs` avisa si pasan de cuatro. Y **ejecutivo es también el texto**: frases cortas, una
   idea por frase, el detalle en la demo. En la página de los cambios, el texto y su captura van en **dos columnas**,
   así cada cambio ocupa una franja y no una pantalla: de 7.722 px a 5.253 por las dos columnas y a **4.472** tras
   recortar la prosa, con las mismas siete capturas (820 px las de pantalla completa, 245-265 las del lateral y el
   móvil). El documento entero, **9.563 px** frente a los 23.579 de la versión de 18 páginas.
   **Y la paginación es una mejora, no un requisito:** la enciende el guion de la propia página
   (`document.documentElement.classList.add("paginado")`), así que **sin JavaScript el fichero es un documento largo y
   completo**, con sus cuatro páginas una detrás de otra, y al imprimir vuelven todas con un salto de hoja entre ellas.
   Lo contrario —esconderlas con CSS y enseñarlas con JS— deja un fichero vacío en cuanto algo no ejecuta guiones, que
   es justo lo que pasa en un visor de correo o al imprimir a PDF.
8. **`comprobar.mjs` es la puerta.** Abre el fichero montado por `file://` y comprueba lo que de verdad importa:
   que no pidió **nada** a la red, que el menú navega, que un «Ver cálculo» se abre con su contenido dentro, que al
   tocar un filtro sale el aviso, y que no se ha colado ninguna de las unidades que no se publican. Medido en el corte
   del 15/11: la demo, 49 pantallas, 0 peticiones, 5 fuentes incrustadas, 0 imágenes, sin errores de consola; el
   documento, 0 peticiones, 7 imágenes todas cargadas, **4 páginas** con una sola visible, el navegador moviéndose con
   el botón, con la flecha, con `End` y desde el índice, y las 4 páginas visibles con JavaScript desactivado.
9. **El panel del móvil se recoloca a mano, con el mismo corte.** El portal decide en React dónde montar el panel de
   la pantalla (ADR-0047 §7); la demo no tiene React, así que repite esa decisión con `matchMedia("(min-width: 64rem)")`
   y mueve los nodos. Medido en la demo a 390 px: la cabecera ocupa **162 px** y el primer título queda a 186 px, las
   mismas cifras que en el portal.

## Consecuencias

- Se puede pedir una revisión de verdad sin instalar nada y sin abrir el portal a la red.
- Lo que el revisor toca es el producto, no un dibujo de él: mismas cifras, mismo estilo, misma evidencia.
- Y se le puede pedir opinión sobre lo que no se ve en una pantalla: el alcance, lo que el extracto no permite y qué
  construir después. El documento dice en voz alta que tres de las cuatro preguntas que más se piden están bloqueadas
  por datos que no existen, no por desarrollo.
- Un corte nuevo son cuatro órdenes y un fichero de texto; el documento no se queda desfasado por pereza.
- Hay dos ficheros que mantener, pero comparten el texto y solo uno de los dos necesita capturas.

## Alternativas descartadas

- **Exportación estática del front (`output: export`).** Son muchos ficheros, el router de Next no va bien desde
  `file://` y las llamadas al API seguirían necesitando algo que responda. Además no se manda por correo.
- **Servir el portal en la red local.** Son cifras reales y el API escucha solo en `127.0.0.1` por decisión expresa; no
  se toca para enseñar una pantalla.
- **Reescribir las pantallas a mano en HTML.** Un segundo punto donde se calculan cifras, que es exactamente lo que
  todo el proyecto evita.
- **Mandar el zip del repositorio a cada revisor.** Treinta minutos de instalación por persona y una copia más de los
  datos confidenciales por ahí.
- **Un PDF.** Pierde «Ver cálculo» (que es la mitad del producto), rompe las tablas anchas y no se navega.
- **Meter las preguntas de la revisión también en la demo.** Era lo que había: un panel con la pregunta de cada
  pantalla. Convertía la demo en un cuestionario y repetía lo que el documento ya dice mejor y entero.
- **Esconder las páginas con CSS y enseñarlas con JavaScript.** Sin guiones el documento se queda en blanco, y al
  imprimir sale una sola página. La paginación tiene que ser lo que se añade, no lo que hace falta.
- **Una página por pantalla (las 18 de la primera versión).** Era completo y era inútil: nadie pasa dieciocho páginas
  antes de una reunión, y el detalle pantalla a pantalla ya está en la demo, mejor contado y además clicable. Un
  documento que compite con la demo pierde; uno que la complementa, no.

## Up

[[00-decisions-MOC]]
