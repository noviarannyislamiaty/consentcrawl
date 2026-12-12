"""Who said we may use this page, and for what?

ConsentCrawl builds knowledge for retrieval-augmented generation (RAG). That
use is "AI input" (Cloudflare Content Signals) or "AI use" (IETF AIPREF), not
model training and not search. Before a page enters the knowledge base, five
signals are read and combined:

1. ``robots.txt`` Allow/Disallow, matched as RFC 9309 says (our product token
   group, else ``*``; longest match wins; a tie goes to Allow).
2. ``Content-Signal:`` lines in the matching robots.txt group
   (Cloudflare Content Signals Policy, Sept 2025): ``ai-input=yes|no``.
3. ``Content-Usage:`` rules in robots.txt, optionally path-scoped
   (IETF draft-ietf-aipref-attach), with the AIPREF vocabulary
   (draft-ietf-aipref-vocab): ``ai-use=y|n`` and ``train-ai=y|n``.
4. The ``Content-Usage`` HTTP response header (same vocabulary).
5. Page-level opt-outs: ``<meta name="robots" content="noai">`` and the
   ``X-Robots-Tag`` header (``noai``, and ``noindex``/``none`` by default).

Combination follows the AIPREF rule: any "no" wins, otherwise any "yes" makes
consent explicit, otherwise consent is *unknown*. Unknown is allowed by
default (as the open web has always been crawled for retrieval) but recorded,
and ``require_explicit=True`` turns it into a refusal.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

PURPOSE_SIGNAL = "ai-input"   # Cloudflare Content-Signal key for RAG/grounding
PURPOSE_AIPREF = "ai-use"     # IETF AIPREF key for using content with AI (not training)

ALLOWED, DENIED = "allowed", "denied"
EXPLICIT, DEFAULT = "explicit", "default"

_KEY = re.compile(r"^[a-z*][a-z0-9_\-.*]*$")


# ---------------------------------------------------------------- vocabularies
def parse_content_usage(value: str) -> dict[str, str]:
    """Parse an AIPREF preference string such as ``train-ai=n, ai-use=y``.

    A simplified Structured Fields Dictionary parser that keeps the draft's
    edge cases: values must be the bare tokens ``y`` or ``n`` (anything else,
    including a quoted string or a bare key, means unknown and is dropped);
    parameters after ``;`` are ignored; the last duplicate wins; a key that is
    not lowercase makes the whole field unparseable, so every preference is
    unknown.
    """
    prefs: dict[str, str] = {}
    if not value or not value.strip():
        return prefs
    for member in _split_members(value):
        member = member.strip()
        if not member:
            continue
        body = member.split(";", 1)[0].strip()
        key, sep, val = body.partition("=")
        key, val = key.strip(), val.strip()
        if not _KEY.match(key):
            return {}  # parse failure: every preference unknown
        if sep and val in ("y", "n"):
            prefs[key] = val
        else:
            prefs.pop(key, None)  # last one wins, and this one is unknown
    return prefs


def _split_members(value: str) -> list[str]:
    out, buf, quoted = [], [], False
    for ch in value:
        if ch == '"':
            quoted = not quoted
        if ch == "," and not quoted:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return out


def parse_content_signal(value: str) -> dict[str, str]:
    """Parse ``search=yes, ai-train=no`` into ``{"search": "yes", ...}``."""
    out: dict[str, str] = {}
    for part in value.split(","):
        key, _, val = part.strip().partition("=")
        key, val = key.strip().lower(), val.strip().lower()
        if key and val in ("yes", "no"):
            out[key] = val
    return out


def parse_meta_robots(value: str) -> set[str]:
    """``"noindex, noai"`` -> ``{"noindex", "noai"}``; a ``bot: rule`` prefix is dropped."""
    out = set()
    for part in value.split(","):
        part = part.strip().lower()
        if ":" in part:  # X-Robots-Tag "googlebot: noindex" form
            part = part.split(":", 1)[1].strip()
        if part:
            out.add(part)
    return out


# -------------------------------------------------------------------- robots
@dataclass
class Rule:
    allow: bool
    pattern: str

    def match_len(self, path: str) -> int:
        """Length of the pattern if it matches ``path``, else -1."""
        return len(self.pattern) if _pattern_match(self.pattern, path) else -1


@dataclass
class UsageRule:
    pattern: str | None   # None = applies to every path
    prefs: dict[str, str]

    def match_len(self, path: str) -> int:
        if self.pattern is None:
            return 0
        return len(self.pattern) if _pattern_match(self.pattern, path) else -1


@dataclass
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)
    usage: list[UsageRule] = field(default_factory=list)
    signals: dict[str, str] = field(default_factory=dict)
    crawl_delay: float | None = None


def _pattern_match(pattern: str, path: str) -> bool:
    if not pattern:
        return False
    anchored = pattern.endswith("$")
    core = pattern[:-1] if anchored else pattern
    regex = ".*".join(re.escape(piece) for piece in core.split("*"))
    return re.match(regex + ("$" if anchored else ""), path) is not None


def _norm_path(url_or_path: str) -> str:
    parts = urlsplit(url_or_path)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return unquote(path)


@dataclass
class Robots:
    """A parsed robots.txt, seen through the eyes of one product token."""

    groups: list[Group]
    sitemaps: list[str]
    token: str
    status: str = "ok"   # ok | missing | unreachable

    @classmethod
    def parse(cls, text: str, token: str) -> "Robots":
        groups: list[Group] = []
        sitemaps: list[str] = []
        current: Group | None = None
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, _, value = line.partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if current is None or not last_was_agent:
                    current = Group()
                    groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if key == "sitemap":
                sitemaps.append(value)
                continue
            if current is None:
                continue  # rules before any user-agent line are ignored (RFC 9309)
            if key in ("allow", "disallow"):
                if value:  # an empty Disallow means "allow everything"
                    current.rules.append(Rule(key == "allow", value))
            elif key == "content-signal":
                current.signals.update(parse_content_signal(value))
            elif key == "content-usage":
                pattern, prefs = None, value
                first = value.split(None, 1)
                if first and first[0].startswith("/"):
                    pattern = first[0]
                    prefs = first[1] if len(first) > 1 else ""
                current.usage.append(UsageRule(pattern, parse_content_usage(prefs)))
            elif key == "crawl-delay":
                try:
                    current.crawl_delay = float(value)
                except ValueError:
                    pass
        return cls(groups, sitemaps, token)

    @classmethod
    def missing(cls, token: str) -> "Robots":
        return cls([], [], token, status="missing")

    @classmethod
    def unreachable(cls, token: str) -> "Robots":
        return cls([Group(["*"], [Rule(False, "/")])], [], token, status="unreachable")

    def _groups(self) -> list[Group]:
        mine = [g for g in self.groups if self.token.lower() in g.agents]
        return mine or [g for g in self.groups if "*" in g.agents]

    def allowed(self, url: str) -> bool:
        path = _norm_path(url)
        if path == "/robots.txt":
            return True
        best_len, best_allow = -1, True
        for g in self._groups():
            for r in g.rules:
                n = r.match_len(path)
                if n > best_len or (n == best_len and r.allow):
                    best_len, best_allow = n, r.allow
        return best_allow if best_len >= 0 else True

    def crawl_delay(self) -> float | None:
        delays = [g.crawl_delay for g in self._groups() if g.crawl_delay is not None]
        return max(delays) if delays else None

    def content_signals(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for g in self._groups():
            for k, v in g.signals.items():
                out[k] = "no" if "no" in (v, out.get(k)) else v
        return out

    def content_usage(self, url: str) -> dict[str, str]:
        """AIPREF preferences for ``url``: longest matching rule; ties combined most-restrictively."""
        path = _norm_path(url)
        best, chosen = -1, []
        for g in self._groups():
            for r in g.usage:
                n = r.match_len(path)
                if n > best:
                    best, chosen = n, [r.prefs]
                elif n == best and n >= 0:
                    chosen.append(r.prefs)
        return combine_prefs(chosen)


def combine_prefs(statements: list[dict[str, str]]) -> dict[str, str]:
    """AIPREF combination: any ``n`` wins, else any ``y``, else unknown (absent)."""
    out: dict[str, str] = {}
    for prefs in statements:
        for k, v in prefs.items():
            if v == "n":
                out[k] = "n"
            elif out.get(k) != "n":
                out[k] = "y"
    return out


# ------------------------------------------------------------------ decision
@dataclass
class Consent:
    decision: str                      # allowed | denied
    basis: str                         # explicit | default | refused
    reasons: list[str]
    signals: dict[str, str]

    @property
    def ok(self) -> bool:
        return self.decision == ALLOWED

    def to_dict(self) -> dict:
        return {"decision": self.decision, "basis": self.basis,
                "reasons": list(self.reasons), "signals": dict(self.signals)}


def decide(url: str, robots: Robots, *, headers: dict[str, str] | None = None,
           meta_robots: set[str] | None = None, require_explicit: bool = False,
           honor_noindex: bool = True) -> Consent:
    """Combine every signal that applies to ``url`` for the RAG purpose."""
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    signals: dict[str, str] = {}
    no: list[str] = []
    yes: list[str] = []

    if not robots.allowed(url):
        reason = "robots.txt unreachable, so nothing is fetched" if robots.status == "unreachable" \
            else "robots.txt disallows this path"
        return Consent(DENIED, "refused", [reason], {"robots": "disallow"})
    signals["robots"] = "allow" if robots.status == "ok" else robots.status

    cs = robots.content_signals()
    if PURPOSE_SIGNAL in cs:
        signals["content-signal"] = f"{PURPOSE_SIGNAL}={cs[PURPOSE_SIGNAL]}"
        (no if cs[PURPOSE_SIGNAL] == "no" else yes).append(f"robots.txt Content-Signal {PURPOSE_SIGNAL}={cs[PURPOSE_SIGNAL]}")

    statements = []
    cu_robots = robots.content_usage(url)
    if PURPOSE_AIPREF in cu_robots:
        statements.append(("robots.txt Content-Usage", cu_robots[PURPOSE_AIPREF]))
    if "content-usage" in headers:
        cu_header = parse_content_usage(headers["content-usage"])
        if PURPOSE_AIPREF in cu_header:
            statements.append(("Content-Usage header", cu_header[PURPOSE_AIPREF]))
    for where, val in statements:
        signals.setdefault("content-usage", "")
        signals["content-usage"] = (signals["content-usage"] + f" {where}: {PURPOSE_AIPREF}={val}").strip()
        (no if val == "n" else yes).append(f"{where} {PURPOSE_AIPREF}={val}")

    page_flags = set(meta_robots or set())
    if "x-robots-tag" in headers:
        page_flags |= parse_meta_robots(headers["x-robots-tag"])
    if page_flags:
        signals["page"] = ",".join(sorted(page_flags))
    if "noai" in page_flags:
        no.append("page opts out with noai")
    if honor_noindex and page_flags & {"noindex", "none"}:
        no.append("page asks not to be indexed (noindex)")

    if no:
        return Consent(DENIED, "refused", no, signals)
    if yes:
        return Consent(ALLOWED, EXPLICIT, yes, signals)
    if require_explicit:
        return Consent(DENIED, "refused", ["no explicit AI-input consent and --require-explicit is on"], signals)
    return Consent(ALLOWED, DEFAULT, ["no AI-use preference stated; allowed by default"], signals)
