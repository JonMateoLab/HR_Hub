# Benchmark — «EMEA Chargeability Employee Follow-up» (Tile)

Lectura de la herramienta interna publicada en Tile
(`tile.accenture.com/view/chargeability-followup`), hecha sobre la página guardada en
local el 3/12/2026. La página trae su propia metodología completa (pestaña *Methodology
And Data Quality*) y el código del cliente sin minificar (`app.js`, ~248 KB, cabecera
«CEE Chargeability Employee Follow-up Tool — single-file client application, no external
dependencies»).

**Los ficheros de origen no entran en git**: quedan en `~/Downloads/EMEA Chargeability
Employee Follow-up.html` y su carpeta `_files`. Este documento solo recoge metodología y
decisiones de diseño; ninguna cifra ni dato personal de los suyos.

## 1. En una frase

No compite con el Chargeability Monitor: **mide lo contrario**. El monitor explica la
chargeability de Iberia por nodo, nivel, país e industria y la monetiza. Esta herramienta
convierte un extracto por empleado en **una lista de seguimiento con nombre y apellidos**:
nueve reglas, cada una con su dueño, su umbral y, cuando el asunto es del empleado, un
borrador de Outlook. Agregado frente a individuo. Son complementarias.

## 2. Qué tiene

| Pestaña | Qué resuelve |
|---|---|
| Review And Follow Up | Marcador de 9 categorías, lista de empleados con todas sus razones, ficha individual a una pantalla, borrador de correo |
| LTA Analysis | Población *Long Term Available* 3+ periodos repartida en 5 motivos excluyentes por cascada de prioridad; LTA por organización y por top-25 clientes |
| Chargeability Leakage | Desvío entre lo que la reserva comprometía y lo que se cargó, en 9 bandas; por organización, por MLG y por cliente |
| Trends | Seis poblaciones a lo largo de los periodos cargados, con su headcount, su % y su impacto |
| Leadership View / Presentation | Siete láminas, una por pantalla, toda cifra trazable a una lista en dos clics |
| Methodology And Data Quality | La metodología entera, versionada (2.5.0), con la tabla de calidad de datos |

Las nueve reglas: *New Joiner To Productive*, *Booked LTA To Chargeable*, *Booked
Available To Chargeable*, *Missed MyTE Submission*, *Review Leaked Chargeable Hours*,
*Excess Hours On Career Counselling And Annual Process* (>5 h), *Excess Hours On Other
Professional Development* (>4 h), *Long Term Available 3+ Periods* y *Available (Time
Category)*. Cinco son de liderazgo y no generan correo; cuatro se escriben al empleado
con el People Lead en copia.

## 3. Qué datos necesita, y por qué hoy no podemos replicar el núcleo

El extracto es de **181 columnas y una fila por empleado**, construido uniendo ocho
informes: roster de RR. HH. (57 columnas, clave *Employee Number*), LTA (6), Reinventor
Separation WR0266 (4), Supply (17), QTD (3), PTD (44) y MTD (44).

Lo que tenemos en Iberia, comprobado:

- `Detalle_Cargable_YYMMDD.xlsx` es un **pivot agregado** (hoja = nodo × país × management
  level × job family × industria). No hay Enterprise ID, ni reserva, ni MyTE.
- `All Iberia MU - ATP Data Export_FY27.xlsb` es otro **pivot de organización** (FTE,
  joiners, promotions, attrition, payroll estimado por mes y unidad). Tampoco es por persona.
- El fichero *Availability* que ya lee `app/supply/source.py` **sí es una fila por persona**
  (estado *Staffable Detailed* y *AE Status* = LTA), pero la ingesta se queda hoy con seis
  columnas agregadas y no trae chargeability por individuo.

Conclusión: las reglas 1 a 7 (todas las que miran horas cargadas contra reserva) **no son
reproducibles** con el dato actual. Las reglas 8 y 9 (LTA 3+ periodos y Available) sí lo
serían a partir del fichero de Availability, si se conservan los identificadores.

## 4. Lo primero, antes de construir nada

La herramienta está hecha para desplegarse **por Org Unit Level 2**, y su propia
metodología dice que la cabecera nombra ese nivel, «por ejemplo *CEE MU deployed* o
**SPP MU deployed**». SPP es exactamente nuestro ámbito. Antes de replicar una sola regla
hay que preguntar al dueño de la herramienta si existe o puede existir una instancia SPP,
y si pueden darnos el extracto de 181 columnas para Iberia. Si la respuesta es sí, el
trabajo deja de ser «rehacer» y pasa a ser «enchufar»: el monitor tendría por fin dato por
empleado y las dos capas encajarían sin solapamiento.

## 5. Lo que sí podemos incorporar ya, sin dato nuevo

Por orden de valor sobre esfuerzo.

1. **Denominador fijo para el impacto.** Su `Impact On MU Chg %` divide siempre por las
   horas disponibles de toda la población activa del fichero, no por la selección. Filtrar
   estrecha el numerador y deja quieto el patrón de medida, así que las unidades **suman el
   total** en cualquier nivel de agrupación. Esto ataca de frente el problema anotado en
   `00-DOMAIN-SPEC.md` §2.3: que la variación de un servicio frente al objetivo oficial no
   es la suma de las de sus hijos. Es aritmética de agregados, cabe en `engine/kpis.py`.
