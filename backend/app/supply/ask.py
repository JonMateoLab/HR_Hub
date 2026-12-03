"""Ask of Supply & Demand: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM).

A question is read by pieces: WHAT is asked (supply: staffable now / coming / total, LTA, headcount; demand: open, sold, not
sold, overdue, on hold), ABOUT WHAT (an Org Unit L3, a country, a level group, a client, a month) and HOW it is cut (by unit,
level, country, client, role status, month by month). Names come from the data; the keywords of the three languages sit side
by side. Answers are always in English, in the shape of every Ask (``kit.result``), so the portal renders them with the same page.
"""

from __future__ import annotations

import re
from typing import Any

from app.cargable.fmt import num, pct
from app.cargable.kit import fact, norm, result
from app.supply.engine import LEVELS, SupplyDemand
from app.supply.source import month_label

# Demand has an engine but no sheet yet: until it does, Ask answers about Supply only (flip this when the Demand sheet exists)
DEMAND_IN_ASK = False

SUGGESTIONS = [
    "How many people are staffable now?",
    "Staffable people by level",
    "Which unit has the highest share of staffable people?",
]

P_SUP = re.compile(r"staffab|\bbench\b|availab|disponib|\blta\b|long term|largo plazo|longo prazo|headcount|\bhc\b|\bpeople\b|\bpersonas\b|\bpessoas\b|plantilla|banquillo|supply|oferta|\bstaff\b")
P_DEM = re.compile(r"demand|demanda|\broles?\b|\bsold\b|vendid|not sold|unsold|overdue|vencid|retrasad|atrasad|on.?hold|en espera|client|cliente|requisition|vacante|posiciones|open position")
P_NOW = re.compile(r"\bnow\b|ahora|agora|ya disponible|actualmente|currently")
P_COMING = re.compile(r"coming|upcoming|proxim|em breve|next (?:two )?weeks|proximas semanas|will be")
P_LTA = re.compile(r"\blta\b|long term|largo plazo|longo prazo")
P_HC = re.compile(r"headcount|\bhc\b|\bpeople\b|\bpersonas\b|\bpessoas\b|plantilla|how many (?:employees|colleagues)|empleados")
P_NS = re.compile(r"not sold|unsold|\bns\b|no vendid|nao vendid|sin vender|por vender|not yet sold")
P_SOLD = re.compile(r"\bsold\b|vendid|vendas|ya vendid")
P_OVERDUE = re.compile(r"overdue|vencid|retrasad|atrasad|fuera de plazo|late")
P_HOLD = re.compile(r"on.?hold|en espera|em espera|paused|pausad")
P_OPEN = re.compile(r"open|abiert|aberta|pending|pendiente|unfilled|sin cubrir|por cubrir")
P_PCT = re.compile(r"\bpercent|\bpercentage|\b%|porcentaje|porcentagem|\bshare\b|\bratio\b|how much of|que parte|cuanta parte|proporcion")
P_EVOL = re.compile(r"evolution|evolved|evolve|trend|over time|month by month|monthly|by month|per month|history|historic|mensual|por mes|evoluc|tendencia|historico|mes a mes|ao longo")
P_RANK_HI = re.compile(r"\bmost\b|highest|largest|biggest|worst|\btop\b|greatest|mayor|\bmas\b|maior|peor|pior")
P_RANK_LO = re.compile(r"lowest|smallest|\bleast\b|\bfewest\b|best|menor|\bmenos\b|mejor|melhor")
P_BY_UNIT = re.compile(r"by unit|per unit|by service|by org unit|by l3|por unidad|por servicio|por unidade|por servico|which unit|which service|what unit|what service|cual unidad|que unidad|qual unidade|que servicio|each unit|cada unidad")
P_BY_LEVEL = re.compile(r"by level|per level|by management level|by grade|by seniority|which level|what level|por nivel|por niveles|por seniority|por categoria|cual nivel|qual nivel|each level|cada nivel")
P_BY_COUNTRY = re.compile(r"by country|per country|por pais|por paises|in each country|em cada pais|which country|que pais|qual pais")
P_BY_CLIENT = re.compile(r"by client|per client|top clients?|which client|what client|biggest clients?|por cliente|que cliente|cual cliente|qual cliente|principales clientes|maiores clientes|clients?\b|clientes?\b")
P_BY_STATUS = re.compile(r"by status|role status|por estado|por estatus|statuses|filled|cubiert|cancelled|cancelad")
P_WHY = re.compile(r"\bwhy\b|\bpor que\b|\bporque\b|what explains|how come|\bexplica|\bexplain|\bmotivo|\bcausa|\breason|o que explica")
P_HOW = re.compile(r"how (?:are|is) (?:we|it|things)|como vamos|como estamos|how are we doing|overview|resumen|summary|resumo")
P_GAP = re.compile(r"\bgap\b|cover|cubr|coverage|cobertura|match|fit\b|balance|vs\b|versus|against|frente a|contra")

