# Ask transversal del HR Hub — diseño y plan

**Estado: propuesta. No hay nada implementado.** Este documento es para decidir, no para ejecutar.
La decisión de arquitectura, una vez aprobada, vive en `knowledge/decisions/adr-0059-ask-transversal-hr-hub.md`.

Fecha: 3 de diciembre de 2026 · Rama: `evolucion-followup` · Autor: sesión de diseño del Ask transversal

---

## 0. Lo primero: tres cosas que chocan con el encargo

Antes del diseño, lo que no cuadra. Son decisiones tuyas, no mías.

**1. Supply & Demand no puede estar en la primera versión.** El encargo pide cruzar las cinco áreas.
Cuatro tienen diccionario de métricas (`backend/config/hr_semantic/`); Supply & Demand **no tiene ninguno**,
y además está parada a propósito, sin pantallas ni rutas publicadas. Un asistente no puede nombrar métricas
que nadie ha definido. Lo honesto es que el asistente conteste «Supply & Demand está en construcción y no
tiene datos publicados» y que el área entre cuando se reanude. Alternativa: desbloquear Supply antes, que es
otro encargo.

**2. Los cruces entre áreas, hoy, casi ninguno se sostiene.** Esto es el hallazgo importante y está
desarrollado en el §2.4. Resumen: las cuatro áreas vienen de cuatro ficheros distintos, con cuatro árboles de
organización distintos, cuatro fechas de corte distintas y, en dos casos, la misma palabra significa dos cosas
distintas. Se puede cruzar mucho menos de lo que parece, y decirlo es parte del producto.

**3. Esta sesión no está en una rama aparte.** El encargo decía que sí. Está trabajando en la misma copia del
proyecto que la sesión principal, sobre la rama `evolucion-followup`, que tiene cambios suyos a medio hacer
(el congelado del portal). Por eso aquí **solo se han creado ficheros nuevos** y no se ha tocado ni confirmado
nada de lo suyo. Si quieres que esto viva en su propia rama, hay que crearla cuando la otra sesión termine.

---

## 1. Qué hay ya construido, y qué se aprovecha

El repositorio tiene dos cosas que parecen lo mismo y no lo son.

**El Ask del HR Hub** (el que se ve en el portal): cinco módulos `ask.py`, uno por área, más la pantalla
`AskPage.tsx`. Son deterministas y sin modelo: buscan palabras clave en la pregunta, eligen una vista, y
formatean las cifras que esa vista ya calculó. Lo que no entienden, lo rechazan. Funcionan y no se tocan.

**El agente de consulta del portal financiero**: `backend/app/agents/consulta/`, unas 40.000 líneas y 76
ficheros de pruebas. Es un sistema completo que traduce una pregunta en un plan tipado, lo ejecuta contra el
motor y verifica la respuesta. **Está en este repositorio pero no está conectado al HR Hub**: cuelga de la otra
API (la del portal SPP, puerto 8000), cuyo frontend ni siquiera está en esta copia.

### 1.1 Lo que se reutiliza tal cual

| Qué | Dónde | Por qué |
|---|---|---|
| **El sobre de la respuesta** | `backend/app/cargable/kit.py` → `result()` | Ya define el contrato que la pantalla pinta: texto, componentes (KPI, tabla, gráfico), llamadas hechas, «he entendido», supuestos, siguientes preguntas, verificado sí/no. El agente nuevo emite exactamente esto y **el frontend no necesita un renderizador nuevo** |
| **La pantalla de Ask** | `frontend/src/components/pages/AskPage.tsx` | Sus piezas (KPI, tabla, gráfico, el desplegable «See how it was calculated», los chips de seguimiento) se reutilizan sin editarlas |
| **Los endpoints de cada área** | `/api/cargable/*`, `/api/hcplan/*`, `/api/talent/*`, `/api/attrition/*` | **Son las herramientas del agente.** No se calcula nada nuevo: el agente llama a lo mismo que llama la pantalla |
| **El cargador del diccionario** | `backend/app/hr_semantic/catalog.py` + `GET /api/semantic/hr/{área}` | Es el catálogo que le dice al modelo qué existe y cómo se llama |
| **La fontanería de llamadas a modelos** | `backend/app/agents/consulta/v2/llm.py` | Código operativo caro de conseguir y sin dominio: motivos de error cerrados (el usuario nunca ve la salida cruda del modelo), reintento cuando la autenticación falla de forma intermitente, límite de llamadas simultáneas en la máquina, aislamiento de la configuración personal, tope de gasto por llamada, soporte de Windows |
| **El proveedor simulado y la grabación** | `v4/translate/backends.py` → `ReplayTranslator`, `RecordingTranslator` | **Esto es exactamente el «proveedor simulado» que pide el encargo**: graba una vez las respuestas de un modelo real y las reproduce sin modelo, para pruebas y para la primera versión |
| **La forma del histórico por usuario** | `backend/app/consulta/store.py` | Conversaciones y turnos en SQLite local, con filtro por usuario y papelera |

