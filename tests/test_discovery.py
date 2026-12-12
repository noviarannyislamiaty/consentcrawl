from consentcrawl.discovery import Scope, parse_llms_txt, parse_sitemap


def test_urlset():
    xml = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://d.example/docs/a/#x</loc><lastmod>2026-12-01</lastmod></url>
    <url><loc> https://d.example/docs/b/ </loc></url></urlset>"""
    pages, nested = parse_sitemap(xml)
    assert [(p.url, p.lastmod) for p in pages] == [("https://d.example/docs/a/", "2026-12-01"),
                                                    ("https://d.example/docs/b/", None)]
    assert nested == []


def test_sitemap_index_and_garbage():
    xml = """<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <sitemap><loc>https://d.example/s1.xml</loc></sitemap></sitemapindex>"""
    assert parse_sitemap(xml) == ([], ["https://d.example/s1.xml"])
    assert parse_sitemap("<html>not xml") == ([], [])


def test_llms_txt():
    text = "# Site\n\n- [Install](/docs/install/): how\n- [API](https://d.example/docs/api/)\n"
    assert parse_llms_txt(text, "https://d.example/llms.txt") == [
        ("Install", "https://d.example/docs/install/"), ("API", "https://d.example/docs/api/")]


def test_scope():
    s = Scope("https://d.example/docs/")
    assert s.contains("https://d.example/docs/x/")
    assert not s.contains("https://d.example/blog/")
    assert not s.contains("https://other.example/docs/")
    assert not s.contains("https://d.example/docs/logo.png")
    assert not s.contains("mailto:a@d.example")
    assert Scope("https://d.example/docs/intro").prefix == "/docs/"
