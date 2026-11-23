"""Missing Rev list (FR-08, B6): Book1 'Missing Revenues' rows per (Master Client, Service Group) + persisted tracking.

Tracking lives in data/missing_rev_tracking.sqlite, keyed by (period, contract key), so edits survive a reload of the
same month. Book1 Missing Revenues rows carry no contract name: `contract` = '<SG> · <Master Client #>'.

The store is the ONE place the tracking is read and written: the /missing-rev page, the lens chase lists
(app/lenses/tracking.py) and the PRD Close export (engine/export.py) all go through `read_tracking`.

Rows come from `repo.aggregate` (never from the in-memory fact). The Responsable of a row is the block whose view
(config/lenses.yaml `responsable` parts -> config/views/responsable-*.yaml) includes the row's Sub-Ind; the names of
the block leaders are not in the data (D6), so the code (NS, JMP, ...) is shown.

TRACE: REQ FR-08 (TDS §8); K-019, K-059; ADR-0026; review 2026-10-27 B6
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from app import parallel as PAR
from app.api import lenses as L
from app.api import nodes as N
from app.api import schemas as S
from app.engine.kpis import BASE_MEASURES, compute_kpis
from app.engine.views import ViewDef
from app.paths import CONFIG_DIR
from app.repo.base import FinancialsRepository
from app.semantic.request import AggregateRequest, DimFilter

SCHEMA = """CREATE TABLE IF NOT EXISTS missing_rev_tracking (
  period TEXT NOT NULL, contract TEXT NOT NULL, recoverable INTEGER, date TEXT, comment TEXT,
  author TEXT NOT NULL DEFAULT 'local', updated_at TEXT NOT NULL, PRIMARY KEY (period, contract))"""
HISTORY_SCHEMA = """CREATE TABLE IF NOT EXISTS missing_rev_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, period TEXT NOT NULL, contract TEXT NOT NULL, at TEXT NOT NULL,
  author TEXT NOT NULL, field TEXT NOT NULL, before TEXT, after TEXT)"""

CLIENT_NO, CLIENT, SG = "Master Client Level 1#", "Master Client Level 1 Name", "Service Group"
SUB_IND, SUB_CG, SEGMENTO, MM_CLUSTER = "Sub-Ind", "Sub-CG", "Segment Classification-NEW", "MM-Cluster"
MM_SEGMENT = "MM-PRD"  # MM-Cluster only makes sense inside it (K-059)
SMALL_ACCOUNTS = "Pequeñas cuentas (sin cliente)"  # the "0" bucket
NO_BLOCK = PAR.FILTER_VALUE  # "fuera-portfolio"; the legacy "sin-bloque" is accepted too (PAR.FILTER_VALUES)

RECOVERABILITY = ("si", "no", "parcial")
RECOVERABILITY_LABEL = {"si": "Sí", "no": "No", "parcial": "Parcial", None: "Sin revisar"}
ESTADOS = ("sin_revisar", "recuperable", "parcial", "no_recuperable")
ESTADO_LABEL = {
    "sin_revisar": "Sin revisar",
    "recuperable": "Recuperable",
    "parcial": "Parcial",
    "no_recuperable": "No recuperable",
}
ESTADO_OF = {None: "sin_revisar", "si": "recuperable", "parcial": "parcial", "no": "no_recuperable"}
FIELD_LABEL = {
    "recoverability": "¿Recuperable?",
    "date": "Fecha prevista de facturación",
    "comment": "Comentario",
}
MAX_COMMENT = 500
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FILTER_KEYS = ("responsable", "sub_cg", "segmento", "mm_cluster", "sg", "estado")


class TrackingError(ValueError):
    """A rejected edit; the message is user-facing Spanish (the router maps it to 422)."""


@dataclass(frozen=True)
class Tracked:
    recoverability: str | None = None
    date: str | None = None
    comment: str | None = None
    author: str | None = None
    updated_at: str | None = None

    @property
    def estado(self) -> str:
        return ESTADO_OF[self.recoverability]

    @property
    def recoverable(self) -> bool | None:
        return {"si": True, "no": False}.get(self.recoverability or "")


# ---------------------------------------------------------------- store
def _conn(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(db)
    c.execute(SCHEMA)
    c.execute(HISTORY_SCHEMA)
    cols = {r[1] for r in c.execute("PRAGMA table_info(missing_rev_tracking)")}
    if (
        "recoverability" not in cols
    ):  # B6: tri-state (sí / no / parcial); `recoverable` stays as the legacy bool
        c.execute("ALTER TABLE missing_rev_tracking ADD COLUMN recoverability TEXT")
    return c


def _legacy(v: Any) -> str | None:
    return None if v is None else ("si" if v else "no")


def read_tracking(db: Path | None, period: str) -> dict[str, Tracked]:
    """Tracking of `period` by contract key. Read-only: a missing file/table is "nothing tracked" and is never
    created here. Understands the pre-B6 schema (no `recoverability`)."""
    if db is None or not Path(db).exists():
        return {}
    try:
        with closing(sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)) as c:
            cols = {r[1] for r in c.execute("PRAGMA table_info(missing_rev_tracking)")}
            if not cols:
                return {}
            pick = lambda name: name if name in cols else "NULL"  # noqa: E731
            rows = c.execute(
                f"SELECT contract, recoverable, {pick('recoverability')}, date, comment, {pick('author')}, "
                f"{pick('updated_at')} FROM missing_rev_tracking WHERE period=?",
                (period,),
            ).fetchall()
    except sqlite3.Error:
        return {}
    return {r[0]: Tracked(r[2] or _legacy(r[1]), r[3], r[4], r[5], r[6]) for r in rows}


def contract_key(client_no: object, sg: object) -> str:
    return f"{sg} · {client_no}"


def validate(
    recoverability: str | None, date_: str | None, comment: str | None
) -> tuple[str | None, str | None, str | None]:
    """Normalises an edit and raises TrackingError with the Spanish message the user sees."""
    rec = (recoverability or "").strip().lower() or None
    if rec == "sí":
        rec = "si"
    if rec is not None and rec not in RECOVERABILITY:
        raise TrackingError("¿Recuperable? debe ser Sí, No o Parcial.")
    d = (date_ or "").strip() or None
    if d is not None:
        try:
            if not _ISO_DATE.match(d):
                raise ValueError
            date.fromisoformat(d)
        except ValueError:
            raise TrackingError(
                "La fecha prevista de facturación debe ser una fecha válida (AAAA-MM-DD)."
            ) from None
        if rec == "no":
            raise TrackingError("Un Missing Rev no recuperable no puede tener fecha prevista de facturación.")
    c = (comment or "").strip() or None
    if c is not None and len(c) > MAX_COMMENT:
        raise TrackingError(f"El comentario no puede superar {MAX_COMMENT} caracteres.")
    return rec, d, c


# ---------------------------------------------------------------- Book1 rows (via repo.aggregate)
@dataclass(frozen=True)
class BookRow:
    key: str
    client: str
    service_group: str | None
    sub_ind: str | None
    sub_cg: str | None
    segmento: str | None
    mm_cluster: str | None
    missing_revenue: float
    missing_cci: float


def _agg(repo: FinancialsRepository, load_id: str, group_by: tuple[str, ...], filters: dict | None = None):
    req = AggregateRequest(
        measures=("Missing Revenues", "Missing CCI"),
        group_by=group_by,
        filters=filters or {},
        load_id=load_id,
        row_types=("Missing Revenues",),
    )
    return [r for r in repo.aggregate(req) if float(r.get("Missing Revenues") or 0.0) != 0.0]


def book_rows(repo: FinancialsRepository, load_id: str) -> list[BookRow]:
    """One row per (Master Client, Service Group) key. Perimeter attributes come from the key's biggest group."""
    mm = {
        (r[CLIENT_NO], r[SG]): r[MM_CLUSTER]
        for r in _agg(
            repo, load_id, (CLIENT_NO, SG, MM_CLUSTER), {"Segment": DimFilter(include=(MM_SEGMENT,))}
        )
    }
    by_key: dict[str, list[dict[str, Any]]] = {}
    for r in _agg(repo, load_id, (CLIENT_NO, CLIENT, SG, SUB_IND, SUB_CG, SEGMENTO)):
        by_key.setdefault(contract_key(r[CLIENT_NO], r[SG]), []).append(r)
    out = []
    for key, grp in by_key.items():
        top = max(grp, key=lambda r: abs(float(r["Missing Revenues"])))
        out.append(
            BookRow(
                key,
                str(top[CLIENT]),
                top[SG],
                top[SUB_IND],
                top[SUB_CG],
                top[SEGMENTO],
                mm.get((top[CLIENT_NO], top[SG])),
                sum(float(r["Missing Revenues"]) for r in grp),
                sum(float(r["Missing CCI"]) for r in grp),
            )
        )
    return sorted(out, key=lambda b: (-b.missing_revenue, b.key))