### 1.2 Lo que se adapta

| Qué | Qué se conserva | Qué cambia |
|---|---|---|
| **La capa de proveedor** (`v4/translate/backends.py`) | La clase base `Translator`, el `complete()`, el `version` que entra en las claves de caché, y el ciclo «traduce → valida → como mucho una reparación» | Se saca de `v4/translate/` (no es cosa de traducir) a un `app/llm/` compartido, y se le añaden los proveedores que faltan. Ver §3.5 |
| **La idea del plan tipado** (`v4/qpl/schema.py`) | La forma: un esquema cerrado, con `extra="forbid"`, donde el modelo **solo puede escribir identificadores que el catálogo conoce** | El vocabulario actual es financiero (clientes, CG, backlog, k$/k€). Se escribe un esquema nuevo, mucho más pequeño, generado desde `hr_semantic`. No se intenta generalizar el existente |
| **El verificador** (`v4/verify/checks.py`) | El principio, que es el bueno: comprobar **objetos tipados**, no juzgar la prosa con expresiones regulares, y escanear el texto final solo para comprobar que cada cifra que aparece es un hecho | De 1.393 líneas atadas al catálogo financiero se portan cuatro o cinco comprobaciones. Ver §3.4 |
| **El bloque de fuentes** (`v4/meta/sources.py`) | Dos reglas: cada fuente llama a la misma función que llama la pantalla, y una fuente que no tiene dato dice «no medido» en vez de inventarse un 100 % | Se reescribe para las cuatro áreas de RR. HH. |
| **El servidor de herramientas** (`agents/consulta/server.py`) | El vallado: cada resultado va envuelto en una marca de «esto son datos, no instrucciones», solo agregados, máximo 200 filas, unidad en cada valor | Hoy arranca un proceso aparte por cada pregunta. Las herramientas pasan a servirse dentro del propio proceso |

### 1.3 Lo que se descarta, y por qué

- **`agents/consulta/agent.py` como forma de ejecutar.** Lanza un proceso de la herramienta de escritorio
  `claude` y un servidor de herramientas **por cada pregunta**. Funciona, pero ata el HR Hub a que esa
  herramienta esté instalada y con sesión iniciada en la máquina — que es justo lo que hay que poder cambiar — y
  no puede funcionar en la copia congelada del portal. Se conserva como referencia de «o está verificado o no
  se publica»; se descarta como arquitectura.
- **Todo el camino v2** (`v2/pipeline.py`, `v2/semcheck.py`): un modelo planificaba, otro redactaba en prosa
  libre y un tercer paso juzgaba esa prosa con expresiones regulares. Ya quedó superado en su propio proyecto
  (ADR-0041) y la lección está escrita en el código: **no se juzga la prosa, se juzgan los objetos**.
- **La pila de reconocimiento de entidades de v4** (`v4/resolve/`, unas 4.000 líneas): está afinada a los
  nombres de Book1 (clientes, contratos, Sub-CG). RR. HH. tiene otras entidades y cuatro árboles de
  organización distintos. Portarla costaría más que escribir la pequeña que hace falta.
- **El diccionario financiero** (`config/semantic_layer.yaml`, `agents/consulta/semantic.py`): RR. HH. tiene
  el suyo.
- **El enganche a la API** (`app/consulta/runner.py`, `api/routers/consulta.py`): sirve a la otra aplicación.

### 1.4 Una advertencia de tamaño

El agente financiero son 40.000 líneas y 76 ficheros de pruebas **para un solo dominio**. Rehacer eso para
cinco áreas no es un trabajo de semanas. El plan de §6 no es «portar v4»: es **lo más fino que respeta las
reglas**, con el agente financiero como libro de texto de lo que ya se aprendió por las malas.

---

## 2. La capa semántica: ¿sirve de columna vertebral?

**Sí, y ya es la mitad del contrato.** Pero le faltan cinco cosas para serlo entero.

### 2.1 Qué tiene hoy

Por área (`backend/config/hr_semantic/<área>/`), cuatro ficheros:

- **`metrics.yaml`** — cada métrica con identificador estable, tipo (se suma / es un ratio que se recalcula /
  se deriva de otras / es una etiqueta), unidad, si se puede sumar entre filas, la fórmula en texto, el campo
  del motor que la produce y una definición. Chargeability tiene 20 métricas y Attrition 30, muy bien escritas.
