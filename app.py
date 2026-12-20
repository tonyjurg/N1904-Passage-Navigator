"""Local N1904 passage navigator. Run: python navigator/app.py."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from collections import defaultdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tf.fabric import Fabric


HERE = Path(__file__).resolve().parent
CORE_DEFAULT = HERE / "tf/1.0.0"
EDGE_DEFAULT = HERE / "tf/1.0.0"
BSB_FEATURE = HERE / "tf/1.0.0/bsbtext.tf"
CORE_FILES = ("otype", "oslots", "otext", "book", "chapter", "verse", "text", "trailer", "gloss", "lemma", "morph")
VERSE_EDGES = ("simlex", "simlev", "simw2v", "rarelemma", "sharedphrase", "simdomain", "simwindow", "bestcross", "clausepar")
NODE_FEATURES = ("keywords", "clusterterms")
FEATURE_DOCS = "https://tonyjurg.github.io/tf-idf-extention-edge-features/features"
EDGE_LABELS = {
    "simlex": ("Shared vocabulary", "Compares verses by TF-IDF-weighted Greek lemmas. Word order is ignored."),
    "simlev": ("Ordered lemma parallels", "Combines TF-IDF vocabulary similarity with Levenshtein similarity of ordered Greek lemmas. Experimental."),
    "simw2v": ("Greek Word2Vec", "Compares Greek lemma contexts learned from N1904. Experimental: inspect each suggested parallel."),
    "rarelemma": ("Rare lemmas", "Finds verses sharing uncommon Greek lemmas, with rarer lemmas contributing more."),
    "sharedphrase": ("Shared phrases", "Finds ordered sequences of two or three content lemmas in both verses."),
    "simdomain": ("Meaning domains", "Compares Louw-Nida meaning-domain profiles, which can connect different words."),
    "simwindow": ("Five-verse passages", "Compares windows of five verses; each link marks a window's first verse."),
    "bestcross": ("Best cross-book link", "Shows each verse's strongest TF-IDF match in another book."),
    "clausepar": ("Clause parallels", "Finds clauses sharing a verb and a subject or object lemma."),
}


def stage_files(core: Path, edges: Path, cache: Path) -> tuple[list[str], list[str]]:
    """Copy the small set of needed features to a writable TF location."""
    if not core.is_dir():
        raise FileNotFoundError(f"N1904 corpus not found: {core}")
    if not edges.is_dir():
        raise FileNotFoundError(f"Edge feature directory not found: {edges}")
    missing = [name for name in CORE_FILES if not (core / f"{name}.tf").is_file()]
    if missing:
        raise FileNotFoundError(f"N1904 corpus is missing: {', '.join(missing)}")
    cache.mkdir(parents=True, exist_ok=True)
    available = [name for name in VERSE_EDGES + ("simbook",) if (edges / f"{name}.tf").is_file()]
    node_features = [name for name in NODE_FEATURES if (edges / f"{name}.tf").is_file()]
    if not available:
        raise FileNotFoundError(f"No related-passage edge features found in {edges}")
    for name in CORE_FILES + tuple(available) + tuple(node_features):
        source = (core if name in CORE_FILES else edges) / f"{name}.tf"
        target = cache / source.name
        if not target.exists() or source.stat().st_size != target.stat().st_size or source.stat().st_mtime_ns != target.stat().st_mtime_ns:
            shutil.copy2(source, target)
    if BSB_FEATURE.is_file():
        target = cache / BSB_FEATURE.name
        if not target.exists() or BSB_FEATURE.stat().st_size != target.stat().st_size or BSB_FEATURE.stat().st_mtime_ns != target.stat().st_mtime_ns:
            shutil.copy2(BSB_FEATURE, target)
    return available, node_features


def reference_book_name(book: str) -> str:
    for prefix, number in (("III_", "3 "), ("II_", "2 "), ("I_", "1 ")):
        if book.startswith(prefix):
            return number + book[len(prefix):].replace("_", " ")
    return book.replace("_", " ")


class Navigator:
    def __init__(self, core: Path, edges: Path, cache: Path):
        self.available, self.node_features = stage_files(core, edges, cache)
        self.bsb_feature = (cache / "bsbtext.tf").is_file()
        tf = Fabric(locations=str(cache), silent="deep")
        names = " ".join(CORE_FILES + tuple(self.available) + tuple(self.node_features) + (("bsbtext",) if self.bsb_feature else ()))
        self.api = tf.load(names, silent="deep")
        if not self.api:
            raise RuntimeError("Text-Fabric could not load the N1904 corpus")
        self.F, self.L, self.T, self.E = self.api.F, self.api.L, self.api.T, self.api.E
        self.verses = tuple(self.F.otype.s("verse"))
        self.verse_position = {v: i for i, v in enumerate(self.verses)}
        self.keyword_index = defaultdict(list)
        if "keywords" in self.node_features:
            for verse in self.verses:
                for lemma in set((self.F.keywords.v(verse) or "").split()):
                    self.keyword_index[lemma].append(verse)
        self.books = []
        self.book_nodes = {}
        self.first_verse = {}
        for book_node in self.F.otype.s("book"):
            book = self.F.book.v(book_node) or self.T.sectionFromNode(book_node)[0]
            self.books.append(book)
            self.book_nodes[book] = book_node
        for v in self.verses:
            book = self.T.sectionFromNode(v)[0]
            self.first_verse.setdefault(book, v)

    def ref(self, node: int) -> dict:
        book, chapter, verse = self.T.sectionFromNode(node)[:3]
        return {"node": int(node), "book": str(book), "chapter": int(chapter), "verse": int(verse), "label": f"{str(book).replace('_', ' ')} {chapter}:{verse}"}

    def resolve(self, query: dict) -> int:
        if "node" in query:
            node = int(query["node"][0])
            if node not in self.verse_position:
                raise ValueError("Unknown verse node")
            return node
        book = query.get("book", ["Matthew"])[0].replace(" ", "_")
        if book not in self.book_nodes:
            raise ValueError("Unknown book")
        chapter = int(query.get("chapter", ["3"])[0])
        verse = int(query.get("verse", ["3"])[0])
        node = self.T.nodeFromSection((book, chapter, verse))
        if node not in self.verse_position:
            raise ValueError("Verse not found")
        return node

    def tokens(self, node: int) -> list[dict]:
        result = []
        for word in self.L.d(node, "word"):
            greek = self.F.text.v(word) or ""
            result.append({
                "greek": greek,
                "gloss": self.F.gloss.v(word) or "",
                "lemma": self.F.lemma.v(word) or "",
                "morph": self.F.morph.v(word) or "",
                "trailer": self.F.trailer.v(word) or " ",
            })
        return result

    def passage(self, node: int, span: int = 1) -> dict:
        reference = self.ref(node)
        start = self.verse_position[node]
        entries = []
        for other in self.verses[start:start + span]:
            other_ref = self.ref(other)
            if other_ref["book"] != reference["book"]:
                break
            tokens = self.tokens(other)
            entries.append({"ref": other_ref, "tokens": tokens,
                            "greek": "".join(t["greek"] + t["trailer"] for t in tokens).strip(),
                            "gloss": " ".join(t["gloss"] for t in tokens if t["gloss"]),
                            "keywords": (self.F.keywords.v(other) or "").split() if "keywords" in self.node_features else [],
                            "clusterTerms": (self.F.clusterterms.v(other) or "").split() if "clusterterms" in self.node_features else []})
        return {"ref": reference, "entries": entries}

    def verse(self, node: int, span: int = 1) -> dict:
        payload = self.passage(node, span)
        for entry in payload["entries"]:
            reference = entry["ref"]
            value = self.F.bsbtext.v(reference["node"]) if self.bsb_feature else None
            entry["english"] = {"edition": "BSB", "text": value,
                                "error": None if value else "No BSB text for this verse"}
        pos = self.verse_position[node]
        payload["previous"] = self.ref(self.verses[pos - 1]) if pos else None
        payload["next"] = self.ref(self.verses[pos + 1]) if pos + 1 < len(self.verses) else None
        return payload

    def keyword_links(self, node: int, lemma: str, offset: int = 0, limit: int = 24) -> dict:
        source_keywords = set((self.F.keywords.v(node) or "").split()) if "keywords" in self.node_features else set()
        if lemma not in source_keywords:
            raise ValueError("This lemma is not a keyword in the selected verse")
        candidates = []
        for other in self.keyword_index[lemma]:
            if other != node:
                shared = sorted(source_keywords & set((self.F.keywords.v(other) or "").split()))
                candidates.append((other, shared))
        candidates.sort(key=lambda item: (-len(item[1]), self.verse_position[item[0]]))
        results = []
        for other, shared in candidates[offset:offset + limit]:
            tokens = self.tokens(other)
            results.append({"ref": self.ref(other),
                            "greek": "".join(token["greek"] + token["trailer"] for token in tokens).strip(),
                            "bsb": self.F.bsbtext.v(other) if self.bsb_feature else None,
                            "sharedKeywords": shared})
        return {"lemma": lemma, "total": len(candidates), "offset": offset, "results": results}

    def _clause_links(self, verse: int) -> dict[int, int]:
        links = {}
        clauses = set()
        for word in self.L.d(verse, "word"):
            clauses.update(self.L.u(word, "clause"))
        for clause in clauses:
            for other_clause, score in self.E.clausepar.b(clause):
                words = self.L.d(other_clause, "word")
                if not words:
                    continue
                target_ref = self.T.sectionFromNode(words[0])
                target = self.T.nodeFromSection(target_ref[:3])
                if target and target != verse:
                    links[target] = max(links.get(target, 0), score)
        return links

    def related(self, node: int, selected: list[str], mode: str, weights: dict[str, float], limit: int) -> dict:
        selected = [name for name in selected if name in self.available and name in VERSE_EDGES]
        if not selected:
            raise ValueError("Select at least one available verse feature")
        if mode not in ("any", "all"):
            raise ValueError("Mode must be any or all")
        values = defaultdict(dict)
        maxima = {}
        for name in selected:
            if name == "clausepar":
                links = self._clause_links(node)
            else:
                links = {}
                for other, raw in getattr(self.E, name).b(node):
                    if other != node and other in self.verse_position:
                        links[other] = max(links.get(other, 0), raw)
            maxima[name] = max(links.values(), default=0)
            for other, raw in links.items():
                values[other][name] = raw
        total_weight = sum(weights.get(name, 1.0) for name in selected)
        if total_weight <= 0:
            raise ValueError("At least one weight must be above zero")
        overlaps = {}
        scores = {}
        for other, raw_values in values.items():
            score = sum(weights.get(name, 1.0) * (raw_values.get(name, 0) / maxima[name] if maxima[name] else 0) for name in selected) / total_weight
            scores[other] = score
            key = tuple(name for name in selected if name in raw_values)
            group = overlaps.setdefault(key, {"features": list(key), "count": 0, "sample": None, "span": 1, "_score": -1, "_scoreSum": 0, "_position": len(self.verses)})
            group["count"] += 1
            group["_scoreSum"] += score
            if score > group["_score"] or (score == group["_score"] and self.verse_position[other] < group["_position"]):
                group["sample"] = self.ref(other)
                group["span"] = 5 if "simwindow" in raw_values else 1
                group["_score"] = score
                group["_position"] = self.verse_position[other]
        source_lemmas = {t["lemma"] for t in self.tokens(node) if t["lemma"]}
        results = []
        for other, raw_values in values.items():
            if mode == "all" and len(raw_values) != len(selected):
                continue
            target = self.passage(other)
            target_lemmas = {t["lemma"] for t in target["entries"][0]["tokens"] if t["lemma"]}
            results.append({"ref": target["ref"], "greek": target["entries"][0]["greek"],
                            "gloss": target["entries"][0]["gloss"],
                            "bsb": self.F.bsbtext.v(other) if self.bsb_feature else None,
                            "score": round(scores[other], 4),
                            "values": raw_values, "sharedLemmas": sorted(source_lemmas & target_lemmas)})
        results.sort(key=lambda r: (-r["score"], -len(r["values"]), self.verse_position[r["ref"]["node"]]))
        groups = [{**{k: v for k, v in group.items() if not k.startswith("_")},
                   "avgBlend": round(group["_scoreSum"] / group["count"], 4)}
                  for group in overlaps.values()]
        groups.sort(key=lambda group: (-group["count"], group["features"]))
        return {"total": len(results), "results": results[:limit], "maxima": maxima,
                "selected": selected, "mode": mode, "overlaps": groups, "unionTotal": len(values)}

    def book_links(self, book: str) -> list[dict]:
        if "simbook" not in self.available:
            return []
        if book not in self.book_nodes:
            raise ValueError("Unknown book")
        links = []
        for target, raw in self.E.simbook.b(self.book_nodes[book]):
            target_book = self.F.book.v(target) or self.T.sectionFromNode(target)[0]
            first = self.first_verse.get(target_book)
            if first:
                links.append({"book": target_book, "ref": self.ref(first), "score": raw / 1_000_000})
        return sorted(links, key=lambda x: -x["score"])

    def metadata(self) -> dict:
        return {"books": self.books, "verseFeatures": [
            {"name": name, "label": EDGE_LABELS[name][0], "description": EDGE_LABELS[name][1],
             "url": f"{FEATURE_DOCS}/{name}.html"}
            for name in VERSE_EDGES if name in self.available], "bookLinks": "simbook" in self.available}

def handler_for(navigator: Navigator):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, payload, status=HTTPStatus.OK):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/about", "/logo.svg"):
                filename = {"/": "index.html", "/about": "about.html", "/logo.svg": "logo.svg"}[parsed.path]
                data = (HERE / filename).read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/svg+xml" if parsed.path == "/logo.svg" else "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path != "/api/meta" and not parsed.path.startswith("/api/"):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/api/meta":
                    payload = navigator.metadata()
                elif parsed.path == "/api/verse":
                    payload = navigator.verse(navigator.resolve(query), min(max(int(query.get("span", ["1"])[0]), 1), 5))
                elif parsed.path == "/api/keywords":
                    payload = navigator.keyword_links(
                        navigator.resolve(query), query.get("lemma", [""])[0],
                        min(max(int(query.get("offset", ["0"])[0]), 0), len(navigator.verses)),
                        min(max(int(query.get("limit", ["24"])[0]), 1), 100))
                elif parsed.path == "/api/related":
                    node = navigator.resolve(query)
                    selected = query.get("features", ["simlex"])[0].split(",")
                    weights = {}
                    for item in query.get("weights", [""])[0].split(","):
                        if ":" in item:
                            name, value = item.split(":", 1)
                            weights[name] = min(max(float(value), 0), 5)
                    payload = navigator.related(node, selected, query.get("mode", ["any"])[0], weights,
                                                min(max(int(query.get("limit", ["20"])[0]), 1), 100))
                elif parsed.path == "/api/books":
                    book = query.get("book", ["Matthew"])[0]
                    payload = {"links": navigator.book_links(book)}
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self.send_json(payload)
            except (ValueError, TypeError) as error:
                self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Explore N1904 related-passage edges")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    core = Path(os.environ.get("N1904_TF_DIR", CORE_DEFAULT)).expanduser()
    edges = Path(os.environ.get("N1904_EDGE_DIR", EDGE_DEFAULT)).expanduser()
    navigator = Navigator(core, edges, HERE / ".cache")
    print(f"Loaded {len(navigator.verses)} verses; features: {', '.join(navigator.available)}")
    print(f"Open http://{args.host}:{args.port}")
    with ThreadingHTTPServer((args.host, args.port), handler_for(navigator)) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
