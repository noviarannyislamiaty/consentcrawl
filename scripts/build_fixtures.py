"""Regenerate the two fictional demo sites in consentcrawl/fixtures/.

"Orbit Notes" is an invented note-taking app on the reserved ``.example``
domain. Version 1 is the site on the first crawl; version 2 is the same site a
week later, with edits, a new page, a deleted page and a new AI-use opt-out.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "consentcrawl" / "fixtures"
HOST = "https://docs.orbitnotes.example"

LAYOUT = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title} | Orbit Notes Docs</title>
<meta name="description" content="{desc}">{extra_head}
<link rel="canonical" href="{path}">
<script>window.analytics = {{track: function() {{}}}};</script>
<style>body {{ font-family: sans-serif; }}</style>
</head>
<body>
<header class="site-header"><a href="/">Orbit Notes</a>
<nav aria-label="Main"><a href="/docs/">Docs</a> <a href="/docs/install/">Install</a> <a href="/docs/sync/">Sync</a>
<a href="/docs/api/authentication/">API</a> <a href="/blog/">Blog</a> <a href="/private/admin/">Admin</a></nav></header>
<aside class="sidebar"><p>On this page</p><ul>{toc}</ul></aside>
<main>
{body}
</main>
<div class="cookie-banner" aria-hidden="true">We use cookies. <button>OK</button></div>
<footer>Orbit Notes is a fictional product used for testing. <a href="/docs/faq/">FAQ</a> <a href="/docs/changelog/">Changelog</a></footer>
</body>
</html>
"""


def page(title, desc, body, path, extra_head=""):
    import re
    toc = "".join(f'<li><a href="#{a}">{t}</a></li>' for a, t in re.findall(r'<h2 id="([^"]+)">([^<]+)</h2>', body))
    return LAYOUT.format(title=title, desc=desc, body=body.strip(), path=path, toc=toc, extra_head=extra_head)


COMMON = {
    "/docs/": ("Orbit Notes documentation", "Start here: what Orbit Notes is and where to find things.", """
<h1 id="overview">Orbit Notes documentation</h1>
<p>Orbit Notes is a local-first note-taking app. Notes live on your device as Markdown files and sync between devices when you are online.</p>
<h2 id="where-to-start">Where to start</h2>
<ul><li><a href="/docs/install/">Install Orbit Notes</a> on macOS, Windows or Linux.</li>
<li>Learn how <a href="/docs/sync/">sync and offline mode</a> work.</li>
<li>Build integrations with the <a href="/docs/api/notes/">Notes API</a>.</li></ul>
<h2 id="support">Getting help</h2>
<p>Read the <a href="/docs/faq/">FAQ</a> or check the <a href="/docs/changelog/">changelog</a> for recent fixes. Partners can read the <a href="/docs/internal-roadmap/">draft roadmap</a>.</p>
"""),
    "/docs/sync/": ("Sync and offline mode", "How Orbit Notes syncs and resolves conflicts.", """
<h1 id="sync">Sync and offline mode</h1>
<p>Every change is written to disk first and synced in the background. You can keep writing without a connection.</p>
<h2 id="how-sync-works">How sync works</h2>
<p>Orbit Notes keeps a change log per device. When a device comes online it sends the changes it made since the last successful sync and receives the changes made elsewhere.</p>
<h2 id="conflicts">Conflicts</h2>
<p>If the same paragraph changed on two devices, Orbit Notes keeps both versions and marks the note with a <strong>conflict</strong> badge. Open the note and pick the version to keep.</p>
<blockquote><p>Conflicts are rare: sync works paragraph by paragraph, not file by file.</p></blockquote>
<h2 id="offline">Offline mode</h2>
<p>Offline mode has no time limit. Changes wait in the local log until the device reconnects.</p>
"""),
    "/docs/api/authentication/": ("API authentication", "Create and use personal access tokens.", """
<h1 id="authentication">API authentication</h1>
<p>The Orbit Notes API uses personal access tokens. Send the token in the <code>Authorization</code> header.</p>
<h2 id="create-token">Create a token</h2>
<ol><li>Open <strong>Settings</strong> and choose <strong>Developer</strong>.</li><li>Select <strong>New token</strong> and give it a name.</li><li>Copy the token. It is shown once.</li></ol>
<h2 id="use-token">Use the token</h2>
<pre><code class="language-bash">curl https://api.orbitnotes.example/v1/notes \\
  -H "Authorization: Bearer $ORBIT_TOKEN"</code></pre>
<h2 id="scopes">Scopes</h2>
<table><tr><th>Scope</th><th>Allows</th></tr><tr><td><code>notes:read</code></td><td>Read notes and folders</td></tr><tr><td><code>notes:write</code></td><td>Create, edit and delete notes</td></tr></table>
"""),
    "/docs/faq/": ("Frequently asked questions", "Short answers to common questions.", """
<h1 id="faq">Frequently asked questions</h1>
<h2 id="price">Is Orbit Notes free?</h2>
<p>The app is free for personal use. Teams pay per member per month.</p>
<h2 id="export">Can I export my notes?</h2>
<p>Yes. Your notes are already plain Markdown files. Use <strong>File &gt; Export</strong> to save a ZIP archive.</p>
<h2 id="encryption">Are my notes encrypted?</h2>
<p>Notes are encrypted in transit and at rest on our sync servers. End-to-end encryption is available on the Team plan.</p>
"""),
    "/docs/partners/": ("Partner program", "Information for integration partners.", """
<h1 id="partners">Partner program</h1>
<p>Partners can list integrations in the Orbit Notes gallery. Contact the partnerships team to apply.</p>
"""),
    "/docs/internal-roadmap/": ("Internal roadmap", "Draft roadmap, not for reuse.", """
<h1 id="roadmap">Internal roadmap</h1>
<p>Draft plans for next year. This page opts out of AI use with a noai meta tag.</p>
"""),
    "/blog/": ("Blog", "News.", """<h1 id="blog">Blog</h1><p>Outside the crawl scope of /docs/.</p>"""),
    "/private/admin/": ("Admin", "Private.", """<h1 id="admin">Admin</h1><p>Disallowed by robots.txt.</p>"""),
}