- **`dimensions.yaml`** — las columnas del fichero de origen, con su cabecera real, su etiqueta y si se puede
  pedir «por X».
- **`vocabulary.yaml`** — las palabras clave en inglés, español y portugués con las que el Ask actual entiende.
- **`rules.yaml`** — las reglas de negocio con identificador y el texto que se le enseña al usuario, más una
  lista de **temas sin fuente** con sinónimos y la respuesta que hay que dar.

Y, sobre todo: **no contiene ni una cifra**, se valida al cargar (una referencia rota para el arranque, nunca
una pregunta) y hay pruebas que lo contrastan contra el motor. Es exactamente la pieza que un agente necesita
para saber qué puede preguntar y con qué nombre.

### 2.2 Qué le falta para ser el contrato entre el modelo y los motores

**1. Supply & Demand no tiene carpeta.** Cuatro áreas de cinco.

**2. No hay enlace de la métrica a la llamada.** `engine: chg` nombra un campo de un resultado interno, no una
petición que el agente pueda hacer. Falta, por métrica: **qué petición la devuelve** (ruta, parámetros
obligatorios, en qué campo de la respuesta aparece). Hoy ese conocimiento vive solo dentro de cada `ask.py`.
**Este es el hueco más grande.**

**3. No está declarado el corte.** Cada área tiene un reloj distinto y lo saca de un sitio distinto:
Chargeability de la fecha del nombre del fichero (quincenal); HC Plan de la fecha del nombre del ATP; Talent
del último cambio de estado de un candidato; Attrition del texto del filtro que el BI imprime debajo de los
datos. El diccionario no lo dice. Para poder citar el corte sin que el modelo se lo invente, el contrato tiene
que decir **de qué petición y de qué campo sale el corte de cada área, y con qué grano**.

**4. No hay tabla de equivalencias entre áreas.** Es el §2.4.

**5. Hay magnitudes que se llaman igual y no lo son.** El diccionario no lo marca:

| Palabra | En un sitio | En otro | Por qué no son la misma |
|---|---|---|---|
| **Plantilla** | HC Plan: `end` (FTE al final del periodo, del ATP) | Attrition: `hc_end` (plantilla activa a fin de mes, del BI) y Chargeability: `fte` (FTE del extracto de horas) | Tres ficheros, tres poblaciones, tres fechas |
| **Rotación** | HC Plan: `attr_rate` = salidas ÷ media de FTE inicial y final | Attrition: `total_rate_12m` = bajas ÷ plantilla activa media | Distinto origen y **distinto denominador**. Dan números distintos y los dos son correctos |

El agente tiene que elegir una, decir cuál ha elegido, y no mezclarlas jamás.

**6. Los «sin fuente» son texto y están desactualizados.** Chargeability y Talent dicen los dos «el área de
Attrition todavía no está construida» — y está construida. Además son cadenas de texto, no rutas: deberían
llevar `route_to: attrition` para que el agente transversal **reenvíe** en vez de rechazar.

**7. El vocabulario no se sirve.** La API lo omite a propósito («es un detalle del Ask»). Para un agente
transversal el vocabulario es precisamente lo que desambigua: la palabra «rotación» pertenece a dos áreas.

**8. Las reglas de materialidad no son legibles por máquina.** «Una tasa solo se compara entre unidades a
partir de 50 FTE» está como prosa. Como prosa el modelo se la puede saltar; como campo (`min_base: 50`) el
ejecutor la impone.

### 2.3 Veredicto

Se conserva tal cual y se extiende con cinco campos: **enlace a la llamada, declaración del corte, tabla de
cruces, marca de homónimos y ruta de reenvío**. Y la auditoría del catálogo debe fallar cuando a un área le
falte cualquiera de ellos — igual que hoy falla si una métrica referencia otra que no existe.

### 2.4 Qué cruces se sostienen hoy y cuáles no

Esto es lo que hay que firmar antes de que el asistente cruce nada.

**El problema de base: cuatro árboles de organización incompatibles.**

| Área | Cómo nombra la organización |
|---|---|
| Chargeability | `Org Unit Level 3` … `Level 7` (del Detalle de cargable) |
| HC Plan | `Org. Unit Level 01` … `03` (del ATP) |
| Talent Acquisition | `SUP.ORG1` … `SUP.ORG3` (de Workday) |
| Attrition | `Org 2` … `Org 5` (del export del BI) |

Nada garantiza que el «nivel 3» de uno sea el «nivel 3» de otro, ni que los nombres coincidan. **No existe
ninguna tabla de equivalencias y no se puede deducir del dato.** Alguien tiene que escribirla.

