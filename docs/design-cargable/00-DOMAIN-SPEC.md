# Chargeability Monitor — Especificación de dominio (borrador v1)

Proyecto hermano de SPP Monitor: mismo patrón (ingesta determinista → motor de KPIs → vistas reconciliadas → alertas por excepción con causa → preguntas en lenguaje natural), cambiando el dominio de **ventas** por **cargable (chargeability)** de Iberia.

> Estado: v2 a partir de los cortes quincenales `Detalle_Cargable_YYMMDD.xlsx` (15/09 a 15/11/2026). El corte del 15/11 **reconcilia con el email HTML del 15/11** con el fichero de detalle completo (total, niveles, servicios, país y variación frente al periodo anterior; 109 tests en verde). Los extractos agregados del 31/10 (`Datos_*`) son el mismo corte que `..._261030` y quedan como referencia secundaria. Todo lo marcado como "provisional" no está validado por el negocio. Las cifras de este documento salen de scripts de análisis, no de memoria.

## 1. Qué cambia respecto a SPP Monitor

| Aspecto | SPP Monitor (ventas) | Chargeability Monitor |
|---|---|---|
| Entrada | Book1: filas de detalle por cliente/contrato | **Detalle_Cargable**: pivot jerárquico (Org Unit L3→L7 × Management Level Group × País × Management Level × Job Family × Industria), PTD y QTD, en **cortes quincenales** |
| Trazabilidad | Todo número llega a filas de Book1 | Todo número llega a una **fila del Detalle** (fichero, fila, columna) |
| Cálculo | El motor calcula Revenue, CCI, B/(W) desde filas | El motor **recalcula la chargeability desde horas** (`Chg Hrs / Std Available Hrs`) y deriva variaciones. FTE, horas, objetivos y monetizada vienen de la fuente |
| Reconciliación | Contra el PRD oficial (12 hojas) | Contra el **email HTML oficial de la misma fecha** y por aditividad jerárquica |
| Unidades | k$ frente a k€ | Chargeability en %, variaciones en **pp**, monetizada en **$K**, horas, FTE |
| Drill | Hasta fila de Book1 | Hasta nodo L7 × Management Level Group × país × Management Level × Job Family × industria (no hay persona ni proyecto) |

## 2. Hallazgos sobre `Detalle_Cargable_YYMMDD.xlsx`

### 2.1 Estructura (formato de 87 columnas, el vigente)
- Ámbito `Org Unit Level 2: SPP` (la misma entidad que el email llama "Europe Market · Iberia"). Una fila de cabecera de periodo (`PTD` ×38, `QTD` ×38) y otra de nombres. **Las cinco cabeceras (15/09 a 15/11) son idénticas**; la ingesta valida las 87 y se detiene (`SchemaError`) si cambian.
- **11 identificadores**: Date, Org Unit L3…L7, Management Level Group, Country/Territory, Management Level, Job Family Group, Industry Level 1.
- **38 métricas por periodo**: FTE, Curr Chg %, Official Target %, Var Target, Standard Available Hrs, Prev Chg %, Var Prev, Chg Hrs; y para cada categoría no cargable (BD, MD&I, M&O, S&U, PD&R) su % actual, su % anterior, la variación y las horas; Absence and Non Std Hrs, Dynamic Chg Goal %, Var Dynamic Goal y Var Monetized ($K). Las categorías llegan ahora con su **anterior por nodo**, que antes no existía.
- **Jerarquía irregular**: unas 12 unidades L3 → 65 L4 → 119 L5 → 111 L6 → 49 L7 (profundidad de nodo 1 a 5). Un nodo puede tener personas propias y además hijos.
- **Management Level Group**: 6 valores (Accenture Leadership, Senior Manager, Manager, Consultant, Analyst, Associate). El fichero no trae orden: el portal los presenta **por senioridad** en ese mismo orden (`ingest.LEVEL_ORDER`), nunca por tamaño, porque la lista se lee como un escalafón.
- **Management Level**: el career level viene **dentro del propio valor** (`5-Associate Director`, `6-Senior Manager`, `7-Manager`, `8-Associate Manager`, `9-Team Lead/Consultant`, `10-Senior Analyst`, `11-Analyst`, `12-Associate`, `13-New Associate`), salvo `Senior Managing Director` y `Managing Director`, que no lo traen y van por delante. El orden sale por tanto del dato (`ingest.value_rank`), sin ninguna tabla CL↔grupo escrita a mano: alfabéticamente `10-` iría antes que `5-`, que es justo lo que había que evitar.
- **Campos finos** (país, Management Level, Job Family, Industria): hay **dos versiones del fichero**.
  - *Primera versión* (~1,2 MB): solo vienen rellenos para *Accenture Leadership* (191 FTE, el 1,9 %): país Spain 170 y Portugal 21, Management Level en 2 valores (Managing Director, Senior Managing Director), 16 job families y 6 industrias. Para el 98 % restante el detalle paraba en el nivel de gestión.
  - *Versión con detalle completo* (~5,5 MB, la actual): **100 % de los FTE con todos los campos** (comprobado en los cortes 15/09 y 30/09: 3 países incluido Andorra, 10–11 niveles finos, 26 job families, 7 industrias; unas 5.400 hojas por periodo). El control `detail-coverage` de la ingesta informa de esta cobertura en cada carga.