V1 = {
    "/docs/install/": ("Install Orbit Notes", "Install Orbit Notes on macOS, Windows and Linux.", """
<h1 id="install">Install Orbit Notes</h1>
<p>The current release is <strong>version 3.2</strong>. It needs about 200 MB of disk space.</p>
<h2 id="macos">macOS</h2>
<p>Requires macOS 13 or later.</p>
<pre><code class="language-bash">brew install --cask orbit-notes</code></pre>
<h2 id="windows">Windows</h2>
<p>Download the installer from the website and run it. Windows 10 and 11 are supported.</p>
<h2 id="linux">Linux</h2>
<pre><code class="language-bash">flatpak install flathub example.OrbitNotes</code></pre>
"""),
    "/docs/api/notes/": ("Notes API", "List, create and update notes over HTTP.", """
<h1 id="notes-api">Notes API</h1>
<p>All endpoints live under <code>https://api.orbitnotes.example/v1</code> and return JSON.</p>
<h2 id="list-notes">List notes</h2>
<p><code>GET /notes</code> returns up to 50 notes per page, newest first. Pass <code>cursor</code> to get the next page.</p>
<h2 id="create-note">Create a note</h2>
<pre><code class="language-json">POST /notes
{"title": "Groceries", "body": "- milk\\n- coffee", "folder": "home"}</code></pre>
<h2 id="rate-limits">Rate limits</h2>
<p>Each token may make 60 requests per minute. Responses include <code>X-RateLimit-Remaining</code>.</p>
"""),
    "/docs/changelog/": ("Changelog", "What changed in each release.", """
<h1 id="changelog">Changelog</h1>
<h2 id="v3-2">3.2</h2>
<ul><li>Faster search across large vaults.</li><li>Fixed a crash when importing nested folders.</li></ul>
<h2 id="v3-1">3.1</h2>
<ul><li>Added offline mode indicator.</li></ul>
"""),
    "/docs/migrate-v2/": ("Migrating from version 2", "Move notes from Orbit Notes 2.", """
<h1 id="migrate">Migrating from version 2</h1>
<p>Version 3 converts version 2 notebooks the first time it opens them. Keep a backup before you upgrade.</p>
"""),
    "/docs/beta/ai-summaries/": ("AI summaries (beta)", "Summarise long notes.", """
<h1 id="ai-summaries">AI summaries (beta)</h1>
<p>Beta users can summarise a long note into five bullet points from the note menu.</p>
<h2 id="limits">Limits</h2><p>Summaries work on notes up to 20,000 words.</p>
"""),
}

