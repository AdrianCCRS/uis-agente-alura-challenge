"""Extraccion de enlaces y metadatos basicos desde HTML.

Este modulo no decide que dominios estan autorizados: solo extrae enlaces
absolutos y su texto visible. El filtrado de dominios vive en `crawler.py`
usando las reglas de `config/allowed_domains.yaml`.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin

from bs4 import BeautifulSoup

from uis_catalog.normalizer import normalize_title, normalize_whitespace

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "#")


@dataclass
class ExtractedLink:
    url: str
    text: str | None


def extract_title(html_text: str) -> str | None:
    soup = BeautifulSoup(html_text, "lxml")
    if soup.title and soup.title.string:
        return normalize_title(soup.title.string)
    h1 = soup.find("h1")
    if h1:
        return normalize_title(h1.get_text())
    return None

def looks_like_js_only(html_text: str, links_found: int) -> bool:
    """Heuristica simple para requires_browser=True.

    No intenta ejecutar JavaScript: solo detecta paginas con muy poco HTML
    util (pocos enlaces, cuerpo casi vacio) que probablemente dependen de un
    framework de front-end para renderizar el contenido real.
    """
    soup = BeautifulSoup(html_text, "lxml")
    body = soup.find("body")
    body_text = normalize_whitespace(body.get_text()) if body else ""
    has_spa_root = bool(soup.select_one("#app, #root, [data-reactroot], [ng-app]"))
    return has_spa_root and links_found == 0 and len(body_text) < 200


def extract_links(html_text: str, base_url: str) -> list[ExtractedLink]:
    soup = BeautifulSoup(html_text, "lxml")
    links: list[ExtractedLink] = []
    seen: set[str] = set()

    for tag in soup.find_all("a", href=True):
        href = str(tag["href"]).strip()
        if not href or href.startswith(_SKIP_SCHEMES):
            continue

        absolute = urljoin(base_url, href)
        absolute, _fragment = urldefrag(absolute)
        if not absolute.startswith(("http://", "https://")):
            continue
        if absolute in seen:
            continue
        seen.add(absolute)

        link_title = tag.get("title")
        text = normalize_title(tag.get_text()) or (str(link_title) if link_title else None)
        links.append(ExtractedLink(url=absolute, text=text))

    return links
