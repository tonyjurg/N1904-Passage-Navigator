"""Export the navigator as a static site for GitHub Pages. Run: python build_site.py."""

from __future__ import annotations

import json
import hashlib
from pathlib import Path

from app import CORE_DEFAULT, EDGE_DEFAULT, HERE, VERSE_EDGES, Navigator


OUTPUT = HERE / "docs"


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def build() -> None:
    navigator = Navigator(CORE_DEFAULT, EDGE_DEFAULT, HERE / ".cache")
    OUTPUT.mkdir(exist_ok=True)

    html = (HERE / "index.html").read_text(encoding="utf-8")
    api_source = "const api = async path => {const response=await fetch(path);const data=await response.json();if(!response.ok)throw Error(data.error||`Request failed (${response.status})`);return data};"
    if html.count(api_source) != 1 or html.count('href="/about"') != 1:
        raise ValueError("index.html changed; update the static site conversion")
    html = html.replace(api_source, "const api = window.staticApi;")
    html = html.replace('href="/about"', 'href="about.html"')
    api_bytes = (HERE / "static_api.js").read_bytes()
    api_version = hashlib.sha256(api_bytes).hexdigest()[:12]
    html = html.replace("  <script>\n", f'  <script src="static_api.js?v={api_version}"></script>\n  <script>\n', 1)
    (OUTPUT / "index.html").write_text(html, encoding="utf-8")
    about = (HERE / "about.html").read_text(encoding="utf-8").replace('href="/"', 'href="./"')
    (OUTPUT / "about.html").write_text(about, encoding="utf-8")
    (OUTPUT / "logo.svg").write_bytes((HERE / "logo.svg").read_bytes())
    (OUTPUT / "static_api.js").write_bytes(api_bytes)
    (OUTPUT / ".nojekyll").touch()

    metadata = navigator.metadata()
    metadata["bookLinksByBook"] = {book: navigator.book_links(book) for book in navigator.books}
    write_json(OUTPUT / "data/meta.json", metadata)

    index = []
    keyword_index = {}
    current_book = None
    book_verses = {}
    names = [name for name in VERSE_EDGES if name in navigator.available]
    for node in navigator.verses:
        ref = navigator.ref(node)
        if current_book is not None and ref["book"] != current_book:
            write_json(OUTPUT / f"data/books/{current_book}.json", book_verses)
            book_verses = {}
        current_book = ref["book"]
        tokens = navigator.tokens(node)
        greek = "".join(token["greek"] + token["trailer"] for token in tokens).strip()
        bsb = navigator.F.bsbtext.v(node) if navigator.bsb_feature else None
        index.append({"ref": ref, "greek": greek, "bsb": bsb})
        edges = {}
        for name in names:
            links = navigator._clause_links(node) if name == "clausepar" else {}
            if name != "clausepar":
                for other, raw in getattr(navigator.E, name).b(node):
                    if other != node and other in navigator.verse_position:
                        links[other] = max(links.get(other, 0), raw)
            if links:
                edges[name] = links
        book_verses[node] = {
            "tokens": tokens,
            "keywords": (navigator.F.keywords.v(node) or "").split() if "keywords" in navigator.node_features else [],
            "clusterTerms": (navigator.F.clusterterms.v(node) or "").split() if "clusterterms" in navigator.node_features else [],
            "edges": edges,
        }
        for lemma in sorted(set(book_verses[node]["keywords"])):
            keyword_index.setdefault(lemma, []).append(node)
    if current_book is not None:
        write_json(OUTPUT / f"data/books/{current_book}.json", book_verses)
    write_json(OUTPUT / "data/index.json", index)
    write_json(OUTPUT / "data/keywords.json", keyword_index)
    print(f"Wrote {len(index)} verses in {len(navigator.books)} books to {OUTPUT}")


if __name__ == "__main__":
    build()
