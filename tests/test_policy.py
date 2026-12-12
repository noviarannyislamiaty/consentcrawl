import pytest

from consentcrawl.policy import (Robots, combine_prefs, decide, parse_content_signal, parse_content_usage,
                                 parse_meta_robots)

T = "ConsentCrawl"


# --- AIPREF vocabulary: examples from draft-ietf-aipref-vocab ---------------
@pytest.mark.parametrize("value,expected", [
    ("train-ai=y, search=n", {"train-ai": "y", "search": "n"}),
    ('train-ai=y, train-ai, search=n, search="n"', {}),          # bare key and quoted value -> unknown
    ("train-ai;allow=n, train-ai=y", {"train-ai": "y"}),          # parameters ignored, last wins
    ('train-ai;has;parameters="?";', {}),
    ("Train-AI=n", {}),                                           # uppercase key: parse failure
    ("ai-use=n", {"ai-use": "n"}),
    ("", {}),
    ("ai-use=maybe", {}),
])
def test_content_usage_parsing(value, expected):
    assert parse_content_usage(value) == expected


def test_combine_most_restrictive():
    assert combine_prefs([{"ai-use": "y"}, {"ai-use": "n"}]) == {"ai-use": "n"}
    assert combine_prefs([{"ai-use": "n"}, {"ai-use": "y"}]) == {"ai-use": "n"}
    assert combine_prefs([{"ai-use": "y"}, {}]) == {"ai-use": "y"}
    assert combine_prefs([{}, {}]) == {}


def test_content_signal_and_meta():
    assert parse_content_signal("search=yes, ai-train=no, AI-Input = YES, bogus=1") == {
        "search": "yes", "ai-train": "no", "ai-input": "yes"}
    assert parse_meta_robots("NoIndex, noai") == {"noindex", "noai"}
    assert parse_meta_robots("googlebot: noindex") == {"noindex"}


# --- robots.txt, RFC 9309 ---------------------------------------------------
def test_groups_and_longest_match():
    r = Robots.parse("""
User-agent: *
Disallow: /

User-agent: consentcrawl
User-agent: otherbot
Disallow: /private/
Allow: /private/public-page
Disallow: /*.pdf$
""", T)
    assert r.allowed("https://x.example/docs/")                # our group, not '*'
    assert not r.allowed("https://x.example/private/secret")
    assert r.allowed("https://x.example/private/public-page")  # longer Allow wins
    assert not r.allowed("https://x.example/files/report.pdf")
    assert r.allowed("https://x.example/files/report.pdf?v=1")  # $ anchors the end
    assert r.allowed("https://x.example/robots.txt")


def test_star_group_and_tie_goes_to_allow():
    r = Robots.parse("User-agent: *\nDisallow: /page\nAllow: /page\n", T)
    assert r.allowed("https://x.example/page")
    r = Robots.parse("User-agent: *\nDisallow:\n", T)  # empty Disallow = allow all
    assert r.allowed("https://x.example/anything")


def test_missing_and_unreachable():
    assert Robots.missing(T).allowed("https://x.example/a")
    assert not Robots.unreachable(T).allowed("https://x.example/a")


def test_crawl_delay_sitemaps_signals():
    r = Robots.parse("User-agent: *\nCrawl-delay: 5\nContent-Signal: search=yes, ai-input=no\n"
                     "Sitemap: https://x.example/sitemap.xml\n", T)
    assert r.crawl_delay() == 5.0
    assert r.sitemaps == ["https://x.example/sitemap.xml"]
    assert r.content_signals() == {"search": "yes", "ai-input": "no"}


def test_content_usage_path_rules():
    # Example from draft-ietf-aipref-attach.
    r = Robots.parse("User-Agent: *\nAllow: /\nDisallow: /never/\nContent-Usage: train-ai=n\n"
                     "Content-Usage: /ai-ok/ train-ai=y\n", T)
    assert r.content_usage("https://x.example/ai-ok/test") == {"train-ai": "y"}
    assert r.content_usage("https://x.example/test") == {"train-ai": "n"}
    # identical paths combine most-restrictively
    r = Robots.parse("User-Agent: *\nContent-Usage: /a/ ai-use=y\nContent-Usage: /a/ ai-use=n\n", T)
    assert r.content_usage("https://x.example/a/b") == {"ai-use": "n"}


# --- the decision ------------------------------------------------------------
def robots(extra=""):
    return Robots.parse("User-agent: *\nDisallow: /private/\n" + extra, T)


def test_decide_default_and_require_explicit():
    c = decide("https://x.example/docs/", robots())
    assert c.ok and c.basis == "default"
    c = decide("https://x.example/docs/", robots(), require_explicit=True)
    assert not c.ok and "explicit" in c.reasons[0]


def test_decide_robots_disallow():
    c = decide("https://x.example/private/x", robots())
    assert not c.ok and "disallows" in c.reasons[0]


@pytest.mark.parametrize("extra,headers,meta,ok,basis", [
    ("Content-Signal: ai-input=yes\n", {}, set(), True, "explicit"),
    ("Content-Signal: ai-input=no\n", {}, set(), False, "refused"),
    ("Content-Signal: ai-train=no\n", {}, set(), True, "default"),     # training opt-out does not stop RAG
    ("Content-Usage: ai-use=y\n", {}, set(), True, "explicit"),
    ("Content-Usage: train-ai=n\n", {}, set(), True, "default"),
    ("Content-Signal: ai-input=yes\n", {"Content-Usage": "ai-use=n"}, set(), False, "refused"),  # no wins
    ("", {"X-Robots-Tag": "noai"}, set(), False, "refused"),
    ("", {}, {"noai"}, False, "refused"),
    ("", {}, {"noindex"}, False, "refused"),
    ("Content-Signal: ai-input=yes\n", {}, {"index", "follow"}, True, "explicit"),
])
def test_decide_matrix(extra, headers, meta, ok, basis):
    c = decide("https://x.example/docs/a", robots(extra), headers=headers, meta_robots=meta)
    assert c.ok is ok and c.basis == basis


def test_noindex_can_be_ignored_but_noai_cannot():
    assert decide("https://x.example/a", robots(), meta_robots={"noindex"}, honor_noindex=False).ok
    assert not decide("https://x.example/a", robots(), meta_robots={"noai"}, honor_noindex=False).ok