- El pivot **repite filas `Total`** en cada profundidad en blanco (más de un tercio de las filas son subtotales duplicados).

**Regla de extracción** (verificada en los cortes disponibles): hoja = fila con L3 y Management Level Group informados y **sin ningún `Total` en ninguna columna identificadora**; los campos finos pueden estar vacíos. Su suma iguala al Total raíz **exactamente** (FTE, horas disponibles, horas cargables y monetizada, en PTD y QTD) y no hay duplicados de clave. Con la primera versión: 1.478 hojas y 385 rutas de nodo en el corte 15/11.

### 2.2 Reconciliación con el email HTML del 15/11
Total Iberia: 9.826,97 FTE, PTD 85,7 %, QTD 84,5 %, monetizada −194,9 $K PTD y −3.022,3 $K QTD: **coincide con el HTML**. Los niveles (Analyst 3.599 FTE y −44,6 $K, Manager 1.119 y −81,4 $K, Senior Manager 936 y +43,5 $K, Associate 532 y +14,9 $K, Consultant 3.451 y −95,3 $K, Leadership 191 y −32,0 $K) y los servicios (Finance 247 y −21,7 $K, Song 1.119 y −62,9 $K…) también. El HTML es por tanto una **referencia oficial reproducible al 100 %**.

### 2.3 Objetivos: oficial y dinámico
- El **objetivo oficial** solo aparece en 11 filas: los totales de servicio y el total raíz. Por debajo de ese nivel no existe.
- El **objetivo dinámico** (`Dynamic Chg Goal %`) aparece en 1.621 filas, redondeado a 3 decimales.
- Donde coexisten difieren (Leadership & Ops 17,6 % oficial frente a 21,9 % dinámico; GCC 58,0 % frente a 52,7 %; Finance 86,3 % frente a 85,8 %).
- **Regla del usuario:** si no aparece el objetivo oficial se usa el dinámico. Se guarda siempre `goal_source` (`official` / `dynamic` / `none`).
- 17 hojas de PTD (26,7 FTE) y 20 de QTD (24,7 FTE) tienen chargeability pero ningún objetivo: se muestran como **"Sin objetivo"**, no se inventa un valor.
- Consecuencia: la variación de un servicio frente al objetivo oficial **no es la suma** de las variaciones de sus hijos frente al dinámico. Cada vista etiqueta la fuente del objetivo.
- **El objetivo dinámico de un agregado es una estimación.** La fuente solo lo informa en los totales de servicio y en la raíz. Ponderando por horas disponibles (probado frente a otras ponderaciones: FTE, horas cargables, horas con ausencias) se queda a 0,07 pp de media y 0,19 pp como máximo del que imprime la fuente, con ligero sesgo a la baja (raíz: 86,26 % frente a 86,4 %). Se usa donde no hay otro y se documenta como aproximado.
- **Convención de visualización del informe.** El HTML calcula la variación restando porcentajes **ya redondeados a 1 decimal** (Song: 82,4 − 83,4 = −1,0 pp, aunque la exacta es −1,08; Finance −4,4 frente a −4,48 exacta). El motor guarda la exacta (`var_goal_pp`) y calcula también la del informe (`var_goal_pp_display`) para que las cifras cuadren con lo que ve la gente. **Decidido (A7): el portal muestra por defecto la del informe**, y la exacta queda disponible como detalle.

### 2.4 Variación monetizada
- Se calcula contra el objetivo **dinámico**, no contra el oficial (el signo coincide con `curr − dinámico` en 448 de 448 filas; en el total son −4.318 horas frente al dinámico, unos 45 $/h de media).
- Equivale a `horas de desvío × tarifa por hora`, con tarifa por nivel (mediana implícita, $/h): Associate ≈ 20, Analyst ≈ 26, Consultant ≈ 43, Manager ≈ 64, Senior Manager ≈ 88, Leadership ≈ 160–185. La dispersión dentro de cada nivel (7–22 %) impide reconstruirla exacta: **se carga como dato de la fuente**, no se recalcula.
- Es **aditiva** (51 nodos comprobados, 0 desajustes) y por tanto sirve como comprobación exacta.

