---
title: Guion de demo — escaparate en Castellana (20 min)
status: ensayado 2026-10-27 sobre el portal en vivo (1440×900, cierre Sep FY27)
sources: ../sources/meetings/2026-10-26-modelo-agentico-comites-product.md; docs/design/16-LENS-DESIGNS.md
---

# Guion de demo — sesión de Castellana

## Chuleta (1 página)

Portal `http://localhost:3001` · cierre **Sep FY27, un solo mes** · cifras en k$ con 2 decimales.

| # | Min | URL | Una frase |
|---|---|---|---|
| 1 | 0:00–2:30 | `/lens/cg-lead` | "Esto lee el CG Lead dos minutos antes del comité: Revenue 68.491,32 k$, **−5.372,28 k$** frente a plan, y de eso **−5.072,19 k$** es plan de pequeñas cuentas sin cliente." |
| 2 | 2:30–5:00 | `/lens/responsable` → `?block=JMP` | "Cada responsable ve su bloque: NS −1.438,61 k$ y SANOFI explica el 86,69 %; JMP tiene 477,20 k$ de Missing Rev por perseguir." |
| 3 | 5:00–7:00 | `/alerts` y `?lens=cg-lead` | "Alertas por excepción, deterministas y sin email: 36 en total, 11 para CG Lead, 9 para Responsable; la campana avisa una sola vez por cierre." |
| 4 | 7:00–10:30 | `/ask` | "Preguntas en lenguaje natural: el LLM explica, el motor calcula." (3 preguntas abajo) |
| 5 | 10:30–12:00 | `/explore/sub-cg?path=LS` | "Todo número baja a su fórmula sobre Book1: LS = 1.490 filas, SANOFI = 150 filas." |
| 6 | 12:00–13:30 | `/cierre/borrador` | "El comentario de cierre sale escrito con las cifras del motor; lo que este extracto (Book1) no incluye es un hueco resaltado (16 huecos)." |
| 7 | 13:30–16:00 | `/config`, `/config/usuarios`, `/lens/clusters` (final de página) | "Umbrales del negocio, provisionales, con impacto antes de guardar; y lo que no existe se dice 'Sin fuente'." |
| 8 | 16:00–18:00 | menú **Agentes** (barra lateral) | "Esto es lo que ya hace Fase 1 (Consulta, Diagnóstico); a lo que podemos llegar: Previsión, Simulación, Estrategia, Talento y Seguimiento. Las ideas, en la pizarra." |

Colchón: 2:00 → **20:00**.

**3 preguntas de Consulta** (una cada vez, esperar la respuesta; 15–30 s cada una):

1. `¿Cómo va el Revenue total de SPP frente al plan?` → **−5.372,28 k$**.
2. `¿Qué Sub CG tiene peor Revenue frente al plan?` → **LS, −1.166,70 k$** (SANOFI −1.247,20 k$).
3. `¿Qué clientes explican la caída de Sales vs plan en Life Sciences?` (es el primer botón sugerido) → **Sales −5.678,29 k$**, SANOFI −2.455,34 k$.

Reserva: CCI% (30,57 % frente a 32,61 %, −2,03 pp), Missing Rev (1.253,61 k$), backlog (1.098.223,89 k$).

**No tocar en la sala:** Guardar, Eliminar, los desplegables y fechas de `/missing-rev` (son editables y guardan), "Redactar en prosa (beta)".

---

**Objetivo de la demo:** el portal es un **escaparate de capacidades**: demostrar a lo que podemos llegar (un informe distinto por nivel de responsabilidad, alertas tempranas, consulta en lenguaje natural, borrador de cierre) y qué viene después (las 7 funciones de agente y el ciclo oportunidad → venta). No es una herramienta de sesión: las ideas del grupo (su "lista de Reyes Magos": qué quiere cada uno, qué datos hacen falta, cómo se podría hacer) se recogen **en la pizarra**, no en el portal (ADR-0037).

**Duración:** 20 min de demo (18 min de guion + 2 de colchón); después, las ideas en la pizarra.

## Antes de entrar en la sala (checklist, 10 min)

1. **`claude` → `/login`** en el portátil, antes de nada. Consulta usa el CLI de Claude: si no hay sesión responde "Consulta no disponible: Not logged in". Comprobarlo lanzando una pregunta de prueba **desde el ejecutor directo** (no desde `/ask`, que guarda historial):
   `cd backend && uv run python -c "from app.consulta.runner import run_consulta as r; x=r('¿Cuánto Missing Rev hay?',{},[]); print(x.answer_md)"` → debe decir 1.253,61 k$.
