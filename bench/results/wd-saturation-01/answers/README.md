# How many answers have an independent full-graph check?

**Ten distinct queries.** All ten Apache Jena ARQ results matched both the
registered typed bags and the earlier independent [HDT answers](../../crj-reference/independent-v1.json).
Five of those comparisons were previously missing. These are additional checks
on existing answers. The experiment keeps its original references and timings.

| Direct Jena check | Distinct queries | Rows across distinct bags | Timed calls covered in each API and start |
| --- | ---: | ---: | ---: |
| [Earlier full graph](../../wd-arq-01/coverage.tsv) | 5 | 21,252 | 320 / 640 |
| [Indexed full graph](indexed.tsv) | 10 | 732,075 | 640 / 640 |
| Additional coverage | 5 | 710,823 | 320 / 640 |

Every query appears 64 times in each of four cells. The ten identities
account for all 2,560 measured calls. Another 320 calls, 160 per API,
were diagnostics. This study cannot estimate the fraction of the other
2,648 WDBench queries that ARQ would answer.

## What changed

The [earlier check](../../wd-arq-01/README.md) retained five direct
timeouts and ten successful comparisons on projected support. The five
direct timeouts involved `/129`, `/133`, `/125`, `/143` and `/132`.
This check kept all the edges of seven predicates in both orientations
and used HDT for other lookups. It reran the control and **all nine**
targets, one unchanged SELECT per fresh process on the mapped
1,253,567,798-triple graph. The maximum query allowance also increased
from 900 to 1,800 seconds. Other applications were active on the
verification host. These runs establish compatibility. They do not
isolate an indexing speedup.

Each graph lookup gives ARQ 4.3.2 a set of matching triples. The seven
tables cover P31, P105, P106, P171, P279, P361 and P1423. They contain
117,507,895 pairs per direction and occupy 1,880,126,320 bytes together.
The reverse streams are transposes. The acquisition checked content
digests before and after the ten queries. Each worker used JDK 21.0.1,
a 4 GiB heap, two advertised processors and a limit of one million
rows or 512 MiB per response. It executed the nine-row control first.

## What counts as a match

After each complete frame we retained a private body and wire digest.
A second reader sorted the typed rows with SQLite. The check requires
the full projection, lexical values, RDF types, language tags and
multiplicities. Order does not affect the bag. The zero-row `/124`
still needed a complete response. The 709,993 rows for `/143` arrived
in 196,444,682 bytes. The ledger counts forward and reverse table
lookups, fallback lookups and indexed pairs emitted. These are adapter
counters. They give no measure of TripleLight's edge visits.

Run `python3 -IBS -Werror check.py` and `python3 -IBS -Werror test.py`
here. The checker joins query digests and typed commitments against the
published HDT file. It verifies the earlier outcomes, checks all recorded
reference grades and cardinalities, and regenerates [coverage](counts.tsv).
The public checker verifies the registered V3 digest and recorded grades.
It does not recompute the original V3 bags. Rechecking their terms
requires the private bodies or a new acquisition. Nothing in the replay
changes the original reference mix.