### 2.5 Horas y cierre
- `Curr Chg % = Chg Hrs / Standard Available Hrs` exacto (error 4·10⁻¹⁶). Se agrega siempre **sumando horas**, nunca promediando porcentajes.
- Las categorías no cargables ya vienen **por nodo**: BD, MD&I, M&O, S&U (= `Susp and Unassign`) y PD&R. Coinciden con el HTML (PTD: BD 5,5 %, S&U 6,3 %, PD&R 2,6 %, MD&I 0,0 %, M&O 0,4 %). Esto elimina la limitación que había con los extractos agregados.
- `Absence and Non Std Hrs` (26,9 % en PTD) queda **fuera de la base** de horas disponibles.
- Cargables + BD + MD&I + M&O + S&U + PD&R = 100,5 % de las horas disponibles en PTD y 100,4 % en QTD. La mediana por fila es exactamente 100,00 %, pero 448 de 1.645 filas superan el 100,01 % (máximo 119 %): el exceso es un residuo de la fuente que hay que documentar y mostrar, no cuadrar a mano.

### 2.6 Calidad de datos
- **Horas QTD sin FTE**: el informe de calidad detecta 104 hojas de QTD con horas cargables y 0 FTE, repartidas en 8 unidades L3. Es esperable en un acumulado trimestral (personas que han salido o cambiado de unidad: el FTE es el actual y las horas son del trimestre), y no es un error. Además, *Commercial* y *Strategy & Consulting* no tienen FTE en ninguno de los dos periodos, pero *Commercial* arrastra un 57,3 % de chargeability en QTD y *S&C* un 0 %. Regla: avisar, nunca excluir.
- Los **2 FTE que faltaban en Servicio** en el extracto del 31/10 son *SPP Global Capability Centers* (2,0 FTE, 90,2 % frente a un 58 % de objetivo, +10,9 $K).
- Los extractos `Datos_*_PTD.xlsx` (31/10) redondean las variaciones: `Var Prev` es la diferencia de porcentajes ya redondeados a 1 decimal. Tolerancia de comparación **±0,05 pp**, recalculando siempre desde valores sin redondear.

### 2.7 Keepler
Existe como nodo (Digital Core › AI and Data › Keepler): **215,8 FTE** (el HTML dice 216), 72,1 % de chargeability y **−100,4 $K de monetizada, la mitad de los −194,9 $K de Iberia en PTD**. Sus horas de QTD son iguales a las de PTD (se incorporó en este periodo). El efecto de dilución que da el HTML (−0,9 pp en Digital Core y −0,4 pp en Iberia) **no se reproduce exacto**: quitando Keepler del numerador y del denominador sale −0,80 pp y −0,27 pp en PTD. Hace falta saber cómo lo calcula quien escribe el informe.

### 2.8 Histórico y periodo anterior
- **Cinco cortes quincenales** de FY27 Q1: 15/09, 30/09, 15/10, 30/10 (31/10 en el contenido) y 15/11, con cabeceras idénticas. Evolución de Iberia (PTD y QTD): chargeability PTD 82,8 % → 84,0 % → 85,1 % → 84,9 % → 85,7 %; QTD 82,8 % → 83,5 % → 84,0 % → 84,2 % → 84,5 %; FTE 10.275 → 10.288 → 9.664 → 9.650 → 9.827; monetizada PTD −1.003 → −869 → −430 → −528 → −195 $K.
- **`Prev Chg %` está definido** (comprobado en los cuatro enlaces y en cada servicio): en **PTD es el PTD del corte anterior**; en **QTD es una constante, el cierre del trimestre anterior** (85,01 % en todos los cortes). Por eso el HTML dice "+0,8 pp vs previous period" (85,71 − 84,89) y "−0,5 pp vs previous QTD" (84,49 − 85,01).
- La fuente da el anterior **exacto** en el total y en cada servicio; para nodos más profundos no hay horas del periodo anterior detrás, y el motor usa una **estimación ponderada por horas que se equivoca 0,43 pp en el total**: se etiqueta `prev_is_estimate` y nunca se presenta como exacta. El anterior exacto de cualquier nodo en PTD sale de la vista de evolución (el corte anterior).
- **La monetizada QTD ≈ suma de las PTD de cada corte** (dentro de unos pocos $K: la fuente recalcula entre cortes).
- En el primer corte del trimestre QTD = PTD.
- Los extractos `Datos_*_PTD.xlsx` del 31/10 son el mismo corte que `..._261030`: la reconciliación entre ambos queda como referencia secundaria.

