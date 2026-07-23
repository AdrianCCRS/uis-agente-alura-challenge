from pathlib import Path

import pytest

from uis_catalog.metadata import extract_metadata
from uis_catalog.models import ResourceCategory

RULES_PATH = Path(__file__).resolve().parents[1] / "config" / "classification_rules.yaml"


@pytest.fixture(autouse=True)
def _clear_rules_cache():
    from uis_catalog.metadata import load_rules

    load_rules.cache_clear()
    yield
    load_rules.cache_clear()


def test_extract_acuerdo_numero_y_anio():
    meta = extract_metadata("Acuerdo 248 de 2025", RULES_PATH)
    assert meta.tipo_documento == "Acuerdo"
    assert meta.numero_documento == "248"
    assert meta.anio == 2025
    assert meta.categoria == ResourceCategory.ACUERDO


def test_extract_acuerdo_con_fecha_completa():
    meta = extract_metadata("Acuerdo n.° 248 del 23 de septiembre de 2025", RULES_PATH)
    assert meta.numero_documento == "248"
    assert meta.anio == 2025
    assert meta.fecha_documento is not None
    assert meta.fecha_documento.day == 23
    assert meta.fecha_documento.month == 9


def test_extract_resolucion():
    meta = extract_metadata("Resolución 1335 de 2023", RULES_PATH)
    assert meta.tipo_documento == "Resolución"
    assert meta.numero_documento == "1335"
    assert meta.anio == 2023
    assert meta.categoria == ResourceCategory.RESOLUCION


def test_extract_reglamento_sin_numero_marca_revision():
    meta = extract_metadata("Reglamento Académico-Estudiantil de Pregrado", RULES_PATH)
    assert meta.tipo_documento == "Reglamento"
    assert meta.numero_documento is None
    assert meta.poblacion == "pregrado"
    assert meta.categoria == ResourceCategory.REGLAMENTO
    assert meta.requiere_revision_manual is False


def test_extract_calendario():
    meta = extract_metadata("Calendario académico 2026", RULES_PATH)
    assert meta.categoria == ResourceCategory.CALENDARIO
    assert meta.anio == 2026


def test_extract_organismo_consejo_academico():
    meta = extract_metadata("Acta del Consejo Académico No. 12", RULES_PATH)
    assert meta.organismo_emisor == "Consejo Académico"


def test_extract_organismo_consejo_superior():
    meta = extract_metadata("Acuerdo del Consejo Superior 100 de 2024", RULES_PATH)
    assert meta.organismo_emisor == "Consejo Superior"


def test_extract_sede_bucaramanga():
    meta = extract_metadata("Reglamento de residencias sede Bucaramanga", RULES_PATH)
    assert meta.sede == "Bucaramanga"


def test_extract_unknown_marks_manual_review():
    meta = extract_metadata("Pagina de inicio", RULES_PATH)
    assert meta.tipo_documento is None
    assert meta.categoria == ResourceCategory.OTRO
    assert meta.requiere_revision_manual is True
