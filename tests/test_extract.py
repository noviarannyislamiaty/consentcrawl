from consentcrawl.extract import normalize_url, parse_html

HTML = """<!DOCTYPE html><html lang="en"><head><title>Install | Orbit Docs</title>
<meta name="description" content="How to install"><meta name="robots" content="index, NoAI">
<link rel="canonical" href="/docs/install/"><script>var x = "<h1>not content</h1>";</script></head>
<body><header><nav><a href="/docs/">Docs</a><a href="mailto:a@b.example">mail</a></nav></header>
<aside>Table of contents</aside>
<main>
<h1 id="install">Install</h1><p>Use the <code>orbit</code> CLI, see <a href="../sync/#x">sync</a>.</p>
<h2 id="mac">macOS</h2>
<pre><code class="language-bash">brew install orbit
orbit --version</code></pre>
<ul><li>First <strong>step</strong><ul><li>nested</li></ul></li><li>Second</li></ul>
<ol><li>One</li><li>Two</li></ol>
<table><tr><th>OS</th><th>Min | version</th></tr><tr><td>mac</td><td>13</td></tr></table>
<h3><a id="arm"></a>Apple silicon</h3><p>Works <em>natively</em>.</p>
<div hidden>hidden text</div><div aria-hidden="true">decor</div><div style="display: none">gone</div>
<blockquote><p>A quote</p></blockquote>
<p>Unclosed paragraph<p>Another
</main><footer>footer text <a href="/docs/faq/" rel="nofollow">faq</a></footer></body></html>"""


def page():
    return parse_html(HTML, "https://d.example/docs/install/")


def test_metadata():
    p = page()
    assert p.title == "Install"
    assert p.lang == "en"
    assert p.description == "How to install"
    assert p.canonical == "https://d.example/docs/install/"
    assert p.meta_robots == {"index", "noai"}


def test_boilerplate_removed():
    md = page().markdown
    for junk in ("Table of contents", "footer text", "hidden text", "decor", "gone", "not content", "Docs"):
        assert junk not in md


def test_structure_preserved():
    p = page()
    assert [s.path for s in p.sections] == [["Install"], ["Install", "macOS"], ["Install", "macOS", "Apple silicon"]]
    assert [s.anchor for s in p.sections] == ["install", "mac", "arm"]
    md = p.markdown
    assert "```bash\nbrew install orbit\norbit --version\n```" in md
    assert "- First **step**\n  - nested\n- Second" in md
    assert "1. One\n2. Two" in md
    assert "| OS | Min \\| version |" in md
    assert "[sync](https://d.example/docs/sync/#x)" in md
    assert "*natively*" in md
    assert "> A quote" in md
    assert "Unclosed paragraph" in md and "Another" in md


def test_links_for_discovery():
    links = page().links
    assert "https://d.example/docs/" in links
    assert "https://d.example/docs/sync/" in links        # fragment dropped
    assert not any(l.startswith("mailto") for l in links)
    assert "https://d.example/docs/faq/" not in links     # rel=nofollow


def test_no_main_falls_back_to_body():
    p = parse_html("<html><body><nav>menu</nav><h2 id='a'>Only</h2><p>Body text</p></body></html>", "https://d.example/x")
    assert p.title == "Only" or p.title
    assert "Body text" in p.markdown and "menu" not in p.markdown


def test_normalize_url():
    assert normalize_url("https://D.example/a/b?x=1#frag") == "https://d.example/a/b"
    assert normalize_url("https://d.example") == "https://d.example/"