COUNTRIES = {"spain": "Spain", "espana": "Spain", "portugal": "Portugal", "andorra": "Andorra"}
_LEVEL_ALIASES = {
    "accenture leadership": "Accenture Leadership",
    "leadership": "Accenture Leadership",
    "senior manager": "Senior Manager",
    "senior managers": "Senior Manager",
    "gerentes senior": "Senior Manager",
    "manager": "Manager",
    "managers": "Manager",
    "gerente": "Manager",
    "gerentes": "Manager",
    "consultant": "Consultant",
    "consultants": "Consultant",
    "consultor": "Consultant",
    "consultores": "Consultant",
    "consultoras": "Consultant",
    "analyst": "Analyst",
    "analysts": "Analyst",
    "analista": "Analyst",
    "analistas": "Analyst",
    "associate": "Associate",
    "associates": "Associate",
    "asociado": "Associate",
    "asociados": "Associate",
    "associado": "Associate",
    "associados": "Associate",
}
_MONTHS = {
    "jan": 1, "january": 1, "enero": 1, "janeiro": 1, "ene": 1,
    "feb": 2, "february": 2, "febrero": 2, "fevereiro": 2, "fev": 2,
    "mar": 3, "march": 3, "marzo": 3, "marco": 3,
    "apr": 4, "april": 4, "abril": 4, "abr": 4,
    "may": 5, "mayo": 5, "maio": 5,
    "jun": 6, "june": 6, "junio": 6, "junho": 6,
    "jul": 7, "july": 7, "julio": 7, "julho": 7,
    "aug": 8, "august": 8, "agosto": 8, "ago": 8,
    "sep": 9, "sept": 9, "september": 9, "septiembre": 9, "setembro": 9, "set": 9,
    "oct": 10, "october": 10, "octubre": 10, "outubro": 10, "out": 10,
    "nov": 11, "november": 11, "noviembre": 11, "novembro": 11,
    "dec": 12, "december": 12, "diciembre": 12, "dezembro": 12, "dic": 12, "dez": 12,
}
_STOP_CAPS = {"org", "unit", "units", "level", "levels", "group", "management", "country", "client", "clients", "month", "status", "supply", "demand", "spp", "iberia", "staffable", "open", "sold", "overdue", "accenture", "role", "roles"}

SUP_METRICS = {"hc": "headcount", "now": "now staffable", "coming": "coming staffable", "total": "total staffable", "lta": "LTA (long term available)"}
DEM_METRICS = {"open": "open demand", "sold": "sold", "not_sold": "not sold", "overdue": "overdue", "on_hold": "on hold"}


