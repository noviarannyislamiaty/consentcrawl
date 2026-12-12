from consentcrawl.chunk import chunk_page, estimate_tokens, split_text
from consentcrawl.extract import parse_html

URL = "https://d.example/docs/a/"


def html(body):
    return f"<html><head><title>T</title></head><body><main>{body}</main></body></html>"


def test_ids_stable_when_text_changes():
    a = chunk_page(parse_html(html("<h1 id='t'>Guide</h1><p>v1</p><h2 id='s'>Setup</h2><p>old</p>"), URL), URL)
    b = chunk_page(parse_html(html("<h1 id='t'>Guide</h1><p>v1</p><h2 id='s'>Setup</h2><p>new</p>"), URL), URL)
    assert [c.id for c in a] == [c.id for c in b]
    assert a[0].content_hash == b[0].content_hash
    assert a[1].content_hash != b[1].content_hash


def test_breadcrumb_and_citation():
    cs = chunk_page(parse_html(html("<h1 id='t'>Guide</h1><p>x</p><h2 id='s'>Setup</h2><p>y</p>"), URL), URL)
    assert cs[1].breadcrumb == ["Guide", "Setup"]
    assert cs[1].cite_url == URL + "#s"
    assert cs[1].page_content.startswith("Guide > Setup\n\n")
    assert [c.metadata["position"] for c in cs] == [0, 1]


def test_page_title_prefixed_without_h1():
    cs = chunk_page(parse_html(html("<h2 id='s'>Setup</h2><p>y</p>"), URL), URL)
    assert cs[0].breadcrumb[-1] == "Setup"


def test_duplicate_headings_get_unique_ids():
    cs = chunk_page(parse_html(html("<h2>Notes</h2><p>a</p><h2>Notes</h2><p>b</p>"), URL), URL)
    assert len({c.id for c in cs}) == 2


def test_split_never_breaks_code_fences():
    code = "```python\n" + "\n\n".join(f"x{i} = {i}" for i in range(50)) + "\n```"
    text = "Intro paragraph.\n\n" + code + "\n\n" + "Tail. " * 300
    parts = split_text(text, max_chars=400)
    assert len(parts) >= 2
    for p in parts:
        assert p.count("```") % 2 == 0


def test_long_section_split_into_parts():
    body = "<h2 id='s'>Long</h2>" + "".join(f"<p>{'word ' * 80}{i}</p>" for i in range(10))
    cs = chunk_page(parse_html(html(body), URL), URL, max_chars=800)
    assert len(cs) > 1 and [c.part for c in cs] == list(range(len(cs)))
    assert estimate_tokens("abcd" * 10) == 10


def test_record_roundtrip():
    from consentcrawl.chunk import Chunk
    c = chunk_page(parse_html(html("<h1 id='t'>Guide</h1><p>hello</p>"), URL), URL, {"lang": "en"})[0]
    back = Chunk.from_record(c.to_record())
    assert back.as_dict() == c.as_dict()