2. **`make dev` desde tu propia terminal** (no desde un proceso en segundo plano): levanta API `127.0.0.1:8000` y portal `http://localhost:3001` (Ctrl-C para ambos). Esperar a que `http://localhost:3001` devuelva 200. Comprobar `GET http://127.0.0.1:8000/api/me`: el usuario que sale tiene que tener `"role":"admin"` para ver **Configuración** y **Usuarios y bloques** (`SPP_ADMINS` o `backend/config/users.yaml`).
3. **Abrir las pestañas en este orden** (cada una carga una vez para que no compile en directo; en el ensayo `/ask` tardó 11 s, `/alerts` y `/config` 5,5 s la primera vez):
   `/lens/cg-lead` · `/lens/responsable` · `/alerts` · `/ask` · `/explore/sub-cg` · `/cierre/borrador` · `/config` · `/lens/clusters`.
4. **Cierre cargado:** en `/lens/cg-lead` debe poner "Total SPP PRD · Sep FY27 · mes" y Revenue **68.491,32 k$**. Si el número es otro, las cifras de este guion ya no valen.
5. **Zoom del navegador al 100 %** (el ensayo y las capturas son a 1440×900), ventana a pantalla completa, sin barra de favoritos.
6. **Notificaciones apagadas:** No molestar de macOS, Teams, Outlook y Slack cerrados.
7. **Pizarra lista** (rotuladores, y la línea del ciclo de vida de abajo dibujada). El portal no recoge ideas: no hay nada que preparar ni borrar en él.
8. **No ensayar con `/ask`:** cada pregunta se guarda en el historial del usuario. En la sala sí se usará y quedará el historial del presentador; después se puede borrar desde "Conversaciones". Hoy el historial ya tiene una conversación de ayer ("¿Qué clientes explican la caída de Sales vs plan en Life Sciences?").
9. **La campana de avisos está a 0 sin leer** (25 avisos, todos leídos): se abre y se ve la lista, pero sin punto de aviso. No hay botón para volver a marcar como no leído; decirlo así.

## Mapa de la demo

| # | Minutos | Nivel / pieza | URL |
|---|---|---|---|
| 1 | 0:00–2:30 | CG Lead, "Briefing de comité" | `/lens/cg-lead` |
| 2 | 2:30–5:00 | Responsable, "Mi cartera" (NS y JMP) | `/lens/responsable`, `?block=JMP`, `/missing-rev` |
| 3 | 5:00–7:00 | Alertas agrupadas por regla, filtro por nivel y campana | `/alerts` |
| 4 | 7:00–10:30 | Consulta, 3 preguntas | `/ask` |
| 5 | 10:30–12:00 | Explorador hasta la fórmula de Book1 | `/explore/sub-cg` |
| 6 | 12:00–13:30 | Borrador del comentario de cierre | `/cierre/borrador` |
| 7 | 13:30–16:00 | Configuración, usuarios y bloques, "Sin fuente" | `/config`, `/config/usuarios`, `/lens/clusters`, `/lens/mid-market` |
| 8 | 16:00–18:00 | Límites honestos, peticiones y menú de agentes ("a lo que podemos llegar") | barra lateral → Agentes |

Tiempos de carga medidos en el ensayo (pestaña en frío): `/lens/*` 1,7–3 s, `/alerts` 5,5 s, `/ask` 11,5 s, `/explore` 3,6 s, `/config` 5,5 s, `/cierre/borrador` 5,3 s. Con las pestañas precargadas, todo es inmediato salvo Consulta.

## Paso 1 — CG Lead: "Briefing de comité" (2:30)