### 2.9 País y campos finos (fichero con detalle completo)
- **País reconcilia con el HTML**: Spain 8.831 FTE, 85,4 %, −173,6 $K; Portugal 970, 87,7 %, −20,2 $K; Andorra 26, 89,6 %, −1,1 $K. Responde a la duda de "país por servicio y nivel": ya está en el Detalle.
- Management Level fino: 10 valores (de `12-Associate` a `Senior Managing Director`); Job Family Group: 26; Industria: 7 (incluye `Not Assigned` con 584 FTE y `Cross Industries` con 64).
- Los objetivos oficiales **no existen por país, industria ni job family**: solo en servicios y total. Esas vistas usan el objetivo dinámico (estimado, marcado con `~`).
- **Hallazgo: la industria `Not Assigned` concentra casi todo el desvío de Iberia en PTD.** 584 FTE (6 %) rinden 73,1 % frente a un objetivo dinámico de 88,0 % (−14,9 pp) y suman **−196,5 $K**, prácticamente los −194,9 $K del total: el resto de industrias, juntas, compensan. Dentro de Digital Core son 389 FTE y −138,4 $K. **Keepler explica el 37 % de esos FTE (214,8) y el 48 % de esa monetizada (−95,0 $K)**; el resto está repartido por otras unidades (p. ej. AI and Data fuera de Keepler y Software & Platform Engineering). Hace falta saber si "Not Assigned" es un dato pendiente de clasificar o una situación real (personas sin cuenta asignada).
- Por país: Spain −1,0 pp frente a su objetivo dinámico (−173,6 $K), Portugal +1,5 pp (−20,2 $K) y Andorra −0,2 pp (−1,1 $K). Con el objetivo oficial del HTML (86,0 % / 86,1 %) los pp son −0,6 y +1,6: **el objetivo oficial por país existe en el informe pero no en el Detalle**.
- Por job family, los mayores desvíos en monetizada son AI & Data (−203,9 $K, 1.268 FTE), Creative (−78,9 $K), Engineering & Networks (−58,8 $K) y Strategy Services (−57,7 $K). Por Management Level fino, 6-Senior Manager aporta +105,2 $K y 7-Manager −81,4 $K.

## 3. Modelo de datos

`fact_chargeability`, una fila por hoja (nodo × nivel × país × management level × job family × industria) y periodo:

| Campo | Notas |
|---|---|
| `as_of`, `period_type` | `PTD` / `QTD` |
| `l3`…`l7`, `node_path`, `depth` | ruta jerárquica del nodo |
| `level`, `country`, `mgmt_level`, `job_family`, `industry` | los cuatro últimos pueden ser nulos (fichero con detalle parcial) |
| `fte`, `std_hrs`, `chg_hrs` | base de cálculo |
| `bd_hrs`, `mdi_hrs`, `mo_hrs`, `susp_hrs`, `pdr_hrs`, `absence_hrs` | categorías |
| `bd_prev`, `mdi_prev`, `mo_prev`, `susp_prev`, `pdr_prev` | % anterior de cada categoría, por hoja |
| `official_target`, `dynamic_goal`, `prev_chg` | nulos si no vienen |
| `mon_var_kusd` | de la fuente, aditiva |
| `*_src` | variaciones tal como vienen, solo para reconciliar |
| `src_file`, `src_row` | trazabilidad |

Derivados en el motor: `chg = chg_hrs / std_hrs`, `effective_goal = official_target ?? dynamic_goal`, `goal_source`, `var_goal_pp = chg − effective_goal`, `var_prev_pp = chg − prev_chg`.

El histórico son **los propios cortes** (una carga por fecha, ordenadas por `as_of`); `DATOS PARA EL GRAFICO.xlsx` (serie larga desde 2023) queda como fuente secundaria opcional.

## 4. KPIs (un solo punto de cálculo por cantidad, `engine/kpis.py`)

| KPI | Definición |
|---|---|
| Chargeability PTD / QTD | `Σ chg_hrs / Σ std_hrs` |
| Objetivo efectivo | oficial si existe, si no dinámico, si no "Sin objetivo" |
| Var vs objetivo (pp) | `chg − objetivo efectivo`, sin redondear antes |
| Var vs anterior (pp) | `chg − prev_chg` |
| FTE y peso FTE | suma de FTE y `fte / fte_total` |
| Var monetizada ($K) | suma de la fuente |
| % por categoría | `Σ horas categoría / Σ std_hrs` (BD, MD&I, M&O, S&U, PD&R) |
| % por categoría del periodo anterior | media de `*_prev` de la fuente **ponderada por las horas de ahora** (ESTIMACIÓN, igual que `prev_chg`: la fuente da porcentajes por hoja sin horas detrás). Sirve para decir de qué se mueve el cargable dentro del propio corte |
| % de ausencia | `Σ absence_hrs / Σ std_hrs`. **Fuera de la base**: no es un trozo del 100 %, es capacidad que ese periodo no existió, y puede pasar del 100 % |
| Capacidad sin asignar (FTE eq.) | `susp_hrs × fte / std_hrs`: las horas de S&U en la unidad en la que se habla de plantilla (15/11, PTD: 617 FTE de Iberia, el 6,3 % de la capacidad) |
| Efecto de un nodo | cambio de chargeability del total al quitar el nodo (numerador y denominador) |
| Déficit bruto / neto de un desglose | `Σ` de los déficit negativos y `Σ` de los positivos de las filas, **por separado**. El neto dice cómo va el perímetro; el bruto, a cuántos equipos hay que ir a ver (15/11, L3: −5.637 h brutas frente a −3.821 h netas) |
| Cronicidad de un nodo | cortes (de los publicados) con gap peor que −1,0 pp, y la serie completa del gap. No es una media: la serie viaja entera |
| Mix frente a tasa | `R₁ − R₀ = Σ w₁ᵢ(r₁ᵢ − r₀ᵢ) + Σ (w₁ᵢ − w₀ᵢ)r₀ᵢ` con `w` = peso en horas disponibles. Identidad exacta sobre las unidades presentes en los dos cortes; el resto se declara como residuo, nunca se reparte |
| Ruido propio de un nodo | desviación típica de los saltos de chargeability entre cortes consecutivos (≥3 cortes). **No valida ningún umbral**: dice si el último salto es excepcional para ESE nodo |
| Horas de déficit sostenidas | `déficit × cortes por debajo ÷ cortes en los que aparece`. Una sola multiplicación, para ordenar una única lista de prioridad sin pesos elegidos a dedo |