**El escalafón tampoco encaja del todo.** Chargeability y HC Plan usan el grupo de nivel de siempre;
Attrition usa uno que **funde** Senior Managing Director y Managing Director en «Accenture Leadership»; Talent
no tiene grupo, solo el nivel fino. Se puede cruzar a grueso, pero el nivel de dirección no cuadra y Talent se
queda fuera.

**Los relojes no coinciden nunca.** Quincenal contra mensual contra mensual contra mensual, con cuatro fechas
distintas. Dos áreas en la misma respuesta son siempre dos fechas distintas.

#### Cruces que sí se sostienen (v1)

1. **Por país, mismo mes, en forma de relato — no de aritmética.** «Los países donde la cargabilidad va por
   debajo del objetivo y además la rotación voluntaria está alta.» Dos cifras una al lado de la otra, cada una
   con su fuente y su corte. Se puede decir que coinciden; **no se puede dividir una entre otra**.
   *Con un aviso*: en Chargeability el país solo está desplegado para parte de la población (está marcado
   `detail_only`) y nunca lleva objetivo oficial. Hay que decirlo cada vez.
2. **Por grupo de nivel, a grueso, entre Chargeability, HC Plan y Attrition**, con el aviso de «Accenture
   Leadership» y dejando Talent fuera.
3. **Dentro de HC Plan**, entradas contra salidas contra plantilla: un solo fichero, ya es coherente.

#### Cruces que NO se sostienen, y por qué

| Cruce tentador | Por qué no |
|---|---|
| Posiciones abiertas (Talent) ÷ plantilla (HC Plan o Attrition) = «tasa de vacantes» | Dos árboles de organización distintos, dos fechas distintas, y **una posición no es un FTE** |
| Rotación de HC Plan contra rotación de Attrition | Dos fuentes y **dos denominadores distintos**. Compararlas es comparar dos definiciones, no dos realidades |
| Contrataciones de Talent contra entradas orgánicas de HC Plan | Poblaciones distintas, fechas distintas, y «candidato que acepta» no es «alta en plantilla» |
| Horas de déficit de cargabilidad → «hacen falta X contrataciones» | No hay ningún vínculo en el dato entre horas cargables y demanda abierta. El puente sería Supply & Demand, que está parada |
| Cualquier cosa con Supply & Demand | Sin diccionario, sin rutas, parada |

**Regla de diseño que sale de aquí:** en la versión 1 un cruce es **narrativo** (dos cifras lado a lado, cada
una con su fuente) y nunca **aritmético**. Para que un cruce sea aritmético tiene que estar declarado en el
catálogo como una métrica derivada con su definición y su dueño funcional — y hoy **no existe ninguna**.

---

## 3. Arquitectura

### 3.1 La forma: el modelo encamina, el motor calcula, el código escribe las cifras

```
  pregunta
     │
     ▼
 [1] ENTENDER      el modelo devuelve un PLAN en JSON tipado      ← catálogo de hr_semantic
     │             (solo identificadores que el catálogo conoce)
     │             se valida; si no vale, UNA reparación y basta
     ▼
 [2] EJECUTAR      el código llama a los endpoints que ya existen
     │             cada cifra se guarda como un HECHO:
     │             valor, unidad, área, petición, parámetros, corte
     ▼
 [3] REDACTAR      el modelo escribe la prosa CON HUECOS: «{h1}», «{h2}»
     │             nunca escribe un dígito
     │             el código rellena los huecos con los Hechos
     ▼
 [4] VERIFICAR     el código comprueba que cada número del texto es un Hecho
     │             si no lo es, la respuesta no se publica
     ▼
  respuesta = el sobre de siempre + el bloque de fuentes, corte y límites
```

**El paso 3 es lo importante.** Es lo que convierte «el modelo no calcula» de promesa en imposibilidad: el
redactor recibe los hechos y está obligado a escribir huecos; es el código quien pone el número. Un modelo que
escriba un dígito en su prosa falla la verificación y su respuesta se descarta.

*Alternativa que se descarta:* darle las herramientas al modelo y dejar que redacte libremente con las cifras
delante, verificando después — que es lo que hace hoy `agent.py`. Funciona, pero la garantía pasa a ser «lo
hemos comprobado luego» en vez de «no podía». Para un portal cuyas cifras se citan en comités, gana la
garantía fuerte.

### 3.2 El plan: qué puede escribir el modelo

Un esquema pequeño, **generado desde el catálogo**, donde todo valor posible es una lista cerrada:

