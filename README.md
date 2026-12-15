# HR Hub — el cuadro de mando de RRHH de SPP Iberia

Portal interno que reúne en un solo sitio las áreas de RRHH de SPP Iberia. Cada área lee el extracto oficial que ya existe (el mismo fichero que hoy se maneja en Excel), reproduce sus cifras **exactamente** y añade lo que una hoja de cálculo no da: filtros que atraviesan todas las pantallas, análisis de qué es crónico y qué es de este mes, y una caja donde se pregunta en lenguaje normal.

> **Material interno de Accenture.** Este repositorio es privado a propósito. Contiene código y documentación; **los ficheros de datos reales no están aquí** y no deben subirse (ver [Datos](#datos)).

## Áreas

| Área | Estado | Qué responde |
|---|---|---|
| **Chargeability** | En uso | Cargable de Iberia por servicio, país y nivel, reconciliado contra el informe oficial. Incluye Focus (a quién mirar primero), Hours (dónde van las horas) y Analysis (si el problema es de siempre o de hoy). |
| **HC Plan** | En uso | El plan de plantilla frente a lo que está pasando: altas, bajas, promociones y margen que queda por contratar, por unidad y nivel. |
| **Talent Acquisition** | En uso | Demanda gestionada (posiciones abiertas, congeladas, canceladas y cubiertas), antigüedad de las vacantes y embudo de candidatos. |
| **Attrition** | En uso | Rotación voluntaria e involuntaria y crecimiento de plantilla, por unidad, nivel y país. |
| **Supply & Demand** | En construcción | Dónde está la gente frente a dónde está el trabajo. |
| **Learning** | Pendiente | Formación, certificaciones y skills frente a la demanda. |

Las cuatro áreas en uso tienen además **Ask**: se le pregunta en español, inglés o portugués y responde siempre en inglés, con las cifras de las propias pantallas.

## Cómo está hecho, y por qué importa

Son cuatro reglas que condicionan todo el código:

1. **El motor calcula; el modelo de lenguaje nunca.** Ask traduce la pregunta a una vista y enseña las cifras que ya ha calculado el motor. No inventa números porque no sabe hacerlos.
2. **Toda cifra es trazable hasta las filas del fichero de origen.** La página *Methodology & data quality* de cada área escribe la cadena completa: cuántas filas traía la hoja, qué se descartó en cada paso y por qué, y contra qué total oficial se contrasta el resultado.
3. **Si no hay fuente, se dice.** Un indicador sin dato se muestra como «Sin fuente», nunca como cero. Un nombre que no existe en los datos se rechaza explicando qué falta, en vez de ignorarse en silencio.
4. **Las definiciones no viven en el código, sino en una capa semántica** (`backend/config/hr_semantic/`): métricas, dimensiones, vocabulario y reglas de negocio en ficheros YAML, que los tests comparan contra el motor. La página de metodología se genera desde ahí.

## Datos

**Ningún fichero de datos está en este repositorio, ni debe estarlo.** Los extractos (cargable, ATP de plantilla, dashboard de Talent, HC & Attrition) viven en la carpeta local de cada persona, junto a la carpeta del proyecto, y el `.gitignore` los bloquea. Lo mismo ocurre con las exportaciones y los informes generados.

Esto no es una formalidad: el portal maneja plantilla, rotación y retribución indirecta de personas identificables por unidad. Al cargar los datos de Talent Acquisition, por ejemplo, el código **descarta los nombres** de candidatos y reclutadores antes de agregar nada.

Sin esos ficheros el portal arranca igual, y los tests marcados `data` se saltan solos avisando.

## Arrancarlo

Requiere Python 3.12 y Node.

**Los dos lanzadores no están en este repositorio.** `preparar-entorno.ps1` y `arrancar-cargable.ps1` viven en la
carpeta que CONTIENE al proyecto, junto a los ficheros de datos, por la misma razón que ellos. Clonar el repositorio
no te los da: pídeselos a quien te dio acceso. La estructura que esperan es esta:

```
Cargable\                        <- aquí van los lanzadores y los Excel
  preparar-entorno.ps1
  arrancar-cargable.ps1
  Detalle_Cargable_*.xlsx
  cargable-monitor\              <- este repositorio
```

La primera vez, una sola vez (unos 10 minutos: entorno de Python, paquetes del portal y carga de los datos):

```powershell
powershell -ExecutionPolicy Bypass -File .\preparar-entorno.ps1
```

Y a partir de ahí, cada día:

```powershell
powershell -ExecutionPolicy Bypass -File .\arrancar-cargable.ps1
```

Compila el portal la primera vez, levanta la API y abre <http://localhost:3001>. `-Parar` lo cierra; `-Recompilar` fuerza una compilación nueva tras tocar el front.

Para desarrollo:

```
make setup    # entorno de Python + dependencias del front
make verify   # tests + reconciliación + lint
make dev      # API en 127.0.0.1:8100 + portal en localhost:3001
```

## Mapa del repositorio

```
backend/          API (FastAPI) y motores de cálculo
  app/cargable/     Chargeability: ingesta, vistas, informe, Ask
  app/hcplan/       HC Plan
  app/talent/       Talent Acquisition
  app/attrition/    Attrition
  app/supply/       Supply & Demand (sin terminar)
  config/hr_semantic/  La capa semántica: métricas, dimensiones, reglas
  tests/            Tests sintéticos + tests contra los ficheros reales
frontend/         El portal (Next.js); `src/lib/modules.ts` es la lista de áreas
docs/design/      Estrategia, PRD, diseño técnico, arquitectura Azure
knowledge/        Decisiones (ADR), planes e incidencias conocidas
infra/            Plantillas de Azure (diseñadas, nunca desplegadas)
```

El backend conserva también el motor del **SPP Monitor** (el cierre financiero PRD, origen del proyecto); su portal no está en esta copia.

## Por dónde seguir

- **`CLAUDE.md`** — el documento denso: cómo funciona cada área, qué decisiones se tomaron y por qué. Es largo, pero es donde está todo.
- **`knowledge/decisions/`** — una ficha por decisión tomada, con su contexto.
- **`knowledge/reviews/known-issues.md`** — lo que está roto o abierto.
- **`docs/design/`** — el diseño original y la arquitectura prevista en Azure.

Dentro del portal, el enlace **Methodology & data quality** al final de la columna izquierda de cada área explica, en la propia pantalla, de dónde sale cada número.

## Ramas

| Rama | Qué es |
|---|---|
| `evolucion-followup` | La línea de trabajo actual, y la que se ve al entrar aquí. |
| `hub-hr` | La línea principal. Desde el 15/12/2026 está en el mismo punto que la anterior. |
| `foco-deficit-evidencia` | Rama previa, conservada porque quedan piezas por portar desde ella. |
| `master` | El punto del que salieron las dos anteriores. |