## 5. Vistas (formato de ventas: vistas reconciliadas, no el formato del email)

1. **Resumen** Iberia: PTD y QTD, KPIs clave y semáforo.
2. **Por Servicio (L3)** con desglose navegable L4→L7.
3. **Por Management Level Group** (así se llama la dimensión en la fuente y así se llama en el portal; antes «Nivel de gestión»). Las filas salen en orden de escalafón, no por tamaño, y con el **perfil del escalafón** delante: distribución de FTE y desvío frente al objetivo, las dos medidas en gráficos separados que comparten las filas (nunca dos ejes en uno).
4. **Servicio × Management Level Group.**
5. **Por País, Management Level fino, Job Family e Industria** (implementada como una sola vista por dimensión, filtrable por nodo, p. ej. la industria dentro de Digital Core). Las filas suman siempre el nodo; las hojas sin dato forman `(sin dato)`.
6. **Evolución** PTD y QTD frente al objetivo y frente al corte anterior (implementada).
7. **Tiempo no cargable** por nodo y su evolución.
8. **Puente de variación monetizada**: aportación de cada nodo al total.
9. **Calidad y cobertura de objetivo**: filas sin objetivo, unidades fantasma, residuo de cierre de horas. Es una comprobación técnica del fichero, **no una vista de negocio**: no está en el menú de secciones, se llega desde el pie de página (y desde Cargar, antes de publicar).
10. **Análisis entre cortes** (`app/cargable/analysis.py`, `GET /api/cargable/analysis`): lo que una sola foto no dice —cronicidad por nodo sobre todos los cortes, mix frente a tasa, servicios cuyo agregado esconde déficit, y una sola lista de prioridad—. Lee la serie entera, así que **no sigue al corte elegido**, solo al periodo; y como el resto, no calcula: agrega con `kpis` sobre el **subárbol** de cada nodo (`analysis.by_node`, contrastado contra `views.by_service` y `views.tree`).

11. **Dónde están esas horas** (`views.hours_split`, `GET /api/cargable/hours`, pantalla `/horas`): una categoría del
    tiempo no cargable (BD, MD&I, M&O, S&U, PD&R o la ausencia) partida por **todas las dimensiones a la vez** y seguida
    corte a corte. Dos medidas por fila: el **peso** dentro de la fila (horas de la categoría / horas disponibles de la
    fila) y el **volumen** (qué parte de las horas del nodo se concentra ahí). La **industria es la última parada**: no
    hay cliente en el extracto (§2.1) y la pantalla lo dice.

Cada vista se reconcilia contra el HTML oficial de su fecha y contra el total raíz.

## 6. Alertas por excepción (YAML, umbrales provisionales)

