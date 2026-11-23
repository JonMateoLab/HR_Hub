"""Synthetic Book1 for the demo video: invented clients, invented figures, real organisational structure.

Writes a Book1-shaped workbook (Sheet1, header in row 1, the 95 columns of config/columns.yaml) so the
whole portal (lenses, alerts, Consulta) runs on it with no confidential figure on screen.

Nothing here is derived from the real close: every magnitude is a hand-written target in ``SUBCG`` below,
rows are drawn from a seeded RNG and rescaled to hit those targets. Only the organisational vocabulary
(Sub-CG, Sub-Ind blocks, clusters, MM-clusters, segments, service groups) mirrors the real structure,
because the lenses and the Responsable blocks are defined on it (config/views/*.yaml).

Usage (from backend/):
    python scripts/make_synthetic_book1.py                       # -> <SPPMonitor>/demo-sources/data/FY27-09-Sep/Book1.xlsx
    python scripts/make_synthetic_book1.py --out /tmp/Book1.xlsx --scale 0.2

TRACE: demo-video v2-panel; knowledge/reference/ref-synthetic-demo-data.md
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ingest.schema import load_schema  # noqa: E402

SEED = 20261116
FX = 1.085  # k$ per k€, invented and constant: Restated / Prior Year are k€ (K-030)
SYN = "SYN"  # visible marker in every id (client, contract, WBS): drill-throughs read "SYN-..."


def _project_root() -> Path:
    """The SPPMonitor folder (holds platform/, sources/, worktrees/): works from the repo and from a worktree."""
    for p in BACKEND.parents:
        if p.name == "SPPMonitor":
            return p
    return BACKEND.parent.parent


DEFAULT_OUT = _project_root() / "demo-sources" / "data" / "FY27-09-Sep" / "Book1.xlsx"

# --------------------------------------------------------------------------------------------------
# Hand-written targets per Sub-CG (k$ unless noted). The demo story lives here:
#   plan/f      : Revenue Plan and Revenue / Plan (f < 1 is under plan)
#   b2b_plan/b2b: Sales Plan / Revenue Plan and Sales / Revenue (a plain ratio, 0,3 - 1,2)
#   cci_plan/cci_d: CCI% plan and the actual-minus-plan difference (fraction, 0.01 = 1 pp)
#   gr/gs       : Revenue / Sales GILC target (k€ / k€)
#   n           : number of clients
# --------------------------------------------------------------------------------------------------
SUBCG: dict[str, dict] = {
    "Top Client": dict(
        plan=16500, f=0.965, b2b_plan=0.95, b2b=0.62, cci_plan=0.262, cci_d=-0.006, gr=0.06, gs=-0.04, n=14
    ),
    "CGS": dict(
        plan=9800, f=0.86, b2b_plan=0.92, b2b=0.71, cci_plan=0.235, cci_d=-0.027, gr=0.03, gs=-0.06, n=38
    ),
    "LS": dict(
        plan=7600, f=0.985, b2b_plan=1.00, b2b=0.96, cci_plan=0.285, cci_d=-0.029, gr=0.11, gs=0.07, n=30
    ),
    "RTL": dict(
        plan=6400, f=0.93, b2b_plan=0.90, b2b=0.66, cci_plan=0.210, cci_d=-0.012, gr=0.02, gs=-0.09, n=26
    ),
    "I&S": dict(
        plan=5200, f=0.83, b2b_plan=1.00, b2b=0.44, cci_plan=0.225, cci_d=-0.058, gr=-0.05, gs=-0.22, n=28
    ),
    "TRV": dict(
        plan=3300, f=1.04, b2b_plan=0.90, b2b=0.88, cci_plan=0.240, cci_d=0.010, gr=0.19, gs=0.12, n=14
    ),
    "MOBILITY": dict(
        plan=3700, f=0.91, b2b_plan=0.95, b2b=0.33, cci_plan=0.200, cci_d=-0.015, gr=-0.02, gs=-0.31, n=14
    ),
    "IE": dict(
        plan=2500, f=0.97, b2b_plan=1.00, b2b=0.77, cci_plan=0.260, cci_d=-0.004, gr=0.05, gs=0.01, n=12
    ),
    "PORTUGAL": dict(
        plan=1700, f=1.00, b2b_plan=0.85, b2b=1.05, cci_plan=0.220, cci_d=0.000, gr=0.08, gs=0.15, n=10
    ),
    "A&D": dict(
        plan=1200, f=1.09, b2b_plan=1.00, b2b=1.18, cci_plan=0.300, cci_d=0.010, gr=0.22, gs=0.27, n=6
    ),
    "AUTO SUPP": dict(
        plan=800, f=0.88, b2b_plan=1.00, b2b=0.41, cci_plan=0.190, cci_d=-0.020, gr=-0.08, gs=-0.18, n=6
    ),
    # small accounts: plan sits here without a client (K-074); little is delivered against it
    "0": dict(
        plan=4300, f=0.163, b2b_plan=1.08, b2b=0.74, cci_plan=0.200, cci_d=-0.070, gr=0.04, gs=0.02, n=10
    ),
}

CLUSTERS: dict[str, dict[str, float]] = {  # cluster -> weight inside the Sub-CG
    "Top Client": {"Top Client": 1.0},
    "CGS": {"Consumer": 0.55, "AgriBusiness & Food": 0.30, "International Delivery": 0.15},
    "LS": {"Pharma": 0.62, "MedTech": 0.25, "International Delivery": 0.13},
    "RTL": {
        "Grocery": 0.34,
        "Fashion Retailers": 0.28,
        "Multi-category & Lifestyle Retailers": 0.28,
        "International Delivery": 0.10,
    },
    "I&S": {"General Services": 0.50, "Construction, Infra & RE": 0.38, "International Delivery": 0.12},
    "TRV": {"Travel & Hospitality": 0.52, "Transportation": 0.38, "International Delivery": 0.10},
    "MOBILITY": {"OEMs": 0.88, "International Delivery": 0.12},
    "IE": {
        "Industrial Equipment": 0.62,
        "Eng. Serv. & Log": 0.20,
        "Transportation": 0.08,
        "International Delivery": 0.10,
    },
    "PORTUGAL": {
        "Consumer": 0.20,
        "General Services": 0.18,
        "Construction, Infra & RE": 0.22,
        "Transportation": 0.20,
        "Pharma": 0.20,
    },
    "A&D": {"Defense": 0.85, "International Delivery": 0.15},
    "AUTO SUPP": {"Auto Suppliers": 0.8, "International Delivery": 0.2},
    "0": {"0": 1.0},
}
MM_CLUSTER = {
    "Pharma": "Life Sciences", "MedTech": "Life Sciences", "Consumer": "Consumer",
    "AgriBusiness & Food": "AgriBusiness & Food", "Fashion Retailers": "Non-Grocery",
    "Multi-category & Lifestyle Retailers": "Non-Grocery", "Grocery": "Grocery",
    "Construction, Infra & RE": "Construction, Infra & RE", "General Services": "General Services",
    "Transportation": "Transportation", "Travel & Hospitality": "Travel & Hospitality", "OEMs": "OEMs",
    "Defense": "AutoSupplier-Defense", "Auto Suppliers": "AutoSupplier-Defense",
    "Industrial Equipment": "Industrial Equipment", "Eng. Serv. & Log": "Eng. Serv. & Log",
    "International Delivery": "International Delivery",
}  # fmt: skip
IND = {  # Sub-CG -> (Industry, Ind, Industry Segment, Portfolio)
    "CGS": ("CRT", "CGS", "CG&S, Retail, Travel", "PTF.JMP"), "RTL": ("CRT", "Retail", "CG&S, Retail, Travel", "PTF.AM"),
    "TRV": ("CRT", "Travel", "CG&S, Retail, Travel", "PTF.AS"), "LS": ("LS", "LS", "Life Sciences", "PTF.NS"),
    "I&S": ("INDUSTRIALS", "Industrial", "Industrials", "PTF.JC"), "IE": ("INDUSTRIALS", "Industrial", "Industrials", "PTF.BP"),
    "MOBILITY": ("INDUSTRIALS", "Auto & Mobility", "Industrials", "PTF.MO"),
    "AUTO SUPP": ("INDUSTRIALS", "Auto & Mobility", "Industrials", "PTF.AG"),
    "A&D": ("INDUSTRIALS", "Aerospace & Defense", "Industrials", "PTF.AG"),
    "PORTUGAL": ("OTHER", "OTHER", "Not Assigned", "PTF.NMS"), "Top Client": ("CRT", "Retail", "CG&S, Retail, Travel", "PTF.JMP"),
    "0": (0, 0, "Not Assigned", 0),
}  # fmt: skip
SERVICE = {  # service group -> service dimension (the PRD vocabulary)
    "SI": "TECHNOLOGY SERVICES", "AMS": "TECHNOLOGY SERVICES", "IMS": "TECHNOLOGY SERVICES",
    "CON": "STRATEGY & CONSULTING", "SC": "STRATEGY & CONSULTING", "BPMS": "OPERATIONS",
}  # fmt: skip
SG_P = {"SI": 0.30, "AMS": 0.22, "IMS": 0.11, "CON": 0.19, "SC": 0.06, "BPMS": 0.12}

# Top clients: (name, cluster-flavour for 'Ind', plan share weight, performance multiplier vs Sub-CG f)
TOP_CLIENTS = [
    ("Grupo Alameda", "CGS", 2.6, 1.02), ("Nortia Farma", "LS", 2.2, 1.05), ("Aerolíneas Tramuntana", "TRV", 1.8, 0.98),
    ("Supermercados Ribera", "RTL", 1.7, 0.90), ("Moda Valdemar", "RTL", 1.2, 1.00), ("Construcciones Quintela", "I&S", 1.5, 0.94),
    ("Costalmar Hoteles", "TRV", 1.0, 1.03), ("Automoción Gavilar", "MOBILITY", 1.4, 0.96), ("Defensa Iberlux", "A&D", 0.8, 1.04),
    ("Alimentos Mirandel", "CGS", 1.1, 0.99), ("Logística Montesol", "TRV", 0.9, 1.01), ("Biotech Zafiro", "LS", 0.7, 1.06),
    ("Industrias Brisamar", "IE", 0.8, 0.97), ("Cosmética Orbeluz", "CGS", 0.6, 0.93),
]  # fmt: skip
# narrative clients (performance multipliers): who carries the gap inside a Sub-CG
OVERRIDE = {
    "Laboratorios Vidalba": 0.74,
    "Textil Solbarna": 0.62,
    "Servicios Fontanar": 0.55,
    "Foods Valmonte": 0.68,
}

STEMS = """Alameda Nortia Valdemar Costalmar Vidalba Orbeluz Tramuntana Quintela Mirandel Solbarna Ventoral Aurelia
Zarcillo Brisamar Calderona Dalmora Fontanar Gavilar Hontanal Iberlux Jacarandal Keralta Lunara Montesol Nevadal
Olivarra Pinares Quimera Riveral Serrana Torrelaz Umbria Valmonte Xarela Yedra Zafiro Almendral Belmonte Dehesalba
Encinar Fresnedo Galdana Ibarreta Junquera Lagunar Marisol Navalcarro Ortigal Paramera Quejigo Retamar Sotomar
Tablares Ulmedo Vallarta Zumaque Arbolada Bardales Cantaluz Duendal Elmora Floresta Granvía Hayedal Isleña Jaralta
Lomaverde Mesetal Nogueral Ocaso Pedrera Rosaluz Sabinar Tejedal Urbion Vega-Sol Altamar Brezal Caleta Dunaria Ermita
Fuentealba Gaviota Hontoba Ilurco Lavanda Moraleja Nácar Oleaje Pradoluz Quiñón Rasines Salinar Tormes Uvaria Vivero
Alcorza Berrocal Carrasca Dorada Escalona Fragata Guadalba Henares Iruela Jabalí Lantisco Mondúbar Nueva-Luz Oropesa
Piedralba Rondeña Sierralta Tarifa-Sol Urdiales Veleta Yeguada Zahorí Albaida Bornos Cenizal Dornal Espeluz""".replace(
    "\n", " "
).split()

SECTOR_TEMPLATES = {
    "Pharma": ["Laboratorios {s}", "{s} Farma", "{s} Pharma"],
    "MedTech": ["{s} Medical", "Dispositivos {s}", "{s} Salud"],
    "Consumer": ["{s} Consumo", "Cosmética {s}", "Hogar {s}", "{s} Brands"],
    "AgriBusiness & Food": ["Alimentos {s}", "Conservas {s}", "{s} Foods", "Bodegas {s}"],
    "Fashion Retailers": ["Moda {s}", "Textil {s}", "{s} Fashion"],
    "Grocery": ["Supermercados {s}", "{s} Distribución", "Ultramarinos {s}"],
    "Multi-category & Lifestyle Retailers": ["Grandes Almacenes {s}", "{s} Retail", "Bazar {s}"],
    "Construction, Infra & RE": ["Construcciones {s}", "{s} Infraestructuras", "Inmobiliaria {s}"],
    "General Services": ["Servicios {s}", "{s} Facility", "{s} Servicios Integrales"],
    "Transportation": ["Transportes {s}", "{s} Logística", "Ferroviaria {s}"],
    "Travel & Hospitality": ["Hoteles {s}", "{s} Viajes", "Aerolíneas {s}", "Resorts {s}"],
    "OEMs": ["Automoción {s}", "{s} Motor", "Vehículos {s}"],
    "Defense": ["Defensa {s}", "{s} Aeroespacial", "Sistemas {s}"],
    "Auto Suppliers": ["Componentes {s}", "{s} Autopartes", "Aceros {s}"],
    "Industrial Equipment": ["Maquinaria {s}", "{s} Industrial", "Equipos {s}"],
    "Eng. Serv. & Log": ["Ingeniería {s}", "{s} Engineering", "Logística {s}"],
    "International Delivery": ["{s} Group", "{s} Internacional", "{s} Holdings"],
    "0": ["Taller {s}", "{s} y Hermanos", "Comercial {s}", "{s} Servicios"],
}  # fmt: skip
SUFFIX = ["", "", ", S.A.", ", S.L."]

# Names that must never appear (real companies seen in the real structure / our client base); also a unit test.
DENY = """inditex mercadona grifols puig fcc acciona ferrovial gestamp gonvarri airbus amadeus sonae corte ingles acs
iberdrola repsol endesa mapfre fnac bel santander bbva telefonica naturgy cepsa zara dia carrefour lidl""".split()


def _client_names(rng: np.random.Generator, need: dict[str, int]) -> dict[str, list[str]]:
    """Unique invented names per cluster (stems are shuffled once; top-client names are reserved)."""
    stems = list(STEMS)
    rng.shuffle(stems)
    used = {n for n, *_ in TOP_CLIENTS}
    out: dict[str, list[str]] = {}
    it = iter(stems * 3)
    for cl, k in need.items():
        names: list[str] = []
        while len(names) < k:
            stem = next(it)
            tpl = SECTOR_TEMPLATES[cl][int(rng.integers(0, len(SECTOR_TEMPLATES[cl])))]
            nm = tpl.format(s=stem)
            if nm in used or any(d in nm.lower().replace("í", "i") for d in DENY):
                continue
            used.add(nm)
            names.append(nm)
        out[cl] = names
    # a few forced narrative clients (names reserved so the mapping below stays stable)
    return out


def _scale_to(x: np.ndarray, target: float) -> np.ndarray:
    s = float(x.sum())
    return x * (target / s) if s != 0 else x


def _round(x: np.ndarray, nd: int = 3) -> np.ndarray:
    return np.round(x.astype(float), nd)


def build(seed: int = SEED, scale: float = 1.0) -> pd.DataFrame:
    schema = load_schema()
    rng = np.random.default_rng(seed)
    rows_all: list[pd.DataFrame] = []
    # ----- client roster per (Sub-CG, cluster)
    need: dict[str, int] = {}
    roster: dict[tuple[str, str], int] = {}
    for sc, sp in SUBCG.items():
        if sc == "Top Client":
            continue
        n_total = max(2, round(sp["n"] * scale)) if sc != "0" else max(3, round(sp["n"] * scale))
        w = np.array(list(CLUSTERS[sc].values()))
        counts = np.maximum(1, np.round(w / w.sum() * n_total)).astype(int)
        for cl, c in zip(CLUSTERS[sc], counts, strict=True):
            roster[(sc, cl)] = int(c)
            need[cl] = need.get(cl, 0) + int(c)
    names = _client_names(rng, need)
    cursor = {cl: 0 for cl in need}
    cid = 0
    contract = 100000
    wbs = 5000

    def pick_name(cl: str) -> str:
        nm = names[cl][cursor[cl]]
        cursor[cl] += 1
        return nm

    all_clients: list[dict] = []
    for sc, sp in SUBCG.items():
        clients: list[dict] = []
        if sc == "Top Client":
            tc = TOP_CLIENTS[: max(3, round(len(TOP_CLIENTS) * scale))]
            for nm, flavour, share, mult in tc:
                clients.append(dict(name=nm, cluster="Top Client", flavour=flavour, w=share, mult=mult))
        elif sc == "0":
            clients.append(dict(name="Not Assigned", cluster="0", flavour="0", w=14.0, mult=0.03, na=True))
            for _ in range(roster[("0", "0")] - 1):
                clients.append(
                    dict(
                        name=pick_name("0"),
                        cluster="0",
                        flavour="0",
                        w=float(rng.uniform(0.2, 0.9)),
                        mult=float(rng.uniform(0.7, 1.4)),
                    )
                )
        else:
            for cl in CLUSTERS[sc]:
                k = roster[(sc, cl)]
                wsum = CLUSTERS[sc][cl]
                ws = np.exp(rng.normal(0, 0.95, k))
                ws = ws / ws.sum() * wsum * 10
                for i in range(k):
                    nm = pick_name(cl)
                    clients.append(
                        dict(
                            name=nm,
                            cluster=cl,
                            flavour=sc,
                            w=float(ws[i]),
                            mult=float(np.exp(rng.normal(0, 0.16))),
                        )
                    )
        # narrative overrides: biggest client of a few Sub-CGs underperforms visibly
        if sc in ("LS", "CGS", "I&S", "RTL") and sc != "Top Client":
            tgt = {
                "LS": "Laboratorios Vidalba",
                "CGS": "Textil Solbarna",
                "I&S": "Servicios Fontanar",
                "RTL": "Foods Valmonte",
            }[sc]
            big = max(clients, key=lambda c: c["w"])
            big["name"] = tgt
            big["mult"] = OVERRIDE[tgt]
            big["w"] *= 1.5
        # ----- rows per client
        recs: list[dict] = []
        for c in clients:
            cid += 1
            c["_sc"] = sc
            c["id"] = f"{SYN}-C{cid:04d}"
            c["plan_share"] = c["w"]
        tot_w = sum(c["w"] for c in clients)
        for c in clients:
            plan_c = c["w"] / tot_w * sp["plan"]
            nrow = int(
                np.clip(
                    round(3 + 2.4 * math.sqrt(max(plan_c, 1.0) / 25.0) * min(1.0, scale**0.5 + 0.3)), 2, 70
                )
            )
            wr = rng.dirichlet(np.ones(nrow) * 0.8)
            sgs = rng.choice(list(SG_P), size=nrow, p=np.array(list(SG_P.values())))
            gs_ = rng.choice(
                [0, 1], size=nrow, p=[0.55, 0.45]
            )  # lumpy Sales: only some rows book in the month
            for r in range(nrow):
                contract += int(rng.integers(1, 9))
                plan_r = plan_c * wr[r] * (0 if rng.random() < 0.10 else 1)
                perf = c["mult"] * float(np.exp(rng.normal(0, 0.28)))
                rev_r = plan_c * wr[r] * perf * (0 if rng.random() < 0.07 else 1)
                if plan_r == 0 and rev_r == 0:
                    rev_r = plan_c * wr[r] * perf
                splan_r = (
                    plan_r
                    * sp["b2b_plan"]
                    * (float(np.exp(rng.normal(0, 0.5))) if rng.random() < 0.55 else 0.0)
                )
                sales_r = rev_r * sp["b2b"] * (float(np.exp(rng.normal(0, 0.9))) * 1.8 if gs_[r] else 0.0)
                cp = float(np.clip(sp["cci_plan"] + rng.normal(0, 0.06), -0.1, 0.6))
                ca = float(np.clip(sp["cci_plan"] + sp["cci_d"] + rng.normal(0, 0.07), -0.3, 0.6))
                sg = str(sgs[r])
                recs.append(
                    dict(
                        client=c, sg=sg, rev=rev_r, plan=plan_r, sales=sales_r, splan=splan_r,
                        cci_p=plan_r * cp, cci=rev_r * ca, r=r, contract=contract, wbs=wbs + len(recs),
                    )
                )  # fmt: skip
        df = pd.DataFrame(recs)
        # ----- rescale each driver to the Sub-CG target (the story), keep zeros / signs
        rev_t = sp["plan"] * sp["f"]
        df["plan"] = _scale_to(df["plan"].to_numpy(), sp["plan"])
        df["rev"] = _scale_to(df["rev"].to_numpy(), rev_t)
        df["splan"] = _scale_to(df["splan"].to_numpy(), sp["plan"] * sp["b2b_plan"])
        df["sales"] = _scale_to(df["sales"].to_numpy(), rev_t * sp["b2b"])
        df["cci_p"] = _scale_to(df["cci_p"].to_numpy(), sp["plan"] * sp["cci_plan"])
        df["cci"] = _scale_to(df["cci"].to_numpy(), rev_t * (sp["cci_plan"] + sp["cci_d"]))
        df["sc"] = sc
        rows_all.append(df)
        all_clients.extend(clients)
    d = pd.concat(rows_all, ignore_index=True)

    # ----- prior year / restated (k€)
    def gilc_cols(prefix: str, val: np.ndarray, target_by_sc: pd.Series) -> tuple[np.ndarray, np.ndarray]:
        restated = val / FX
        noise = np.exp(rng.normal(0, 0.35, len(val)))
        g = d["sc"].map(target_by_sc).to_numpy() * noise
        py = restated / (1 + g)
        py = np.where(rng.random(len(val)) < 0.06, 0.0, py)  # new work without prior-year base
        sc = d["sc"].to_numpy()
        for s in np.unique(
            sc
        ):  # keep each Sub-CG's GILC on its hand-written target despite the new-work rows
            m = sc == s
            py[m] = _scale_to(py[m], float(restated[m].sum()) / (1 + float(target_by_sc[s])))
        return restated, py

    gr = pd.Series({k: v["gr"] for k, v in SUBCG.items()})
    gsr = pd.Series({k: v["gs"] for k, v in SUBCG.items()})
    rev_rest, rev_py = gilc_cols("Revenue", d["rev"].to_numpy(), gr)
    sal_rest, sal_py = gilc_cols("Sales", d["sales"].to_numpy(), gsr)
    cci_py = rev_py * np.clip(
        d["sc"].map({k: v["cci_plan"] for k, v in SUBCG.items()}).to_numpy() + rng.normal(0, 0.05, len(d)),
        0,
        0.5,
    )

    n = len(d)
    out = pd.DataFrame(index=range(n))
    for c in schema.columns:
        out[c.name] = 0.0 if c.role == "metric" else None
        if c.role == "dimension":
            out[c.name] = out[c.name].astype(object)

    cl_ = d["client"]
    cluster = cl_.map(lambda c: c["cluster"]).to_numpy()
    sc_ = d["sc"].to_numpy()
    ind = [IND.get(IND_KEY(s, c), IND["PORTUGAL"]) for s, c in zip(sc_, cl_, strict=True)]
    big_cut = {}
    for s in SUBCG:
        ws = sorted((c["w"] for c in all_clients if c["_sc"] == s), reverse=True)
        big_cut[s] = ws[max(0, int(len(ws) * 0.15) - 1)] if ws else 0.0

    # ---- dimension fill
    seg, segcls, mmc, gb, desig_h1, desig_sep = [], [], [], [], [], []
    for i in range(n):
        c, s, cl = cl_.iat[i], sc_[i], cluster[i]
        if s == "Top Client":
            seg.append("Top Client")
            segcls.append("ELE")
            mmc.append(None)
            gb.append(["G2K Nat", "G2K Int", "G3K-G4K"][int(c["id"][-2:]) % 3])
            desig_h1.append("Edge Governed" if int(c["id"][-1]) % 3 == 0 else "ELE")
            desig_sep.append("ELE")
        elif s == "0":
            seg.append("MM-PRD" if c.get("na") else 0)
            segcls.append("Accenture Edge" if c.get("na") else 0)
            mmc.append(0)
            gb.append(0 if c.get("na") else "G-Beyond")
            desig_h1.append(0)
            desig_sep.append("TbC" if not c.get("na") else 0)
        else:
            big = c["w"] >= big_cut[s] and cl != "International Delivery"
            if cl == "International Delivery":
                seg.append("Internat. Delivery" if int(c["id"][-1]) % 2 else "MM-PRD")
                segcls.append("Accenture Edge")
                mmc.append("International Delivery")
                gb.append("G2K Int")
            elif big:
                seg.append("G2K")
                segcls.append("Large Enterprise")
                mmc.append(None)
                gb.append("G2K Nat")
            else:
                seg.append("MM-PRD")
                segcls.append("ELE" if int(c["id"][-1]) % 4 == 0 else "Accenture Edge")
                mmc.append("PRD-Portugal" if s == "PORTUGAL" else MM_CLUSTER[cl])
                gb.append("G-Beyond")
            desig_h1.append("Accenture Edge" if segcls[-1] == "Accenture Edge" else 0)
            desig_sep.append(
                "Accenture Edge" if segcls[-1] == "Accenture Edge" else ("ELE" if segcls[-1] == "ELE" else 0)
            )

    sub_ind = [c["name"] if s == "Top Client" else s for c, s in zip(cl_, sc_, strict=True)]
    out["Industry"] = [x[0] for x in ind]
    out["Growth Strategy"] = 0
    out["New Growth Strategy"] = [
        ["Accelerate", "Extend", "Incubate", "V&A", "Sustain"][int(c["id"][-1]) % 5] if s != "0" else 0
        for c, s in zip(cl_, sc_, strict=True)
    ]
    out["Portfolio"] = [x[3] for x in ind]
    out["G Bucket"] = gb
    out["Mid Market PRD Iberia"] = 0
    out["Sub-CG"] = [0 if s == "0" else s for s in sc_]
    out["Ind"] = [x[1] for x in ind]
    out["Sub-Ind"] = [0 if s == "0" else x for s, x in zip(sc_, sub_ind, strict=True)]
    out["Cluster"] = [0 if cl == "0" else cl for cl in cluster]
    out["Segment"] = seg
    out["Segment Classification-NEW"] = segcls
    out["Client Designation H1 Official (Acc Edge/Edge Gov)"] = desig_h1
    out["MM-Cluster"] = mmc
    out["Client Designation SepFY27 Review"] = desig_sep
    out["B"] = "MMB"
    out["Quarter"] = "Q1"
    out["Month"] = "Sep"
    out["Country/ Location"] = [
        "Portugal" if s == "PORTUGAL" or rng.random() < 0.03 else "Spain" for s in sc_
    ]
    out["Client Group"] = "SPP DEMO"
    out["Industry Segment"] = [x[2] for x in ind]
    out["Industry oficial"] = [
        ("Not Assigned" if x[1] == 0 else f"{x[1]}-{str(cl).upper()}")
        for x, cl in zip(ind, cluster, strict=True)
    ]
    sgs = d["sg"].to_numpy()
    out["Service Dimension"] = [SERVICE[g] if rng.random() > 0.2 else SERVICE[g].title() for g in sgs]
    out["Type of Work"] = ["Consulting" if g in ("CON", "SC") else "Managed Services" for g in sgs]
    out["Service Group"] = sgs
    out["Client Classification"] = [
        ["Diamond", "Foundation", "Portfolio", "Opportunistic"][int(c["id"][-1]) % 4]
        if s != "0"
        else "Not Assigned"
        for c, s in zip(cl_, sc_, strict=True)
    ]
    out["Responsible Delivery"] = [f"Resp. Delivery {1 + int(c['id'][-2:]) % 10:02d}" for c in cl_]
    out["Master Client Level 1#"] = [c["id"] for c in cl_]
    out["Master Client Level 1 Name"] = [c["name"] for c in cl_]
    out["Master Client Level 2 #"] = [c["id"] for c in cl_]
    out["Master Client L2 Name"] = [c["name"] for c in cl_]
    out["Customer #"] = [c["id"].replace("-C", "-U") for c in cl_]
    out["Customer Name"] = [c["name"] + SUFFIX[int(c["id"][-1]) % 4] for c in cl_]
    out["Master Contract #"] = [f"{SYN}-M{k}" for k in d["contract"]]
    out["Master Contract Name"] = [f"{c['name']} · {g}" for c, g in zip(cl_, sgs, strict=True)]
    out["Contract Number"] = [f"{SYN}-K{k}" for k in d["contract"]]
    out["Contract Name"] = [
        f"{c['name']} · {g} {2025 + k % 3}" for c, g, k in zip(cl_, sgs, d["contract"], strict=True)
    ]
    out["Business Activity L1"] = "EXTERNAL CHARGEABLE SERVICES"
    out["Parent WBS #"] = [f"{SYN}-W{k}" for k in d["wbs"]]
    out["Parent WBS"] = [f"{SYN}-W{k} {g}" for k, g in zip(d["wbs"], sgs, strict=True)]

    # ---- metrics (k$ except PY / restated / BD plan: k€)
    rev, plan, sales, splan = (
        d["rev"].to_numpy(),
        d["plan"].to_numpy(),
        d["sales"].to_numpy(),
        d["splan"].to_numpy(),
    )
    cci, cci_p = d["cci"].to_numpy(), d["cci_p"].to_numpy()
    out["Revenue"] = _round(rev)
    out["Revenue Plan"] = _round(plan)
    out["Revenue B/(W) Plan"] = _round(out["Revenue"].to_numpy() - out["Revenue Plan"].to_numpy())
    out["Revenue B/(W) Plan Operations"] = out["Revenue B/(W) Plan"]
    out["Sales"] = _round(sales)
    out["Sales Plan"] = _round(splan)
    out["Sales B/(W) Plan"] = _round(out["Sales"].to_numpy() - out["Sales Plan"].to_numpy())
    out["Sales B/(W) Plan Operations"] = out["Sales B/(W) Plan"]
    out["Contract CI"] = _round(cci)
    out["Contract CI Plan"] = _round(cci_p)
    out["Contract CI B/(W) Plan"] = _round(out["Contract CI"].to_numpy() - out["Contract CI Plan"].to_numpy())
    out["Contract CI B/(W) Plan Operations"] = out["Contract CI B/(W) Plan"]
    out["Revenue Restated"] = _round(rev_rest)
    out["Revenue Prior Year"] = _round(rev_py)
    out["Revenue GILC"] = _round(rev_rest - rev_py)
    out["Sales Restated"] = _round(sal_rest)
    out["Sales Prior Year"] = _round(sal_py)
    out["Sales GILC"] = _round(sal_rest - sal_py)
    out["Contract CI Prior Year"] = _round(cci_py)
    fc = np.exp(rng.normal(0.02, 0.03, n))
    out["Revenue Forecast"] = _round(rev * fc)
    out["Contract CI Forecast"] = _round(cci * fc)
    out["Contract CI B/(W) Forecast"] = _round(
        out["Contract CI Forecast"].to_numpy() - out["Contract CI Plan"].to_numpy()
    )
    out["Contract CI B/(W) Forecast Operations"] = out["Contract CI B/(W) Forecast"]
    out["Sales Forecast"] = _round(sales * np.exp(rng.normal(0.05, 0.05, n)))
    out["Revenue Gilc $ Variance Forecast"] = _round(rev * fc / FX - rev_py)
    out["Sales Gilc $ Variance Forecast"] = _round(out["Sales Forecast"].to_numpy() / FX - sal_py)
    out["Book to Bill"] = _round(np.where(rev > 0, sales / np.where(rev > 0, rev, 1), 0.0), 3)
    # backlog (k$): Current FY split by quarter + next FY; CCI % backlog is a per-row fraction, never aggregated
    cur = rev * rng.uniform(1.2, 3.0, n) * (rev > 0)
    nxt = rev * rng.uniform(0.2, 1.2, n) * (rev > 0)
    for q, sh in zip(("Q1", "Q2", "Q3", "Q4"), (0.32, 0.26, 0.24, 0.18), strict=True):
        out[f"Current FY{q} Backlog"] = _round(cur * sh)
    out["Current FY Backlog"] = _round(cur)
    out["Next FY Backlog"] = _round(nxt)
    out["Total Backlog"] = _round(cur + nxt)
    pct = np.where(rev > 0, np.clip(0.2 + rng.normal(0, 0.05, n), 0.05, 0.4), 0.0)
    for c in ("Total CCI % Backlog", "Current FY CCI % Backlog", "Current FYQ1 CCI % Backlog", "Current FYQ2 CCI % Backlog",
              "Current FYQ3 CCI % Backlog", "Current FYQ4 CCI % Backlog", "Next FY CCI % Backlog"):  # fmt: skip
        out[c] = _round(pct, 4)
    out["Market Unit Controllable Income"] = _round(cci * 0.35)

    mmb = out
    # ---- business-development rows (Revenue 0): BD vs BD plan, both k€ / k$ as in the PRD
    bd_n = max(4, int(len(mmb) * 0.03))
    bd = mmb.sample(bd_n, random_state=seed).copy()
    for c in schema.metrics:
        bd[c] = 0.0
    bdv = _round(rng.uniform(4, 38, bd_n))
    bd["Business Development"] = bdv
    bd["BD Plan"] = _round(bdv * rng.uniform(0.7, 1.3, bd_n) / FX)
    bd["BD Actual restated"] = _round(bdv / FX)
    bd["Business Activity L1"] = "BUSINESS DEVELOPMENT"
    mmb = pd.concat([mmb, bd], ignore_index=True)

    # ---- EAC rows: contract-level CTD / EAC (never mixed with P&L, K-060)
    live = mmb[(mmb["Revenue"] > 0) & (mmb["Business Activity L1"] == "EXTERNAL CHARGEABLE SERVICES")]
    eac = live.sample(frac=0.4, random_state=seed + 1).copy()
    ctd = eac["Revenue"].to_numpy() * rng.uniform(1.5, 4.0, len(eac))
    eacv = ctd * rng.uniform(1.1, 1.6, len(eac))
    cm = np.clip(0.2 + rng.normal(0, 0.06, len(eac)), 0.02, 0.4)
    for c in schema.metrics:
        eac[c] = 0.0
    eac["B"] = "EAC"
    eac["CTD Rev"], eac["EAC Rev"] = _round(ctd), _round(eacv)
    eac["CTD Contract CI"], eac["EAC Contract CI"] = _round(ctd * cm), _round(eacv * cm)

    # ---- Missing Revenues rows (unbilled revenue to claim): designed totals, mixed severities (rules: 100 / 500 k$)
    targets = {("Top Client", None): [150.0, 110.0, 50.0], ("CGS", None): [75.0, 55.0], ("LS", None): [70.0, 40.0],
               ("I&S", None): [60.0], ("TRV", None): [30.0]}  # fmt: skip
    miss = []
    for (s, _), amounts in targets.items():
        pool = live[live["Sub-CG"].astype(str) == s]
        if pool.empty:
            continue
        pool = pool.sort_values("Revenue", ascending=False).head(8)
        for k, amt in enumerate(amounts):
            r = pool.iloc[k % len(pool)].copy()
            for c in schema.metrics:
                r[c] = 0.0
            r["B"] = "Missing Revenues"
            r["Missing Revenues"] = amt
            r["Missing CCI"] = amt
            r["Contract Number"] = None
            r["Contract Name"] = None
            miss.append(r)
    missing = pd.DataFrame(miss)

    full = pd.concat([mmb, eac, missing], ignore_index=True)
    full = full[schema.names]
    # contract-level ids belong to P&L / EAC rows only
    for c in schema.metrics:
        full[c] = full[c].astype(float)
    return full


def IND_KEY(sc: str, client: dict) -> str:
    return client["flavour"] if sc == "Top Client" else sc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument(
        "--scale", type=float, default=1.0, help="client-count multiplier (tests use 0.2); targets stay fixed"
    )
    a = ap.parse_args(argv)
    df = build(a.seed, a.scale)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(a.out, index=False, sheet_name="Sheet1", engine="openpyxl")
    mm = df[df["B"] == "MMB"]
    print(f"wrote {a.out}: {len(df)} rows ({df['B'].value_counts().to_dict()}), 95 columns, seed {a.seed}")
    print(
        f"Revenue {mm['Revenue'].sum():,.0f} k$ vs plan {mm['Revenue Plan'].sum():,.0f} k$ (B/(W) {mm['Revenue B/(W) Plan'].sum():,.0f})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
