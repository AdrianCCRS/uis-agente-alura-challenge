from pathlib import Path

from langchain_core.documents import Document

from uis_agent.ingest import (
    CatalogDocument,
    IngestError,
    build_page_documents,
    chunk_documents,
    clean_text,
    extract_pdf_pages,
)
from uis_agent.settings import AgentSettings

FIXTURES = Path(__file__).parent / "fixtures" / "pdfs"


def test_clean_text_normaliza_espacios_y_saltos():
    sucio = "Hola   mundo\t\t\n\n\n\nSegundo parrafo"
    assert clean_text(sucio) == "Hola mundo\n\nSegundo parrafo"


def test_extract_pdf_pages_texto_nativo():
    pages = extract_pdf_pages(FIXTURES / "nativo.pdf")
    assert len(pages) == 1
    assert pages[0].origin == "nativo"
    assert "CONSTANCIA" in pages[0].text


def test_extract_pdf_pages_pdf_cifrado_con_password_vacio():
    pages = extract_pdf_pages(FIXTURES / "cifrado.pdf")
    assert len(pages) == 5
    assert all(p.origin == "nativo" for p in pages)
    assert "ACUERDO" in pages[0].text


def test_extract_pdf_pages_hace_ocr_cuando_no_hay_texto_nativo():
    pages = extract_pdf_pages(FIXTURES / "escaneado.pdf")
    assert len(pages) == 3
    assert all(p.origin == "ocr" for p in pages)
    assert any("ACUERDO" in p.text.upper() for p in pages)


def test_extract_pdf_pages_archivo_inexistente_lanza_ingest_error():
    try:
        extract_pdf_pages(FIXTURES / "no-existe.pdf")
        raise AssertionError("Se esperaba IngestError")
    except IngestError:
        pass


def test_build_page_documents_adjunta_metadata_del_catalogo():
    settings = AgentSettings()
    catalog_doc = CatalogDocument(
        resource_id="abc123",
        path=FIXTURES / "nativo.pdf",
        metadata={"titulo": "Constancia de prueba", "categoria": "acuerdo", "anio": 2025},
    )
    docs = list(build_page_documents(catalog_doc, settings))
    assert len(docs) == 1
    assert docs[0].metadata["titulo"] == "Constancia de prueba"
    assert docs[0].metadata["pagina"] == 1
    assert docs[0].metadata["texto_origen"] == "nativo"


def test_chunk_documents_respeta_chunk_size():
    settings = AgentSettings(chunk_size=200, chunk_overlap=20)
    long_text = "Lorem ipsum dolor sit amet. " * 50
    page_doc = Document(page_content=long_text, metadata={"pagina": 1})
    chunks = chunk_documents([page_doc], settings)
    assert len(chunks) > 1
    assert all(len(c.page_content) <= 200 + 20 for c in chunks)
    assert all(c.metadata["pagina"] == 1 for c in chunks)