2. **Umbral de tolerancia por unidad: *Affordable LTA* (1,5 %).** Cada unidad se mide
   contra su propio headcount, no contra la región, y la cifra se pinta en rojo o verde
   según pase o no su tolerancia. Con el fichero de Availability que ya leemos tenemos HC y
   LTA por L3/L4/país/nivel: es una vista nueva en el área de Supply, no un motor nuevo.
   (El rojo y el verde aquí son color de *cifra*, no de gráfica: no chocan con la decisión
   del 30/11 de pintar las gráficas en un solo tono morado.)
3. **Una puntuación de prioridad.** Su *Follow-up Priority* es una mezcla 0–100: 45 % el
   déficit de horas cargables contra el objetivo propio (tope 80 h), 25 % el número de
   categorías que arrastra, 20 % los periodos consecutivos en LTA (tope 12) y 10 % el nivel
   de gestión como proxy de coste. Nuestras alertas tienen `min_fte` y `min_abs` para callar
   ruido, pero no **ordenan**. Una puntuación equivalente por nodo (déficit de horas, número
   de reglas disparadas, persistencia entre cortes, coste del nivel) daría a `alerts.yaml`
   un primer renglón defendible en vez de una lista.
4. **Conteos antes de exclusiones, y qué quita cada una.** Imprimen el headcount bruto y
   lo que resta cada exclusión en una línea, de modo que la cifra publicada se reconcilia
   con el extracto crudo a la vista. Nuestro equivalente son los controles en vivo de
   `backend/app/methodology.py` y la narrativa de `frontend/src/lib/methodology.ts` (las
   definiciones y reglas salen ya de `config/hr_semantic/<área>/`, no de ahí). Esa línea de
   reconciliación bruto → publicado es lo que nos falta, y es el listón a igualar.
5. **El resto del estado de la vista en la URL.** Los filtros ya viven ahí en las cinco
   áreas (ADR-0056, `lib/urlfilters.ts`) y todos los enlaces los conservan. Lo que ellos
   llevan además y nosotros no: **orden de tabla, búsqueda, pestaña activa y selección de
   categorías**, más un gesto explícito de «copiar el enlace de esta vista». Es solo front y
   cierra el círculo que ADR-0056 dejó a medias.
6. **Una sola tabla en todas partes.** Toda lista que se abre desde cualquier número usa el
   mismo juego de columnas, en el mismo orden, con el mismo formato, y el export de Excel es
   esa misma tabla. Cambiar la lista de columnas las cambia todas a la vez: no pueden
   divergir. Es una regla de diseño, no código, y nos vale.
7. **Retención y registro.** Guardan los seis últimos periodos más el activo y la línea
   base; lo anterior se borra con sus importaciones, cálculos y notas. Registran qué hace el
   usuario (borradores abiertos, notas, exports), con un interruptor para apagarlo. Encaja
   con nuestra regla 5 de no negociables.
8. **El patrón de «construir el extracto desde los informes de origen».** Su Admin acepta
   los ocho informes crudos, reconoce cada fichero por las columnas que trae (y solo si
   trae al menos la mitad de las de ese informe), elige en cada libro la hoja y la fila de
   cabecera con más columnas conocidas, deja constancia de lo que no pudo usar y por qué, y
   verifica el resultado celda a celda contra el fichero hecho a mano (3.113.640 celdas,
   cero diferencias). Eso es exactamente el diseño que nos falta para **Cargar un corte**
   (`upload.py`, pendiente de portar desde `897e29b`: staging que ninguna vista lee hasta
   pasar las comprobaciones). Vale la pena rehacerlo con su nivel de rigor en el informe de
   importación, no solo con un «ok / ko».

## 6. Lo que conviene mirar pero no copiar

- **Los borradores de Outlook por `mailto:`.** Elegante (no descarga fichero, así que la
  política de descargas no lo bloquea) pero el protocolo solo lleva texto plano y la versión
  con formato va por portapapeles con un *Ctrl+A / Ctrl+V*. Nosotros ya tenemos
  `notify/mailer.py` con plantillas Jinja: mejor camino.
- **La aplicación de un solo fichero sin dependencias.** Funciona para una herramienta que
  vive dentro de Tile. Nuestro monitor ya es Next.js + FastAPI con motor determinista
  verificado; no es un modelo a seguir, es una restricción suya.
- **Los umbrales fijos de 5, 30, 60 y 100 pp.** Están elegidos para que las bandas de
  seguimiento repartan un impacto comparable sobre la chargeability de EMEA. No son
  trasladables a Iberia sin rehacer ese reparto con nuestros cortes.

## 7. Dudas que esto abre sobre nuestro propio alcance

- **Accenture Leadership.** Ellos lo quitan del fichero antes de codificar nada: no aparece
  en ninguna lista, filtro ni denominador. Nosotros lo tenemos dentro (191 FTE, −32,0 $K en
  PTD). Es una decisión consciente pendiente, no un detalle.
- **Sales y Sales Enablement.** Su metodología 2.4 y 2.5 los mete en tres categorías y los
  saca de los impactos, porque no se espera que carguen. Habría que ver qué job families de
  nuestras 26 están en ese caso y si la industria `Not Assigned` (584 FTE, −196,5 $K, casi
  todo el desvío de Iberia) se explica en parte por ahí.
- **Chargeability oficial frente a calculada.** Ellos entran a mano la oficial de Insight
  Marketplace por periodo y la etiquetan aparte de la razón de horas que calcula la
  herramienta, porque «responden a preguntas distintas». Nosotros reconciliamos contra el
  HTML del informe; merece la misma etiqueta explícita.