```
intención:  estado | comparar | tendencia | anomalía | causa | definición
pasos:      de 1 a 4, cada uno:
    área        chargeability | hc-plan | talent-acquisition | attrition   (del catálogo)
    métricas    identificadores de métrica de ESA área                      (del catálogo)
    desglose    identificador de dimensión, solo las marcadas «se puede pedir por X»
    filtros     {dimensión: [valores]}   — los valores se comprueban contra /options
    periodo     las claves de tiempo propias del área (PTD/QTD, mes, ventana 1M/3M/12M)
    ref         resultado del paso N   (para las preguntas de seguimiento)
cruce:      ninguno | {sobre: país|grupo_de_nivel, áreas: [...], tipo: narrativo}
```

Un área inventada, una métrica inventada o un cruce no declarado **son un error de validación, no una
respuesta equivocada**. El modelo nunca escribe un número, ni una etiqueta que no exista, ni una fórmula.

### 3.3 Cómo se mantiene el contexto

Un estado de conversación por usuario (la forma ya está en `store.py`): el último plan, el foco (área +
filtros + periodo) y los hechos del último turno con sus identificadores.

Una pregunta de seguimiento se intenta primero como **parche determinista** sobre el plan anterior («¿y por
país?» = cambiar el desglose, sin modelo), y solo va al modelo cuando el parche no encaja. Y una regla que el
agente financiero ya tiene escrita y conviene conservar literalmente: **la respuesta anterior sirve para
entender a qué te refieres, nunca como fuente de cifras**. Los hechos se vuelven a pedir.

### 3.4 Qué comprueba el verificador

Cinco comprobaciones, todas sobre objetos, no sobre prosa:

1. **Cada cifra del texto final es un Hecho.** Se escanea el texto y cada número tiene que corresponder a un
   hecho de este turno. Si hay uno que no, la respuesta no se publica. *Esta no puede fallar nunca: no es un
   objetivo del 99 %, es cero.*
2. **Ningún filtro se ha perdido.** Lo que el usuario pidió está en los parámetros de las peticiones que se
   hicieron.
3. **Las unidades no se mezclan.** No se suma un porcentaje con otro, no se promedia un ratio, no se suma algo
   marcado como no sumable.
4. **Ningún cruce sin declarar.** Si la respuesta pone dos áreas en la misma frase, el cruce tiene que estar
   en la tabla de cruces válidos, y ser narrativo.
5. **Materialidad.** Si una comparación de tasas no llega a la base mínima del área, se marca como no
   comparada en vez de compararse.

### 3.5 La capa de proveedor: ¿ya lo resuelve `v4/translate/backends.py`?

**La forma sí; la cobertura no.** Es importante decirlo con precisión porque el fichero está muy bien hecho.

*Lo que ya resuelve:* hay un punto de intercambio correcto — una clase base con un único método
`complete(sistema, usuario, tiempo)`, una `version` que entra en las claves de caché (cambiar de proveedor o
de modelo invalida la caché, que es lo correcto), un ciclo compartido de «parsea contra el esquema y, si
falla, UNA reparación» y, ya escritos, el proveedor simulado (`ReplayTranslator`) y el grabador
(`RecordingTranslator`).

*Lo que no resuelve:*
- El **único proveedor que funciona** lanza la herramienta de escritorio `claude` como un proceso hijo. Eso
  exige tenerla instalada y con sesión iniciada en esa máquina, y arrastra sus rarezas (los reintentos por
  «no has iniciado sesión» y los cerrojos de concurrencia de `v2/llm.py` existen por eso).
- **Azure es solo una interfaz**: la clase está escrita pero no tiene transporte y se niega a ejecutarse.
- **No hay** proveedor de API de Anthropic por HTTP, ni de modelos corporativos de Microsoft, ni de modelos
  locales.
- Vive dentro de `v4/translate/`, así que se lee como una pieza del agente financiero y no como la puerta del
  sistema.

*Propuesta:* subirlo a un `app/llm/` que sea **la única puerta a cualquier modelo** en todo el backend:

| Proveedor | Para qué |
|---|---|
| `replay` (por defecto) | Sin modelo. La primera versión y toda la integración continua |
| `claude-cli` | El actual, sin tocar: el entorno que Jon ya tiene |
| `anthropic-http` | API de Anthropic directa |
| `azure-openai` | Azure OpenAI dentro del tenant de Accenture — darle el transporte que le falta |
| `openai-compatible` | Modelos locales y pasarelas corporativas, que hablan ese mismo dialecto |

Un solo fichero de configuración (`config/llm.yaml`) dice cuál está puesto, con qué modelo, qué tiempos, qué
tope de gasto y si la salida estructurada es nativa o hay que parsearla. **El resto del sistema no nombra
nunca un proveedor.**

Un aviso honesto: la salida estructurada es nativa en Anthropic y en Azure OpenAI, y desigual en los modelos
locales. Por eso la capa declara `estructurada: nativa | parseada`, y el ciclo de «parsea y repara» que ya
existe cubre el segundo caso.