- **URL:** `http://localhost:3001/lens/cg-lead`
- **Qué decir:** "Esto es lo que lee el CG Lead dos minutos antes del comité: dónde estamos frente al plan, qué se tuerce y qué llevo. Un informe que vale para todos no vale para nada, por eso cada nivel tiene el suyo: las pestañas de arriba (CG Lead, Top Clients, Clusters, Mid Market, Responsable) son los niveles."
- **Qué debe notar el público (cifras de pantalla, Total SPP PRD · Sep FY27 · mes):**
  - Revenue **68.491,32 k$**, vs plan **−5.372,28 k$ (−7,27 %)**, vs LFY +0,83 %. Debajo: Rendimiento **−300,09 k$** y Pequeñas cuentas **−5.072,19 k$**. Mensaje: casi toda la desviación es plan de cartera sin cliente, no rendimiento ni error de mapeo.
  - CCI% **30,57 %**, −2,03 pp vs plan, −2,51 pp vs LFY (REVISAR). Sales **31.116,94 k$** (rendimiento −11.345,98 k$, −27,41 %; total −40.353,54 k$, de ellos −29.007,56 k$ de pequeñas cuentas). Missing Rev **1.253,61 k$** (ALERTA).
  - Las unidades siempre pegadas al número (k$, %, pp), todo con 2 decimales.
  - "3 temas para el comité", cada uno con su responsable: **LS** −1.166,70 k$ (mayor aportación SANOFI −1.247,20 k$, responsable NS); **Top Client** −557,19 k$ (SONAE GROUP −706,77 k$, responsable "Fuera de portfolio · Sonae"); **I&S** −513,77 k$ (BROOKFIELD CORPORATE OPERATIONS LP −231,09 k$, responsable JC). Más la fila fija "Plan de pequeñas cuentas sin realizar" −5.072,19 k$.
  - "Fuera de portfolio" significa cuentas que no cuelgan de ningún bloque de responsable (es una etiqueta, no un error).
  - El puente (waterfall) Plan 73.864 → pequeñas cuentas −5.072 → CGS +2.854 → LS −1.167 → Top Client −557 → I&S −514 → RTL −333 → resto −584 → Real 68.491 (k$, redondeado en el gráfico). Hay que **bajar la página** para verlo.
  - Tabla "Sub-CG de un vistazo": I&S (−15,03 %) y LS (−11,12 %) en alerta de Revenue; MOBILITY (−10,20 pp) en CCI%.
- **Si falla:** si sale "Motor no disponible — arranca `make dev`", ver "Si pasa X". Si la API no arranca, no improvisar cifras: pasar al paso 8 (menú de agentes) y recoger las ideas en la pizarra; la demo se repite otro día.

## Paso 2 — Responsable: "Mi cartera" (2:30)

- **URL:** `http://localhost:3001/lens/responsable` (abre en el bloque **NS**; el bloque queda en la URL: `?block=<código>`). Hay 7 bloques: NS, JMP, AM, JC, BP, AG, MO.
- **Qué decir:** "El responsable de un portfolio ve su bloque, sus clientes por desviación y su lista de tareas de la semana. Es donde un agente podría proponer y el responsable validar."
- **NS (30 s de más para el cliente):** Revenue **9.670,91 k$**, vs plan **−1.438,61 k$ (−12,95 %)**; CCI% 32,79 % (+1,86 pp); Sales 9.989,74 k$ (+1.580,17 k$). "Mis clientes por desviación": SANOFI −1.247,20 k$ (aporta 86,69 %), GRUPO FERRER INTERNA −514,96 k$, GRIFOLS S.A. −271,91 k$ (15 de 44 clientes). "Mi bloque frente a los demás": Revenue vs plan −12,95 % frente a −1,91 % de la media de los 7 bloques. Mi alerta: Revenue muy por debajo del plan (ALERTA). **Missing Rev de NS: "Nada pendiente"**, así que aquí no hay tareas de perseguir.
- **Cambiar a JMP** (botón del selector o `?block=JMP`) para mostrar la lista de tareas: Missing Rev **477,20 k$** (REVISAR; CON 160,55 · SC 147,00 · SI 146,15 · resto 23,50 k$). Tareas de "Qué tengo que hacer esta semana": Perseguir Missing Rev de PERFETTI VAN MELLE HOLDING B.V. 146,15 k$ (SI · 70004129), ESTRELLA GALICIA 95,00 k$, ANTONIO PUIG, S.A. 91,70 k$, todas "Pendiente". Pulsar **Abrir →** en una lleva a `/missing-rev`.
- **`/missing-rev` (30 s):** Missing Rev total **1.253,61 k$ en 19 contratos** (CON 739,70 · SC 215,85 · SI 201,15 · AMS 61,97 · IMS 25,06 · BPMS 9,88 k$); impacto **+125 bps** en CCI% (31,82 % con Missing Rev frente a 30,57 % sin él); "Referencia BAU: sin referencia configurada" (no se enseña ninguna cifra hasta que negocio la dé); estado de revisión: 19 sin revisar. Las columnas "¿Recuperable?" y "Fecha prevista de facturación" son editables y guardan: **enseñarlas, no tocarlas.**
- **Qué debe notar el público:** los bloques salen con **iniciales** (NS, JMP…), no con nombres: no hay nombres en los datos (pendiente D6, ver paso 8). El bloque JMP, con diferencia positiva, muestra "aporta" en negativo y el gap sin signo: evitarlo y usar NS para hablar de clientes.
- **Si falla:** si el selector no responde, abrir `/lens/responsable?block=<otro código>` a mano. Si un bloque no tiene clientes, cambiar de bloque: el vacío es legítimo y se muestra como tal.

