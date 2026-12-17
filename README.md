[![Project Status: Active – The project has reached a stable, usable state and is being actively developed.](https://www.repostatus.org/badges/latest/active.svg)](https://www.repostatus.org/#active)   [![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)]() [![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)]() [![Online Tool](https://img.shields.io/badge/online%20tool-%F0%9F%95%B9-blueviolet)](https://tonyjurg.github.io/N1904-Passage-Navigator)  [![Docs](https://img.shields.io/badge/docs-%F0%9F%93%96-success.svg)](https://tonyjurg.github.io/N1904-Passage-Navigator/about.html) [![Ask DeepWiki](https://img.shields.io/badge/Ask-DeepWiki-blue)](https://deepwiki.com/tonyjurg/N1904-Passage-Navigator)

# N1904 Passage Navigator

This is an **experimental** tool for testing methods of identifying parallels within the Nestle 1904 Greek New Testament. Select one or more similarity types, change their weights, and follow suggested verses or books. A match is a lead to inspect in context, not proof of a parallel. The current passage shows Greek text with word glosses and the Berean Standard Bible (BSB) translation. [How it works](about.html) explains the connections and scores.

## Run

Python 3.10 or later is required. From the repository root:

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:8765/>. The required Text-Fabric files are included in `tf/1.0.0`, so the app does not need another repository or a network connection at runtime. It copies them to the ignored `.cache/` directory to let Text-Fabric build its local index. The first launch may take a little longer.

Change the listening address or port with `--host` and `--port`. To use another compatible N1904 or edge dataset, set `N1904_TF_DIR` or `N1904_EDGE_DIR` to the corresponding `tf/1.0.0` directory before launching.

## GitHub Pages

The [published navigator](https://tonyjurg.github.io/N1904-Passage-Navigator/) is a static export in `docs/`. It uses the same Greek text, glosses, BSB translation, verse keywords, cluster terms, and similarity scores as the local app. GitHub Pages serves the files; the browser combines selected edge scores and follows links without a Python server. Clicking a marked key lemma finds other verses where it is also a keyword.

After changing the app or Text-Fabric data, rebuild and commit the export:

```powershell
python build_site.py
```

The exporter writes the page, explanation, a verse index, and one data file per book to `docs/`. The repository's Pages publishing source is `main` → `/docs`.

## Included data

Only the Text-Fabric files the app reads are bundled:

| Source | Files | Use |
|---|---|---|
| [CenterBLC/N1904](https://github.com/CenterBLC/N1904) v1.0.0 | `otype`, `oslots`, `otext`, `book`, `chapter`, `verse`, `text`, `trailer`, `gloss`, `lemma`, `morph` | Verse structure, Greek words, glosses, lemmas, Sandborg–Petersen morphology codes |
| [Related-passage edge features](https://github.com/tonyjurg/tf-idf-extention-edge-features) v1.0.0 | `simlex`, `simlev`, `simw2v`, `rarelemma`, `sharedphrase`, `simdomain`, `simwindow`, `bestcross`, `simbook` | Similarity links and scores; `simlev` combines TF-IDF with ordered-lemma Levenshtein similarity |
| [Verse and cluster features](https://github.com/tonyjurg/tf-idf-extention-edge-features) v1.0.0 | `keywords`, `clusterterms` | Key lemmas in each verse and characteristic lemmas of its cluster |
| [N1904 Berean Bible feature](https://github.com/tonyjurg/N1904-Berean-Bible-Feature) | `bsbtext` | English verse text aligned to N1904 |

The BSB feature covers all 7,944 N1904 verse nodes. The [standalone generator](https://github.com/tonyjurg/N1904-Berean-Bible-Feature) documents four reference differences: Mark 16:99 and John 5:4 use wording from BSB publisher footnotes, while III John 1:15 and Revelation 12:18 use sentences that BSB includes in the preceding verse. The latter sentences are removed from those preceding nodes, so they appear only once. Build or refresh the feature in that repository, then copy its `tf/1.0.0/bsbtext.tf` here and run `python build_site.py`.

The bundled `otext.tf` omits text-format declarations for features the app does not load; its section mapping remains unchanged. The N1904 files are redistributed under the upstream [MIT license](LICENSES/N1904-MIT.md). The app code follows the [MIT license](LICENSE.md); the similarity edges follow CC BY 4.0 and carry their own attribution headers. The [Berean Bible terms](https://berean.bible/terms.htm) dedicate the BSB text to the public domain, and the app displays the requested publisher attribution.

## Navigation

- Pick a book, chapter, and verse or use Previous/Next.
- Select any combination of available verse features. **Any** ranks the union of their links; **All** requires every selected feature to link the two passages.
- Each selector keeps its title and weight slider visible. Open its chevron for a short explanation and a link to the [full feature description](https://tonyjurg.github.io/tf-idf-extention-edge-features/features/simlev.html).
- **Ordered lemma parallels** combines TF-IDF vocabulary similarity with the order of Greek lemmas. It is experimental; inspect the suggested passages in context.
- **Greek Word2Vec** selects the pure, experimental Greek-lemma embedding links. It can be combined with **Meaning domains** when you want Louw–Nida to influence the ranking separately.
- Each score is scaled to its strongest link from the current verse before the chosen weights are applied. The result badges show the original feature values.
- Below the selected passage and above **Your trail**, **Feature overlap** shows a clickable Venn diagram when two or three features are selected, or a set matrix when four or more are selected. Each count covers all stored links from the current verse with exactly that combination of features, including links beyond the first 30 displayed results. The circle areas are schematic. Color intensity and each region's average blend follow the sliders; selecting a region opens its highest-ranked passage under the current weights. Counts are independent of the **Any/All** filter.
- `simwindow` opens a five-verse passage. The book panel uses `simbook` and opens the first verse of another book.
- N1904 word glosses sit beneath Greek words. Hover over a Greek word to see its lemma and raw Sandborg–Petersen `morph` code on one line. Key lemmas add a second line explaining that they can be selected. The separate BSB line is the verse translation.
- Greek words whose lemma is in `keywords` have a light dotted underline and can be clicked to find other verses where that lemma is a keyword. These links rank verses by the number of shared keywords. `clusterterms` appears in a muted line beneath the translation when available.

The features are sparse and thresholded. A verse with no results under **All** may still have links under **Any**. If an optional feature file such as `clausepar.tf` is supplied, the app detects it and adds it to the controls.
