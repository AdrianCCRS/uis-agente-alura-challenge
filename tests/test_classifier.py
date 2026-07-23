import yaml

from uis_catalog.classifier import assign_priority, guess_resource_type
from uis_catalog.models import Priority, ResourceCategory


def test_guess_resource_type_pdf_by_signature():
    assert (
        guess_resource_type(url_final="https://uis.edu.co/doc", content_type=None, initial_bytes=b"%PDF-1.4 rest")
        == "pdf"
    )


def test_guess_resource_type_pdf_by_content_type():
    assert (
        guess_resource_type(url_final="https://uis.edu.co/doc", content_type="application/pdf; charset=binary")
        == "pdf"
    )


def test_guess_resource_type_docx_by_content_type():
    assert (
        guess_resource_type(
            url_final="https://uis.edu.co/manual",
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        == "docx"
    )


def test_guess_resource_type_xlsx_by_extension_fallback():
    assert guess_resource_type(url_final="https://uis.edu.co/reporte.xlsx", content_type=None) == "xlsx"


def test_guess_resource_type_by_content_disposition():
    assert (
        guess_resource_type(
            url_final="https://uis.edu.co/download?id=42",
            content_type="application/octet-stream",
            content_disposition='attachment; filename="calendario.pdf"',
        )
        == "pdf"
    )


def test_guess_resource_type_html_default():
    assert guess_resource_type(url_final="https://uis.edu.co/pagina", content_type="text/html; charset=UTF-8") == "html"


def test_guess_resource_type_unknown_is_other():
    assert guess_resource_type(url_final="https://uis.edu.co/raro", content_type=None) == "other"


def _rules():
    return yaml.safe_load(
        """
priority_rules:
  high:
    - "calendario academico"
    - "reglamento"
  medium:
    - "politica"
  low:
    - "biblioteca"
  default: medium
"""
    )


def test_assign_priority_high_for_calendar():
    priority = assign_priority(
        categoria=ResourceCategory.CALENDARIO,
        titulo="Calendario académico 2026",
        url="https://uis.edu.co/calendario-2026",
        rules=_rules(),
    )
    assert priority == Priority.HIGH


def test_assign_priority_low_for_library():
    priority = assign_priority(
        categoria=ResourceCategory.OTRO,
        titulo="Biblioteca central",
        url="https://uis.edu.co/biblioteca",
        rules=_rules(),
    )
    assert priority == Priority.LOW


def test_assign_priority_default_when_no_match():
    priority = assign_priority(
        categoria=ResourceCategory.OTRO, titulo="Pagina cualquiera", url="https://uis.edu.co/x", rules=_rules()
    )
    assert priority == Priority.MEDIUM