Implementadas (`backend/config/cargable/alerts.yaml`, una regla = una entrada, todo marcado `provisional`):
- `chg-vs-goal`: var ≤ −1 pp = REVISAR, ≤ −3 pp = ALERTA, evaluada sobre la variación **exacta**, con `min_fte` (20) y `min_abs` en $K por periodo. Ámbitos: servicio, unidades L4 y niveles de gestión. Un nodo sin objetivo no se evalúa (se cuenta).
- `mon-drag`: monetizada ≤ −25 $K (REVISAR) / −75 $K (ALERTA) en PTD y −150 / −400 en QTD.
- **Una alerta por nodo**: si saltan varias reglas se fusionan (gana la severidad más alta, la lista de reglas queda en `hits`).
- Las unidades se etiquetan con su **ruta completa** (`Digital Core > AI and Data`), porque el mismo nombre existe bajo varios servicios.
- `goal_is_estimate` avisa de que el objetivo dinámico agregado es una estimación.
- Causa: top-3 hijos con más monetizada negativa (con su peso sobre el nodo) y la categoría no cargable que más supera a Iberia (≥ 0,5 pp). El caso Keepler sale solo de los datos.
- `chg-vs-prev-cut`: caída frente al corte anterior, REVISAR ≤ −2 pp y ALERTA ≤ −4 pp en PTD (−0,75 y −1,5 pp en QTD), con `min_fte` 30. **Compara cada nodo con su propio valor exacto en el corte anterior**, recalculado desde horas, y no con el `Prev Chg %` de la fuente, que solo es exacto en servicios y total (en el resto es una estimación que se equivoca 0,43 pp en el total). Por eso vale para cualquier nodo y nivel. Necesita el corte anterior: en el primer corte no se evalúa y se avisa en `summary.rules_not_evaluated`. La API lo busca sola.
- Causa de la caída: los hijos que más horas cargables pierden **a su propio ritmo anterior** (`horas disponibles ahora × cambio de chargeability`) y la categoría no cargable que más sube frente al corte anterior. Los umbrales se justifican con el histórico de Iberia: el PTD se mueve entre −0,2 y +1,2 pp por corte y el QTD entre +0,2 y +0,7 pp.
- Cada regla conserva su propio texto en `hits[].action`: en una alerta fusionada el titular sigue a la regla más grave.
- Volumen sobre el 15/11 con el fichero completo: **23 alertas en PTD y 27 en QTD** con las tres reglas (de ~120 nodos evaluados); la regla del anterior aporta 3 en PTD (Client Groups −3,2 pp, igual que el HTML; Digital Core › Amazon Web Services −3,1 pp; Supply Chain › Planning −2,0 pp) y ninguna en QTD. En el corte del 31/10 frente al 15/10 aporta 13 en PTD y 6 en QTD. Es alto frente a las 3–10 por lente del proyecto de ventas: depende de los umbrales, que están sin validar.

Pendiente: reglas de negocio por industria / job family (ahora viables), p. ej. sobre `Not Assigned`.

### 6.1 Alertas de calidad de datos (`config/cargable/quality.yaml`, `app/cargable/quality.py`)
Van **aparte** de las de negocio: una alerta de negocio dice "esta unidad está por debajo del objetivo"; una de calidad dice "este número puede no significar lo que crees". Severidades ALERTA / REVISAR / INFO (INFO avisa de cualquier valor positivo, salvo que la regla lo desactive con `info: null`). Cada regla es una entrada con sus umbrales, la nota que los justifica y su texto; la lógica de cada comprobación vive en `CHECKS`. Los umbrales son **provisionales** y se fijaron mirando los cinco cortes reales.

| Regla | Qué mide | Umbrales (revisar / alerta) |
|---|---|---|
| `no-goal` | % de FTE con chargeability y sin objetivo oficial ni dinámico | 1 % / 3 % (INFO > 0) |
| `qtd-hours-without-fte` | % de horas QTD de hojas con 0 FTE (bajas o cambios de unidad) | 1 % / 10 % |
| `category-overflow` | exceso del cierre de horas (cargables + BD + MD&I + M&O + S&U + PD&R sobre las disponibles) | 1 % / 3 % |
| `chg-over-capacity` | horas cargables por encima de las disponibles, sobre el total | 1 % / 3 % |
| `negative-values` | hojas con FTE u horas negativos | 1 hoja / 50 hojas |
| `not-assigned-share` | % de FTE con industria `Not Assigned`, con su chargeability y monetizada | 2 % / 10 % |
| `detail-coverage` | % de FTE sin algún campo de detalle (país, nivel fino, job family, industria) | 0,5 % / 10 % |
| `fte-total-change` | salto relativo de la plantilla total frente al corte anterior | 1 % / 5 % |
| `unit-fte-change` | unidad (L4 y L5) que aparece, desaparece o cambia de plantilla | 50 / 200 FTE |
| `prev-source-mismatch` | el `Prev Chg %` de la fuente frente a la chargeability del corte anterior cargado | 0,05 / 0,5 pp |
| `official-target-change` | cambio del objetivo oficial entre cortes | 0,05 / 1 pp |

Las cuatro últimas **comparan cortes**: sin el corte anterior no se evalúan y se listan en `summary.rules_not_evaluated` (en el primer corte). `unit-fte-change` aplica "un evento, una alerta": un nodo no se avisa si un hijo ya explica ≥ 80 % de su cambio en la misma dirección. La API sirve el resultado en `/api/cargable/quality/alerts` y busca sola el corte anterior; `/api/cargable/quality` sigue devolviendo el informe crudo de la ingesta.