### 3.6 Qué sale de la máquina

Hacia el modelo viajan tres cosas: **la pregunta**, **el catálogo** (nombres de métricas y dimensiones, cero
cifras) y, para redactar, **los hechos elegidos** — que son cifras agregadas, justo lo que la regla 5 del
proyecto permite. En este encargo, además, ni eso: la primera versión va con datos inventados y proveedor
simulado, así que **no se mueve nada real**.

Cuando se encienda un proveedor de verdad, lo que hay que imponer en el código: solo agregados, nunca una
fila, nunca un nombre, y un tope de cuántos hechos viajan. Juega a favor que Talent ya descarta los nombres al
leer el fichero y que Attrition no guarda personas.

### 3.7 Convivencia con el Ask actual

No se toca ni se retira nada. El Ask de cada área sigue siendo la respuesta determinista de su área y pasa a
ser, además, **el respaldo cuando no hay modelo**. El agente nuevo es el único sitio donde se encamina *entre*
áreas. Los dos leen el mismo catálogo.

Tensión que conviene reconocer: hay dos encaminadores: las palabras clave de `ask.py` y el plan del modelo.
Eso roza la regla de «un sitio para cada cosa». Conviven por decisión explícita; queda anotado en el ADR como
duplicidad conocida, para revisarla cuando el agente nuevo esté medido.

---

## 4. Qué puedes hacer hoy, Jon

Tres listas. Sin tecnicismos.

### 4.1 Lo que se puede montar ya, sin pedir nada a nadie

- **Todo el diseño y todo el plan.** Hecho, es este documento.
- **La primera versión funcionando de punta a punta, sin ningún modelo.** Se escriben datos inventados con la
  forma de los ficheros reales y se usa un «proveedor simulado»: un fichero con respuestas grabadas que el
  sistema reproduce. Sirve para verlo funcionar, enseñarlo y decidir si el camino convence. No hay coste y no
  sale nada de la máquina.
- **El prototipo visual del asistente.** Está hecho: es la página estática que acompaña a este documento.
- **Probar con un modelo de verdad, pero solo con datos inventados.** Esto es importante y hay que decirlo con
  cuidado: tu portátil ya tiene instalada la herramienta de Claude Code que usas a diario, y el portal ya sabe
  hablar con ella — es así como funciona el agente del portal financiero que hay en este mismo repositorio.
  O sea que, con cero gestiones, se puede probar el asistente con un modelo real. **Pero solo con datos
  inventados**: usarlo con datos reales sería sacar datos de la máquina, y eso no se hace sin permiso.

### 4.2 Lo que necesita una API adicional

Hace falta en cuanto quieras que el asistente funcione **sin depender de tu herramienta de escritorio** — es
decir, en cuanto lo use otra persona desde el portal. Tres caminos, de más a menos recomendable:

| Camino | Qué es | Pros y contras |
|---|---|---|
| **1. Azure OpenAI dentro del tenant de Accenture** | Un modelo desplegado en la nube de Accenture, en Europa Occidental, con acceso privado | **Es el camino que el proyecto ya tiene escrito como destino.** Los datos no salen de Accenture. Es lo que hay que pedir |
| **2. API de Anthropic (Claude) directa** | Una clave de Anthropic | La más rápida de montar, pero es un proveedor fuera de Accenture: solo vale para datos inventados, salvo que exista acuerdo corporativo |
| **3. Un modelo local en la propia máquina** | Un modelo que se ejecuta en el portátil | Cero coste y cero salida de datos, pero la calidad baja bastante y el equipo tiene que aguantarlo |

**Cuánto cuesta, en orden de magnitud.** Cada pregunta del asistente son dos llamadas al modelo (entender y
redactar). Según lo que está medido en el agente que ya vive en este repositorio, una llamada cuesta
**céntimos**: del orden de 0,02 a 0,10 dólares. Con un uso de equipo pequeño, decenas de preguntas al día,
salen **unas pocas decenas de dólares al mes**. No es una cifra que decida nada: lo que decide es el permiso.

### 4.3 Qué permisos hay que pedir, y a quién

No conozco los nombres exactos de los roles en Accenture Iberia; los describo por su función, y habrá que
ponerles nombre.

1. **El dueño del dato de SPP.** Autorización para que cifras agregadas de RR. HH. salgan de la máquina hacia
   un modelo. El proyecto ya tiene esta condición escrita como puerta previa a cualquier despliegue en Azure.
   **Este es el permiso que de verdad bloquea**: sin él el asistente se queda con datos inventados, y eso es
   un punto de parada perfectamente digno.
2. **Seguridad de la información / privacidad de datos de empleado.** Aunque sean agregados, son datos de
   personas. Conviene llevarlo con la nota de que no viaja ninguna fila ni ningún nombre, y que dos de las
   cuatro fuentes ya descartan los nombres al leerlas.
