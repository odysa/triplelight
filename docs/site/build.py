"""Build the static TripleLight docs from content.py using only the standard library."""

from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
from shutil import copyfile, copytree

from content import DOCS, GROUPS, REVISION

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "dist"
REPO = "https://github.com/odysa/triplelight"


class VisibleText(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.parts = []
        self.feed(html)

    def handle_data(self, data):
        self.parts.append(data)

    def words(self):
        return " ".join(" ".join(self.parts).split())


def href(slug):
    return f"{slug}.html" if slug else "index.html"


def brand():
    return '<a class="brand" href="index.html"><span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>TripleLight</a>'


def sidebar(active):
    groups = []
    for group, slugs in GROUPS:
        links = []
        for slug in slugs:
            current = ' aria-current="page"' if slug == active else ""
            links.append(f'<a href="{href(slug)}"{current}>{escape(DOCS[slug]["nav"])}</a>')
        groups.append(f'<div class="nav-group"><h2>{escape(group)}</h2>{"".join(links)}</div>')
    return '<nav id="sidebar" class="sidebar" aria-label="Documentation">' + "".join(groups) + "</nav>"


def page(slug, doc):
    sections = doc.get("sections", [])
    toc = "".join(f'<a href="#{key}">{escape(title)}</a>' for key, title, _ in sections)
    side = f'<aside class="toc"><nav aria-label="On this page"><h2>On this page</h2>{toc}</nav></aside>' if toc else ""
    content = "".join(f'<section id="{key}"><h2>{escape(title)}</h2>{body}</section>' for key, title, body in sections)
    title = f'{doc["title"]} · TripleLight Docs' if slug else "TripleLight Documentation"
    heading = ""
    if slug:
        heading = f'''<p class="breadcrumb"><a href="index.html">Docs</a> <span aria-hidden="true">/</span> {escape(doc["nav"])}</p>
          <h1>{escape(doc["title"])}</h1><p class="lede">{escape(doc["description"])}</p>'''
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{escape(doc["description"], quote=True)}">
  <meta name="theme-color" content="#f8f7f2">
  <title>{escape(title)}</title>
  <link rel="stylesheet" href="assets/site.css">
  <script defer src="assets/search-index.js"></script>
  <script defer src="assets/site.js"></script>
</head>
<body>
  <a class="skip-link" href="#main">Skip to content</a>
  <header class="topbar">
    <div class="topbar-inner">
      <button class="menu-button" type="button" aria-controls="sidebar" aria-expanded="false" hidden>Menu</button>
      {brand()}
      <span class="topbar-label">Documentation</span>
      <div class="topbar-actions">
        <button class="search-button" type="button" hidden><span class="magnifier" aria-hidden="true"></span> Search docs <kbd aria-hidden="true">Ctrl K</kbd></button>
        <a href="{REPO}">GitHub <span aria-hidden="true">↗</span></a>
      </div>
    </div>
  </header>
  <div class="layout {"home-layout" if not slug else ""}">
    {sidebar(slug)}
    <main id="main">
      <article>{heading}{doc.get("intro", "")}{content}</article>
      <footer class="footer"><span>TripleLight · 0.1 development</span><a href="{REPO}/tree/{REVISION}">Source snapshot {REVISION[:8]} ↗</a></footer>
    </main>
    {side}
  </div>
  <dialog id="search-dialog" aria-labelledby="search-title">
    <form method="dialog" class="dialog-header"><h2 id="search-title">Search documentation</h2><button aria-label="Close search">×</button></form>
    <label class="visually-hidden" for="search-query">Search the docs</label>
    <input type="search" id="search-query" placeholder="Try “Python” or “SPARQL”" autocomplete="off">
    <p id="search-status" role="status"></p>
    <ul id="search-results"></ul>
  </dialog>
</body>
</html>
'''


def build():
    OUTPUT.mkdir(exist_ok=True)
    assets = OUTPUT / "assets"
    copytree(ROOT / "assets", assets, dirs_exist_ok=True)
    bench = ROOT.parents[1] / "bench"
    copyfile(bench / "results/wd-directions-01/contrast.svg", assets / "wd-directions.svg")
    copyfile(bench / "vldb/sp2/ordered/comparison.svg", assets / "ordered-counts.svg")
    for name in ("explore-owned.svg", "explore-http.svg"):
        copyfile(bench / "results/bsbm-peer-01/figures" / name, assets / name)
    index = []
    for slug, doc in DOCS.items():
        url = href(slug)
        (OUTPUT / url).write_text(page(slug, doc), encoding="utf-8")
        index.append({"title": doc["nav"], "url": url, "page": "", "text": doc["description"]})
        for key, title, body in doc.get("sections", []):
            index.append({
                "title": title, "url": f"{url}#{key}", "page": doc["nav"],
                "text": VisibleText(body).words(),
            })
    search_data = "window.TRIPLELIGHT_SEARCH = " + json.dumps(index, ensure_ascii=True) + ";\n"
    (OUTPUT / "assets" / "search-index.js").write_text(search_data, encoding="utf-8")


if __name__ == "__main__":
    build()
