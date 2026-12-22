# Building the review copy

[paper.md](../paper.md) is the manuscript. The LaTeX build keeps its
paragraphs, formulas, examples and quantitative tables together.
[prepare.py](prepare.py) maps primary-source links to entries in
[references.bib](references.bib), converts the Markdown with Pandoc and
substitutes vector drawings for the two Mermaid figures, the
[measured Pareto frontiers](../attribution.md), the
[two-pass query comparison](../example/README.md) and the
[delivery limits](../output_limits/wildcard.md). Edit captions
in the manuscript. If a diagram changes, revise its TikZ rendering as
well. The bibliography uses the source URL in the comment immediately
before each entry as its key.

The layout uses the [official PVLDB Volume 20 files](https://github.com/vldbproceedings/VLDB-Template/tree/39c95f5c6fcbe652a83be24e4eff8f2134cd3fbc)
without modifications. Keep a separate checkout of this revision.
The delivery bars use the post hoc 1,280 MiB diagnostic on the
calibrated direct cohort. Keep its path measurements separate from
the historical worker attempts. The earlier 768 MiB counter failed
and contributes no new lengths. The path packet is
`bench/results/wd-output-limits/paths-extended.json` with digest
`204baca3d01e5285556e4ef908f1873e91c40bff761a5b535865785b35b87444`.
The adjacent `path-equalities.json` adds one exclusion from eight
length identities. The final `wildcard.json` adds 52 after removing
17 prior overlaps. Its digest is
`b0f11b24116011a331265d00355495bfb8c800194ca9cd41083803ea156632e1`.

The preparation step checks the three file digests and
[all eight tables](../evidence.py), the five layout points,
eight weighted-query rows and two delivery cohorts before typesetting. It includes
the four [independent answer replays](../rescore.md) behind Tables
4 and 5. It writes only to
`tmp/pdfs/triplelight-vldb`. Ordinary repository links in the PDF target
the manuscript's source snapshot. Use the Markdown for links to work
in this branch.

From the repository root, using Python 3.11 or later and Pandoc 3.12.1,
run the following with `PVLDB_TEMPLATE` pointing to that checkout.

```sh
python3 -B -m docs.vldb.example.check
python3 -B -m docs.vldb.example.aliases
python3 -B -m unittest docs.vldb.example.test_integrated docs.vldb.example.test_cache
python3 -B -m unittest docs.vldb.test_pareto docs.vldb.test_delivery docs.vldb.test_scale_table
python3 -B -m docs.vldb.chasing
python3 -B -m docs.vldb.sweep
python3 -B -m docs.vldb.navigation
python3 -B docs/vldb/tex/prepare.py "$PVLDB_TEMPLATE"
(
  cd tmp/pdfs/triplelight-vldb
  pdflatex -halt-on-error triplelight.tex
  bibtex triplelight
  pdflatex -halt-on-error triplelight.tex
  pdflatex -halt-on-error triplelight.tex
)
```

For a local layout preview with a populated Tectonic 0.17 cache, replace
the parenthesized commands with the following. The two engines can
choose different page breaks.

```sh
(
  cd tmp/pdfs/triplelight-vldb
  tectonic --only-cached --keep-logs --keep-intermediates --untrusted triplelight.tex
  pdfinfo triplelight.pdf
  pdffonts triplelight.pdf
  pdftoppm -png -r 110 triplelight.pdf page
)
```

Check the rendered pages for legible legends and tables, the first page
blocks and the start of references. Check `triplelight.log` for overfull
lines, missing glyphs and unresolved citations. Check `triplelight.blg`
for missing fields. Generated PDFs and template files stay outside
version control.

This produces an **internal typesetting proof**. Author and publication
fields are deliberately unassigned. The license and reference text
come from the template and are illustrative in this proof. There has
been no submission or grant of publication rights. Author metadata,
artifact availability, the final toolchain and page limits require
review against the [current format](https://www.vldb.org/pvldb/volumes/20/formatting)
and [submission rules](https://www.vldb.org/pvldb/volumes/20/submission)
before submission.

## Checks specific to the class reader

The [component audit](../role-components.md) compares actual files
to startup, construction and query receipts. Table 7 checks the
[systematic projection](../attribution.md#systematic-projection-and-the-six-order-readers).
The [reader](../scale_table.py) rebuilds the two Pareto sets from
the 22 starts. Run the independent archived replay first, as
documented in the [scale experiment](../../../bench/results/unified-scale-01/README.md).
The separate YAGO ID table remains checked in the attribution note.
Table 8 reads four
event ledgers and checks the exact minimum for each search. The
[retirement measurements](../role-retirement.md) compare full
peaks to earlier predictions, keeping the 96 later baselines
separate. The second example takes an optional path to the G6
or GR trial binary to run the compressed reader on the supplied
factors.

```sh
python3 -B -m unittest docs.vldb.test_role_components docs.vldb.test_role_retirement
python3 -B -m docs.vldb.example.aliases "$G6/launch" "$GR/launch"
```