**Qué encuentra en tus cinco cortes:**
- **15/10**: plantilla −6,1 % (−624,8 FTE, ALERTA), casi todo en `Supply Chain and Engineering > Infra & Capital Projects Engineering` (−628,6 FTE). Las horas QTD de personas con 0 FTE suben al 4,9 % de las horas del trimestre.
- **15/11**: aparece `Digital Core > AI and Data > Keepler` (+215,85 FTE, ALERTA) y la plantilla sube +1,8 % (REVISAR); sus nodos padre no se repiten.
- **Los cortes ordinarios (30/09, 31/10) no generan avisos de plantilla.**
- **Constantes en todos los cortes**: 5-10 hojas con FTE u horas negativos (REVISAR); `Not Assigned` entre el 3,8 % y el 6,8 % de los FTE (REVISAR) con una monetizada de −265, −235, −169, −192 y −197 $K en cada corte; y, como INFO, un exceso de cierre de horas del 0,3-0,5 %, un 0,4-0,8 % de horas cargables por encima de la capacidad en PTD y un 0,45-0,8 % de FTE sin objetivo.
- **Los controles de integridad no saltan en ningún corte**: el `Prev Chg %` de la fuente coincide con el corte anterior (0,0000 pp) y el objetivo oficial es 86,148 % en todos. Si algún día saltan, el corte anterior está desfasado o la fuente ha reexpresado el histórico.
- Ninguna regla de un solo corte llega a ALERTA con los datos reales (guardia de calibración en los tests).

## 7. Mapa de reutilización del código de ventas

| Acción | Módulos |
|---|---|
| **Reutilizar casi igual** | `repo/` (protocolo + parquet/sqlite), `ingest/dq.py` (patrón), `config_store`, `users`, `notify`, `analysis`, `agents/diagnostico` (motor de reglas), `api/` base, `frontend` (shell, filtros, gráficos), `infra/azure` |
| **Adaptar** | `ingest/schema|loader|normalise` (parser del pivot con `Total` repetidos), `engine/kpis|views|export|reconcile`, `config/*.yaml`, plantillas de alerta/email, vocabulario del portal |
| **Rehacer** | `lenses/*`, las 22 `config/views/*.yaml`, tests de reconciliación |
| **Descartar** | `engine/pivot_extract`, `prd_cache`, `close_draft`, `missing_rev`, `parallel_accounts`, drill a filas de Book1 |
| **Replantear** | `agents/consulta` v1–v4: muy acoplado a ventas. Propuesta: **Consulta mínima** (herramientas MCP sobre el motor) en lugar de portar la v4 |

## 8. Decisiones propuestas (ADR pendientes)

- **A1** Proyecto nuevo con la base copiada, no un fork con renombrado masivo.
- **A2** Reconciliar contra el HTML oficial de la misma fecha y por aditividad, con tolerancia ±0,05 pp.
- **A3** Consulta mínima sobre el motor; la v4 de ventas no se porta.
- **A4** Datos solo locales; el LLM recibe solo agregados.
- **A5** Objetivo efectivo = oficial si existe, si no dinámico (regla del usuario), siempre con `goal_source` visible.
- **A6** La monetizada es dato de la fuente (contra objetivo dinámico), nunca recalculada.
- **A7** Las variaciones en pp se muestran con la convención del informe oficial (diferencia de porcentajes redondeados a 1 decimal, `var_goal_pp_display`) para que las cifras cuadren con lo que ve la gente. La exacta (`var_goal_pp`) se conserva para alertas, umbrales y cálculos, y se ofrece como detalle.

## 9. Dudas

**Resueltas con el Detalle**
- La monetizada: se calcula contra el objetivo dinámico, es aditiva y se toma de la fuente.
- Referencia oficial: el HTML del 15/11, reproducible al 100 %.
- Los 2 FTE sin clasificar: *SPP Global Capability Centers*.
- Desglose no cargable por nodo: ya disponible.
- País por servicio y nivel: el fichero de detalle completo lo trae para el 100 % de los FTE y reconcilia con el HTML.
- Qué es `Prev Chg %`: en PTD el PTD del corte anterior; en QTD el cierre del trimestre anterior (constante).
- Histórico: cinco cortes quincenales cargados.

