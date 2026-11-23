"""Cargar un corte: subir NO es publicar.

Lo que estos tests protegen, por orden de gravedad:

* un fichero subido **no cambia nada** de lo que el portal enseña hasta que alguien lo publica;
* un corte con una comprobación de calidad **fallida no se puede publicar**, ni por la puerta de atrás;
* lo que no es un Detalle_Cargable se rechaza **diciendo por qué**, sin adivinar nada;
* el cuadre que se enseña antes de publicar lleva lo que delata un fichero equivocado: el movimiento de FTE y de
  puntos frente al corte anterior, y las unidades que aparecen o desaparecen.
"""

from __future__ import annotations

import io

import openpyxl
import pytest

from app.cargable import upload
from app.cargable.ingest import build_load
from app.cargable.repo import CargableRepository
from tests.cargable.synthetic_detalle import DATE, make_raw


def _xlsx_bytes(raw) -> bytes:
    """El pivot sintético escrito como un .xlsx de verdad, para pasar por el mismo camino que un fichero real."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in raw.itertuples(index=False):
        ws.append([None if v is None or (isinstance(v, float) and v != v) else v for v in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def repo(tmp_path) -> CargableRepository:
    """Un portal con UN corte publicado, el del 31/10."""
    r = CargableRepository(tmp_path / "loads")
    r.save_load(build_load(make_raw(date=DATE.replace(month=10, day=31), chg_scale=0.9), "b" * 64, "syn_261031.xlsx"))
    return r


@pytest.fixture()
def staging(tmp_path) -> CargableRepository:
    return upload.staging_repo(tmp_path / "staging")


@pytest.fixture()
def nuevo() -> bytes:
    return _xlsx_bytes(make_raw())


# ------------------------------------------------------------------ subir no es publicar
def test_staging_does_not_touch_the_portal(repo, staging, nuevo) -> None:
    before = [c["as_of"] for c in repo.cuts()]
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    assert pv["as_of"] == "2026-11-15"
    assert [c["as_of"] for c in repo.cuts()] == before  # el portal sigue igual
    assert len(upload.list_staged(staging, repo)["staged"]) == 1


def test_publishing_is_a_separate_deliberate_step(repo, staging, nuevo) -> None:
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    res = upload.publish(pv["staged_id"], staging, repo, warm_alerts=False)
    assert res["as_of"] == "2026-11-15"
    assert "2026-11-15" in [c["as_of"] for c in repo.cuts()]
    assert repo.current_load_id() == pv["staged_id"]
    assert upload.list_staged(staging, repo)["staged"] == []  # ya no está en preparación


def test_discarding_leaves_no_trace(repo, staging, nuevo) -> None:
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    upload.discard(pv["staged_id"], staging)
    assert upload.list_staged(staging, repo)["staged"] == []
    assert "2026-11-15" not in [c["as_of"] for c in repo.cuts()]
    with pytest.raises(upload.UploadError):
        upload.discard(pv["staged_id"], staging)


def test_a_failed_quality_check_blocks_publishing(repo, staging, nuevo, monkeypatch) -> None:
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    assert pv["can_publish"] is True
    # se ensucia la calidad del corte preparado: el motor debe negarse a publicarlo
    stored = staging.get(pv["staged_id"])
    stored.dq["checks"].append({"id": "roto", "status": "fail", "detail": "a propósito"})
    import json
    from pathlib import Path

    (Path(staging.root) / pv["staged_id"] / "dq.json").write_text(json.dumps(stored.dq), encoding="utf-8")
    assert upload.get_staged(staging, pv["staged_id"], repo)["can_publish"] is False
    with pytest.raises(upload.UploadError) as e:
        upload.publish(pv["staged_id"], staging, repo, warm_alerts=False)
    assert e.value.status == 409
    assert "2026-11-15" not in [c["as_of"] for c in repo.cuts()]


# ------------------------------------------------------------------ lo que se rechaza, y por qué
@pytest.mark.parametrize(
    ("data", "name", "status"),
    [
        (b"", "x.xlsx", 422),
        (b"no soy un excel", "x.xlsx", 415),
        (b"PK\x03\x04" + b"0" * 50, "x.txt", 415),
        (b"PK\x03\x04" + b"0" * 50, "", 415),
    ],
)
def test_obvious_rubbish_is_refused_before_opening_it(repo, staging, data, name, status) -> None:
    with pytest.raises(upload.UploadError) as e:
        upload.stage(data, name, repo, staging)
    assert e.value.status == status
    assert e.value.message  # siempre con motivo


def test_a_file_too_big_is_refused(repo, staging, monkeypatch) -> None:
    monkeypatch.setattr(upload, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(upload.UploadError) as e:
        upload.stage(b"PK\x03\x04" + b"0" * 50, "x.xlsx", repo, staging)
    assert e.value.status == 413


def test_an_excel_that_is_not_the_extract_says_so(repo, staging) -> None:
    wb = openpyxl.Workbook()
    wb.active.append(["hola", "mundo"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(upload.UploadError) as e:
        upload.stage(buf.getvalue(), "otra_cosa.xlsx", repo, staging)
    assert e.value.status == 422
    assert "Detalle_Cargable" in e.value.message
    assert "87 columns" in e.value.message  # dice QUÉ no encaja, no «formato incorrecto»


# ------------------------------------------------------------------ el cuadre
def test_the_preview_carries_the_headline_figures(repo, staging, nuevo) -> None:
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    for period in ("PTD", "QTD"):
        h = pv["headline"][period]
        assert h["chg"] is not None and h["fte"] is not None
        assert h["goal_source"] in ("official", "dynamic", "none")


def test_the_preview_compares_with_the_previous_published_cut(repo, staging, nuevo) -> None:
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    vs = pv["vs_previous"]
    assert vs is not None and vs["as_of"] == "2026-10-31"
    d = vs["periods"]["PTD"]
    assert d["chg_before"] is not None and d["chg_after"] is not None
    assert d["chg_delta_pp"] == pytest.approx((d["chg_after"] - d["chg_before"]) * 100)
    assert isinstance(vs["units_appeared"], list) and isinstance(vs["units_gone"], list)


def test_without_an_earlier_cut_there_is_nothing_to_compare(tmp_path, nuevo) -> None:
    empty = CargableRepository(tmp_path / "vacio")
    staging = upload.staging_repo(tmp_path / "staging")
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", empty, staging)
    assert pv["vs_previous"] is None


def test_a_cut_with_the_same_date_says_it_replaces(repo, staging, nuevo) -> None:
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    assert pv["replaces"] is None  # el 15/11 aún no está publicado
    upload.publish(pv["staged_id"], staging, repo, warm_alerts=False)
    again = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    assert again["replaces"] is not None
    assert again["replaces"]["as_of"] == "2026-11-15"


def test_the_preview_times_every_step(repo, staging, nuevo) -> None:
    """El objetivo de los 60 s no se podía medir mientras la carga fuese por consola. Aquí queda cronometrado."""
    t = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)["timings_s"]
    assert set(t) >= {"leer_excel", "validar_y_calcular", "guardar", "total"}
    assert t["total"] >= max(t["leer_excel"], t["validar_y_calcular"])


def test_publishing_also_warms_the_alerts_and_times_it(repo, staging, nuevo) -> None:
    """«Del extracto al portal CON ALERTAS»: si no se calculan al publicar, las paga el primero que abra la pestaña."""
    pv = upload.stage(nuevo, "Detalle_Cargable_261115.xlsx", repo, staging)
    res = upload.publish(pv["staged_id"], staging, repo, warm_alerts=True)
    assert res["alerts"] is not None and res["alerts"] >= 0
    assert "calcular_alertas" in res["timings_s"]


def test_an_unknown_staged_id_is_an_error(repo, staging) -> None:
    for call in (
        lambda: upload.get_staged(staging, "noexiste", repo),
        lambda: upload.publish("noexiste", staging, repo),
        lambda: upload.discard("noexiste", staging),
    ):
        with pytest.raises(upload.UploadError) as e:
            call()
        assert e.value.status == 404


@pytest.mark.data
def test_the_real_cut_goes_through_the_whole_cycle(tmp_path) -> None:
    """Con los ficheros reales: subir el 15/11 sobre un portal que tiene los cuatro cortes anteriores."""
    from app.cargable.ingest import ingest_detalle
    from app.cargable.paths import find_detalles

    paths = find_detalles()
    if len(paths) < 2:
        pytest.skip("SKIPPED (not passed): hacen falta al menos dos cortes reales")
    repo = CargableRepository(tmp_path / "loads")
    for p in paths[:-1]:
        repo.save_load(ingest_detalle(p))
    staging = upload.staging_repo(tmp_path / "staging")

    pv = upload.stage(paths[-1].read_bytes(), paths[-1].name, repo, staging)
    assert pv["can_publish"] is True
    assert pv["blocking"] == []
    assert pv["headline"]["PTD"]["chg"] == pytest.approx(0.8571, abs=5e-5)
    assert pv["headline"]["PTD"]["goal_source"] == "official"
    assert pv["vs_previous"]["as_of"] == "2026-10-31"
    assert pv["vs_previous"]["units_gone"] == []  # un corte sano no pierde unidades de golpe

    res = upload.publish(pv["staged_id"], staging, repo, warm_alerts=False)
    assert res["as_of"] == "2026-11-15"
    assert len(repo.cuts()) == len(paths)