V2 = dict(V1)
V2["/docs/install/"] = (V1["/docs/install/"][0], V1["/docs/install/"][1], V1["/docs/install/"][2]
                        .replace("version 3.2", "version 3.3").replace("macOS 13", "macOS 14"))
V2["/docs/api/notes/"] = (V1["/docs/api/notes/"][0], V1["/docs/api/notes/"][1], V1["/docs/api/notes/"][2] + """
<h2 id="update-note">Update a note</h2>
<p><code>PATCH /notes/{id}</code> changes the title, body or folder. Send only the fields you want to change.</p>
""")
V2["/docs/changelog/"] = ("Changelog", "What changed in each release.", """
<h1 id="changelog">Changelog</h1>
<h2 id="v3-3">3.3</h2>
<ul><li>New <code>PATCH /notes/{id}</code> endpoint.</li><li>Requires macOS 14 or later.</li></ul>
<h2 id="v3-2">3.2</h2>
<ul><li>Faster search across large vaults.</li><li>Fixed a crash when importing nested folders.</li></ul>
<h2 id="v3-1">3.1</h2>
<ul><li>Added offline mode indicator.</li></ul>
""")
V2["/docs/api/webhooks/"] = ("Webhooks", "Get notified when notes change.", """
<h1 id="webhooks">Webhooks</h1>
<p>Webhooks send a POST request to your server when a note is created, updated or deleted.</p>
<h2 id="events">Events</h2>
<table><tr><th>Event</th><th>When</th></tr><tr><td><code>note.created</code></td><td>A note is created</td></tr><tr><td><code>note.updated</code></td><td>A note is saved with changes</td></tr><tr><td><code>note.deleted</code></td><td>A note is moved to trash</td></tr></table>
<h2 id="retries">Retries</h2><p>Failed deliveries are retried five times over one hour.</p>
""")
del V2["/docs/migrate-v2/"]

ROBOTS_V1 = f"""# Orbit Notes docs (fictional)
User-agent: *
Allow: /
Disallow: /private/
Content-Signal: search=yes, ai-input=yes, ai-train=no
Content-Usage: train-ai=n

Sitemap: {HOST}/sitemap.xml
"""
ROBOTS_V2 = ROBOTS_V1.replace("Content-Usage: train-ai=n\n",
                              "Content-Usage: train-ai=n\nContent-Usage: /docs/beta/ ai-use=n\nCrawl-delay: 1\n")

HEADERS = {"/docs/partners/": {"Content-Usage": "ai-use=n"}}


def write_site(name: str, pages: dict, robots: str, lastmod: dict) -> None:
    root = ROOT / name
    if root.exists():
        shutil.rmtree(root)
    for path, (title, desc, body) in {**COMMON, **pages}.items():
        extra = '\n<meta name="robots" content="noai, noimageai">' if path == "/docs/internal-roadmap/" else ""
        f = root / path.strip("/") / "index.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(page(title, desc, body, path, extra), encoding="utf-8")
    (root / "robots.txt").write_text(robots, encoding="utf-8")
    (root / "_headers.json").write_text(json.dumps(HEADERS, indent=1), encoding="utf-8")
    listed = [p for p in {**COMMON, **pages} if p.startswith("/docs/") and p != "/docs/internal-roadmap/"]
    urls = "".join(f"  <url><loc>{HOST}{p}</loc><lastmod>{lastmod.get(p, '2026-12-01')}</lastmod></url>\n"
                   for p in sorted(listed))
    (root / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + urls + "</urlset>\n", encoding="utf-8")
    llms = ["# Orbit Notes", "", "> Documentation for Orbit Notes, a fictional local-first note-taking app.", "",
            "## Docs", ""]
    for p in ("/docs/", "/docs/install/", "/docs/sync/", "/docs/api/authentication/", "/docs/api/notes/"):
        llms.append(f"- [{({**COMMON, **pages})[p][0]}]({HOST}{p})")
    (root / "llms.txt").write_text("\n".join(llms) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_site("orbit_v1", V1, ROBOTS_V1, {})
    write_site("orbit_v2", V2, ROBOTS_V2, {"/docs/install/": "2026-12-09", "/docs/api/notes/": "2026-12-09",
                                          "/docs/changelog/": "2026-12-09", "/docs/api/webhooks/": "2026-12-09"})
    print("fixtures written to", ROOT)
