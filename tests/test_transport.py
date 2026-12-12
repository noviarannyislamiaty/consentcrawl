from consentcrawl.demo import FIXTURES, HOST
from consentcrawl.transport import DirectoryTransport, SiteFolder


def test_directory_transport_etag_and_headers():
    t = DirectoryTransport({HOST: FIXTURES / "orbit_v1"})
    r = t.get(f"{HOST}/docs/partners/")
    assert r.status_code == 200 and r.headers["Content-Usage"] == "ai-use=n"
    again = t.get(f"{HOST}/docs/partners/", headers={"If-None-Match": r.headers["ETag"]})
    assert again.status_code == 304 and again.text == ""
    assert t.get(f"{HOST}/nope/").status_code == 404


def test_no_path_traversal_or_header_file():
    site = SiteFolder(FIXTURES / "orbit_v1")
    assert site.resolve("/../../pyproject.toml") is None
    assert site.respond("/_headers.json")[0] == 404


def test_host_rewrite():
    site = SiteFolder(FIXTURES / "orbit_v1", {HOST: "http://127.0.0.1:9"})
    status, _, body = site.respond("/sitemap.xml")
    assert status == 200 and b"http://127.0.0.1:9/docs/" in body and HOST.encode() not in body
