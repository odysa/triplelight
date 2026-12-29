# Which WDBench requests were checked?

The timing study has two separate workloads on the mapped, 1,253,567,798-triple
graph. Keep their latency, completion and correctness denominators separate.
Twenty-six single patterns occur in both workloads under different projections.

| Workload | Form | Requests | Rows per sweep | Answer reference |
|---|---|---:|---:|---|
| mini | Original normalized `SELECT *` | 36 | 17,258 | Complete mapped Jena typed bags |
| counts | Single pattern with `SELECT (COUNT(*) AS ?n)` | 280 | 280 | Independent HDT subject-scan sizes |

WDBench provides patterns. The [pinned preparation](../../../vldb/wdbench/prepare.py)
wraps all 2,658 in `SELECT * WHERE { … }`, preserving the pattern bytes after
the first comma. None originally requests a count. The rewrite replaces only
the projection and prefixes the private identifier with `count/`. It includes
all 280 singles regardless of answer size. It cannot establish that the
corresponding original bindings were produced or verified. Only 203 of the 280
original singles have a mapped Jena bag in the archive.

## Selection and controls

A written POS candidate has a variable subject and fixed predicate and object.
A property path stays opaque. Of 1,065 original mapped Jena successes,
482 are singles or have such a written candidate anywhere, including OPTIONAL.
This larger pool was excluded from the timed study. Filtering to at most
4,096 answer rows leaves 400 possible mini inputs. The eight targeted strata
below use mandatory occurrences. Some inputs fit no stratum.

| Stratum | Eligible for mini | Sampled | All count rewrites |
|---|---:|---:|---:|
| Single without a POS candidate | 52 | 4 | 112 |
| Single POS, zero | 26 | 4 | 26 |
| Single POS, 1–54 | 29 | 4 | 29 |
| Single POS, 55–256 | 23 | 4 | 23 |
| Single POS, 257–511 | 13 | 4 | 13 |
| Single POS, at least 512 | 24 | 4 | 77 |
| Repeated mandatory key in one nonsingle | 7 | 4 | — |
| Distinct mandatory keys, at least one certified long, no repeat | 56 | 4 | — |

Take the first four in each stratum by ascending SHA-256 of ASCII
`slim-pos-v1|mini|<id>`. Add both ends of every long single whose key also
occurs in a nonsingle mandatory atom in the small pool. The two such pairs
add four distinct requests. Mini has 26 singles, five multiple BGPs, three
OPTIONAL and two C2RPQ cases. Nine return empty bags. The retrospective
sample favors externally checkable, bounded answers and repeated keys.
It cannot estimate prevalence or full-corpus performance.

The timing labels are zero-based positions in each suite's first order.
Pair i sorts by SHA-256 of `slim-pos-v1|<suite>|<i>|<id>` and then reverses
that order. Timing used pairs 0–2. Diagnostics used only block zero.

| Static exposure | mini | counts |
|---|---:|---:|
| `none` with no written POS candidate | 4 | 112 |
| `short` with a mandatory candidate and no certified long key | 17 | 91 |
| `long` with a mandatory posting of at least 512 proven rows | 15 | 77 |

A one-variable mandatory BGP can lower-bound a participating posting.
Where every atom is POS, independent subject variables give a product of
intersection sizes. The checker solves only exact integer products with
one unknown factor and nonzero known factors. A general join size cannot
stand in for a posting length. The 54-row cut is the graph size modulo
the 256-row block width.

The `none` group is a negative control. Across both APIs and passes,
all 16 mini and 448 counts diagnostic comparisons showed zero pair,
eligibility and hit counters on both arms. The `short` label includes
unresolved lengths and partial-block cases. The reuse arm recorded
eligibility in 16 of 68 such mini slots and 36 of 364 counts slots.
Static exposure alone does not establish that a query activated reuse.

## Reproduce

[panel.json](panel.json) fixes the graph, original manifest and SHA-256
of every complete request manifest and oracle collection. The
[graph and input instructions](../../../vldb/wdbench/README.md) give
the five original files at WDBench revision
`6767ee2612ad0cde510c3e2791f4ad7acf7794ab` and the substitutions for
`derived-55-v1`. Use Python 3.12 or 3.14 from the repository root.

```sh
panel=bench/results/slim-wd-queries-01/panel
(cd "$panel" && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror "$panel/verify.py"
python3.12 -IBS -Werror "$panel/tests.py"
```

This checks the published [Jena results](../../vldb-wave75/derived.json),
[HDT registration and scan](../../wd-cardinality-hdt/README.md), graph mapping
and parser hashes. The two sources agree on all 408 overlapping original
cardinalities. All 32 zero counts still require a scalar zero answer.

To check selection and exact request bytes, set `WDBENCH` to a checkout
containing `Queries/`. Omit `--emit` to verify in memory. The optional
output must be a fresh private folder. Keep its contents outside version
control. This release ships no original patterns, rewritten requests,
bindings, or per-case identifiers.

```sh
python3.12 -IBS -Werror "$panel/verify.py" --source "$WDBENCH" --emit "$PRIVATE"
```

The resulting twelve manifests are the exact registered query orders.
`labels.json` maps local labels to IDs and strata. `oracle.json` contains
the expected variables, query SHA-256 and answer per ID. The Jena check
sorts projected variables and encoded rows, preserving multiplicities,
unbound positions, URI and literal fields, language and datatype. It
rejects blank nodes. The count check requires exactly one binding, a
canonical decimal literal typed as `xsd:integer` under `n`.

[checked.json](checked.json) records a replay of 45,504 timed and 2,528
diagnostic responses. The private capture directories contain `plan.json`,
`raw/` and, for diagnostics, the counter ledger in `analysis/`. Holders can
check staged request bytes, receipt identities, status, body hashes, typed
answers and negative controls with the commands below. The public archives
alone cannot revalidate withheld raw bodies or hardware observations.

```sh
python3.12 -IBS -Werror "$panel/answers.py" "$PRIVATE" timing "$TIMING"
python3.12 -IBS -Werror "$panel/answers.py" "$PRIVATE" diagnostic "$DIAGNOSTIC"
```