## Paso 3 — Alertas con filtro por nivel y campana (2:00)

- **URL:** `http://localhost:3001/alerts` y después `/alerts?lens=cg-lead` (y `?lens=clusters`, `?lens=responsable` si hay tiempo).
- **Qué decir:** "Alertas tempranas en lugar de informes a toro pasado. Cada nivel ve las suyas: las pestañas de arriba son el filtro, y la campana avisa en el portal, no por correo."
- **Qué debe notar el público:**
  - "Todas": **36 alertas**, agrupadas por regla y plegables: Plan de pequeñas cuentas sin realizar (1), Sales vs plan (6), Revenue vs plan (8), Missing Rev > 100 k$ (7), CCI% vs plan (12), más B/(W) Operations y reconciliación. Por nivel: **CG Lead 11, Clusters 10, Responsable 9**.
  - Cada alerta lleva severidad con icono y texto (ALERTA / REVISAR), no solo color, el responsable, la acción propuesta ("NS: revisar el gap de LS (−1.166,70 k$ vs plan, −11,12 %); mayor aportación: SANOFI") y "Regla, valor y aportaciones" desplegable.
  - Las alertas son deterministas: umbrales fijos, el LLM no decide nada. "Ver reglas" (arriba a la derecha) abre las reglas en solo lectura.
  - **Campana (arriba a la derecha):** lista "Avisos" con "Ver en el detalle" y "Ver todo" (`/avisos`: 25 avisos, filtrables por regla y bloque, con Descartar y "Silenciar esta regla"). Cada aviso aparece una sola vez por cierre. Hoy está todo leído, así que no hay punto de aviso.
  - **No hay email.** El grupo pidió cero correos y "que no sea otro recordatorio más". Abierto: cómo evitar que sean ruido (se decide en la sesión).
- **Si falla:** si una pestaña sale con "Sin alertas — todo dentro de umbral", es una respuesta válida: enseñar los umbrales activos y pasar a la siguiente. No pulsar Descartar ni Silenciar.

## Paso 4 — Consulta: 3 preguntas (3:30)

- **URL:** `http://localhost:3001/ask` (la pestaña ya cargada; la primera carga en frío tarda ~11 s).
- **Qué decir:** "Esto es el primer paso hacia el 'brain' que pidió Joan: preguntas en lenguaje natural, cifras que salen del motor, nunca las calcula el LLM." Lanzar **una pregunta cada vez y esperar** la respuesta (15–30 s; el tiempo máximo es 60 s). Mientras corre, hablar: "estoy preguntando al motor, no a internet".
- **Qué debe notar el público:** cada respuesta lleva el perímetro ("todo el cierre (sin filtros) · Sep FY27 (mes)") y una tarjeta o gráfico verificados por el motor.
- **Preguntas probadas** (`run_consulta`, 2026-10-27, cierre Sep FY27):