def block_map(defs: dict[str, ViewDef]) -> dict[str, str]:
    """Sub-Ind (case-folded) -> Responsable block code, from the `responsable` lens parts and their views."""
    out: dict[str, str] = {}
    lens = L.load_lenses().get("responsable")
    for part in lens.parts if lens else []:
        view = defs.get(part.view)
        if view is None:
            continue
        for label in (N.resolve(view, defs).filters.get(SUB_IND) or N.FilterDef()).include or []:
            if label is not None:
                out[str(label).casefold()] = part.label
    return out


def _owner_label(code: str | None, sub_ind: object = None) -> str | None:
    """Block row -> "NS · María P."; a cuenta paralela (no block) -> "Fuera de portfolio · Airbus" (K-078)."""
    from app.users import owner_label_for  # lazy: avoids importing the users store at module load

    if code is not None:
        return owner_label_for(code)
    return owner_label_for(str(sub_ind)) if sub_ind not in (None, "") else PAR.OUT_OF_PORTFOLIO


def block_of(sub_ind: object, bmap: dict[str, str]) -> str | None:
    return None if sub_ind is None else bmap.get(str(sub_ind).casefold())


# ---------------------------------------------------------------- rows
def _row(b: BookRow, t: Tracked | None, bmap: dict[str, str]) -> S.MissingRevRow:
    t = t or Tracked()
    return S.MissingRevRow(
        contract=b.key,
        client=b.client,
        missing_revenue=b.missing_revenue,
        missing_cci=b.missing_cci,
        recoverable=t.recoverable,
        date=t.date,
        comment=t.comment,
        service_group=b.service_group,
        sub_ind=b.sub_ind,
        sub_cg=b.sub_cg,
        segmento=b.segmento,
        mm_cluster=b.mm_cluster,
        responsable=(code := block_of(b.sub_ind, bmap)),
        responsable_label=_owner_label(code, b.sub_ind),
        recoverability=t.recoverability,
        estado=t.estado,
        updated_by=t.author if t.updated_at else None,
        updated_at=t.updated_at,
    )