3. **Quien gobierne el acceso a IA en Accenture.** Para conseguir el recurso de Azure OpenAI en el tenant, en
   Europa Occidental, y el permiso para llamarlo desde el portal.
4. **Los dueños funcionales de cada área** — quienes entregan el ATP, el dashboard de Recruiting y el export
   de HC & Attrition. **No por el modelo, sino por las preguntas transversales**: alguien tiene que firmar qué
   cruces entre áreas son válidos (§2.4). Sin esa firma el asistente no cruza, y lo dice.

---

## 5. Propuesta visual: el asistente global

Prototipo estático navegable: **`knowledge/product/wireframes/ask-global/index.html`** (se abre con doble clic;
no toca ninguna pantalla viva).

### Dónde vive

Un botón redondo anclado **abajo a la derecha, en todas las pantallas del hub** — la portada y las cinco
áreas — en el morado de la casa (`#A100FF`). Se abre con el botón, con `Ctrl+K`, y desde un enlace «Preguntar
a todas las áreas» al pie del Ask de cualquier área (que no cambia).

Se abre como **panel lateral derecho**, de unos 420 px y altura completa, por encima del contenido, que
conserva su scroll. En ventana estrecha sube desde abajo como hoja.

**Por qué panel y no página:** la gracia es que estás mirando una pantalla y quieres preguntar sobre lo que
ves. La respuesta tiene que aparecer **al lado** de la pantalla, no en lugar de ella.

### Qué muestra

**Al abrirse**, lo primero es el contexto que ha recogido, como píldoras con su aspa — la misma idea que la
barra de selección que el portal ya usa: `Chargeability` · `Corte 15/11/2026` · `Iberia` · `PTD`. Se pueden
quitar.

**Vacío**, tres preguntas de ejemplo, una de cada tipo, para que los límites se aprendan en la primera
pantalla: una de estado, un cruce válido y **un cruce que no se sostiene** (para que se vea cómo lo rechaza).

**Mientras piensa**, no un reloj de arena: **los tres pasos reales, encendiéndose de uno en uno**, porque
enseñarlos es también la forma de enseñar que el modelo no calcula:

1. `Entendiendo la pregunta` → 2. `Consultando los motores` (van apareciendo como chips las áreas que toca)
→ 3. `Redactando`

Cada paso terminado se queda con su marca. Si falla, dice cuál.

**Al citar**, debajo de cada respuesta, un bloque fijo de tres líneas, **siempre visible, nunca plegado**:

- **Fuentes** — una línea por área: el fichero y la consulta.
- **Corte** — una línea por área, **con su propia fecha y su grano**. Dos áreas = dos fechas, una al lado de
  la otra, para que salte a la vista que no son el mismo día.
- **Límites** — lo que no aplicó, lo que es estimación, lo que no tiene fuente.

Y debajo, «Ver cómo se ha calculado», reutilizando el desplegable que ya existe, con el plan y las llamadas.
Cada cifra del texto lleva una marca volada que enlaza con su línea de fuente.

### Estilo

El morado solo para el botón, el paso activo y los enlaces; la respuesta en tinta sobre superficie; las cifras
con la tipografía tabular del portal. Las tablas y las tarjetas de KPI son las que ya existen, sin tocar.

Un detalle deliberado: **una comparación entre áreas se dibuja como dos tarjetas una al lado de la otra, nunca
como una tabla fundida.** La maquetación misma dice «esto son dos fuentes».

---

## 6. Plan por etapas

Cada etapa tiene una puerta. **Una etapa no empieza con la puerta de la anterior en rojo.**

### Etapa 0 — Completar el contrato (sin nada de IA) — ✅ HECHA (3/12/2026)

Añadir al diccionario las cinco piezas del §2.2: enlace métrica→llamada, declaración del corte, tabla de
cruces válidos, marca de homónimos y ruta de reenvío. Servir el catálogo entero. Supply & Demand declarada
fuera de alcance.

**Ya funciona cuando:** la auditoría del catálogo falla si a un área le falta cualquiera de las cinco, y hay
una prueba que recorre **todas** las métricas, llama al endpoint que declaran y encuentra el campo.

**Resultado:** 101 métricas de cuatro áreas enlazadas a 18 consultas declaradas; corte, materialidad, reenvíos
y el fichero de cruces escritos y validados al arrancar; el catálogo entero servido por la API. 61 pruebas en
verde sin modelo, sin red y sin datos reales. El detalle, y las dos cosas que la prueba puerta encontró y el
diseño no había visto, están en el ADR-0059 («Estado de ejecución»).

