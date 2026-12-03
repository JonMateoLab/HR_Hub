---
type: decision
title: "ADR-0049 El portal pasa a ser un área de un hub: la raíz es un menú de áreas, las pantallas cuelgan de /chargeability, el periodo y el corte suben a la banda de marca y las secciones se parten en dos bloques"
slug: adr-0049-portal-como-area-de-un-hub
status: accepted (2026-11-26)
last_updated: 2026-12-03
tags: [decision, cargable, ui, navegacion, hub]
---

# ADR-0049 El portal deja de ser la aplicación y pasa a ser un área

> **Estado sobre la base del 2026-12-03** (ADR-0051): la decisión se cumplió y **el hub lo implementó el equipo**, con más alcance del que esta ADR previó: `frontend/src/lib/modules.ts` + `components/hub/`, con cinco áreas (Chargeability, HC Plan, Talent Acquisition, Attrition y Supply & Demand en pausa) y no una sola activa. Las rutas del área están en inglés (`/chargeability/focus|hours|analysis|ask`) y las pantallas Explore, Evolution, Alerts y Quality salieron del portal.

Van a convivir varios proyectos de RR. HH. de Iberia —chargeability, el plan de plantilla y los que vengan—, y hasta
hoy este portal ocupaba la raíz: `/` era el resumen de chargeability. Con un segundo proyecto delante, la raíz tiene
que **elegir**, y un portal que se queda con la puerta de entrada obliga a cualquier otro a colgar de un sitio raro.

El empujón vino de la demo de un compañero (**HR Hub · Iberia**), que ya había reordenado estas mismas pantallas:
menú inicial con una tarjeta por área, el portal bajo `/chargeability`, el periodo y el corte en una cabecera, y los
filtros y las secciones juntos en el lateral. Se integra lo que resiste una medición y se descarta lo que no.

## Decisión

1. **La raíz es el hub, no un portal.** `/` enseña una tarjeta por área de RR. HH. (`components/pages/HubPage.tsx`),
   con la banda de marca arriba y nada más: ni secciones, ni periodo, ni corte, porque esas tres cosas son de **un**
   área. El `layout` de la raíz se queda en el `<html>` y el armazón se muda a `chargeability/layout.tsx`, así que la
   segunda área traerá el suyo sin pelearse con este.
2. **Un área sin motor no enseña ni una cifra.** La tarjeta de Chargeability lleva su titular de verdad —el último
   corte servido por `GET /api/cargable/report`, con la variación frente al objetivo y la tendencia por corte en un
   *sparkline*—; las demás llevan su nombre, una frase de qué contestarán y la etiqueta **«Aún no integrada»**. Un hub
   que inventa el titular de un área que no calcula deja de ser útil el primer día que alguien lo comprueba, y aquí la
   regla de «ninguna cifra inventada» vale igual que dentro del portal. Si la API no responde, la tarjeta lo dice y
   sigue llevando a su sitio.
3. **El portal cuelga de `/chargeability`, y el prefijo lo pone una línea.** `lib/cut.ts` exporta `AREA` y
   `areaPath()`, y `href()` los aplica; las páginas **siguen escribiendo rutas relativas al área** (`/foco`, `/horas`,
   `/` para el resumen). Mover el área de sitio es cambiar una constante, no cuarenta enlaces repartidos por nueve
   ficheros. Se eligió `/chargeability` —y no `/cargable`— porque es el nombre con el que el área aparece en el hub
   compartido y el que ya usa la demo del compañero: dos equipos apuntando al mismo sitio.
4. **El armazón se parte en dos: una cabecera a lo ancho y un lateral de cromo.** Arriba, la banda de marca de
   ADR-0047 §1 —sigue siendo el **único fondo oscuro** y sigue sin tocar ninguna cifra— con la vuelta al hub
   («← Todas las áreas»), el nombre del área y **el periodo y el corte**. Es pegajosa, para que el corte que se está
   mirando esté a la vista en cualquier punto de una tabla larga. El periodo y el corte mandan sobre el área entera:
   en el lateral, entre los filtros de la pantalla, parecían un filtro más.
