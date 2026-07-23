from sqlalchemy import create_engine

from uis_catalog import database
from uis_catalog.models import AccessStatus, DuplicateCandidate, Priority, Resource, ResourceCategory, ResourceOrigin


def _engine():
    engine = create_engine("sqlite:///:memory:", future=True)
    database.init_db(engine)
    return engine


def _resource(**overrides) -> Resource:
    base = dict(
        id="c" * 64,
        titulo="Estatuto General",
        url="https://uis.edu.co/estatuto",
        url_normalizada="https://uis.edu.co/estatuto",
        dominio="uis.edu.co",
        tipo_recurso="pdf",
        categoria=ResourceCategory.ESTATUTO,
        prioridad=Priority.HIGH,
        estado_acceso=AccessStatus.AVAILABLE,
        codigo_http=200,
    )
    base.update(overrides)
    return Resource(**base)


def test_upsert_resource_is_idempotent():
    engine = _engine()
    is_new_1 = database.upsert_resource(engine, _resource())
    is_new_2 = database.upsert_resource(engine, _resource(codigo_http=200, estado_acceso=AccessStatus.AVAILABLE))

    assert is_new_1 is True
    assert is_new_2 is False
    assert len(database.fetch_all_resources(engine)) == 1


def test_upsert_resource_preserves_discovery_date():
    engine = _engine()
    database.upsert_resource(engine, _resource())
    original = database.fetch_resource_by_id(engine, "c" * 64)

    database.upsert_resource(engine, _resource(titulo="Estatuto General (actualizado)"))
    updated = database.fetch_resource_by_id(engine, "c" * 64)

    assert updated["fecha_descubrimiento"] == original["fecha_descubrimiento"]
    assert updated["titulo"] == "Estatuto General (actualizado)"


def test_add_resource_origin_does_not_duplicate():
    engine = _engine()
    database.upsert_resource(engine, _resource())
    origin = ResourceOrigin(resource_id="c" * 64, pagina_origen="https://uis.edu.co/inicio/", profundidad=1)

    database.add_resource_origin(engine, origin)
    database.add_resource_origin(engine, origin)

    assert len(database.fetch_resource_origins(engine)) == 1


def test_record_duplicate_candidate_marks_resource_and_is_idempotent():
    engine = _engine()
    database.upsert_resource(engine, _resource(id="d" * 64))
    database.upsert_resource(engine, _resource(id="e" * 64, url="https://uis.edu.co/estatuto-2"))

    dup = DuplicateCandidate(resource_id="e" * 64, duplicate_of_resource_id="d" * 64, nivel="titulo")
    database.record_duplicate_candidate(engine, dup)
    database.record_duplicate_candidate(engine, dup)

    assert len(database.fetch_duplicate_candidates(engine)) == 1
    resource = database.fetch_resource_by_id(engine, "e" * 64)
    assert resource["posible_duplicado"] is True
