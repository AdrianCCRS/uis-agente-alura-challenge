from uis_catalog.normalizer import domain_of, normalize_url, resource_id


def test_normalize_url_lowercases_scheme_and_host():
    assert normalize_url("HTTPS://UIS.EDU.CO/Reglamentos/") == "https://uis.edu.co/Reglamentos"


def test_normalize_url_strips_default_port():
    assert normalize_url("https://uis.edu.co:443/reglamentos") == "https://uis.edu.co/reglamentos"


def test_normalize_url_strips_fragment():
    assert normalize_url("https://uis.edu.co/reglamentos#seccion-2") == "https://uis.edu.co/reglamentos"


def test_normalize_url_strips_trailing_slash_except_root():
    assert normalize_url("https://uis.edu.co/reglamentos/") == "https://uis.edu.co/reglamentos"
    assert normalize_url("https://uis.edu.co/") == "https://uis.edu.co/"


def test_normalize_url_removes_tracking_params_and_sorts_rest():
    a = normalize_url("https://uis.edu.co/x?b=2&a=1&utm_source=facebook")
    b = normalize_url("https://uis.edu.co/x?a=1&b=2")
    assert a == b == "https://uis.edu.co/x?a=1&b=2"


def test_normalize_url_equivalent_urls_produce_same_id():
    a = normalize_url("https://UIS.edu.co/reglamentos/?utm_campaign=x")
    b = normalize_url("https://uis.edu.co/reglamentos?utm_campaign=y")
    assert resource_id(a) == resource_id(b)


def test_domain_of():
    assert domain_of("https://documentos.uis.edu.co/foo.pdf") == "documentos.uis.edu.co"