def list_rows(
    repo: FinancialsRepository, load_id: str, period: str, db: Path | None, defs: dict[str, ViewDef]
) -> list[S.MissingRevRow]:
    tracked, bmap = read_tracking(db, period), block_map(defs)
    return [_row(b, tracked.get(b.key), bmap) for b in book_rows(repo, load_id)]


def matches(r: S.MissingRevRow, f: dict[str, str | None]) -> bool:
    """Row under the page filters (all optional; `responsable=fuera-portfolio` (or the legacy `sin-bloque`) = cuenta paralela, Sub-Ind without a block)."""
    resp = f.get("responsable")
    if resp and r.responsable != (None if PAR.is_out_filter(resp) else resp):
        return False
    for key, attr in (
        ("sub_cg", "sub_cg"),
        ("segmento", "segmento"),
        ("mm_cluster", "mm_cluster"),
        ("sg", "service_group"),
    ):
        if f.get(key) and getattr(r, attr) != f[key]:
            return False
    return not (f.get("estado") and r.estado != f["estado"])


def update(
    repo: FinancialsRepository,
    load_id: str,
    period: str,
    db: Path,
    defs: dict[str, ViewDef],
    u: S.MissingRevUpdate,
    author: str = "local",
) -> S.MissingRevRow:
    """Full replace of the editable state of one row (None clears). Raises KeyError (unknown row) / TrackingError.
    Every changed field leaves a history entry (who/when/before/after)."""
    books = {b.key: b for b in book_rows(repo, load_id)}
    if u.contract not in books:
        raise KeyError(u.contract)
    rec_in = u.recoverability if u.recoverability is not None else _legacy(u.recoverable)
    rec, d, c = validate(rec_in, u.date, u.comment)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with closing(_conn(db)) as conn, conn:
        before = read_tracking(db, period).get(u.contract) or Tracked()
        new = {"recoverability": rec, "date": d, "comment": c}
        changed = [f for f, v in new.items() if getattr(before, f) != v]
        if changed:
            conn.execute(
                "INSERT INTO missing_rev_tracking (period, contract, recoverable, recoverability, date, comment, "
                "author, updated_at) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(period, contract) DO UPDATE SET "
                "recoverable=excluded.recoverable, recoverability=excluded.recoverability, date=excluded.date, "
                "comment=excluded.comment, author=excluded.author, updated_at=excluded.updated_at",
                (
                    period,
                    u.contract,
                    None if rec in (None, "parcial") else int(rec == "si"),
                    rec,
                    d,
                    c,
                    author,
                    now,
                ),
            )
            conn.executemany(
                "INSERT INTO missing_rev_history (period, contract, at, author, field, before, after) VALUES (?,?,?,?,?,?,?)",
                [(period, u.contract, now, author, f, getattr(before, f), new[f]) for f in changed],
            )
    return _row(books[u.contract], read_tracking(db, period).get(u.contract), block_map(defs))


