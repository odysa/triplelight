# Ordered group pages on Wikidata

Run `python3 bench/vldb/check_group_pages.py` at the repository root. See the [execution notes](../../../docs/vldb/group-pages.md) for the method, scope and regressions.

* `queries.tsv` lists 29 derived first pages in submission order. Replace the trailing LIMIT and OFFSET for the other pages. The cross and route subsets and all mode rotations appear in the checker.
* `audit.tsv` records each build's four decoded comparisons. The IRI digest covers ordered UTF-8 lines of IRI, tab, decimal count and LF. The stream answer contains row count, sum and SHA-256 of alternating little-endian u64 IDs and counts. Materialized fallback uses the IRI digest. These are separate checks because IDs depend on the dictionary.
* `observations.tsv` contains all timed attempts. Times are nanoseconds. Peak query charges, spill and process maximum RSS are bytes. RSS repeats for the same process and must not be summed. Position is zero-based within a rotated A/B or A/B/C request. The mode suffix is the consumer batch size. A dash records a failed request. A successful materialized result is normalized from SPARQL JSON to the IRI digest above. A streamed result retains the ID answer.
* `builds.tsv` identifies local research revisions, executable hashes and hashes of the source manifests. These revisions are experimental branches. The data and checker support reanalysis. Rebuilding requires the private local source snapshots, dictionary, graph and reference data, which are outside this evidence package.

The checker verifies integrity, rotation, coverage, budget, absence of spill, the two-second deadline for successes and consistency with recorded audits. It cannot independently regenerate HDT answers from digests. To repeat that check, independently count each grouped BGP on the same graph with bag multiplicity, sort the unique center IRIs as raw UTF-8 under the C locale, then slice and hash each page. Do not sort angle-bracketed term serializations.
