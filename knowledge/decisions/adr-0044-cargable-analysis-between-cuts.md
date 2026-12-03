---
type: decision
title: "ADR-0044 Análisis entre cortes del Chargeability Monitor: subárbol, identidad mix/tasa y ruido sin umbrales nuevos"
slug: adr-0044-cargable-analysis-between-cuts
status: accepted (2026-11-24)
last_updated: 2026-12-03
tags: [decision, cargable, analysis, alerts]
---

# ADR-0044 Análisis entre cortes: lo que una sola foto no dice

> **Estado sobre la base del 2026-12-03** (integración del paquete del equipo, ADR-0051): la decisión sigue en pie y las cuatro preguntas están vivas, pero **la implementación es otra**: viven en `app/cargable/report.py` (`report.analysis`, con su propia caché por corte y filtros), no en un `analysis.py` propio. Lo que NO está en la base nueva: el primitivo `by_node` como función aparte y el **ruido propio del nodo añadido a las alertas** (`alerts.evaluate(..., noise=...)`). Siguen en la rama anterior, commit 897e29b.

El portal contestaba bien «¿cómo va X en este corte?». Las cuatro preguntas que aparecen siempre en una reunión
—¿es crónico o de hoy?, ¿hemos mejorado o ha cambiado la composición?, ¿qué esconde un agregado sano?, ¿a quién reviso
primero?— no se pueden contestar con una foto, y el portal tenía cinco cortes guardados sin usarlos para eso.

## Decisión

1. **Módulo propio `app/cargable/analysis.py`**, no más código en `views.py` ni en `focus.py`. Como ellos, **no calcula
   cifras**: agrega con `kpis.aggregate` + `with_effective_goal`. Cuatro funciones puras sobre una lista de cortes
   (`chronicity`, `mix_vs_rate`, `misleading`, `priorities`) más `volatility`, y una caché con el patrón de
   `alerts.evaluate_for` (clave: raíz del repositorio + los `load_id` + periodo + fecha de `hidden_units.yaml`).
2. **El primitivo es el SUBÁRBOL, no el camino exacto de la hoja.** `aggregate(by=["node_path"])` agrupa por el camino
   completo de cada hoja, que es solo la gente colgada de ese nodo (los «(directos)» de `views.tree`): así medido,
   *Digital Core* da 60,3 % en vez de 88,8 %. `analysis.by_node` cuenta cada hoja una vez por cada antepasado hasta
   `MAX_DEPTH=2`. Contrastado contra `views.by_service` y `views.tree`: cero diferencias.
3. **Un nodo de profundidad 1 conserva el objetivo OFICIAL.** `with_effective_goal` gana una rama para
   `by=["node_path"]`, porque un nodo de profundidad 1 **es** un servicio L3 sin filtrar (spec §2.3). Sin ella, la
   pantalla nueva habría dado a los servicios el objetivo dinámico y habría discrepado de las demás sobre el mismo
   servicio. Ningún otro punto del código agrupaba por `node_path`, así que no cambia ninguna cifra ya publicada.
4. **La descomposición mix/tasa es una identidad, y lo que no cuadra se declara.**
   `R₁ − R₀ = Σ w₁ᵢ(r₁ᵢ − r₀ᵢ) + Σ (w₁ᵢ − w₀ᵢ)r₀ᵢ` sobre las unidades presentes en los dos cortes. La variación total se
   toma del **total real**, no de la suma de las partes, y la diferencia (unidades que entran o salen, y las no
   mostradas) va en `residual_pp`. **Nunca se reparte a escondidas**: si no cuadra, se ve.
5. **Una sola lista de prioridad, con el criterio escrito.** `persistent_hrs = déficit × cortes por debajo ÷ cortes`.
   Una multiplicación explicable en una frase, no un índice con pesos elegidos a dedo; el déficit crudo viaja al lado
   para poder discrepar del orden. Es la respuesta al «los tres rankings no coinciden» que Foco deja abierto, y la
   decisión de criterio queda a la vista en vez de dentro de una fórmula.
6. **El ruido propio del nodo NO cambia ningún umbral.** `volatility` mide la desviación típica de los saltos de
   chargeability entre cortes consecutivos (≥3 cortes) y viaja en cada alerta y en cada fila de cronicidad. Sirve para
   leer una caída contra la historia de **ese** nodo (σ 7,8 pp en una unidad de 38 personas frente a σ 0,9 pp en una de
   4.331), no para filtrar alertas: validar los umbrales sigue siendo una decisión de negocio (duda abierta 4), y hay un
   test que fija que con y sin ruido saltan exactamente las mismas alertas con la misma severidad.
7. **Coste acotado a propósito.** Las alertas se calculan **al publicar**, así que el ruido se mide con `chg_by_node`,
   un atajo que solo calcula `Σ chg_hrs / Σ std_hrs`: añade 0,27 s (PTD) y 0,24 s (QTD) sobre los ~11,2 s de cada
   periodo de alertas (2,3 %), de modo que los **32,6 s medidos** del extracto al portal pasan a ~33,1 s en vez de
   crecer segundos. El análisis completo no se paga al publicar: se calienta al arrancar (4,4 s por periodo) y se sirve
   de caché en ~70 ms. Un test contrasta el atajo con el camino largo nodo a nodo.
8. **La pantalla no sigue al corte elegido.** `GET /api/cargable/analysis` no acepta `as_of`: el análisis es la serie
   entera. La pantalla lo dice en su cabecera, para que nadie lea una tabla creyendo que es del corte del selector.

## Consecuencias

- La pregunta «¿esto es nuevo?» se contesta sin abrir cinco pestañas, y «crónico», «nuevo», «mejora» y «empeora» dejan
  de ser interpretación del lector.
- El agregado sano deja de esconder: *Digital Core* aparece el primero de la lista de lo que esconde (+0,1 pp fuera,
  −4.750 h dentro) sin que nadie tenga que tropezarse con ello.
- Una unidad puede mejorar su cargable y aun así restarle a Iberia (*Song*, −0,51 pp por mix): eso ya no se lee como un
  empeoramiento suyo.
- Queda una tentación que esta ADR rechaza explícitamente: usar el ruido para silenciar alertas. Mientras los umbrales
  no estén validados por negocio, el ruido informa; no decide.

## Alternativas descartadas

- **Meterlo en `views.py`.** Habría mezclado «una foto» con «una serie», que es justo la distinción que la pantalla
  necesita enseñar.
- **Un índice de prioridad con pesos** (déficit × tamaño × cronicidad normalizados). Ordena parecido y no se puede
  explicar en una reunión; el criterio dejaría de ser discutible, que es precisamente lo que no interesa.
- **Que el ruido ajustase los umbrales.** Sería inventar una decisión de negocio dentro del código, y además invisible.

## Up

[[00-decisions-MOC]]
