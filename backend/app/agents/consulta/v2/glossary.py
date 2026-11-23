"""Glossary answers of Consulta v2: «¿Qué son las pequeñas cuentas, Sub-CG 0?» is a DEFINITION of the product's own
vocabulary, not a plan and not «No he entendido la pregunta» (CT-07 answered that and flagged it verified).

The text lives in `config/semantic_layer.yaml` (`glossary:`, one entry per term with its synonyms and answer) so the
business owner edits words, not code; until that section is applied the same entries below are the fallback. No
figure: a definition never quotes a number (a figure would need a fact).

TRACE: REQ FR-11 (TDS §7); K-058, K-059, K-074; ADR-0025; bank baseline 2026-10-28 (P6)
"""

from __future__ import annotations

import re

from app.agents.consulta.semantic import fold, load_semantic_layer

DEFAULT_GLOSSARY: list[dict[str, object]] = [
    {
        "term": "pequeñas cuentas",
        "synonyms": [
            "pequeñas cuentas",
            "cartera de pequeñas cuentas",
            "sub-cg 0",
            "subcg 0",
            "sub cg 0",
            "sub-cg «0»",
        ],
        "answer": (
            "Las pequeñas cuentas (Sub-CG «0») son la cartera de cuentas pequeñas cuyo plan se mantiene a nivel de "
            "cartera, sin cliente asignado. Por eso la desviación vs plan se separa en «pequeñas cuentas» y «rendimiento» "
            "(el perímetro con cliente), y los rankings de clientes no la incluyen. Pendiente de validar con el "
            "controller: si Sub-CG «0» tiene también real en el mes o solo plan."
        ),
    },
    {
        "term": "Not Assigned",
        "synonyms": ["not assigned", "cliente not assigned", "sin cliente asignado"],
        "answer": (
            "«Not Assigned» es el valor de cliente de las filas de Book1 sin cliente asignado; no es lo mismo que las "
            "pequeñas cuentas (Sub-CG «0»), que es un grupo de Sub-CG. Los rankings de clientes lo excluyen y lo dicen en "
            "una nota al pie; no es un cliente real al que perseguir. Pendiente de validar con el controller: si cuenta "
            "como parte de las pequeñas cuentas o es un grupo aparte."
        ),
    },
    {
        "term": "Top Client",
        "synonyms": ["top client", "top clients", "cuentas top client"],
        "answer": (
            "Top Client es un valor de Sub-CG: el perímetro de la lente Top Clients (las cuentas globales de mayor peso). "
            "Un «top de clientes» no es eso: es un ranking de los primeros clientes de cualquier perímetro."
        ),
    },
    {
        "term": "Mid Market",
        "synonyms": ["mid market", "mm-prd", "mercado medio"],
        "answer": (
            "Mid Market es el segmento MM-PRD (campo Segment). Sus agrupaciones propias son los MM-Cluster, que solo "
            "existen dentro de Mid Market y no coinciden con los Cluster del resto del cierre."
        ),
    },
    {
        "term": "Cluster y MM-Cluster",
        "synonyms": ["mm-cluster", "mm cluster", "diferencia entre cluster y mm-cluster"],
        "answer": (
            "Cluster es la agrupación transversal de todo el cierre; MM-Cluster es la agrupación propia de Mid Market "
            "(solo válida con Segment = MM-PRD). Una misma palabra (Transportation) puede existir en ambas con cifras "
            "distintas: sin decir Mid Market se usa Cluster."
        ),
    },
    {
        "term": "Missing Rev",
        "synonyms": ["missing rev", "missing revenue", "missing revenues"],
        "answer": (
            "Missing Revenues (k$) es ingreso esperado que no está reconocido en el mes y se sigue a mano (recuperable o "
            "no, fecha de recuperación y comentario). No forma parte del Revenue. «Rev Total» y «CCI% incl. MR» son "
            "vistas de gestión que suman Missing Revenues al Revenue y asumen el margen de Missing CCI; es la cifra que "
            "se persigue cliente a cliente."
        ),
    },
    {
        "term": "GILC%",
        "synonyms": [
            "gilc",
            "gilc%",
            "gilc %",
            "rev gilc",
            "rev gilc%",
            "sales gilc",
            "sales gilc%",
            "gilc de revenue",
        ],
        "answer": (
            "GILC% es el crecimiento frente al año pasado en moneda local: (Restated − Prior Year) / Prior Year, con "
            "ambos importes en k€ (Revenue GILC% y Sales GILC%), calculado sobre las sumas del grupo. No se muestra, y se "
            "marca «no significativo», cuando el Prior Year es diminuto (por debajo de un umbral configurable, en k€) o "
            "cuando el GILC en valor absoluto supera el límite configurado (por defecto, el cien por cien); con Prior "
            "Year a cero el crecimiento no está definido. Esta segunda regla está pendiente de validar con el controller. "
            "Es otra base que el Revenue en k$: nunca se mezclan."
        ),
    },
    {
        "term": "LFY",
        "synonyms": ["lfy", "b/(w) lfy", "last fiscal year", "vs lfy", "prior year", "py"],
        "answer": (
            "LFY es Last Fiscal Year, el año fiscal anterior. Comparar «contra LFY» (o «frente al año pasado») es mirar "
            "Restated (el actual en moneda local) frente a Prior Year (el año anterior), siempre en k€: de ahí salen "
            "B/(W) LFY y el GILC%. No se mezcla con las cifras en k$ del cierre."
        ),
    },
    {
        "term": "Contract CI",
        "synonyms": ["contract ci", "contract ci k$", "coci"],
        "answer": (
            "Contract CI es el margen del contrato: un importe en k$, la suma de la columna «Contract CI». El ratio CCI% "
            "= Contract CI / Revenue es lo que en el negocio se llama «margen»; «margen» a secas es ese porcentaje, y el "
            "importe en k$ es Contract CI."
        ),
    },
    {
        "term": "Total Backlog",
        "synonyms": [
            "total backlog",
            "backlog total",
            "current fy backlog",
            "backlog del año en curso",
            "backlog fy",
        ],
        "answer": (
            "Total Backlog es el backlog contratado completo, en k$: el del año en curso (Current FY Backlog, la suma de "
            "los cuatro trimestres Q1-Q4) más el del año siguiente (Next FY Backlog) y el de los años posteriores. "
            "Current FY Backlog es solo el del ejercicio actual; ninguno es un plan: son contratos ya firmados."
        ),
    },
    {
        "term": "Sub-CG y Sub-Ind",
        "synonyms": ["sub-cg y sub-ind", "diferencia entre sub-cg y sub-ind", "sub-ind", "sub ind", "subind"],
        "answer": (
            "Sub-CG es el grupo de industria del cierre (LS, CGS, A&D, TRV, RTL, Top Client…) y Sub-Ind es el nivel "
            "inferior: cada Sub-Ind cuelga de un único Sub-CG. Los bloques de Responsable (NS, JMP…) se definen como "
            "conjuntos de Sub-Ind. Cluster es otra agrupación, transversal, que no cuelga de ninguna de las dos."
        ),
    },
    {
        "term": "ALERTA y REVISAR",
        "synonyms": ["alerta y revisar", "alerta vs revisar", "alerta o revisar", "revisar y alerta", "diferencia entre alerta y revisar", "alertas y revisar", "severidad de las alertas"],
        "answer": (
            "ALERTA y REVISAR son las dos severidades de una regla de alerta. La regla compara una medida (por ejemplo, el Revenue frente al plan) con dos umbrales: REVISAR salta cuando la medida cruza solo el umbral normal de la regla, y ALERTA cuando cruza además el umbral grave. La misma regla da ALERTA o REVISAR según la cifra del nodo, no según la lente. Todos los umbrales son provisionales y se ven en las reglas de alerta."
        ),
    },
    {
        "term": "k$ y k€",
        "synonyms": ["k$ y k€", "k€ y k$", "k$ vs k€", "k$/k€", "k€", "diferencia entre k$ y k€"],
        "answer": (
            "Sales, Revenue, Contract CI, CCI y backlog van en k$ (la moneda global del cierre); Revenue Restated y Prior "
            "Year, y por tanto el GILC%, van en k€ (moneda local). Son bases distintas: nunca se suman, se restan ni se "
            "convierten entre sí; cada cifra lleva su unidad."
        ),
    },
    {
        "term": "Book1",
        "synonyms": ["book1", "book 1", "el extracto", "de dónde salen los datos"],
        "answer": (
            "Book1 es el extracto plano del cierre PRD, generado a partir de los informes de gestión MMS, MMB y MME "
            "(aquí, el cierre cargado): una fila por combinación de cliente, contrato y jerarquías, con sus columnas de "
            "Sales, Revenue, Contract CI, plan, año pasado, backlog y Missing Revenues. Todas las cifras de SPP Monitor "
            "salen de esas filas; no es una base de datos en tiempo real, sino la foto del cierre."
        ),
    },
    {
        "term": "B/(W) Operations y estándar",
        "synonyms": [
            "b/(w) operations",
            "b/(w) plan operations",
            "operations vs estándar",
            "variante operations",
            "b/(w) estándar",
        ],
        "answer": (
            "B/(W) Plan es Better/(Worse) frente al plan: real menos plan, con signo positivo cuando el real está mejor "
            "que el plan. Hay dos variantes: la estándar (la de casi todas las hojas del PRD, y la que el portal usa por "
            "defecto) y Operations (la que usan Summary y SG), que es una columna propia de Book1 y no real menos plan. "
            "Dan cifras distintas para el mismo cierre, poco en el total y más en algunas cuentas. Pendiente de validar "
            "con el controller: cuál es la oficial y qué define exactamente Operations."
        ),
    },
    {
        "term": "Fuera de portfolio",
        "synonyms": ["fuera de portfolio", "fuera del portfolio", "cuentas paralelas", "cuenta paralela"],
        "answer": (
            "Fuera de portfolio son las cuentas paralelas: los Sub-Ind que ningún bloque de Responsable posee (Airbus, "
            "TRV, Portugal…). Se gestionan en paralelo a las carteras NS, JMP, AM, AG, BP, JC y MO y no son un aviso de "
            "datos."
        ),
    },
    {
        "term": "Responsable",
        "synonyms": ["responsable", "bloque responsable", "bloques de responsable", "cartera responsable"],
        "answer": (
            "Los bloques de Responsable (NS, JMP, AM, AG, BP, JC, MO) agrupan Sub-Ind por líder, como la lente "
            "Responsable. Se conocen los códigos, no los nombres de las personas: no constan en los datos."
        ),
    },
    {
        "term": "B2B (definición)",
        "synonyms": [],
        "answer": (
            "B2B (book to bill) es Sales / Revenue, calculado sobre las sumas del grupo: un número, no un porcentaje. Se "
            "escribe con dos decimales y sin símbolo (0,45; 1,05), igual que en el correo de cierre del controller. No es la "
            "columna «Book to Bill» de Book1, que el PRD no usa. Su desviación frente al plan es la diferencia de dos "
            "números (−0,12)."
        ),
    },
    {
        "term": "Book to Bill",
        "synonyms": ["book to bill", "book-to-bill", "book to bill de book1", "book to bill del book1", "la columna book to bill"],
        "answer": (
            "«Book to Bill» es una columna de Book1 que el PRD no usa y que no es el B2B (K-054). El B2B del PRD es Sales / "
            "Revenue sobre las sumas del grupo: un múltiplo, no un porcentaje. Por eso Consulta no responde cifras con la "
            "columna Book to Bill."
        ),
    },
    {
        "term": "Backlog Months (definición)",
        "synonyms": [],
        "answer": (
            "Backlog Months es Current FY Backlog / Revenue, sobre las sumas del grupo. Solo equivale a meses cuando el "
            "Revenue es el de un único mes, como en el cierre cargado. Pendiente de validar con el controller: qué "
            "backlog va en el numerador (Current FY, el del año siguiente o el Total) y qué Revenue en el denominador (mensual, o "
            "acumulado dividido por los meses)."
        ),
    },
    {
        "term": "CCI% incl. MR",
        "synonyms": [
            "cci% incl. mr",
            "cci incl mr",
            "cci% incl mr",
            "cci% incl. missing rev",
            "cci% con missing rev",
            "cci incluyendo missing rev",
        ],
        "answer": (
            "CCI% incl. MR es (Contract CI + Missing CCI) / (Revenue + Missing Revenues), sobre las sumas del grupo, tal "
            "como lo define el PRD. Es una vista de gestión: Missing Revenues no forma parte del Revenue. Pendiente de "
            "validar con el controller: si Missing CCI es igual a Missing Revenues (margen del cien por cien) y si esa es la "
            "convención de gestión."
        ),
    },
    {
        "term": "Restated",
        "synonyms": ["restated", "revenue restated", "sales restated"],
        "answer": (
            "Restated es el importe del año actual en moneda local (k€) que se compara con Prior Year: GILC% = (Restated "
            "− Prior Year) / Prior Year y B/(W) LFY = Restated − Prior Year. No es una conversión del Revenue en k$ ni "
            "hay tipo de cambio en Book1. Pendiente de validar con el controller: sobre qué base se reexpresa (qué "
            "significa «restated»)."
        ),
    },
]
_DEFINITION_Q = re.compile(
    r"^\s*¿?\s*(?:qu[eé]\s+(?:es|son|significa|significan|quiere\s+decir|quieren\s+decir)|a\s+qu[eé]\s+se\s+refiere|"
    r"defin[eé]|defin[ií]e?me|def[ií]neme|expl[ií]came|dime\s+qu[eé]\s+(?:es|son|significa)|qu[eé]\s+entiendes?\s+por|"
    r"c[oó]mo\s+se\s+define|en\s+qu[eé]\s+consiste|qu[eé]\s+incluye|qu[eé]\s+(?:significan?|son))\b",
    re.I,
)
# glossary questions that do not start like a definition («¿Por qué hay k$ y k€?», «Diferencia entre Sub-CG y Sub-Ind»)
_DIRECT = (
    re.compile(r"k\$\s*(?:y|vs\.?|/|o)\s*k€|k€\s*(?:y|vs\.?|/|o)\s*k\$", re.I),
    re.compile(r"diferencia\s+entre\s+(?:un\s+)?sub-?cg\s+y\s+(?:un\s+)?sub-?ind", re.I),
)
# «¿de dónde sale esta cifra?» / a bare «¿y de dónde sale?» after a figure asks for the data's provenance (Book1). A
# «de dónde viene» about a gap, a fall or a rise asks for its causes and is NOT a glossary question (bank CG-09, R6)
_PROVENANCE = re.compile(
    r"de\s+d[oó]nde\s+(?:salen|sale|vienen|viene|sacas|has\s+sacado)\s+(?:(?:esta|esa|estas|esas|la|las|el|los|este|ese|estos|esos)\s+)?"
    r"(?:cifras?|datos?|n[uú]meros?|informaci[oó]n|valor(?:es)?|importes?)\b"
    r"|^\s*¿?\s*(?:y\s+)?(?:eso\s+)?de\s+d[oó]nde\s+(?:sale|salen|viene|vienen|lo\s+sacas|sacas)(?:\s+(?:eso|esto))?\s*\??\s*$",
    re.I,
)
# «¿X y Y son lo mismo?», «¿en qué se diferencian X e Y?»: a question about the relation between two terms of the
# vocabulary is a glossary question even though it does not start like a definition (R6 P14, qset2 S171)
_RELATION = re.compile(
    r"\blo\s+mismo\b|\bse\s+diferencian?\b|\bdiferencia(?:s)?\s+(?:entre|de)\b|\bdistingu\w+|\bes\s+igual\b|\bson\s+iguales\b"
    r"|\bson\s+distint\w+|\bqu[eé]\s+(?:los\s+)?(?:diferencia|distingue)\b|\bse\s+parec\w+|\bsame\s+(?:as|thing)\b",
    re.I,
)
_BPS = re.compile(r"(?P<n>\d[\d.,]*)\s*(?:puntos\s+b[aá]sicos|bps)", re.I)