def _plain(s: str) -> str:
    t = norm(s).replace("&", " and ")
    t = re.sub(r"[^a-z0-9%]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _find(text: str, names: dict[str, str]) -> tuple[list[str], str]:
    """Names (plain -> real) found in the text, longest first; the text with their spans masked."""
    found: list[str] = []
    for p in sorted(names, key=len, reverse=True):
        pat = r"(?<![a-z0-9])" + re.escape(p).replace(r"\ ", r"\s+") + r"(?![a-z0-9])"
        m = re.search(pat, text)
        if m:
            found.append(names[p])
            text = text[: m.start()] + " " * (m.end() - m.start()) + text[m.end() :]
    return found, text


def _aliases(units: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for u in units:
        p = _plain(u)
        out[p] = u
        short = re.sub(r" and \w+$", "", p)
        if short != p and len(short) >= 6:
            out.setdefault(short, u)
    return out


class Read:
    """What a question asks for."""

    def __init__(self, eng: SupplyDemand, question: str, month: str | None):
        self.q = question
        opts = eng.options(month)
        self.units_all: list[str] = opts["units"]
        t = _plain(question)
        self.t = t
        from app.cargable import views

        self.hidden_hit = [h for h in sorted(views.hidden_units()) if re.search(r"(?<![a-z0-9])" + re.escape(_plain(h)).replace(r"\ ", r"\s+") + r"(?![a-z0-9])", t)]
        units, rest = _find(t, _aliases(self.units_all))
        self.units = units
        levels, rest = _find(rest, _LEVEL_ALIASES)
        self.levels = list(dict.fromkeys(_LEVEL_ALIASES[_plain(x)] if _plain(x) in _LEVEL_ALIASES else x for x in levels))
        self.client_names = self._clients(eng, month)
        clients, rest = _find(rest, {_plain(c): c for c in self.client_names if len(_plain(c)) >= 3})
        self.clients = clients
        self.country = next((v for k, v in COUNTRIES.items() if re.search(rf"\b{k}\b", rest)), None)
        self.rest = rest
        # month: a month name, with an optional year
        self.month: str | None = None
        self.month_name_seen = False
        mm = re.search(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b(?:\s+(?:de\s+)?(20\d\d|\d\d))?", rest)
        if mm and not re.search(r"\b(?:may)\b", rest[: mm.start()] + "x") or (mm and mm.group(1) != "may"):
            self.month_name_seen = True
            mon = _MONTHS[mm.group(1)]
            yr = mm.group(2)
            year = None
            if yr:
                year = int(yr) if len(yr) == 4 else 2000 + int(yr)
            cands = [m for m in eng.months() if int(m[5:]) == mon and (year is None or int(m[:4]) == year)]
            self.month = cands[-1] if cands else None
            self.month_asked = f"{mm.group(1).capitalize()}{' ' + yr if yr else ''}"
        self.sup = bool(P_SUP.search(rest))
        self.dem = bool(P_DEM.search(rest))
        self.why = bool(P_WHY.search(rest))
        self.evol = bool(P_EVOL.search(rest))
        self.pct = bool(P_PCT.search(rest))
        self.hi = bool(P_RANK_HI.search(rest))
        self.lo = bool(P_RANK_LO.search(rest))
        self.how = bool(P_HOW.search(rest))
        self.gap = bool(P_GAP.search(rest)) and self.sup and self.dem
        self.group: str | None = None
        if P_BY_STATUS.search(rest) and self.dem:
            self.group = "status"
        elif P_BY_CLIENT.search(rest) and not self.clients:
            self.group = "client"
        elif P_BY_UNIT.search(rest):
            self.group = "unit"
        elif P_BY_LEVEL.search(rest):
            self.group = "level"
        elif P_BY_COUNTRY.search(rest):
            self.group = "country"
        # metrics
        self.sup_metric = (
            "lta" if P_LTA.search(rest)
            else "coming" if P_COMING.search(rest)
            else "now" if P_NOW.search(rest) and re.search(r"staffab|availab|disponib", rest)
            else "hc" if P_HC.search(rest) and not re.search(r"staffab|availab", rest)
            else "total"
        )
        self.dem_metric = (
            "overdue" if P_OVERDUE.search(rest)
            else "on_hold" if P_HOLD.search(rest)
            else "not_sold" if P_NS.search(rest)
            else "sold" if P_SOLD.search(rest)
            else "open"
        )
        self.unknown = self._unknown(question, eng)

    @staticmethod
    def _clients(eng: SupplyDemand, month: str | None) -> list[str]:
        got = eng._pick(eng.demand, month)  # noqa: SLF001 - same package
        if not got:
            return []
        f = got[1]
        return [str(c) for c in f["client"].astype("string").value_counts().head(60).index if c not in ("Restricted", "(no client)")]

    def _unknown(self, question: str, eng: SupplyDemand) -> list[str]:
        known: set[str] = set(_STOP_CAPS)
        for n in [*self.units_all, *LEVELS, *COUNTRIES, *self.client_names, "Global Operations", "Technology"]:
            known.update(_plain(n).split())
        words = re.findall(r"[A-Za-zÀ-ÿ][\w&'\-]*", question)
        out = []
        for i, w in enumerate(words):
            if i == 0 or not w[0].isupper() or w.isupper() or len(w) <= 3 or re.fullmatch(r"(?:FY|Q)\d+", w):
                continue
            p = _plain(w)
            if p in known or p.rstrip("s") in known or p in _MONTHS:
                continue
            out.append(w)
        return out


# ------------------------------------------------------------------------------------------------------- formatting
def _n(x: float | int | None) -> str:
    return "—" if x is None else num(float(x), 0)


def _sup_vals(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "HC": fact(r["hc"], "people", _n(r["hc"])),
        "Now staffable": fact(r["now"], "people", _n(r["now"])),
        "Coming": fact(r["coming"], "people", _n(r["coming"])),
        "Total staffable": fact(r["total"], "people", _n(r["total"])),
        "% staffable": fact(r["pct"], "%", pct(r["pct"])),
        "LTA": fact(r["lta"], "people", _n(r["lta"])),
    }


def _dem_vals(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "Open": fact(r["open"], "roles", _n(r["open"])),
        "Sold": fact(r["sold"], "roles", _n(r["sold"])),
        "Not sold": fact(r["not_sold"], "roles", _n(r["not_sold"])),
        "% sold": fact(r["sold_pct"], "%", pct(r["sold_pct"])),
        "Overdue": fact(r["overdue"], "roles", _n(r["overdue"])),
        "On hold": fact(r["on_hold"], "roles", _n(r["on_hold"])),
    }


def _table(cid: str, title: str, kind: str, rows: list[dict[str, Any]], total: dict[str, Any] | None = None, limit: int = 15) -> dict[str, Any]:
    vals = _sup_vals if kind == "supply" else _dem_vals
    cols = list(vals({"hc": 0, "now": 0, "coming": 0, "total": 0, "pct": None, "lta": 0, "open": 0, "sold": 0, "not_sold": 0, "sold_pct": None, "overdue": 0, "on_hold": 0}))
    out: dict[str, Any] = {
        "id": cid,
        "type": "table",
        "title": title,
        "columns": cols,
        "rows": [{"label": r["label"], "values": vals(r)} for r in rows[:limit]],
        "rows_total": len(rows),
    }
    if total:
        out["total"] = vals(total)
    return out


def _status_table(title: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": "statuses",
        "type": "table",
        "title": title,
        "columns": ["Roles"],
        "rows": [{"label": r["label"], "values": {"Roles": fact(r["roles"], "roles", _n(r["roles"]))}} for r in rows],
        "rows_total": len(rows),
        "total": {"Roles": fact(sum(r["roles"] for r in rows), "roles", _n(sum(r["roles"] for r in rows)))},
    }


def _refuse(question: str, why: str) -> dict[str, Any]:
    return result(md=why, understood=question.strip().rstrip("?"), components=[], tools=[], steps=SUGGESTIONS, outcome="unsupported")


def _next(domain: str, r: Read) -> list[str]:
    scope = f" in {r.units[0]}" if r.units else ""
    if domain == "supply":
        return [f"How many people are staffable now{scope}?", "Staffable people by level", "How has staffable evolved month by month?"]
    if domain == "demand":
        return [f"How many roles are overdue{scope}?", "Open demand by unit", "Who are the top clients by open demand?"]
    return ["Staffable people by unit", "Open demand by unit", "How has open demand evolved month by month?"]


# -------------------------------------------------------------------------------------------------------- the answer
def answer(question: str, eng: SupplyDemand, month: str | None = None) -> dict[str, Any]:
    if not eng.months():
        return _refuse(question, "There are no Availability or Demand files loaded yet.")
    r = Read(eng, question, month)
    if r.hidden_hit:
        return _refuse(question, f"Figures for {' and '.join(r.hidden_hit)} are not shown in this portal.")
    if r.unknown:
        names = ", ".join(f"«{n}»" for n in r.unknown)
        return _refuse(
            question,
            f"I did not find {names} among the Org Unit L3 units, countries, level groups or clients of the files. Names below Org Unit L3 are not available here. "
            f"The units are: {', '.join(r.units_all)}.",
        )
    if r.month_name_seen and r.month is None:
        have = ", ".join(month_label(m) for m in eng.months())
        return _refuse(question, f"There is no file for {r.month_asked}. The months I have are: {have}.")
    use_month = r.month or month
    domain = "supply" if (r.sup and not r.dem) else "demand" if (r.dem and not r.sup) else "both"
    if r.group in ("client", "status"):
        domain = "demand"
    if r.clients and not r.sup:
        domain = "demand"
    if domain == "both" and not (r.sup and r.dem) and not (r.units or r.country or r.levels or r.how):
        return _refuse(
            question,
            "I did not understand that. I can answer about staffable people, LTA and headcount (Supply)"
            + (" and about open demand, sold, not sold, overdue and on-hold roles (Demand)" if DEMAND_IN_ASK else "")
            + ", by Org Unit L3, level group, country or month.",
        )
    if not DEMAND_IN_ASK:
        if domain == "demand" or (r.group in ("client", "status")):
            return _refuse(question, "Demand (open roles, sold, overdue, clients) is not available in this portal yet. I can answer about Supply: people staffable now or coming, LTA and headcount, by Org Unit L3, level group, country or month.")
        domain = "supply"
    if len(r.units) > 1 or len(r.levels) > 1:
        return _compare(question, eng, r, use_month, domain)
    l3 = r.units[0] if r.units else None
    level = r.levels[0] if r.levels else None
    country = r.country
    tools = [{"tool": "supply.engine", "args": {"month": use_month, "l3": l3, "level": level, "country": country}}]
    try:
        sv = eng.supply_view(use_month, country, l3, level) if domain in ("supply", "both") and eng.supply else None
        dv = eng.demand_view(use_month, country, l3, level) if domain in ("demand", "both") and eng.demand else None
    except LookupError as e:
        return _refuse(question, f"{e}. The months I have are: {', '.join(month_label(m) for m in eng.months())}.")
    if domain == "supply" and sv is None or domain == "demand" and dv is None:
        return _refuse(question, "There is no file of that kind loaded yet.")
    assumptions = []
    for v, name in ((sv, "Availability"), (dv, "Demand")):
        if v and use_month and v["month"] != use_month:
            assumptions.append(f"There is no {name} file for {month_label(use_month)}; the latest before it is {v['month_label']}.")
        elif v and not use_month:
            assumptions.append(f"{name} figures are those of the latest file ({v['month_label']}, snapshot of {v['as_of']}).")
    label = (sv or dv or {})["label"]
    comps: list[dict[str, Any]] = []

    # a time series
    if r.evol:
        return _evolution(question, r, sv, dv, domain, label, tools, assumptions)

    # a breakdown or a ranking
    if r.group or ((r.hi or r.lo) and domain != "both"):
        group = r.group or "unit"
        return _breakdown(question, r, sv, dv, domain, group, label, tools, assumptions)

    # headline of the scope
    parts: list[str] = []
    if sv:
        k = sv["kpi"]
        comps.append(_table("supply", f"{label}: Supply, {sv['month_label']}", "supply", [k | {"label": label}]))
        key = {"hc": "hc", "now": "now", "coming": "coming", "total": "total", "lta": "lta"}[r.sup_metric]
        val = k[key]
        if r.pct and r.sup_metric in ("now", "coming", "total", "lta"):
            share = k["pct"] if r.sup_metric == "total" else _ratio(val, k["hc"])
            parts.append(f"{label}: {pct(share)} of the {_n(k['hc'])} people are {SUP_METRICS[r.sup_metric]} ({_n(val)}).")
        elif r.sup_metric == "hc":
            parts.append(f"{label}: {_n(k['hc'])} people in {sv['month_label']}; {_n(k['total'])} are staffable ({pct(k['pct'])}) and {_n(k['lta'])} are LTA.")
        elif r.sup_metric in ("now", "coming", "lta") and not r.how and not r.gap:
            parts.append(f"{label}: {_n(val)} people are {SUP_METRICS[r.sup_metric]} out of {_n(k['hc'])} ({pct(_ratio(val, k['hc']))}).")
        else:
            parts.append(
                f"{label}: {_n(k['total'])} people are staffable ({pct(k['pct'])} of {_n(k['hc'])}): {_n(k['now'])} now and {_n(k['coming'])} coming. {_n(k['lta'])} are LTA ({pct(k['lta_pct'])})."
            )
    if dv:
        k = dv["kpi"]
        comps.append(_table("demand", f"{label}: Demand, {dv['month_label']}", "demand", [k | {"label": label}]))
        if r.dem_metric == "overdue" and not r.how:
            state = {"ok": "within the target", "watch": "above the 8 % target", "alert": "at or above the 15 % alert"}[k["overdue_state"]]
            parts.append(f"{label}: {_n(k['overdue'])} of the {_n(k['open'])} open roles are overdue ({pct(k['overdue_pct'])}), {state}.")
        elif r.dem_metric == "on_hold" and not r.how:
            parts.append(f"{label}: {_n(k['on_hold'])} roles are on hold, apart from the {_n(k['open'])} open ones.")
        elif r.dem_metric in ("sold", "not_sold") and not r.how:
            v = k[r.dem_metric]
            parts.append(f"{label}: {_n(v)} of the {_n(k['open'])} open roles are {'not sold' if r.dem_metric == 'not_sold' else 'sold'} ({pct(_ratio(v, k['open']))}).")
        else:
            parts.append(
                f"{label}: {_n(k['open'])} open roles in {dv['month_label']}: {_n(k['sold'])} sold ({pct(k['sold_pct'])}) and {_n(k['not_sold'])} not sold. "
                f"{_n(k['overdue'])} are overdue ({pct(k['overdue_pct'])}); {_n(k['on_hold'])} more are on hold."
            )
        comps.append(_status_table(f"{label}: all roles of the file by status", dv["statuses"]))
    if sv and dv and (r.gap or r.how or True):
        ks, kd = sv["kpi"], dv["kpi"]
        parts.append(
            f"Side by side: {_n(ks['total'])} people are staffable against {_n(kd['open'])} open roles ({_n(kd['sold'])} sold). "
            "Skills and levels are not matched here, so this is a size comparison, not a coverage."
        )
    if r.why:
        parts.append("The files say where the figures sit, not why; the tables show the split.")
        extra = None if l3 else _top_contributors(sv, dv, r)
        if extra:
            parts.append(extra)
    return result(md="\n\n".join(parts), understood=_understood(r, label, domain), components=comps, tools=tools, steps=_next(domain, r)) | {"assumptions": assumptions}


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _understood(r: Read, label: str, domain: str) -> str:
    what = {"supply": "supply (staffability)", "demand": "demand", "both": "supply and demand"}[domain]
    return f"{what}, {label}"


def _top_contributors(sv: dict | None, dv: dict | None, r: Read) -> str | None:
    if dv and not sv:
        key = r.dem_metric
        rows = sorted(dv["by_unit"], key=lambda x: -x[key])[:3]
        tot = dv["kpi"][key]
        if tot and rows:
            return f"Most of the {_n(tot)} {DEM_METRICS[key]} sits in " + ", ".join(f"{x['label']} ({_n(x[key])}, {pct(_ratio(x[key], tot))})" for x in rows) + "."
    if sv and not dv:
        key = {"hc": "hc", "now": "now", "coming": "coming", "total": "total", "lta": "lta"}[r.sup_metric]
        rows = sorted(sv["by_unit"], key=lambda x: -x[key])[:3]
        tot = sv["kpi"][key]
        if tot and rows:
            return f"Most of the {_n(tot)} {SUP_METRICS[r.sup_metric]} sits in " + ", ".join(f"{x['label']} ({_n(x[key])}, {pct(_ratio(x[key], tot))})" for x in rows) + "."
    return None


def _evolution(question, r, sv, dv, domain, label, tools, assumptions) -> dict[str, Any]:
    comps: list[dict[str, Any]] = []
    parts: list[str] = []
    if sv:
        rows = [{**t, "label": t["label"]} for t in sv["trend"]]
        comps.append(_table("supply-trend", f"{label}: Supply by month", "supply", rows, limit=36))
        if len(rows) > 1:
            a, b = rows[0], rows[-1]
            parts.append(f"{label}: staffable people go from {_n(a['total'])} in {a['label']} to {_n(b['total'])} in {b['label']} ({'+' if b['total'] - a['total'] >= 0 else '−'}{_n(abs(b['total'] - a['total']))}); LTA from {_n(a['lta'])} to {_n(b['lta'])}.")
        else:
            parts.append(f"{label}: only one Availability file so far ({rows[0]['label']}): {_n(rows[0]['total'])} staffable, {_n(rows[0]['lta'])} LTA. The trend grows with each monthly file.")
    if dv:
        pts = dv["trend"]
        rows = [
            {"label": p["label"] + (" (approx.)" if p["source"] == "history" else ""), "open": p["sold"] + p["not_sold"], "sold": p["sold"], "not_sold": p["not_sold"], "sold_pct": _ratio(p["sold"], p["sold"] + p["not_sold"]), "overdue": 0, "on_hold": 0}
            for p in pts
        ]
        comp = _table("demand-trend", f"{label}: Demand by month", "demand", rows, limit=36)
        comp["columns"] = ["Open", "Sold", "Not sold", "% sold"]
        for row in comp["rows"]:
            row["values"] = {k: v for k, v in row["values"].items() if k in comp["columns"]}
        comps.append(comp)
        if len(pts) > 1:
            a, b = pts[0], pts[-1]
            ao, bo = a["sold"] + a["not_sold"], b["sold"] + b["not_sold"]
            parts.append(f"{label}: open demand goes from {_n(ao)} in {a['label']} to {_n(bo)} in {b['label']}; sold from {_n(a['sold'])} to {_n(b['sold'])}.")
            if any(p["source"] == "history" for p in pts):
                parts.append("Months marked approx. come from the old dashboard's chart (about ±20 roles) and may use a different definition of open demand.")
        else:
            parts.append(f"{label}: only one Demand file so far ({pts[0]['label']}).")
    return result(md="\n\n".join(parts), understood=f"{_understood(r, label, domain)}, month by month", components=comps, tools=tools, steps=_next(domain, r)) | {"assumptions": assumptions}


def _breakdown(question, r, sv, dv, domain, group, label, tools, assumptions) -> dict[str, Any]:
    comps: list[dict[str, Any]] = []
    parts: list[str] = []
    names = {"unit": "Org Unit L3", "level": "level group", "country": "country", "client": "client", "status": "role status"}
    if sv and group in ("unit", "level", "country"):
        rows = {"unit": sv["by_unit"], "level": sv["by_level"], "country": sv["by_country"]}[group]
        key = {"hc": "hc", "now": "now", "coming": "coming", "total": "total", "lta": "lta"}[r.sup_metric]
        by = "pct" if r.pct else key
        rows = sorted(rows, key=lambda x: -(x[by] or 0)) if not r.lo else sorted(rows, key=lambda x: (x[by] or 0))
        title = sv["unit_title"] if group == "unit" else names[group]
        comps.append(_table("supply-cut", f"{label}: Supply by {title}", "supply", rows, sv["kpi"] | {"label": label}))
        if rows:
            top = rows[0]
            word = "lowest" if r.lo else "highest"
            val = pct(top["pct"]) if by == "pct" else _n(top[key])
            parts.append(f"By {title}, the {word} {'share staffable' if by == 'pct' else SUP_METRICS[r.sup_metric]} is {top['label']}: {val}. " + _list(rows, by, key))
    elif sv and group in ("client", "status") and not dv:
        parts.append("Clients and role status are about roles, so they belong to Demand.")
    if dv and group in ("unit", "level", "country", "client", "status"):
        if group == "status":
            comps.append(_status_table(f"{label}: all roles of the file by status", dv["statuses"]))
            top = max(dv["statuses"], key=lambda x: x["roles"])
            parts.append(f"{label}: {_n(dv['kpi']['roles'])} roles in the file; the most common status is {top['label']} ({_n(top['roles'])}). Open demand is the four «Open» statuses.")
        else:
            rows = {"unit": dv["by_unit"], "level": dv["by_level"], "country": dv["by_country"], "client": dv["clients"]}[group]
            key = r.dem_metric
            rows = sorted(rows, key=lambda x: -(x[key] or 0)) if not r.lo else sorted(rows, key=lambda x: (x[key] or 0))
            comps.append(_table("demand-cut", f"{label}: Demand by {names[group]}", "demand", rows, dv["kpi"] | {"label": label}))
            if rows:
                top = rows[0]
                word = "lowest" if r.lo else "highest"
                parts.append(f"By {names[group]}, the {word} {DEM_METRICS[key]} is {top['label']}: {_n(top[key])}. " + _list(rows, key, key))
    if not comps:
        return _refuse(question, "I cannot cut that figure that way. Supply can be cut by unit, level or country; Demand also by client and role status.")
    return result(md="\n\n".join(parts), understood=f"{_understood(r, label, domain)}, by {names.get(group, group)}", components=comps, tools=tools, steps=_next(domain, r)) | {"assumptions": assumptions}


def _list(rows: list[dict[str, Any]], by: str, key: str) -> str:
    tail = rows[1:4]
    if not tail:
        return ""

    def val(x: dict[str, Any]) -> str:
        return pct(x[by]) if by == "pct" else _n(x[key])

    return "Then " + ", ".join(f"{x['label']} ({val(x)})" for x in tail) + "."


def _compare(question: str, eng: SupplyDemand, r: Read, month: str | None, domain: str) -> dict[str, Any]:
    scopes = [(u, None) for u in r.units] if len(r.units) > 1 else [(r.units[0] if r.units else None, lv) for lv in r.levels]
    comps: list[dict[str, Any]] = []
    parts: list[str] = []
    sup_rows: list[dict[str, Any]] = []
    dem_rows: list[dict[str, Any]] = []
    for u, lv in scopes:
        try:
            if domain in ("supply", "both") and eng.supply:
                v = eng.supply_view(month, r.country, u, lv)
                sup_rows.append(v["kpi"] | {"label": v["label"]})
            if domain in ("demand", "both") and eng.demand:
                v = eng.demand_view(month, r.country, u, lv)
                dem_rows.append(v["kpi"] | {"label": v["label"]})
        except LookupError as e:
            return _refuse(question, str(e))
    if sup_rows:
        comps.append(_table("supply-compare", "Supply, side by side", "supply", sup_rows))
        best = max(sup_rows, key=lambda x: x["pct"] or 0)
        parts.append(" · ".join(f"{x['label']}: {_n(x['total'])} staffable ({pct(x['pct'])}), {_n(x['lta'])} LTA" for x in sup_rows) + f". The highest share staffable is {best['label']}.")
    if dem_rows:
        comps.append(_table("demand-compare", "Demand, side by side", "demand", dem_rows))
        parts.append(" · ".join(f"{x['label']}: {_n(x['open'])} open, {pct(x['sold_pct'])} sold, {_n(x['overdue'])} overdue" for x in dem_rows) + ".")
    return result(md="\n\n".join(parts), understood="comparison, " + " vs ".join(x["label"] for x in (sup_rows or dem_rows)), components=comps, tools=[{"tool": "supply.engine", "args": {"month": month}}], steps=_next(domain, r))
