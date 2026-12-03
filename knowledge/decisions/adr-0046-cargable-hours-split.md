---
type: decision
title: "ADR-0046 Split de horas del Chargeability Monitor: dos medidas por fila (dónde está el volumen y cuánto pesa dentro) y la industria como última parada porque no hay cliente"
slug: adr-0046-cargable-hours-split
status: accepted (2026-11-24)
last_updated: 2026-12-03
tags: [decision, cargable, hours, ui]
---

# ADR-0046 Dónde están esas horas

> **Estado sobre la base del 2026-12-03** (ADR-0051): la decisión sigue en pie y la hoja Hours existe, rehecha por el equipo dentro de `app/cargable/report.py` (`report.hours`, `HOURS_CATS` / `HOURS_DIMS`) a partir del HTML demo del 25 de noviembre: las dos medidas por fila se llaman ahí `share` (dónde está el volumen) y `weight` (cuánto pesa dentro). La ruta es `/chargeability/hours`.

«A dónde van las horas» (ADR-0044 y el §11 del diagnóstico) contesta de qué está hecho el tiempo no cargable de un
perímetro: BD, MD&I, M&O, S&U, PD&R y la ausencia aparte. La pregunta siguiente es la que se hace en una reunión en
cuanto se ve un 6,3 % de banquillo: **¿dónde están esas horas?** Y no se podía contestar sin abrir seis pantallas.

## Decisión

1. **Una pantalla por categoría, no una tabla más.** `GET /api/cargable/hours?cat=S%26U&path=…` (`views.hours_split`,
   pantalla `/horas`) parte las horas de UNA categoría por **todas las dimensiones a la vez**: unidad organizativa,
   Management Level Group, Management Level, país, Job Family Group e industria. Se llega clicando la categoría en la
   barra de «a dónde van las horas», en Foco, en Resumen y en Explorar: el gesto natural era clicar y no llevaba a nada.
2. **Dos cifras por fila, y no son la misma pregunta.** `pct` son esas horas sobre las horas disponibles **de la fila**
   (cuánto pesa la categoría ahí dentro) y `share` qué parte de las horas del nodo **se concentra ahí** (dónde está el
   volumen). En el 15/11, S&U por industria: *Financial Services* tiene el 31,4 % de las horas con un peso del 5,1 %, y
   *Cross Industries* el 21,8 % de peso con el 2,1 % del volumen, porque son 64 FTE. Ordenar por una u otra cambia a
   quién se revisa primero, así que se enseñan las dos, cada una con su barra y su número.
3. **La serie entera, no solo la foto.** La pantalla trae la categoría corte a corte (`cuts`), que es lo que distingue
   «siempre ha sido así» de «ha pasado esta quincena» (S&U de Iberia: 8,3 % → 6,3 % en cinco cortes). Un corte donde el
   nodo no existía **se salta**: no se rellena con un cero para que la línea quede continua.
4. **La industria es la última parada, y se dice en la pantalla.** El extracto trae 11 identificadores y **ninguno es el
   cliente**, ni el proyecto ni la persona (spec §2.1); tampoco lo trae ningún otro fichero de la carpeta. En vez de
   dejar al lector buscando un nivel de detalle que no existe, el bloque de industria lo dice y nombra lo que haría
   falta: un extracto con cliente por hoja y estas mismas horas. El payload lo lleva en `deepest`.
5. **Ninguna cifra nueva.** Todo sale de `kpis.aggregate`: las columnas de horas de cada categoría ya venían por hoja
   (`bd_hrs`, `mdi_hrs`, `mo_hrs`, `susp_hrs`, `pdr_hrs`, `absence_hrs`) y el porcentaje es el que ya calcula `kpis`.
   `share` es la única división propia, y es un reparto, no un KPI. Un test contrasta cada bloque con el total del nodo
   y otro con lo que enseña `views.summary`.
6. **Sin caché, a propósito.** El perímetro cambia en cada clic (cualquier nodo × seis categorías), así que una caché
   como la del Análisis acertaría poco y ocuparía mucho. Medido: 0,9-1,6 s en Total Iberia (seis dimensiones más los
   cinco cortes de la serie) y ~0,6 s en un nodo, sobre el mismo orden de magnitud que Foco (0,7 s).
7. **La ausencia se puede recorrer igual, pero viaja marcada.** `outside_base: true`: está fuera de la base de horas
   disponibles, así que la pantalla no la presenta como un trozo del 100 % como las demás.

## Consecuencias

- De «Finance tiene 11,6 % de S&U» a «y está en estas unidades, estos niveles y estas industrias» sin cambiar de
  pantalla ni perder el perímetro.
- La pregunta «¿y por cliente?» tiene ahora una respuesta escrita en el sitio donde se hace, en vez de una ausencia.
- Dos medidas a la vista obligan a decir con cuál se ordena, que es la misma honestidad que los tres rankings de Foco.

## Alternativas descartadas

- **Una sola medida (el volumen).** Esconde a las unidades pequeñas con el peso más alto, que son justo las que se
  arreglan antes.
- **Cruzar con el extracto de ventas (Book1) para poner clientes.** Son horas frente a ingresos, con perímetros y
  fechas distintas: pegaría una lista de clientes debajo de unas horas que no son suyas.
- **Dejar el clic sin destino y explicar las categorías en un texto.** Es lo que había; nadie lee el texto.

## Up

[[00-decisions-MOC]]
