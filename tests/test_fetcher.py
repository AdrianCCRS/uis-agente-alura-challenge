import httpx
import respx

from uis_catalog.fetcher import Fetcher
from uis_catalog.models import AccessStatus


def _fetcher(**overrides) -> Fetcher:
    kwargs = dict(
        user_agent="TestAgent/1.0",
        timeout=5.0,
        max_retries=1,
        delay_seconds=0.0,
        max_consecutive_errors=3,
        http2=False,
        respect_robots_txt=False,
        max_probe_bytes=1024,
    )
    kwargs.update(overrides)
    return Fetcher(**kwargs)


@respx.mock
def test_probe_head_success():
    respx.head("https://uis.edu.co/doc.pdf").mock(
        return_value=httpx.Response(200, headers={"content-type": "application/pdf", "content-length": "1000"})
    )
    with _fetcher() as fetcher:
        outcome = fetcher.probe("https://uis.edu.co/doc.pdf")
    assert outcome.access_status == AccessStatus.AVAILABLE
    assert outcome.status_code == 200
    assert outcome.content_length == 1000


@respx.mock
def test_probe_falls_back_to_get_when_head_not_allowed():
    respx.head("https://uis.edu.co/doc.pdf").mock(return_value=httpx.Response(405))
    respx.get("https://uis.edu.co/doc.pdf").mock(
        return_value=httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4...")
    )
    with _fetcher() as fetcher:
        outcome = fetcher.probe("https://uis.edu.co/doc.pdf")
    assert outcome.access_status == AccessStatus.AVAILABLE
    assert outcome.initial_bytes.startswith(b"%PDF-")


@respx.mock
def test_fetch_html_reports_redirected_when_history_present():
    respx.get("https://uis.edu.co/old/").mock(
        return_value=httpx.Response(301, headers={"location": "https://uis.edu.co/new/"})
    )
    respx.get("https://uis.edu.co/new/").mock(
        return_value=httpx.Response(200, headers={"content-type": "text/html"}, html="<html>ok</html>")
    )
    with _fetcher() as fetcher:
        outcome = fetcher.fetch_html("https://uis.edu.co/old/")
    assert outcome.access_status == AccessStatus.REDIRECTED
    assert outcome.url_final == "https://uis.edu.co/new/"


@respx.mock
def test_fetch_html_forbidden_403():
    respx.get("https://uis.edu.co/privado/").mock(return_value=httpx.Response(403))
    with _fetcher() as fetcher:
        outcome = fetcher.fetch_html("https://uis.edu.co/privado/")
    assert outcome.access_status == AccessStatus.FORBIDDEN
    assert outcome.status_code == 403


@respx.mock
def test_fetch_html_not_found_404():
    respx.get("https://uis.edu.co/no-existe/").mock(return_value=httpx.Response(404))
    with _fetcher() as fetcher:
        outcome = fetcher.fetch_html("https://uis.edu.co/no-existe/")
    assert outcome.access_status == AccessStatus.NOT_FOUND
    assert outcome.status_code == 404


@respx.mock
def test_fetch_html_persistent_421_is_logged_and_not_retried_forever():
    route = respx.get("https://uis.edu.co/raro/").mock(return_value=httpx.Response(421))
    with _fetcher() as fetcher:
        outcome = fetcher.fetch_html("https://uis.edu.co/raro/")
    assert outcome.access_status == AccessStatus.MISDIRECTED
    # Un intento inicial + un unico reintento del "dance" de 421, nunca mas.
    assert route.call_count == 2


@respx.mock
def test_fetch_html_recovers_after_transient_421():
    route = respx.get("https://uis.edu.co/reglamentos-manuales/")
    route.side_effect = [
        httpx.Response(421),
        httpx.Response(200, headers={"content-type": "text/html"}, html="<html>ok</html>"),
    ]
    with _fetcher(max_retries=2) as fetcher:
        outcome = fetcher.fetch_html("https://uis.edu.co/reglamentos-manuales/")
    assert outcome.access_status == AccessStatus.AVAILABLE