class HistoryEntry(S.Strict):
    at: str
    author: str
    field: str
    field_label: str
    before: str
    after: str


def _show(field: str, v: str | None) -> str:
    if field == "recoverability":
        return RECOVERABILITY_LABEL[v if v in RECOVERABILITY else None]
    return v if v else "—"


def history(db: Path | None, period: str, contract: str) -> list[HistoryEntry]:
    """Edits of one row, newest first. No file/table yet = no history."""
    if db is None or not Path(db).exists():
        return []
    try:
        with closing(sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)) as c:
            rows = c.execute(
                "SELECT at, author, field, before, after FROM missing_rev_history WHERE period=? AND contract=? "
                "ORDER BY id DESC",
                (period, contract),
            ).fetchall()
    except sqlite3.Error:
        return []
    return [
        HistoryEntry(
            at=at,
            author=a,
            field=f,
            field_label=FIELD_LABEL.get(f, f),
            before=_show(f, b),
            after=_show(f, af),
        )
        for at, a, f, b, af in rows
    ]


# ---------------------------------------------------------------- header (summary)
class SgAmount(S.Strict):
    service_group: str
    amount: float
    rows: int


class EstadoCount(S.Strict):
    estado: str
    label: str
    rows: int
    amount: float


class FilterOption(S.Strict):
    value: str
    label: str
    rows: int


class MissingRevSummary(S.Strict):
    total: float  # k$, whole load
    rows: int
    by_service_group: list[SgAmount]  # sums to `total`
    cci_pct: float | None  # engine "CCI%" of the whole load
    cci_pct_incl_mr: float | None  # engine "CCI% (incl. Missing Rev)"
    impact_bps: float | None  # (cci_pct_incl_mr - cci_pct) x 10.000
    by_estado: list[EstadoCount]
    bau_k: float | None  # params.yaml `missing_rev_bau_k`; None = no configured reference
    bau_note: str
    filtered_total: float  # rows under the page filters
    filtered_rows: int
    options: dict[str, list[FilterOption]]


