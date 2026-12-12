"""Turn an HTML page into clean, heading-aware Markdown sections.

Standard library only (``html.parser``). The page is built into a small tree,
the main content is chosen (``<main>``, then ``<article>``, then
``[role=main]``, then ``<body>``), and boilerplate is dropped: navigation,
headers, footers, sidebars, scripts, forms, hidden and ``aria-hidden``
elements. Code blocks keep their language, tables become Markdown tables, and
every heading keeps its ``id`` so a chunk can cite ``page#anchor``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr"}
DROP = {"script", "style", "noscript", "template", "nav", "header", "footer", "aside",
        "form", "button", "svg", "iframe", "select", "dialog"}
BLOCK = {"p", "div", "section", "article", "main", "ul", "ol", "li", "pre", "table",
         "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "dl", "dt", "dd", "figure",
         "figcaption", "details", "summary", "hr"}
HEADINGS = {f"h{i}": i for i in range(1, 7)}


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list = field(default_factory=list)   # Node or str
    parent: "Node | None" = None

    def text(self) -> str:
        out = []
        for c in self.children:
            out.append(c if isinstance(c, str) else c.text())
        return "".join(out)

    def find(self, pred) -> "Node | None":
        for c in self.children:
            if isinstance(c, Node):
                if pred(c):
                    return c
                hit = c.find(pred)
                if hit is not None:
                    return hit
        return None

    def find_all(self, pred) -> list["Node"]:
        out = []
        for c in self.children:
            if isinstance(c, Node):
                if pred(c):
                    out.append(c)
                out.extend(c.find_all(pred))
        return out


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs}, parent=self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, {k: (v or "") for k, v in attrs}, parent=self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.cur = node.parent  # tolerant of unclosed tags (<p>, <li>)

    def handle_data(self, data):
        self.cur.children.append(data)


@dataclass
class Section:
    level: int
    title: str
    anchor: str | None
    path: list[str]
    markdown: str


@dataclass
class Page:
    url: str
    title: str
    lang: str | None
    description: str | None
    canonical: str | None
    meta_robots: set[str]
    links: list[str]
    sections: list[Section]

    @property
    def markdown(self) -> str:
        parts = []
        for s in self.sections:
            if s.title:
                parts.append("#" * max(1, s.level) + " " + s.title)
            if s.markdown:
                parts.append(s.markdown)
        return "\n\n".join(parts)


def _ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _hidden(n: Node) -> bool:
    a = n.attrs
    return ("hidden" in a or a.get("aria-hidden") == "true" or a.get("role") in ("navigation", "banner", "contentinfo")
            or "display:none" in a.get("style", "").replace(" ", ""))


class _Renderer:
    """Walks the main-content tree and emits (kind, payload) blocks."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.blocks: list[tuple] = []   # ("heading", level, text, id) | ("text", md)

    def inline(self, node: Node) -> str:
        out = []
        for c in node.children:
            if isinstance(c, str):
                out.append(c)
                continue
            if c.tag in DROP or _hidden(c):
                continue
            if c.tag == "br":
                out.append("\n")
            elif c.tag == "code":
                t = c.text().strip()
                out.append(f"`{t}`" if t else "")
            elif c.tag in ("strong", "b"):
                t = _ws(self.inline(c))
                out.append(f"**{t}**" if t else "")
            elif c.tag in ("em", "i"):
                t = _ws(self.inline(c))
                out.append(f"*{t}*" if t else "")
            elif c.tag == "a":
                t = _ws(self.inline(c))
                href = c.attrs.get("href", "")
                if t and href and not href.startswith(("javascript:", "#")):
                    out.append(f"[{t}]({urljoin(self.base, href)})")
                else:
                    out.append(t)
            elif c.tag == "img":
                alt = c.attrs.get("alt", "").strip()
                out.append(f"[image: {alt}]" if alt else "")
            else:
                out.append(self.inline(c))
        return "".join(out)

    def emit_text(self, md: str) -> None:
        md = md.strip()
        if md:
            self.blocks.append(("text", md))

    def walk(self, node: Node, list_depth: int = 0) -> None:
        buf: list[str] = []

        def flush():
            text = _ws("".join(buf))
            buf.clear()
            self.emit_text(text)

        for c in node.children:
            if isinstance(c, str):
                buf.append(c)
                continue
            if c.tag in DROP or _hidden(c):
                continue
            if c.tag not in BLOCK and c.tag not in ("table",):
                buf.append(self.inline(Node("span", children=[c])))
                continue
            flush()
            tag = c.tag
            if tag in HEADINGS:
                title = _ws(self.inline(c))
                anchor = c.attrs.get("id") or (c.find(lambda n: "id" in n.attrs).attrs["id"]
                                               if c.find(lambda n: "id" in n.attrs) else None)
                if title:
                    self.blocks.append(("heading", HEADINGS[tag], title, anchor))
            elif tag == "pre":
                code = c.find(lambda n: n.tag == "code")
                cls = (code.attrs.get("class", "") if code else "") + " " + c.attrs.get("class", "")
                m = re.search(r"(?:language|lang)-([\w+-]+)", cls)
                body = (code or c).text().strip("\n")
                self.blocks.append(("text", f"```{m.group(1) if m else ''}\n{body}\n```"))
            elif tag in ("ul", "ol"):
                self.emit_text(self.render_list(c, list_depth))
            elif tag == "table":
                self.emit_text(self.render_table(c))
            elif tag == "blockquote":
                inner = _Renderer(self.base)
                inner.walk(c)
                text = "\n\n".join(b[1] if b[0] == "text" else b[2] for b in inner.blocks)
                self.emit_text("\n".join("> " + line for line in text.splitlines()))
            elif tag == "hr":
                continue
            else:
                self.walk(c, list_depth)
        flush()

    def render_list(self, node: Node, depth: int) -> str:
        lines = []
        n = 0
        for li in node.children:
            if not isinstance(li, Node) or li.tag != "li":
                continue
            n += 1
            bullet = f"{n}." if node.tag == "ol" else "-"
            own, nested = [], []
            for c in li.children:
                if isinstance(c, Node) and c.tag in ("ul", "ol"):
                    nested.append(self.render_list(c, depth + 1))
                elif isinstance(c, Node) and c.tag == "pre":
                    nested.append("    " * (depth + 1) + "`" + _ws(c.text()) + "`")
                else:
                    own.append(c if isinstance(c, str) else self.inline(Node("span", children=[c])))
            lines.append("  " * depth + f"{bullet} {_ws(''.join(own))}")
            lines.extend(nested)
        return "\n".join(lines)

    def render_table(self, node: Node) -> str:
        rows = []
        for tr in node.find_all(lambda n: n.tag == "tr"):
            cells = [_ws(self.inline(td)).replace("|", "\\|") for td in tr.children
                     if isinstance(td, Node) and td.tag in ("td", "th")]
            if cells:
                rows.append(cells)
        if not rows:
            return ""
        width = max(map(len, rows))
        rows = [r + [""] * (width - len(r)) for r in rows]
        out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
        out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        return "\n".join(out)