| # | Pregunta | Respuesta actual |
|---|---|---|
| Q1 (principal) | ¿Cómo va el Revenue total de SPP frente al plan? | Por debajo del plan: **−5.372,28 k$** (tarjeta KPI) |
| Q2 (principal) | ¿Qué Sub CG tiene peor Revenue frente al plan? | **LS: −1.166,70 k$** (gráfico). Dentro de LS: SANOFI −1.247,20, GRUPO FERRER INTERNA −514,96, INSUD PHARMA −157,10, NOVARTIS −122,62 k$. Total del perímetro −5.372,28 k$; "excluye la cartera de pequeñas cuentas sin cliente: −5.072,19 k$" |
| Q3 (principal, primer botón sugerido) | ¿Qué clientes explican la caída de Sales vs plan en Life Sciences? | Sales en Life Sciences **−5.678,29 k$**; **SANOFI −2.455,34 k$**; luego NOVARTIS −1.187,06, INSUD PHARMA −922,12, GRUPO FERRER INTERNA −524,64, ALMIRALL SA. −459,35 k$ (gráfico; perímetro Sub-CG = LS) |
| R1 (reserva) | ¿Cuál es el CCI% de SPP y cómo se compara con el plan? | **30,57 %** frente a **32,61 %** de plan: **−2,03 pp** |
| R2 (reserva) | ¿Cuánto Missing Rev hay? | **1.253,61 k$** (tarjeta KPI; sin desglose: el detalle por contrato está en `/missing-rev`) |
| R3 (reserva) | ¿Cuánto es el backlog total? | **1.098.223,89 k$** |
| R4 (no recomendada) | ¿Cuáles son los 3 clientes con más desviación de Revenue respecto al plan? | **SONAE GROUP −706,60 k$**, **INTERNATIONAL AIRLINES GROUP −706,34 k$**, **GRUPO FERRER INTERNA −514,96 k$**. Pie: "excluye la cartera de pequeñas cuentas sin cliente: −5.545,28 k$" |

  - **Por qué Q2 y Q3 y no R4:** Q2 enlaza con el tema 1 del paso 1 (LS, SANOFI) y Q3 con el paso 5 (LS → SANOFI en el Explorador): la historia es una sola. R4 era el gancho de "Not Assigned"; ahora el motor lo excluye y deja un pie que llama "pequeñas cuentas sin cliente" a −5.545,28 k$, mientras Q2 y el paso 1 las dan a −5.072,19 k$: son dos números para el mismo nombre. Además SONAE sale a −706,60 k$ (todo el cliente) y en el paso 1 a −706,77 k$ (dentro del Sub-CG Top Client). Si el público pide "los 3 clientes", usar R4 sabiendo esto y no entrar en el pie.
  - **Pregunta de ejemplo del grupo** ("los 3 clientes con más desviación respecto al año pasado"): no se ha probado vs LFY; el ensayo no tuvo presupuesto para más preguntas. Si la piden, probarla antes con el ejecutor directo.
  - **Qué decir en R2 (si se usa):** "Consulta da la cifra; dónde está en cada contrato lo ves en `/missing-rev`, 19 contratos."
- **Si falla:** ver "Si pasa X" (timeout, "Not logged in"). Si la cifra difiere de la tabla (el LLM redacta, el número no cambia): comprobar la cifra, no la frase; si la cifra difiere, es un fallo: anotarlo en `knowledge/reviews/known-issues.md` y no seguir con esa pregunta. Una pregunta fuera de las preparadas: no improvisar si Consulta va lenta; apuntarla en la pizarra como idea de función "Consultar".

## Paso 5 — Explorador: hasta la fórmula de Book1 (1:30)

- **URL:** `http://localhost:3001/explore/sub-cg` y pulsar **LS**, luego **SANOFI** (equivale a `?path=LS` y `?path=LS+›+SANOFI`). **Usar la vista "Sub CG", no la de arranque "Summary · YTD":** Summary enseña B/(W) Plan en variante *Operations* (Sales −40.261,29 k$, Rev −5.284,67 k$) y no coincide con el resto del portal (variante estándar, −40.353,54 y −5.372,28 k$). Si el público lo ve, explicarlo: hay dos variantes y falta decidir la oficial (D2).
- **Qué decir:** "Todo número se puede seguir hasta Book1. Es la regla número uno: nada sin trazabilidad. Este LS −1.166,70 k$ es el del briefing."
- **Qué debe notar el público:**
  - Al pulsar **LS** aparece "Fórmula y filas de Book1": suma de **1.490 filas**; Revenue 9.321,82 k$; CCI% = 3.076,99 / 9.321,82 = 33,01 % (ratio sobre sumas); Revenue B/(W) Plan −1.166,70 k$ (variante estándar, ADR-0003).
  - Al pulsar **SANOFI**: **150 filas**; Revenue 1.766,67 k$; Sales B/(W) Plan −2.455,34 k$; Revenue B/(W) Plan **−1.247,20 k$**; CCI% 644,20 / 1.766,67 = 36,46 %. Coincide con el paso 1 y con Consulta.
  - La pantalla enseña la fórmula y el número de filas; **no lista las filas ni baja a contrato** en la tabla (el motor sí devuelve las filas, la pantalla aún no las pinta). Decirlo así: "la fórmula y el recuento ya están; la tabla de filas es lo siguiente". No prometer "hasta el contrato" en Explorador: el contrato se ve hoy en `/missing-rev`.
