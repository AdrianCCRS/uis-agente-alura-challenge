from pathlib import Path

import openpyxl
from sqlalchemy import create_engine

from uis_catalog import database, exporter
from uis_catalog.models import AccessStatus, Priority, Resource, ResourceCategory


def _engine():
    engine = create_engine("sqlite:///:memory:", future=True)
    database.init_db(engine)
    return engine


def _seed_resources(engine):
    high = Resource(
        id="a" * 64,
        titulo="Reglamento Académico",
        url="https://uis.edu.co/reglamento",
        url_normalizada="https://uis.edu.co/reglamento",
        url_final="https://uis.edu.co/reglamento",
        dominio="uis.edu.co",
        tipo_recurso="pdf",
        categoria=ResourceCategory.REGLAMENTO,
        prioridad=Priority.HIGH,
        estado_acceso=AccessStatus.AVAILABLE,
        codigo_http=200,
        requiere_revision_manual=False,
    )
    review = Resource(
        id="b" * 64,
        titulo=None,
        url="https://uis.edu.co/pagina-rara",
        url_normalizada="https://uis.edu.co/pagina-rara",
        dominio="uis.edu.co",
        tipo_recurso="other",
        categoria=ResourceCategory.OTRO,
        prioridad=Priority.MEDIUM,
        estado_acceso=AccessStatus.NOT_FOUND,
        codigo_http=404,
        requiere_revision_manual=True,
    )
    database.upsert_resource(engine, high)
    database.upsert_resource(engine, review)


def test_export_all_creates_expected_files(tmp_path: Path):
    engine = _engine()
    _seed_resources(engine)

    summary = exporter.export_all(engine, exports_dir=tmp_path)

    expected_files = [
        "catalogo_fuentes_uis.xlsx",
        "catalogo_fuentes_uis.csv",
        "paginas_semilla.csv",
        "enlaces_bloqueados.csv",
        "posibles_duplicados.csv",
        "resumen_ejecucion.json",
    ]
    for filename in expected_files:
        assert (tmp_path / filename).exists(), filename

    assert summary["total_recursos"] == 2
    assert summary["requieren_revision_manual"] == 1


def test_excel_has_expected_sheets_and_formatting(tmp_path: Path):
    engine = _engine()
    _seed_resources(engine)
    exporter.export_all(engine, exports_dir=tmp_path)

    wb = openpyxl.load_workbook(tmp_path / "catalogo_fuentes_uis.xlsx")
    assert wb.sheetnames == [
        "Resumen",
        "Paginas semilla",
        "Catalogo",
        "Prioridad alta",
        "Bloqueados",
        "Duplicados",
        "Revisión manual",
    ]

    catalog_ws = wb["Catalogo"]
    assert catalog_ws.freeze_panes == "A2"
    assert catalog_ws["A1"].font.bold is True

    high_priority_ws = wb["Prioridad alta"]
    # encabezado + 1 fila (solo el recurso de prioridad alta)
    assert high_priority_ws.max_row == 2

    manual_review_ws = wb["Revisión manual"]
    assert manual_review_ws.max_row == 2