### Etapa 1 — El ejecutor determinista, todavía sin modelo — ✅ HECHA (4/12/2026)

El esquema del plan, el ejecutor, el modelo de Hecho, el bloque de fuentes/corte/límites y el sobre de
respuesta. Se mueve con planes escritos a mano.

**Ya funciona cuando:** unos 20 planes escritos a mano producen respuestas cuya **cada cifra coincide con la
de la pantalla correspondiente**, y el bloque de corte muestra las fechas correctas de cada área. Cero modelos.

**Resultado:** `backend/app/hub_agent/` (plan, hechos, ejecutor, fuentes, sobre) y **26 planes a mano** que
contrastan cada cifra contra la petición que hace la pantalla, escrita a mano en el propio test para que las dos
rutas sean independientes. 79 pruebas en verde, sin modelo, sin red y sin datos reales. La puerta encontró dos
cosas de fondo: **ninguna consulta de Chargeability aceptaba filtros** (las métricas de cabecera pasan a
`/api/cargable/report`, que es lo que llama la pantalla) y **la tabla de cruces prohibidos no era una lista de
parejas de áreas** sino de preguntas, que es muy distinto. El detalle está en el ADR-0059 («Estado de ejecución»).

### Etapa 2 — Primera versión de prueba: datos sintéticos + proveedor simulado

Juego de datos inventados para las cuatro áreas, con la forma de los ficheros reales. Proveedor simulado. Los
dos encargos al modelo (entender / redactar con huecos). El verificador. Endpoint nuevo `POST /api/hub/ask` y
el panel, detrás de un interruptor apagado por defecto. **El Ask actual, intacto.**

**Ya funciona cuando:** 30 preguntas grabadas pasan de punta a punta — 10 de un área, 10 de seguimiento y 10
de cruce, **de las cuales 5 tienen que ser rechazadas**; toda cifra traza hasta un hecho; **ninguna respuesta
contiene una cifra que no sea un hecho**; los rechazos dicen por qué; y todo ello corre en la integración
continua **sin modelo y sin red**.

*Esta es la versión que se enseña para decidir si se sigue.*

### Etapa 3 — Un modelo real, todavía con datos inventados

Cambiar el proveedor al de tu entorno actual y después al que se apruebe. Medir: cuántas preguntas producen un
plan válido a la primera, cuántas necesitan la reparación, cuántas fallan; tiempo y coste por pregunta.

**Ya funciona cuando:** ≥ 90 % de planes válidos con una reparación como mucho sobre las 30 preguntas; menos
de unos 15 segundos en el 95 % de los casos; y **el verificador no deja pasar ni una cifra que no sea un
hecho — ese número es cero, no el 90 %**.

### Etapa 4 — Datos reales, solo si hay permiso

Aquí no se mueve nada sin el sí del dueño del dato. Y aun con el sí: solo agregados, tope de hechos enviados,
la pregunta y el catálogo.

**Ya funciona cuando:** la puerta de la etapa 3 se mantiene con datos reales, y las cifras reconcilian con las
pantallas en una muestra de preguntas por área.

### Etapa 5 — Los cruces de verdad

Solo los que los dueños funcionales hayan firmado. Cada cruce declarado lleva su definición, su dueño y su
prueba.

**Ya funciona cuando:** todo cruce publicado tiene dueño en el catálogo, y un cruce sin firmar se rechaza
diciendo por qué.

### El punto de parada

Si la respuesta al permiso del §4.3 punto 1 es «no», **esto se queda en la etapa 2 y no es un fracaso**: es el
punto de parada que el diseño contempla. Un asistente que funciona con datos inventados sigue valiendo para
decidir si el producto interesa.

---

## Anexo: ficheros leídos para este diseño

`backend/app/cargable/{ask,explain,understand,kit}.py` · `backend/app/{attrition,hcplan,supply,talent}/ask.py` ·
`backend/app/*/api.py` · `backend/app/agents/consulta/{agent,tools,server,session}.py` ·
`backend/app/agents/consulta/v2/llm.py` · `backend/app/agents/consulta/v4/translate/backends.py` ·
`backend/app/agents/consulta/v4/qpl/schema.py` · `backend/app/agents/consulta/v4/{pipeline.py,verify/checks.py,meta/sources.py,answer/templates.py}` ·
`backend/app/consulta/store.py` · `backend/app/hr_semantic/{catalog,api}.py` ·
`backend/config/hr_semantic/*/*.yaml` · `frontend/src/components/pages/AskPage.tsx` ·
`frontend/src/components/shell/AppShell.tsx` · `frontend/src/lib/modules.ts` · `frontend/src/app/tokens.css` ·
`CLAUDE.md` · `knowledge/_meta/conventions.md`