- **Si falla:** si el nodo no tiene filas, sale "Sin filas de Book1 para este nodo": elegir otro (las pequeñas cuentas siempre tienen filas). Si el detalle tarda, esperar y no recargar.

## Paso 6 — Borrador del comentario de cierre (1:30)

- **URL:** `http://localhost:3001/cierre/borrador`
- **Qué decir:** "Lo que hoy se escribe a mano cada mes, en el orden del comentario del controller: el motor lo redacta con sus cifras y marca en naranja lo que este extracto (Book1) no incluye. Nada se inventa, y no se envía nada: es solo local."
- **Qué debe notar el público:**
  - Texto en M$ (k$ / 1.000), misma moneda; así lo dice la nota de arriba. Sales **31,1 M$**, B/(W) Plan −40,4 M$, GILC Sales −2,1 %; Revenue **68,5 M$**, −5,4 M$, GILC +0,8 %; CCI% **30,6 %** (CCI 20,9 M$), **−203 bps** frente al plan (32,6 %) y −251 bps frente al año fiscal anterior; Missing Revenues **1,3 M$**, +125 bps en CCI%.
  - Frase clave: "De la desviación de Revenue (−5.372,28 k$), −5.072,19 k$ corresponden a la cartera de pequeñas cuentas… y −300,09 k$ al rendimiento": la misma cuenta del paso 1.
  - **16 huecos por completar antes de enviar** (Sales 1, Revenues 4, CCI 3, Missing Revenues 2, Indicadores adicionales 4, Summary 2), con la causa o el dato externo que falta (forecast de septiembre, nivel BAU de Missing Revenues, CoPQ, LCI%…). Es la prueba de que el agente no rellena lo que no sabe.
  - Botones: Copiar como HTML / texto, Descargar .eml / .md. No pulsarlos en la sala. **No marcar "Redactar en prosa (beta)"** (llama al LLM y no está ensayado).
- **Si falla:** si la página tarda (5 s en frío), esperar. Si falla del todo, saltar al paso 7 y mostrar el texto en el siguiente ensayo.

## Paso 7 — Configuración, usuarios y "Sin fuente" (2:30)

- **URL:** `http://localhost:3001/config` (solo administradores) → "Usuarios y bloques" (`/config/usuarios`) → `http://localhost:3001/lens/clusters` y `/lens/mid-market`, **al final de la página**.
- **Qué decir:** "Los umbrales son del negocio, no del código: se cambian aquí, con motivo, y queda historial. Ahora son provisionales. Y cuando un dato no está en el extracto, lo decimos: 'Sin fuente'. No lo estimamos ni ponemos un ejemplo."
- **Qué debe notar el público:**
  - `/config`: "Versión de configuración 0", todos los umbrales con la marca **Provisional**. 7 reglas: Revenue B/(W) Plan (REVISAR < −5 %, ALERTA < −10 %), Sales B/(W) Plan (−25 % / −50 %), CCI% B/(W) Plan (−2 pp / −5 pp), Missing Rev > 100 k$ (REVISAR) / > 500 k$ (ALERTA), Plan de pequeñas cuentas sin realizar (> 0 k$ / > 1.000 k$); **CCI% vs LFY y Missing Rev por cliente salen "Desactivada"**, con el motivo. No están validadas por negocio: pedir al CG Lead que las valide (ISSUE-002, D5).
  - Impacto antes de guardar (se puede enseñar **sin guardar**): desplegar una regla, cambiar un valor, aparece "1 cambio sin guardar" y "Ver impacto". Usar **Revenue B/(W) Plan → "Ignorar desvíos menores de": 500 → 1.000 k$** (dry run `POST /api/config/preview`, verificado el 2026-10-27): CG Lead 11 → 10 (−1), Clusters 10 → 8 (−2), Responsable 9 → 7 (−2), Top Clients 1 → 1 y Mid Market 6 → 6 sin cambio; el panel de impacto se abre solo y "Ver cuáles" enseña las alertas que desaparecen. Mensaje: "subir el mínimo quita ruido de redondeo y deja CG Lead dentro de la referencia de 3–10 alertas". Alternativa: Missing Rev REVISAR 100 → 200 k$ (Responsable 9 → 7, el resto igual). Evitar Revenue REVISAR −5 → −3 o −8: casi no mueve nada. Después **Descartar** (nunca Guardar). La barra "N cambios sin guardar" es ahora una franja fina abajo (no tapa el formulario); "Ver detalle" despliega el panel.
  - `/config/usuarios`: quién entra, con qué rol y qué bloque gestiona cada persona; hoy solo un usuario (Administrador, bloques "Ninguno") porque la tabla parte de `config/users.yaml`. Aviso en pantalla: los nombres reales de cada bloque los confirma negocio (D6). Solo un administrador puede añadir o editar; no usar "Añadir usuario" en la sala.
  - "Sin fuente": en `/lens/clusters`, **Pipeline** ("requiere MME: este extracto, Book1, de MMS/MMB/MME, no incluye el pipeline por cluster"); en `/lens/mid-market`, **Utilización** ("requiere HR"). Insignia punteada en lugar de un número. El mockup de Joan traía ambas con cifras de ejemplo: este extracto no los incluye.
