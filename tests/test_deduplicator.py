from uis_catalog.deduplicator import find_duplicate_candidates
from uis_catalog.models import Resource


def _resource(**overrides) -> Resource:
    base = dict(
        id="new-id",
        url="https://uis.edu.co/a",
        url_normalizada="https://uis.edu.co/a",
        dominio="uis.edu.co",
    )
    base.update(overrides)
    return Resource(**base)


def test_duplicate_by_final_url():
    candidate = _resource(id="new", url_final="https://uis.edu.co/final.pdf")
    existing = [{"id": "old", "url_final": "https://uis.edu.co/final.pdf", "titulo": None, "nombre_archivo": None,
                 "tipo_documento": None, "numero_documento": None, "anio": None}]
    matches = find_duplicate_candidates(candidate, existing)
    assert len(matches) == 1
    assert matches[0].nivel == "url_final"
    assert matches[0].duplicate_of_resource_id == "old"


def test_duplicate_by_filename():
    candidate = _resource(id="new", nombre_archivo="reglamento.pdf")
    existing = [{"id": "old", "url_final": None, "titulo": None, "nombre_archivo": "reglamento.pdf",
                 "tipo_documento": None, "numero_documento": None, "anio": None}]
    matches = find_duplicate_candidates(candidate, existing)
    assert any(m.nivel == "nombre_archivo" for m in matches)


def test_duplicate_by_title_ignores_accents_and_case():
    candidate = _resource(id="new", titulo="Reglamento Académico")
    existing = [{"id": "old", "url_final": None, "titulo": "reglamento academico", "nombre_archivo": None,
                 "tipo_documento": None, "numero_documento": None, "anio": None}]
    matches = find_duplicate_candidates(candidate, existing)
    assert any(m.nivel == "titulo" for m in matches)


def test_duplicate_by_act_identity():
    candidate = _resource(id="new", tipo_documento="Acuerdo", numero_documento="248", anio=2025)
    existing = [{"id": "old", "url_final": None, "titulo": None, "nombre_archivo": None,
                 "tipo_documento": "Acuerdo", "numero_documento": "248", "anio": 2025}]
    matches = find_duplicate_candidates(candidate, existing)
    assert any(m.nivel == "acto_administrativo" for m in matches)


def test_no_duplicate_when_nothing_matches():
    candidate = _resource(id="new", titulo="Documento unico")
    existing = [{"id": "old", "url_final": None, "titulo": "Otro documento", "nombre_archivo": None,
                 "tipo_documento": None, "numero_documento": None, "anio": None}]
    assert find_duplicate_candidates(candidate, existing) == []


def test_excludes_self():
    candidate = _resource(id="same-id", titulo="Documento")
    existing = [{"id": "same-id", "url_final": None, "titulo": "Documento", "nombre_archivo": None,
                 "tipo_documento": None, "numero_documento": None, "anio": None}]
    assert find_duplicate_candidates(candidate, existing) == []