def bau_k() -> float | None:
    """BAU reference (k$) configured in config/params.yaml `missing_rev_bau_k`; null/absent = none (never invented)."""
    raw = (yaml.safe_load((CONFIG_DIR / "params.yaml").read_text(encoding="utf-8")) or {}).get(
        "missing_rev_bau_k"
    )
    return float(raw) if isinstance(raw, int | float) and not isinstance(raw, bool) else None


def cci_impact(repo: FinancialsRepository, load_id: str) -> tuple[float | None, float | None, float | None]:
    """(CCI%, CCI% incl. Missing Rev, impact in bps) of the whole load, all from the engine KPIs (K-013)."""
    ms = tuple(dict.fromkeys(BASE_MEASURES))
    row = repo.aggregate(AggregateRequest(measures=ms, load_id=load_id))[0]
    k = compute_kpis({m: float(row.get(m) or 0.0) for m in ms}, ["CCI%", "CCI% (incl. Missing Rev)"])
    base, incl = k.get("CCI%"), k.get("CCI% (incl. Missing Rev)")
    return base, incl, None if base is None or incl is None else (incl - base) * 10_000


def _label(v: str) -> str:
    return SMALL_ACCOUNTS if v == "0" else v


def _options(rows: Iterable[S.MissingRevRow]) -> dict[str, list[FilterOption]]:
    rows = list(rows)

    def build(get, label=_label, sort_key=None) -> list[FilterOption]:
        counts: dict[str, int] = {}
        for r in rows:
            v = get(r)
            if v is not None:
                counts[v] = counts.get(v, 0) + 1
        return [
            FilterOption(value=v, label=label(v), rows=n) for v, n in sorted(counts.items(), key=sort_key)
        ]

    resp = build(lambda r: r.responsable)
    if any(r.responsable is None for r in rows):
        resp.append(
            FilterOption(
                value=NO_BLOCK, label=PAR.OUT_OF_PORTFOLIO, rows=sum(r.responsable is None for r in rows)
            )
        )
    estados = [
        FilterOption(value=e, label=ESTADO_LABEL[e], rows=sum(r.estado == e for r in rows)) for e in ESTADOS
    ]
    return {
        "responsable": resp,
        "sub_cg": build(lambda r: r.sub_cg),
        "segmento": build(lambda r: r.segmento),
        "mm_cluster": build(lambda r: r.mm_cluster),
        "sg": build(lambda r: r.service_group),
        "estado": estados,
    }


def summary(
    repo: FinancialsRepository, load_id: str, rows: list[S.MissingRevRow], filtered: list[S.MissingRevRow]
) -> MissingRevSummary:
    total = sum(r.missing_revenue or 0.0 for r in rows)
    sgs: dict[str, list[float]] = {}
    for r in rows:
        acc = sgs.setdefault(r.service_group or "Sin valor", [0.0, 0])
        acc[0] += r.missing_revenue or 0.0
        acc[1] += 1
    base, incl, bps = cci_impact(repo, load_id)
    bau = bau_k()
    return MissingRevSummary(
        total=total,
        rows=len(rows),
        by_service_group=[
            SgAmount(service_group=k, amount=v[0], rows=int(v[1]))
            for k, v in sorted(sgs.items(), key=lambda kv: (-kv[1][0], kv[0]))
        ],
        cci_pct=base,
        cci_pct_incl_mr=incl,
        impact_bps=bps,
        by_estado=[
            EstadoCount(
                estado=e,
                label=ESTADO_LABEL[e],
                rows=sum(r.estado == e for r in rows),
                amount=sum(r.missing_revenue or 0.0 for r in rows if r.estado == e),
            )
            for e in ESTADOS
        ],
        bau_k=bau,
        bau_note="BAU: sin referencia configurada"
        if bau is None
        else f"BAU de referencia configurado: {bau:g} k$",
        filtered_total=sum(r.missing_revenue or 0.0 for r in filtered),
        filtered_rows=len(filtered),
        options=_options(rows),
    )