- **Si falla:** si `/config` responde 403 ("Solo los administradores pueden cambiar la configuración"), es el comportamiento correcto para un viewer: enseñarlo como control de acceso. Si "Sin fuente" no aparece en la lente, es que alguien conectó la fuente: confirmarlo antes de decirlo.

## Paso 8 — Límites honestos y "a lo que podemos llegar" (2:00)

- **URL:** cualquier página; señalar el menú **Agentes** de la barra lateral (por ejemplo, `http://localhost:3001/ask`).
- **Qué decir:** "Para ser honestos: es un solo mes, aún no hay pipeline porque este extracto no lo incluye, el portal solo lee y los umbrales son provisionales. Y esto es solo la Fase 1: Consulta y Diagnóstico funcionan hoy. Debajo, a lo que podemos llegar: Previsión, Simulación, Estrategia, Talento y Seguimiento, con el pipeline de MME y los datos de RR. HH. Vuestras ideas, en la pizarra."
- **Qué debe notar el público:** en **Agentes**, Consulta y Diagnóstico son enlaces vivos; Previsión, Simulación, Estrategia, Talento y Seguimiento salen atenuados con la etiqueta "Fase 2-3" (no disponibles). No hay ningún formulario de ideas en el portal: la sesión de ideas va en la pizarra.

### Límites honestos (decirlos tal cual)

1. **Un solo mes** (Sep FY27): no hay tendencias ni comparativa entre cierres.
2. **Sin pipeline:** el extracto Book1 (de MMS/MMB/MME) no incluye el pipeline de oportunidades; no es que falte el sistema, es el alcance del extracto (Tony instala los conectores de lectura de MMS, MME y MMB). Sin MME no hay pipeline ni forecast de oportunidades.
3. **Solo lectura sobre las herramientas:** el portal no escribe en MMS, MME ni MMB. Lo único que guarda es local: seguimiento de Missing Rev, historial de Consulta, configuración y usuarios.
4. **Umbrales provisionales:** sin validar por negocio (D5).
5. **Bloques con iniciales, sin nombre:** los responsables salen con códigos (D6).
6. **B/(W) con dos variantes** (estándar y Operations): replicadas del PRD; falta la oficial (D2). Se nota en Explorador "Summary".
7. **Datos solo locales:** el cierre no sale del portátil; el paso a Azure requiere aprobación del data owner.
8. **El borrador de cierre tiene 16 huecos:** lo que este extracto de Book1 no incluye (forecast enviado, BAU, CoPQ, LCI%, planes de mix) lo tienen que dar sus dueños.

### Peticiones a los dueños del dato

| A quién | Qué pedimos |
|---|---|
| **Amancio** (controller, CGFL PRD Iberia) | Calidad y frecuencia del cierre: ¿cuándo llega el Close definitivo?, ¿habrá varios meses cargables?, y la "database" que anuncia en el correo del cierre (K-077). Decidir cuál es el **B/(W) oficial (D2)**: estándar o Operations. Dar el nivel BAU de Missing Revenues. |
| **Alex** | Qué datos hay de forecast y MMS, con qué frecuencia y disponibilidad. Cómo recibir avisos que no sean otro recordatorio. |
| **Eli** | Calidad y disponibilidad de MME (pipeline) y de los datos de staffing/HR para forecast y utilización. |
| **CG Lead** | **Nombres detrás de los códigos de responsable (D6)** y validación de los umbrales (D5). |

### Cómo se cierra

