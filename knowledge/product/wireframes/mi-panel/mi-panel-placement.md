---
type: product
title: "Mi panel: ubicación y anatomía (propuesta de wireframes, rev a)"
slug: mi-panel-placement
status: draft (pendiente de revisión de controller)
last_updated: 2026-11-16
tags: [wireframes, panel, navegación]
---
# Mi panel: dónde vive, dónde se añade y cómo se ve

Contrato de datos: [ADR-0042](../../../decisions/adr-0042-mi-panel.md) (tarjeta = definición, recálculo sin LLM, `stale` sin cifras, `source_line`, `pin_formats`). Esta nota fija solo la ubicación y la anatomía; los wireframes (`index.html`) dibujan cada decisión `P-xx`.

## Decisiones

| id | Decisión | Por qué |
|---|---|---|
| **P-01** | **«Mi panel» es la primera fila del grupo «Panel» que ya existe en la barra lateral** (Mi panel · Resumen · Alertas). No hay sección nueva ni entrada en la barra superior. En el móvil está en el mismo sitio, dentro de «Menú». | El grupo «Panel» ya es «las pantallas donde se mira el cierre»; una fila más no cambia la estructura. El CG Lead abandona con más de 2 clics (P1): hace falta un clic desde cualquier página. Va primera porque es la única pantalla del grupo hecha por el propio usuario. |
| P-02 | **Ni en el menú de usuario ni como pestaña de lente.** | El menú de usuario es cuenta y administración: tiene 2 clics y está oculto, y pocos lo encontrarían. Las pestañas de lente son niveles de gestión (CG Lead → Responsable); Mi panel mezcla tarjetas de varias lentes y de Consulta, así que una pestaña haría creer que es una lente más. |
| **P-03** | **Consulta: el botón va en la fila del veredicto, justo después de «● Verificada»** (encima de «Ver cómo se calculó»). Es un botón secundario con borde, de 32 px y con icono. Solo aparece si la respuesta trae `pin_formats`. | Fijar es una consecuencia de la verificación (el servidor solo fija respuestas verificadas con gráfico, tabla o KPI), así que el botón va junto a la prueba. No usamos una barra que aparece al pasar el ratón porque falla con el tacto y con el teclado. Tampoco es el botón principal: el principal de `/ask` es enviar. |
| P-04 | **Formato.** Si hay un solo formato, se añade al instante. Si hay varios, se abre un menú pequeño: «Toda la respuesta» · «Solo el gráfico» · «Solo la tabla» · «Solo las cifras clave». | Corresponde a `format: all\|chart\|table\|kpi`. Sin preguntar cuando no hay nada que elegir. |
| P-05 | **Respuesta que no se puede fijar** (ISSUE-182, depende de un turno anterior): el botón sale desactivado y el motivo se ve, no se esconde en un tooltip. Las respuestas sin verificar, de aclaración o «Sin fuente» no tienen botón. | Un botón que falla al pulsarlo engaña. Un botón oculto sin explicación genera tickets. |
| **P-06** | **Lente: el botón va en la cabecera de la página, a la derecha del título** (en el móvil, a todo el ancho debajo de la pregunta). Fija la sección de cabecera (bandas de KPI) con los filtros de lente y los globales activos. La definición depende de los filtros: si cambia un filtro, el botón vuelve a «Añadir a mi panel»; si vuelven a ser filtros ya fijados, muestra «En tu panel». | La cabecera es propia de cada lente. La barra de filtros, en cambio, es un componente compartido (alertas, explorador, Missing Rev) y el botón se colaría en páginas sin lente. Que el botón cambie con los filtros enseña que lo que se guarda es *esta vista con estos filtros*. |
| **P-07** | **Confirmación en línea, sin toast.** El botón pasa a «En tu panel» (marca, estado pulsado) y debajo sale una línea `role="status"`: «Añadida a Mi panel: *título o línea de origen*. Se recalcula con cada cierre; no guarda las cifras de hoy.» + «Abrir Mi panel» + «Deshacer». Si ya estaba guardada: «Ya estaba en tu panel» + «Abrir Mi panel». | El portal no tiene toasts. Reutiliza el patrón de FeedbackBar («Gracias: anotado como útil»). Además, la frase enseña el modelo (definición, no foto) en el momento exacto en que se crea la tarjeta. |
| P-08 | **Anatomía común de tarjeta:** etiqueta de tipo · título que se puede renombrar · **línea de origen inmutable** · cuerpo · pie con «Cierre Sep FY27» + «Cómo se calculó» + el camino de vuelta. Las acciones van en un menú «⋯» (con icono SVG): Cambiar nombre · Subir · Bajar · Quitar del panel. | Si alguien llama «Revenue NS» a una tarjeta de Sales, la línea de origen (que el usuario no puede editar) sigue diciendo la verdad. |
| **P-09** | **Consulta frente a lente.** *Consulta*: etiqueta «Consulta» e icono de burbuja, origen «De tu pregunta: «…»», el gráfico o la tabla igual que en la respuesta (con «Ver datos») y vuelta «Abrir en Consulta». *Lente*: etiqueta «Lente · Responsable» e icono de rejilla, chips de filtro de solo lectura (sin ×), una banda de 4 KPI a tamaño de título (en el móvil, en una columna) con vs plan y vs LFY, sin cifra héroe, y vuelta «Abrir la lente» con los mismos filtros. | Se distinguen por la forma y por el origen, no por el color. La cifra héroe es exclusiva del Revenue de cada lente (`.impeccable.md`), y el panel no es una lente. |
| **P-10** | **Tarjeta que no se puede recalcular:** se ve el mismo marco, con el título y el origen, y una caja discontinua (el estilo vacío de las lentes) con el mensaje del backend, «Esta tarjeta ya no se puede recalcular: …», y una frase: «No mostramos la última cifra conocida: sería de otro cierre.» Acciones: «Preguntar de nuevo en Consulta» (o «Abrir la lente») · «Quitar del panel». No se usa color de alerta y la tarjeta mantiene su posición. | No negociable 6: nunca una cifra inventada ni vieja. No es una alerta de negocio, así que no usa la familia `status-*` ni los colores de dinero. |
| P-11 | **Una sola columna, en el orden del usuario,** dentro de `max-w-6xl`. Subir y Bajar mueven la tarjeta y lo anuncian («movida a la posición 2 de 4»). Quitar pide confirmación dentro de la propia tarjeta. Renombrar se hace en línea (Intro guarda, Esc cancela). | Con dos columnas, «subir» deja de tener un sentido claro y las tablas anchas no caben. El orden es la única preferencia del usuario y tiene que leerse sin ambigüedad. |
| **P-12** | **Cabecera de la página:** «Mi panel» · píldora con la etiqueta del cierre «Cierre Sep FY27» · entradilla «Cada tarjeta guarda la pregunta o la vista, no las cifras» · «4 de 50 tarjetas». Cada tarjeta se recalcula por separado y, mientras tanto, muestra un esqueleto con «Recalculando con el cierre Sep FY27…». **Estado vacío:** explica en dos columnas cómo añadir desde Consulta y desde una lente (con el botón real dibujado); el botón principal es «Hacer una pregunta»; también hay preguntas sugeridas. | Si el cierre se ve una sola vez arriba y otra en cada pie, ninguna tarjeta parece una foto. El panel pide una tarjeta cada vez (ISSUE-182), así que la carga es progresiva y honesta. |

