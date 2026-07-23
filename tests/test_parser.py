from uis_catalog.parser import extract_links, extract_title, looks_like_js_only

HTML = """
<html>
<head><title>Reglamentos y Manuales - UIS</title></head>
<body>
  <a href="/wp-content/uploads/2025/estatuto.pdf">Estatuto General</a>
  <a href="https://uis.edu.co/otra-pagina/">Otra pagina</a>
  <a href="#seccion">Ir a seccion</a>
  <a href="mailto:contacto@uis.edu.co">Escribenos</a>
  <a href="javascript:void(0)">No hacer nada</a>
  <a href="https://facebook.com/uis">Facebook</a>
</body>
</html>
"""


def test_extract_title():
    assert extract_title(HTML) == "Reglamentos y Manuales - UIS"


def test_extract_links_resolves_relative_and_absolute():
    links = extract_links(HTML, base_url="https://uis.edu.co/reglamentos-manuales/")
    urls = {link.url for link in links}
    assert "https://uis.edu.co/wp-content/uploads/2025/estatuto.pdf" in urls
    assert "https://uis.edu.co/otra-pagina/" in urls
    assert "https://facebook.com/uis" in urls  # el filtrado de dominio ocurre en crawler.py


def test_extract_links_skips_fragments_mailto_and_js():
    links = extract_links(HTML, base_url="https://uis.edu.co/reglamentos-manuales/")
    urls = {link.url for link in links}
    assert not any(u.startswith("mailto:") for u in urls)
    assert not any(u.startswith("javascript:") for u in urls)
    assert not any(u.endswith("#seccion") for u in urls)


def test_extract_links_captures_link_text():
    links = extract_links(HTML, base_url="https://uis.edu.co/reglamentos-manuales/")
    by_url = {link.url: link.text for link in links}
    assert by_url["https://uis.edu.co/wp-content/uploads/2025/estatuto.pdf"] == "Estatuto General"


def test_looks_like_js_only_detects_spa_shell():
    spa_html = '<html><body><div id="app"></div></body></html>'
    assert looks_like_js_only(spa_html, links_found=0) is True


def test_looks_like_js_only_false_for_normal_page():
    assert looks_like_js_only(HTML, links_found=6) is False
