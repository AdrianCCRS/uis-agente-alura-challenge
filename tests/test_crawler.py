from pathlib import Path

import httpx
import respx
from sqlalchemy import create_engine

from uis_catalog import database
from uis_catalog.crawler import Crawler, DomainAuthorizer
from uis_catalog.fetcher import Fetcher
from uis_catalog.models import DomainRules, SeedPage

RULES_PATH = Path(__file__).resolve().parents[1] / "config" / "classification_rules.yaml"

DOMAIN_RULES = DomainRules(
    allowed=["uis.edu.co", "documentos.uis.edu.co"],
    excluded_path_patterns=["/wp-login", "/logout"],
    excluded_domains=["facebook.com", "moodle.uis.edu.co"],
)


def _engine():
    engine = create_engine("sqlite:///:memory:", future=True)
    database.init_db(engine)
    return engine


def _fetcher() -> Fetcher:
    return Fetcher(
        user_agent="TestAgent/1.0",
        timeout=5.0,
        max_retries=0,
        delay_seconds=0.0,
        max_consecutive_errors=5,
        http2=False,
        respect_robots_txt=False,
        max_probe_bytes=1024,
    )


def test_domain_authorizer_allows_and_rejects():
    authorizer = DomainAuthorizer(DOMAIN_RULES)
    assert authorizer.is_allowed("uis.edu.co")
    assert not authorizer.is_allowed("noesis.uis.edu.co")
    assert authorizer.is_uis_family("noesis.uis.edu.co")
    assert authorizer.is_explicitly_excluded("facebook.com")
    assert authorizer.is_explicitly_excluded("moodle.uis.edu.co")
    assert authorizer.is_excluded_path("https://uis.edu.co/wp-login.php")


@respx.mock
def test_crawl_rejects_unauthorized_domain_and_registers_pending_approval():
    respx.get("https://uis.edu.co/inicio/").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            html='<html><body><a href="https://noesis.uis.edu.co/catalogo">Noesis</a></body></html>',
        )
    )
    engine = _engine()
    seed = SeedPage(name="Inicio", slug="inicio", url="https://uis.edu.co/inicio/", category="x", max_depth=1)

    with _fetcher() as fetcher:
        crawler = Crawler(
            engine=engine, fetcher=fetcher, domain_rules=DOMAIN_RULES, classification_rules_path=RULES_PATH
        )
        crawler.crawl_seed(seed, crawl_run_id="run-1")

    resources = database.fetch_all_resources(engine)
    urls = {r["url"] for r in resources}
    assert "https://noesis.uis.edu.co/catalogo" not in urls

    errors = database.fetch_request_errors(engine)
    assert any(e["tipo_error"] == "dominio_pendiente_aprobacion" and "noesis" in e["dominio"] for e in errors)


@respx.mock
def test_crawl_respects_max_depth():
    respx.get("https://uis.edu.co/nivel0/").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            html='<html><body><a href="https://uis.edu.co/nivel1/">N1</a></body></html>',
        )
    )
    respx.get("https://uis.edu.co/nivel1/").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            html='<html><body><a href="https://uis.edu.co/nivel2/">N2</a></body></html>',
        )
    )
    engine = _engine()
    seed = SeedPage(name="Nivel0", slug="nivel0", url="https://uis.edu.co/nivel0/", category="x", max_depth=1)

    with _fetcher() as fetcher:
        crawler = Crawler(
            engine=engine, fetcher=fetcher, domain_rules=DOMAIN_RULES, classification_rules_path=RULES_PATH
        )
        crawler.crawl_seed(seed, crawl_run_id="run-1")

    resources = database.fetch_all_resources(engine)
    urls = {r["url"] for r in resources}
    assert "https://uis.edu.co/nivel0/" in urls
    assert "https://uis.edu.co/nivel1/" in urls
    assert "https://uis.edu.co/nivel2/" not in urls  # profundidad 2 excede max_depth=1


@respx.mock
def test_crawl_is_idempotent_on_second_run():
    respx.get("https://uis.edu.co/pagina/").mock(
        return_value=httpx.Response(
            200, headers={"content-type": "text/html"}, html="<html><title>P</title><body></body></html>"
        )
    )
    engine = _engine()
    seed = SeedPage(name="Pagina", slug="pagina", url="https://uis.edu.co/pagina/", category="x", max_depth=0)

    with _fetcher() as fetcher:
        crawler = Crawler(
            engine=engine, fetcher=fetcher, domain_rules=DOMAIN_RULES, classification_rules_path=RULES_PATH
        )
        stats1 = crawler.crawl_seed(seed, crawl_run_id="run-1")

    with _fetcher() as fetcher:
        crawler2 = Crawler(
            engine=engine, fetcher=fetcher, domain_rules=DOMAIN_RULES, classification_rules_path=RULES_PATH
        )
        stats2 = crawler2.crawl_seed(seed, crawl_run_id="run-2")

    assert stats1.recursos_nuevos == 1
    assert stats2.recursos_nuevos == 0
    assert stats2.recursos_actualizados == 1
    assert len(database.fetch_all_resources(engine)) == 1
    assert len(database.fetch_resource_origins(engine)) == 1