**Abiertas**
1. Cómo se calcula la dilución de Keepler (−0,9 pp y −0,4 pp en el HTML; el motor da −0,80 y −0,27).
2. ¿Se quiere resumen ejecutivo generado (cifras del motor, redacción del LLM)?
3. Umbrales reales de alerta y qué FTE mínimo cuenta como nodo relevante: hoy salen 21 alertas en PTD y 27 en QTD.
4. Residuo de cierre de horas (100,5 %): ¿conocéis la causa (horas extra, ajustes)?
5. Unidades con horas y sin FTE (382 hojas QTD; Commercial y S&C sin FTE): hoy solo se avisa.
6. Objetivos oficiales por país, industria y job family: el Detalle solo trae oficial en servicios y total. ¿Existen en algún otro sitio?
7. `Industry = Not Assigned` (584 FTE, el 6 %, −196,5 $K): ¿es un dato pendiente de clasificar o personas sin cuenta asignada? Es la clave del desvío de Iberia (ver §2.9).
8. El objetivo oficial por país existe en el informe (Spain 86,0 %, Portugal 86,1 %, Andorra 89,5 %) pero no en el Detalle: ¿se puede añadir al extracto?
9. Hojas con FTE u horas negativos (5-10 por corte): ¿son ajustes o reversos legítimos o errores de extracción?
10. Hojas con más horas cargables que disponibles (160-270 por corte, un 0,4-0,8 % de las horas en PTD): ¿son horas extra? Hoy solo se informa (INFO).
11. ¿Quién debe recibir las alertas de calidad? Son distintas de las de negocio: avisan al dueño del dato, no al responsable de la unidad.

## 10. Entorno

Instalados el 20/11/2026 con winget: Python 3.12.10, uv 0.13.9, Node 26.13.1 y Git 2.56. Dependencias del backend instaladas con `uv sync` (en `backend/.venv`). La carpeta todavía no tiene `.git` y el frontend no tiene `npm ci`.

## 11. Estado de implementación

Módulo nuevo `backend/app/cargable/` (independiente del código de ventas):
- `ingest.py`: lectura del Detalle (87 columnas), guarda de cabecera (`SchemaError` si cambia el formato), extracción de hojas, objetivos y anterior de los subtotales, informe de calidad y manifiesto. CLI: `uv run python -m app.cargable.ingest [--save] [fichero ...]`; sin ficheros carga **todos los cortes** de la carpeta.
- `kpis.py`: agregación por horas, objetivo efectivo (oficial → dinámico → "Sin objetivo"), variación exacta y de informe, anterior (exacto en total y servicios, estimado en el resto), efecto de un nodo.
- `paths.py`: el origen confidencial vive fuera del repo (`CARGABLE_SOURCES_DIR`, por defecto la carpeta superior). Los cortes se ordenan por la **fecha del nombre** (`..._YYMMDD.xlsx`), no por fecha de modificación; se ignoran los `~$` de Excel y los ficheros sin fecha.
- `repo.py`: repositorio parquet de cargas (`fact`, `goals`, manifiesto y calidad); idempotente por sha256; `cuts()`, `get(as_of=...)` y `get_all()`; `CURRENT` es siempre el corte más reciente por fecha, se guarden como se guarden. `--save` no guarda si la calidad tiene fallos. Los datos persistidos van a `data/cargable/` (ignorado por git).
- `views.py`: resumen, por servicio, por nivel, servicio × nivel, árbol navegable L3→L7 (con fila `(directos)` para que los hijos sumen siempre el nodo), puente de monetizada, **evolución histórica** y calidad. No calcula nada: todo sale de `kpis`. Las unidades sin datos devuelven `null`, nunca 0.
- `alerts.py` + `config/cargable/alerts.yaml`: alertas de negocio por excepción con causa (ver §6).
- `quality.py` + `config/cargable/quality.yaml`: alertas de calidad de datos, incluidas las que comparan cortes (ver §6.1).
- `api.py`: app FastAPI propia, de solo lectura (`GET`), en `127.0.0.1:8100`: `/api/cargable/{health,cuts,summary,views/service,views/level,views/service-level,views/dimension,tree,bridge,evolution,alerts,quality/alerts,quality}` (`views/dimension?dim=country|mgmt_level|job_family|industry[&path=...]`) con `period=PTD|QTD` y `as_of=YYYY-MM-DD` para elegir corte. No ingesta: las cargas se crean por CLI.

Tests (`backend/tests/cargable/`, **181 pasan, ruff limpio**): 119 sobre pivots sintéticos sin datos confidenciales (ingesta, KPIs, repositorio, cortes, vistas, dimensiones, alertas de negocio y de calidad, y API) y 62 contra los cinco cortes reales y las cifras del HTML, incluido recorrer **todo el árbol** comprobando que los hijos suman al padre, el anterior exacto (+0,8 pp PTD y −0,5 pp QTD), el país, el histórico, que cada dimensión suma Iberia y que **cada alerta frente al corte anterior coincide con un recálculo independiente** desde los hechos de ambos cortes (todos los pares consecutivos, PTD y QTD). Se saltan con aviso si faltan los ficheros. Informe de calidad real del 15/11: 0 fallos y 7 avisos. Arrancar el servidor real y consultarlo solo se probó con la versión anterior de los ficheros y de la API (antes de `cuts`, `evolution` y `as_of`); con esta versión la API se ha probado solo con el cliente de test.

Pendiente: reglas de negocio por industria / job family (ahora viables); portal; Consulta mínima; `npm ci` y `git init`.
