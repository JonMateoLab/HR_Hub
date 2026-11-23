"""What the Consulta v3 lexicon needs that the catalog's §3.2 sections do NOT define.

The sections themselves (`named_sets`, `measure_axes`, `lexicon_extras`, `ambiguities`, `derived_measures`,
`populations`), WORDS included (`phrases`), are read from the validated catalog (`app.semantic.catalog_v3.load_v3_sections`)
in every build path; nothing here duplicates them. What stays is the resolver-side cue lists of design §4.3.
Nothing here is a business decision of this module.

TRACE: design 18 §3.2, §4.3; ADR-0038
"""

from __future__ import annotations

# The user words of named sets, measure axes and derived measures are the catalog's `phrases` (semantic_layer.yaml).
OUT_OF_PORTFOLIO_PHRASES = ("fuera de portfolio", "fuera del portfolio", "cuentas paralelas", "cuenta paralela",
                            "cuentas en paralelo", "parallel accounts")  # fmt: skip

# Not in the design's lexicon_extras but in its §4.3 type list; small and explicit so they are easy to challenge.
EXTRA_ORDINALS: dict[str, int | str] = {
    "primer": 1, "primera": 1, "segunda": 2, "tercer": 3, "tercera": 3, "cuarta": 4, "quinta": 5, "sexto": 6, "sexta": 6,
    "septimo": 7, "octavo": 8, "noveno": 9, "decimo": 10, "ultima": "last", "ultimo": "last", "penultimo": -2,
    "penultima": -2,
}  # fmt: skip
EXTRA_ANAPHORA = ("ella", "ellos", "ellas", "eso", "los anteriores", "el anterior", "la anterior", "de esas",
                  "lo anterior", "el tema anterior", "la pregunta anterior")  # fmt: skip
# Deviation words that name no base («desviación», «gap»): with an explicit base next to them («respecto al año pasado»,
# «frente al plan») they are part of that comparison, not a second vs cue (design E02: ONE `vs`).
BASELESS_VS_CUES = ("desviacion", "desviaciones", "gap", "gaps")
# accent-sensitive: «él» is a reference, «el» is the article.
RAW_EXACT_ANAPHORA = ("él",)
DEFINITION_CUES = ("que es", "que son", "que significa", "que significan", "que quiere decir", "que entiendes por",
                   "en que se diferencia", "en que se diferencian")  # fmt: skip
META_CUES: dict[str, list[str]] = {
    "alerts": ["alerta", "alertas", "avisos"],
    "reconciliation": ["cuadra", "cuadran", "cuadre", "concilia", "conciliacion", "reconcilia", "reconciliacion"],
    "data_quality": ["calidad del dato", "calidad de datos", "calidad de los datos"],
    "provenance": ["de donde sale", "de donde salen", "procedencia"],  # «de dónde viene» is `drivers` (lexicon_extras)
    "load": ["ultima carga", "fecha de carga", "que carga", "cuando se cargo"],
    "alert_rules": ["reglas de alerta", "umbrales de alerta"],
    "missing_rev_tracking": ["seguimiento de missing rev", "recuperable", "recuperables"],
}  # fmt: skip
SEVERITY: dict[str, list[str]] = {"ALERTA": ["en alerta", "alerta roja", "alertas rojas"],
                                  "REVISAR": ["revisar", "a revisar", "por revisar", "alerta amarilla", "alertas amarillas"]}  # fmt: skip
# B/(W) Plan variants (ADR-0003): cues only when a B/(W) / vs-plan reading is in the question (`bw` pseudo-family)
BW_VARIANTS: dict[str, list[str]] = {
    "operations": ["operations", "variante operations"],
    "estandar": ["estandar", "estándar", "standard", "variante estandar", "variante estándar"],
}  # fmt: skip
ACRONYMS = frozenset(
    "kpi kpis okr okrs roi ebitda pyme pymes erp crm api json csv xml pdf sql html excel python ia ai "
    "cfo ceo cto coo cio cmo cdo vp svp md pm ok vs".split()
)
FILLER = (
    "por favor",
    "xfa",
    "pls",
    "please",
    "dame",
    "dime",
    "muestrame",
    "cuanto",
    "cuantos",
    "cual",
    "cuales",
)
SCOPE_ALL = (
    "spp",
    "prd",
    "spp prd",
    "total spp prd",
    "prd iberia",
    "todo el cierre",
    "todo spp",
    "accenture song",
    "song",
)
PROVENANCE_WORDS = ("mms", "mmb", "mme")  # the sources of Book1: known words, never «unknown entities»

# dimensions whose values are the PRD's own industry FIELDS: a fallback reading unless the user names the field (K-058)
INDUSTRY_FIELD_DIMS = frozenset({"Industry", "Industry Segment", "Ind", "Industry oficial"})
# dimensions that never become value mentions (period words, row type) or whose values are not names
SKIP_VALUE_DIMS = frozenset({"B", "Month", "Quarter"})
SKIP_VALUES = frozenset(
    {
        "0",
        "n/a",
        "(vacio)",
        "(vacío)",
        "other",
        "not assigned",
        "pequeñas cuentas (sin cliente)",
        "sin asignar (0)",
    }
)