def _entries() -> list[dict[str, object]]:
    """The code entries are the version-controlled baseline; `config/semantic_layer.yaml` (`glossary:`) adds terms the
    code does not define (a term defined in both uses the code text, so a stale yaml never contradicts a fix)."""
    from_yaml = [e.model_dump() for e in (getattr(load_semantic_layer(), "glossary", None) or [])]
    known = {fold(str(e["term"])) for e in DEFAULT_GLOSSARY}
    return [*DEFAULT_GLOSSARY, *(e for e in from_yaml if fold(str(e["term"])) not in known)]


def bps_answer(question: str) -> str | None:
    """«¿qué son 203 puntos básicos de margen?»: 1 punto básico = 0,01 pp. The number is the user's own, converted here
    (203 bps = 2,03 pp, never 203 pp); no engine figure is involved."""
    from app.agents.consulta import catalog as C
    from app.agents.consulta import verify as V

    m = _BPS.search(question or "")
    if m is None:
        return None
    cands = V.candidates(m.group("n"))
    if not cands:
        return None
    n = abs(cands[0][0])
    pp = C.value_obj(n / 10000.0, "pp")["display"]
    return (
        f"Un punto básico es una centésima de punto porcentual: {m.group('n')} puntos básicos son {pp} (no {m.group('n')} pp). "
        "En este cierre el margen es el CCI% y sus desviaciones se dan en pp: 100 puntos básicos = 1 pp."
    )