def _main_region(root: Node) -> Node:
    for pred in (lambda n: n.tag == "main", lambda n: n.tag == "article",
                 lambda n: n.attrs.get("role") == "main", lambda n: n.tag == "body"):
        hit = root.find(pred)
        if hit is not None:
            return hit
    return root


def normalize_url(url: str) -> str:
    """Drop the fragment and query; keep the path exactly (docs URLs are stable)."""
    url, _ = urldefrag(url)
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc.lower()}{p.path or '/'}"


def parse_html(html: str, url: str) -> Page:
    tb = _TreeBuilder()
    tb.feed(html)
    tb.close()
    root = tb.root

    def meta(name: str) -> str | None:
        node = root.find(lambda n: n.tag == "meta" and n.attrs.get("name", "").lower() == name)
        return node.attrs.get("content") if node else None

    title_node = root.find(lambda n: n.tag == "title")
    html_node = root.find(lambda n: n.tag == "html")
    canon_node = root.find(lambda n: n.tag == "link" and "canonical" in n.attrs.get("rel", "").lower().split())
    base_node = root.find(lambda n: n.tag == "base" and n.attrs.get("href"))
    base = urljoin(url, base_node.attrs["href"]) if base_node else url

    links = []
    for a in root.find_all(lambda n: n.tag == "a" and n.attrs.get("href")):
        href = a.attrs["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:")) or "nofollow" in a.attrs.get("rel", "").lower():
            continue
        links.append(normalize_url(urljoin(base, href)))

    main = _main_region(root)
    r = _Renderer(base)
    r.walk(main)

    page_title = _ws(title_node.text()) if title_node else ""
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    cur = Section(0, "", None, [], "")
    parts: list[str] = []

    def close():
        cur.markdown = "\n\n".join(parts).strip()
        if cur.markdown or cur.title:
            sections.append(cur)

    for block in r.blocks:
        if block[0] == "heading":
            close()
            parts = []
            _, level, text, anchor = block
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
            cur = Section(level, text, anchor, [t for _, t in stack], "")
        else:
            parts.append(block[1])
    close()

    h1 = next((s.title for s in sections if s.level == 1), None)
    return Page(
        url=url,
        title=h1 or page_title.split(" | ")[0].split(" — ")[0] or url,
        lang=(html_node.attrs.get("lang") if html_node else None) or None,
        description=meta("description"),
        canonical=normalize_url(urljoin(url, canon_node.attrs["href"])) if canon_node and canon_node.attrs.get("href") else None,
        meta_robots={t.strip().lower() for v in [meta("robots") or "", meta("consentcrawl") or ""]
                     for t in v.split(",") if t.strip()},
        links=list(dict.fromkeys(links)),
        sections=sections,
    )