5. **Las secciones, en dos bloques con su rótulo.** «Para empezar» —Resumen, Foco, Análisis, Consulta— es lo que se
   abre sin saber todavía qué se busca; «Y además» —Explorar, Evolución, Alertas, Cargar— es lo que se usa cuando ya
   se sabe. Eran ocho seguidas y la primera y la octava pesaban igual, así que la lista había que leerla entera para
   elegir. Calidad y Mi panel siguen en el pie (ADR-0045, ADR-0047 §4). En un móvil los dos bloques van en la **misma
   fila** que se desplaza, separados por una línea: dos filas de pestañas cuestan demasiada altura.
6. **Lo que NO se copia: los filtros por encima de las secciones.** La demo del compañero pone el bloque de filtros
   arriba del lateral y las secciones debajo, y con sus cuatro secciones y sus cuatro filtros funciona. Aquí no:
   medido en Foco, el panel de la página ocupa **1.113 px**, así que el menú de secciones quedaba a **1.129 px** de
   desplazamiento. Es exactamente el error que ADR-0047 §7 corrigió en el móvil (~1.190 px antes de la primera cifra),
   y en una columna se mide igual de mal. Las secciones van **primero** y el panel debajo.
7. **Lo que tampoco se copia: quitar la evidencia.** La demo del compañero no tiene **ni un solo** `<details>` en sus
   8,6 MB: ningún «Ver cálculo», ninguna «Causa». Simplifica las pantallas y se lleva por delante lo que sostiene a
   este producto (ADR-0045, ADR-0048 §3): una cifra que no se puede abrir no se puede defender en una reunión. Los 269
   «Ver cálculo» y los 23 «Causa» se quedan, plegados, donde están.
8. **El idioma sigue en español, de momento.** El hub del compañero está en inglés. Cambiar el portal es reescribir
   cada texto, cada ayuda y cada título de evidencia, y la decisión se toma cuando el hub tenga de verdad más de un
   área dentro, no antes. Los nombres de las áreas sí van como los escribió él —son nombres propios de proyectos de
   otros equipos—, con el resto de la pantalla en español.
9. **La demo y el documento de revisión se mudan con el portal** (ADR-0048). `demo.mjs` captura también el hub (la
   raíz es una pantalla más, y es la que abre la demo), y sus claves son las rutas **absolutas**, las mismas que el
   portal escribe en sus enlaces. `comprobar.mjs` comprueba además que desde el área se vuelve al hub.

## Medido

- Foco, lateral: panel de la página **1.113 px**; con los filtros arriba, las secciones empezaban a **1.129 px**.
- Móvil (390 px): cabecera **107 px** + tira de secciones **59 px** = 166 px de armazón, y el primer título a
  **190 px**, frente a los 186 px de ADR-0047 §9. La vuelta al hub y la banda de marca cuestan 4 px.
- Enlaces internos: **9 ficheros**, todos a través de `href()`; solo dos enlaces sueltos necesitaron `areaPath()`.

## Consecuencias

- La segunda área se añade sin tocar este portal: una carpeta bajo `app/`, su `layout` y una tarjeta en `AREAS`.
- La portada deja de ser el resumen de chargeability, así que un enlace viejo a `/` ya no cae donde caía. No hay
  enlaces publicados fuera de esta máquina, así que no se monta una redirección que haya que mantener.
- El hub depende de la API de chargeability para su titular: si el motor está parado, la tarjeta lo dice.
- Una pantalla más que capturar en la demo (49 → 50).

## Alternativas descartadas

- **Dejar el portal en la raíz y poner el hub en `/areas`.** La puerta de entrada se la queda quien llegó primero, y
  cada proyecto nuevo hereda una jerarquía que no significa nada.
- **`basePath` de Next.** Mueve la aplicación ENTERA, hub incluido, que es justo lo que no se quiere: el hub tiene que
  vivir por encima de las áreas, no dentro de una.
- **Copiar el lateral del compañero tal cual** (filtros arriba, secciones abajo). Medido arriba: 1.129 px.
- **Pasar el portal a inglés ya.** Es reescribir toda la copia para un hub que todavía tiene un área dentro.
- **Quitar los «Ver cálculo» para simplificar las vistas.** Es lo único que no tiene ningún otro cuadro de mandos.
- **Repetir el titular de cada área con cifras de ejemplo** para que el hub se vea lleno. Una cifra de adorno en una
  portada es una cifra que alguien va a citar.

## Up

[[00-decisions-MOC]]