def _norm(text: str) -> str:
    """Folded, with hyphens / slashes as spaces: «MM-Cluster» = «mm cluster» = «mm_cluster»."""
    return re.sub(r"\s+", " ", re.sub(r"[-_/]+", " ", fold(text))).strip()


def glossary_answer(question: str) -> str | None:
    """The glossary text for «¿Qué es / son X?» when X is a term of the product's vocabulary, else None."""
    from app.agents.consulta.v2 import rules as R

    q = _norm(question)
    relation = bool(_RELATION.search(question or "")) and not R.wants_bw_variants(
        question
    )  # the B/(W) variants have their own reading
    direct = any(rx.search(question or "") for rx in _DIRECT) or bool(_PROVENANCE.search(question or ""))
    if not (direct or _DEFINITION_Q.match(question or "") or relation):
        return None
    if (bps := bps_answer(question)) is not None:
        return bps
    if _PROVENANCE.search(question or ""):
        return next(str(e["answer"]) for e in _entries() if fold(str(e["term"])) == "book1")
    best: tuple[int, str] | None = None
    for e in _entries():
        for syn in e["synonyms"]:  # type: ignore[attr-defined]
            s = _norm(str(syn))
            if re.search(rf"(?<![\w-]){re.escape(s)}(?![\w-])", q) and (best is None or len(s) > best[0]):
                best = (len(s), str(e["answer"]))
    return best[1] if best else None