MONTHS_OTHER = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "octubre", "noviembre", "diciembre",
    "january", "february", "march", "april", "june", "july", "august", "october", "november", "december",
    "ene", "feb", "abr", "ago", "oct", "nov", "dic", "jan", "apr", "aug", "dec",
)  # fmt: skip
LOADED_PHRASES = ("este mes", "este año", "mes actual", "año actual", "actual", "cierre", "este cierre", "periodo actual",
                  "este periodo", "año fiscal actual")  # fmt: skip
OTHER_PERIOD_PHRASES = ("mes anterior", "mes pasado", "año anterior", "año fiscal anterior", "trimestre anterior",
                        "ejercicio anterior", "mes que viene", "proximo mes", "año que viene", "proximo año")  # fmt: skip

STOPWORDS = frozenset(
    "a al algo algun alguna algunas alguno algunos ante antes aqui asi aun aunque bajo cada casi como con contra cual "
    "cuales cuando cuanto cuantos cuanta cuantas de del desde donde dos e el ella ellas ello ellos en entre era eran es "
    "esa esas ese eso esos esta estaba estan estar este esto estos fue ha han hasta hay la las le les lo los mas me mi "
    "mis mucho muy ni no nos nuestro o otra otras otro otros para pero poco por porque que quien quienes se sea segun "
    "ser si sido sin sobre solo son su sus tambien tanto te tiene tienen todo todos tu tus un una uno unos y ya yo "
    "dame dime muestrame damelo cual hay hacer haz hazme quiero quisiera puedes puedo podria vamos va van voy "
    "the of and for in on is are what which how much many show give me tell".split()
)  # fmt: skip
# words that introduce a named entity in a question: «cliente Zorglub», «la cuenta de X»
ENTITY_CUE_WORDS = frozenset(
    {"cliente", "clientes", "cuenta", "cuentas", "client", "account", "empresa", "grupo", "compania"}
)

# ---- unknown terms (F8): a word the question asks FOR that the reader knows nothing about (nps, overhead, forecast, BAU)
# It is only read in the slots where a question asks for a thing («dame el X», «cuál es el X», «y el X», «cuánto X»),
# so verbs, adjectives and chart words in any other position never become one. These lists are the words that DO
# appear in those slots and are no term to look up.
REQUEST_WORDS = frozenset(
    "dame dime muestrame enseñame ensename saca sacame ver quiero necesito cual cuales es son y hay existe tenemos "
    "tienes tengo pasame pegame dibuja".split()
)
DETERMINERS = frozenset("el la los las un una mi mis su sus tu tus nuestro nuestra nuestros nuestras".split())
QUANTITY_WORDS = frozenset({"cuanto", "cuanta", "cuantos", "cuantas"})
GENERIC_WORDS = frozenset(
    """grafico graficos grafica graficas tarta tartas barras barra linea lineas tabla tablas cifra cifras cosa cosas
    parte partes resto base conjunto total totales nota notas mes meses semana semanas dia dias año años trimestre
    trimestres periodo periodos numero numeros valor valores dato datos informacion resumen detalle lista listado
    ranking top tema temas punto puntos caso casos forma modo manera vez veces mismo misma mismos mismas otro otra otros
    otras mejor mejores peor peores mayor mayores menor menores primero primera ultimo ultima ultimos ultimas anterior
    siguiente actual nuevo nueva nuevos nuevas viejo cierre cierres usuario usuarios hoja hojas fila filas columna
    columnas pregunta preguntas respuesta respuestas motivo motivos razon razones causa causas efecto impacto
    diferencia diferencias cambio cambios variacion variaciones evolucion tendencia comparacion explicacion
    nombre nombres apellido apellidos persona personas gente equipo equipos buena bueno buenas buenos mala malo malas
    malos correcta correcto correctas correctos adecuada adecuado cierta cierto real reales oficial oficiales unica
    unico principal importante""".split()
)
COMMON_VERBS = frozenset(
    """pesa pesan vale valen cae caen crece crecen falta faltan queda quedan cuesta cuestan suma suman sube suben baja
    bajan mejora mejoran empeora empeoran gana ganan pierde pierden aporta aportan supone suponen representa
    representan llega llegan lleva llevan cuenta cuentan sale salen entra entran sigue siguen pasa pasan hace hacen
    tira tiran quita quitan tiene tienen puede pueden debe deben mide miden compone componen explica explican
    significa significan""".split()
)

# ---- claims (F12): a number the user ASSERTS about the thing they ask (it is no threshold and no count)
# A number is a threshold when a comparator sits right before it («más de 1 M$», «menor que 2.000») or «o más / o menos»
# right after; otherwise it is a claim when the user signs it («-16%», «+13.056%») or says it with an assertion verb.
COMPARATOR_WORDS = frozenset(
    """mayor mayores menor menores mas menos superior superiores inferior inferiores encima debajo sobre bajo minimo
    maximo hasta desde entre supera superan excede exceden pasa pasan llega llegan alcanza alcanzan sobrepasa
    top primeros primeras ultimos ultimas peores mejores""".split()
)
CLAIM_VERBS = frozenset(
    """es son sale salen soy eres voy vas va vamos van esta estan estoy estamos estas ha han hemos he crecido caido
    bajado subido llevamos llevo tenemos tengo hay dicen dice dijo creo""".split()
)
