"""Subir el extracto quincenal desde el portal: primero se CUADRA, después se publica.

Hasta ahora la carga era por consola (``python -m app.cargable.ingest --save``), así que cada quincena dependía de
alguien con terminal. Esto la trae al portal **sin perder la red de seguridad**, con una regla simple:

    subir NO es publicar.

Un fichero subido entra en un **área de preparación** aparte de los cortes publicados, se lee, se valida y se compara,
y solo pasa a verse en el portal cuando alguien lo publica a propósito, mirando el cuadre. Un fichero con un fallo de
calidad **no se puede publicar**, igual que la CLI se niega a guardarlo.

Lo que se enseña antes de publicar:

* **las comprobaciones de la ingesta**, con sus fallos y avisos (las mismas de ``ingest.build_dq_report``);
* **las cifras de portada** PTD y QTD, para reconocer el corte de un vistazo;
* **la comparación con el corte publicado anterior**: cuántos FTE y cuántos puntos se mueve, y qué unidades aparecen o
  desaparecen. Es lo que delata un fichero equivocado antes de que llegue a nadie;
* **si reemplaza** a un corte ya publicado con la misma fecha;
* **cuánto ha tardado cada paso**. El objetivo de «del extracto al portal en menos de 60 s» no se podía ni cronometrar
  mientras la carga fuese por consola: aquí queda medido, por fin, sobre datos de cargabilidad.

TRACE: spec §3, §6
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from app.cargable.ingest import CargableLoad, SchemaError, build_load, read_detalle, sha256_file
from app.cargable.kpis import aggregate, with_effective_goal
from app.cargable.paths import DATA_DIR
from app.cargable.repo import CargableRepository, RepositoryError, StoredLoad
from app.cargable.views import PERIODS, clean, hidden_units

STAGING_DIR = DATA_DIR / "staging"
MAX_UPLOAD_BYTES = 64 * 1024 * 1024  # los cortes reales pesan ~6 MB; 64 MB es techo de seguridad, no un objetivo
ALLOWED_SUFFIX = ".xlsx"
XLSX_MAGIC = b"PK\x03\x04"  # un .xlsx es un zip: si no empieza así, no es lo que dice ser


class UploadError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def staging_repo(root: Path | None = None) -> CargableRepository:
    """El área de preparación: un repositorio igual que el de verdad, pero que el portal no lee."""
    return CargableRepository(root or STAGING_DIR)


# ------------------------------------------------------------------------------------------------- validación
def check_upload(data: bytes, filename: str) -> None:
    """Lo que se rechaza antes incluso de abrir el fichero."""
    name = (filename or "").strip()
    if not name.lower().endswith(ALLOWED_SUFFIX):
        raise UploadError(415, f"Solo se admite un fichero {ALLOWED_SUFFIX} (has subido «{name or 'sin nombre'}»).")
    if not data:
        raise UploadError(422, "El fichero está vacío.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(413, f"El fichero supera {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    if not data.startswith(XLSX_MAGIC):
        raise UploadError(415, "El fichero no es un Excel válido (no tiene la estructura de un .xlsx).")


# ------------------------------------------------------------------------------------------------- el cuadre
def _headline(load: StoredLoad | CargableLoad, period: str) -> dict[str, Any]:
    agg = with_effective_goal(aggregate(load.fact, period), load.goals, period)
    r = agg.iloc[0]
    return clean(
        {
            "period": period,
            "chg": r["chg"],
            "goal": r["goal"],
            "goal_source": str(r["goal_source"]),
            "var_pp": r["var_goal_pp_display"],
            "fte": r["fte"],
            "std_hrs": r["std_hrs"],
            "chg_hrs": r["chg_hrs"],
            "mon_var_kusd": r["mon_var_kusd"],
        }
    )


def _units(load: StoredLoad | CargableLoad) -> set[str]:
    hidden = hidden_units()
    return {str(u) for u in load.fact["l3"].dropna().unique() if str(u) not in hidden}


def _compare(new: CargableLoad, previous: StoredLoad | None) -> dict[str, Any] | None:
    """Frente al corte publicado anterior. Es lo que delata un fichero equivocado: un salto de FTE, una unidad que
    desaparece de golpe. No juzga: enseña el movimiento y deja la decisión a quien publica."""
    if previous is None:
        return None
    out: dict[str, Any] = {"as_of": (previous.manifest.get("as_of") or [None])[0], "periods": {}}
    for period in PERIODS:
        a, b = _headline(new, period), _headline(previous, period)
        chg_a, chg_b = a["chg"], b["chg"]
        out["periods"][period] = clean(
            {
                "fte_before": b["fte"],
                "fte_after": a["fte"],
                "fte_delta": (a["fte"] or 0) - (b["fte"] or 0),
                "chg_before": chg_b,
                "chg_after": chg_a,
                "chg_delta_pp": None if chg_a is None or chg_b is None else (chg_a - chg_b) * 100,
            }
        )
    new_units, old_units = _units(new), _units(previous)
    out["units_appeared"] = sorted(new_units - old_units)
    out["units_gone"] = sorted(old_units - new_units)
    return out


def preview(staged: StoredLoad | CargableLoad, repo: CargableRepository, timings: dict[str, float] | None = None) -> dict[str, Any]:
    """Todo lo que hay que mirar antes de publicar. Nunca publica nada."""
    m = staged.manifest
    as_of = (m.get("as_of") or [None])[0]
    dq = staged.dq
    blocking = [c for c in dq["checks"] if c["status"] == "fail"]
    warnings = [c for c in dq["checks"] if c["status"] == "warn"]

    published = repo.cuts()
    same_date = [c for c in published if c["as_of"] == as_of]
    # el corte publicado inmediatamente ANTERIOR a este por fecha (no simplemente el último)
    earlier = [c for c in published if c["as_of"] < (as_of or "")]
    previous = repo.get(earlier[-1]["load_id"]) if earlier else None

    return clean(
        {
            "staged_id": m.get("load_id"),
            "source_file": m.get("source_file"),
            "sha256": m.get("sha256"),
            "as_of": as_of,
            "rows_source": m.get("rows_source"),
            "rows_fact": m.get("rows_fact"),
            "leaf_nodes": m.get("leaf_nodes"),
            "engine_version": m.get("engine_version"),
            "dq": dq,
            "blocking": blocking,
            "warnings": warnings,
            "can_publish": not blocking,
            "headline": {p: _headline(staged, p) for p in PERIODS},
            "vs_previous": _compare(staged, previous),
            "replaces": (
                {"load_id": same_date[-1]["load_id"], "as_of": as_of, "source_file": same_date[-1]["source_file"]}
                if same_date
                else None
            ),
            "timings_s": timings or {},
        }
    )


# ------------------------------------------------------------------------------------------------- operaciones
def stage(data: bytes, filename: str, repo: CargableRepository, staging: CargableRepository) -> dict[str, Any]:
    """Lee el fichero, lo valida y lo deja EN PREPARACIÓN. No toca lo que el portal enseña."""
    check_upload(data, filename)
    t0 = time.perf_counter()
    tmp = Path(staging.root) / "_incoming"
    tmp.mkdir(parents=True, exist_ok=True)
    path = tmp / Path(filename).name
    path.write_bytes(data)
    try:
        t_write = time.perf_counter()
        try:
            raw = read_detalle(path)
        except Exception as e:  # openpyxl lanza de todo ante un fichero que no es lo que dice ser
            raise UploadError(422, f"No se ha podido leer el Excel: {e}") from e
        t_read = time.perf_counter()
        try:
            load = build_load(raw, sha256_file(path), Path(filename).name)
        except SchemaError as e:
            raise UploadError(
                422,
                f"El fichero no tiene la estructura de un Detalle_Cargable: {e}. "
                "No se adivina nada: revisa que sea el extracto correcto y sin modificar.",
            ) from e
        t_ingest = time.perf_counter()
        staging.save_load(load)
        t_save = time.perf_counter()
        timings = {
            "recibir": round(t_write - t0, 3),
            "leer_excel": round(t_read - t_write, 3),
            "validar_y_calcular": round(t_ingest - t_read, 3),
            "guardar": round(t_save - t_ingest, 3),
            "total": round(t_save - t0, 3),
        }
        return preview(load, repo, timings)
    finally:
        path.unlink(missing_ok=True)


def list_staged(staging: CargableRepository, repo: CargableRepository) -> dict[str, Any]:
    out = []
    for c in staging.cuts():
        try:
            out.append(preview(staging.get(c["load_id"]), repo))
        except RepositoryError:
            continue
    return {"staged": out}


def get_staged(staging: CargableRepository, staged_id: str, repo: CargableRepository) -> dict[str, Any]:
    try:
        return preview(staging.get(staged_id), repo)
    except RepositoryError as e:
        raise UploadError(404, "Ese fichero no está en preparación.") from e


def publish(staged_id: str, staging: CargableRepository, repo: CargableRepository, *, warm_alerts: bool = True) -> dict[str, Any]:
    """Publica un corte preparado. Con un fallo de calidad se niega, igual que la CLI.

    ``warm_alerts`` calcula las alertas de los dos periodos aquí mismo. Cuesta unos segundos, pero es lo que cierra de
    verdad el recorrido que promete la PPT («del extracto al portal **con alertas**»): si no se calculan ahora, las paga
    el primero que abra la pestaña, y el cronómetro mentiría.
    """
    try:
        stored = staging.get(staged_id)
    except RepositoryError as e:
        raise UploadError(404, "Ese fichero no está en preparación.") from e
    if any(c["status"] == "fail" for c in stored.dq["checks"]):
        raise UploadError(409, "Este corte tiene comprobaciones de calidad fallidas: no se publica.")

    t0 = time.perf_counter()
    repo.save_load(
        CargableLoad(load_id=stored.load_id, fact=stored.fact, goals=stored.goals, dq=stored.dq, manifest=stored.manifest)
    )
    discard(staged_id, staging)
    t_save = time.perf_counter()

    n_alerts = None
    if warm_alerts:
        from app.cargable import alerts as alerts_mod

        published = repo.get(stored.load_id)
        n_alerts = sum(len(alerts_mod.evaluate_for(repo, published, p)["alerts"]) for p in PERIODS)
    t_warm = time.perf_counter()

    return {
        "published": stored.load_id,
        "as_of": (stored.manifest.get("as_of") or [None])[0],
        "current": repo.current_load_id(),
        "cuts": repo.cuts(),
        "alerts": n_alerts,
        "timings_s": {
            "publicar": round(t_save - t0, 3),
            "calcular_alertas": round(t_warm - t_save, 3),
            "total": round(t_warm - t0, 3),
        },
    }


def discard(staged_id: str, staging: CargableRepository) -> None:
    folder = Path(staging.root) / staged_id
    if not folder.exists():
        raise UploadError(404, "Ese fichero no está en preparación.")
    shutil.rmtree(folder, ignore_errors=True)
    current = Path(staging.root) / "CURRENT"
    remaining = staging.cuts()
    if remaining:
        current.write_text(remaining[-1]["load_id"], encoding="utf-8")
    else:
        current.unlink(missing_ok=True)