## Qué pondría cada persona

| Persona | Tarjetas probables |
|---|---|
| P1 · CG Lead | Gap de Revenue vs plan por Sub-CG (gráfico de Consulta) · cabecera de la lente CG Lead sin filtros · cabecera Responsable de cada bloque al que pedirá cuentas · «¿Qué clientes explican la caída de Sales en Life Sciences?» (tabla). Mi panel se convierte en su página de 2 minutos antes del comité. |
| P2 · Responsable (NS, JC…) | Cabecera de la lente Responsable = su bloque · sus 5 clientes con más desviación de Sales vs plan (tabla con B2B) · lente Top Clients con Cliente = su cuenta clave. |
| P3 · Líder de cluster / Mid Market | Lente Mid Market con Segmento = Accenture Edge y MM-Cluster = el suyo · «CCI% por MM-Cluster en Accenture Edge» · lente Clusters con su Sub-Ind. |
| P4 · Controller / PMO | Es quien menos lo usará: Missing Rev por Service Group · «clientes con Missing Rev > 100 k$». Calidad y Reconciliación **no se pueden fijar** en v1; puede ser una petición futura. |

## Riesgos

1. **Duplicar las lentes.** Si se pudiera fijar una lente entera, el panel sería una copia peor de la lente. *Mitigación:* una tarjeta de lente equivale a una sección (la cabecera por defecto) y siempre lleva «Abrir la lente».
2. **Desorden y lentitud.** Hay hasta 50 tarjetas y cada una es una ejecución del motor (ISSUE-182). *Mitigación:* recálculo progresivo con esqueleto por tarjeta, el contador «n de 50» siempre visible y un render por lotes si el uso real lo pide.
3. **Tarjetas que parecen viejas.** El usuario puede pensar que una definición es una foto, o al revés. *Mitigación:* el cierre se muestra en la cabecera y en cada pie, la fecha de creación aparece solo en «Cómo se calculó» y nunca junto a una cifra, y las tarjetas rotas no enseñan la última cifra.
4. **Cambio silencioso de significado.** Una tarjeta fijada con Periodo = Q1 se queda en Q1 para siempre, y una fijada sin periodo sigue al cierre. *Mitigación:* todo filtro, incluido el periodo, aparece en la línea de origen. Sin filtro de periodo, el pie dice «Cierre Sep FY27».
5. **Unidades vecinas.** Tarjetas en k$ y en k€ quedan juntas. *Mitigación:* la unidad va pegada a cada cifra y en la cabecera de cada columna, vs LFY siempre lleva la etiqueta «GILC en moneda local (k€)» y B2B se muestra como número (0,45).
6. **Nombres que mienten.** Un título renombrado puede describir mal la cifra. *Mitigación:* la línea de origen es inmutable (P-08).
7. **Nombres que se pisan.** El grupo se llama «Panel» y la fila «Mi panel». Si molesta, el grupo puede llamarse «Seguimiento» sin tocar la estructura (pregunta abierta, no bloquea).

## Lo que decidimos no hacer (y por qué)

- **Toasts:** no existen en el portal y desaparecen antes de que un lector de pantalla los lea entero.
- **Rejilla de dos columnas con tamaños:** el orden se vuelve ambiguo y aparecen controles de tamaño que nadie pidió.
- **Arrastrar y soltar:** solo funciona con ratón. Subir y Bajar sirven con teclado y en el móvil; arrastrar se puede añadir más tarde encima.
- **Fijar desde la barra de filtros:** es compartida y el botón aparecería en páginas sin lente.
- **Modo oscuro en producto:** el portal es solo claro (`color-scheme: light`). Los tokens oscuros del tablero son una **propuesta** para revisar, no una decisión.

## Up

[[00-product-MOC]]