Las ideas se recogen en la pizarra (ver la línea del ciclo de vida de abajo), no en el portal. El portal cierra con el menú de agentes: lo que hoy funciona (Consulta, Diagnóstico) y a lo que podemos llegar (Fase 2-3). Después de la sesión, fotografiar la pizarra y consolidar: lectura cuanto antes, quick wins sobre lo que más duele, y pedir acceso de escritura sin frenar la ambición.

## Si pasa X (recuperación en menos de 1 minuto)

| Síntoma | Qué hacer |
|---|---|
| **Consulta tarda** (más de 30 s) | Es normal hasta ~30 s; el límite es 60 s. Seguir hablando del paso. Pasados 60 s sale "Consulta no disponible": volver a preguntar **una vez**. Si falla otra vez, decir "la cifra es la del motor" y enseñarla en su sitio: Revenue y CCI% en `/lens/cg-lead`, Missing Rev en `/missing-rev`, LS y SANOFI en `/explore/sub-cg?path=LS`. Y seguir con el paso 5. |
| **"Consulta no disponible: Not logged in · Please run /login"** | En el ensayo salió en 2 de 8 preguntas lanzadas **a la vez**; lanzadas de una en una, funcionó (también al repetir las mismas, sin reiniciar nada). Pasar a otra terminal: `claude` → `/login` → volver a preguntar. No hace falta reiniciar la API ni el portal. Mientras tanto, plan B de la fila anterior. **No lanzar dos preguntas a la vez.** |
| **API caída** ("Motor no disponible — arranca `make dev`") | En la terminal del `make dev`: si sigue vivo, mirar el error; si no, `make dev` otra vez (≈20 s) y recargar. Si solo ha caído la API: `cd backend && uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000` y recargar. Si no levanta en 1 min: pasar a la pizarra y recoger las ideas allí. No improvisar cifras. |
| **Portal en 3001 no responde** (API viva) | `cd frontend && NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev -- -p 3001`. El puerto 3000 lo usa otra app local: no cambiarlo. |
| **Una página tarda 5–11 s** | Es la primera visita en modo desarrollo (compila al abrir). Esperar; no recargar. Por eso las pestañas se abren antes. |
| **Aparece una cifra distinta de este guion** | No leerla en voz alta como si fuera la del guion: reconfirmar el cierre cargado (checklist 4). Si el cierre es el mismo, es un fallo: anotarlo después en `knowledge/reviews/known-issues.md`. |
| **Sales Total SPP sale −11.345,97 en Alertas y −11.345,98 en el briefing** | Diferencia de 0,01 k$ por redondeo (la alerta usa el valor sin redondear, el briefing suma importes ya redondeados). Citar el del briefing y no abrir las dos a la vez. |

## Pizarra: ciclo de vida completo (guía para la sesión)

Dibujar una línea: **oportunidad → propuesta → alta (MMS) → contrato/backlog → facturación (billing plan, proformas) → ingreso (Revenue) → cierre (PRD)**. Bajo cada tramo, que cada persona pegue su idea con la función a la que pertenece. Lo que ya hay hoy (Book1) cubre del backlog al cierre; lo que falta (oportunidad, propuesta, alta) depende de MME/MMS.

## Después de la sesión

1. Fotografiar la pizarra y consolidar las ideas.
2. Anotar en `knowledge/reviews/known-issues.md` cualquier fallo visto en directo (y los de la lista de abajo si no están corregidos).
3. Borrar el historial de Consulta de la demo si no se quiere conservar.

### Pendientes del producto vistos en el ensayo del 2026-10-27

- Explorador: el detalle muestra la fórmula y el recuento, pero no pinta las filas de Book1 (la API devuelve 50 por página) ni baja a contrato; en el nodo hoja, el cliente aparece duplicado (como raíz y como fila).
- Explorador: la vista de arranque "Summary · YTD" usa B/(W) Plan Operations y no cuadra con el briefing (estándar).
- Consulta: el pie "excluye la cartera de pequeñas cuentas sin cliente" da −5.072,19 k$ en una respuesta y −5.545,28 k$ en otra.
- Consulta: SONAE GROUP −706,60 k$ frente a −706,77 k$ en el briefing (distinto perímetro, sin explicar en pantalla).
- Briefing y alertas: Sales Total SPP −11.345,98 frente a −11.345,97 k$.
- Responsable JMP (diferencia positiva): "aporta ▼ −12,49 %" y gap del bloque sin signo.
- Configuración: el panel flotante "1 cambio sin guardar" tapa parte del formulario de la regla.
- Campana: 0 sin leer, sin forma de reactivar avisos para enseñar el punto.
