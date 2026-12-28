# Which answers have an independent Jena check?

Four of the six requests had complete Apache Jena ARQ answers on the
full mapped graph in the original 60-second sweep. A separate evaluator
computed the remaining two typed bags from the same HDT. The historical
basis stays fixed when a follow-up is added.

| WDBench case | Role in reducer trial | Rows | Historical full-graph Jena | Historical reference |
|---|---|---:|---|---|
| paths/216 | Chain | 149 | Complete | Jena |
| paths/213 | Group | 9,786 | Complete | Jena |
| c2rpqs/222 | Power | 10,782 | Timeout | HDT supplement |
| multiple_bgps/677 | Control | 62 | Complete | Jena |
| paths/10 | Control | 82 | Complete | Jena |
| c2rpqs/117 | Control | 174 | Timeout | HDT supplement |

These six bags contain **21,035 rows**, of which **10,079** have a direct
historical Jena check. Duplicate rows count separately. A timeout leaves
the corresponding Jena comparison open. The [mapped](../../vldb-wave75/derived.json)
and [original](../../vldb-wave75/original.json) sweeps give the same four
complete fingerprints and two timeouts in this panel. Only the mapped
view is the trial reference.

## Offline replay

From this directory with Python 3.12 or newer, run

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test.py
```

[The checker](verify.py) verifies the published digests in [public.json](public.json),
the graph and query-manifest identities, source commitments and reference
membership. It cross-checks the [HDT supplement](../../wdbench-hdt-tail/README.md)
against its registration, replay and 18 held Jena controls. The two
supplement targets are among 138 retrospectively chosen cases. Their
evaluator scanned the entire mapped source to extract complete relations,
used its own integer traversal and bag joins, then decoded the terms.
It shares mapping and dictionary dependencies with the Jena path.

The [ten earlier full and projected checks](../../wd-arq-01/README.md)
and [ten indexed checks](../../wd-saturation-01/answers/README.md) cover
a different panel. Their control `c2rpqs/234` has nine rows and is
outside these six. A match on reduced support or a length-only check
does not qualify a new full-graph answer.

Without optional files, the checker reports the historical support only.
Place the original four-assignment receipt in `followup.json`. A longer
run, if eligible, goes in a separate `extension.json`. Include both
files in the containing release's checksum manifest whenever they exist.
The [tests](test.py) use deliberately incompatible in-memory fingerprints
and write no measurements.

| Order | Follow-up role | Required behavior |
|---|---|---|
| 1 | c2rpqs/234, external control | Match the nine-row control |
| 2 | multiple_bgps/677, trial control | Match the 62-row bag |
| 3 | c2rpqs/117, target | Compare with the 174-row supplement |
| 4 | c2rpqs/222, target | Compare with the 10,782-row supplement |

A failed control leaves the suffix unissued. After both controls pass,
a failure on either target leaves the other independently eligible. Every
timeout, missing response or mismatch remains a failure. Replay checks the
claimed qualifications against this rule and requires an intact closure.
A valid receipt can report zero new matches. The output counts distinct
queries and their bag lengths once. It does not upgrade the original
grades or estimate coverage across WDBench.

## Conditional extension

The 10,800-second run is eligible **only** after an intact 1,800-second
run with both controls matched, c2rpqs/117 matched and c2rpqs/222 ending
in `timeout` or `exchange_deadline`. A missing receipt, a failed
control, a mismatch or another failure on the last case cannot authorize
the extension. Preserve the original outcomes even if the longer run
finishes. A repeat prompted by a prior timeout is a targeted correctness
check. Its coverage cannot estimate a new success rate at a longer limit.

Start a new campaign for the extension and issue the four assignments
in the same order, each attempted in a fresh JVM. Repeat both controls.
Use the same pinned queries, mapped graph, complete indexes, Java adapter,
JVM settings, result caps, wire validation, control gates and host policy.
Change only the query deadline. Do not copy a previous control, reuse
a prior partial frame, or split a query across attempts.

Each receipt has exactly the fields `profile` (augmented), `graph_triples`
(1,253,567,798), `timeout_s` (1,800 or 10,800), `integrity` (true),
`controls_passed`, `qualified` and `records`. Include all four records,
each with `case` and `status`. A non-match has no answer fields.
For a match, also include the `typed` row-count and digest pair, the
`counters` vector and `structure` with the distinct projected row count,
maximum multiplicity and number of literal occurrences. Use the field
names `distinct`, `maximum` and `literal_occurrences`. List only
that round's qualifying targets in assignment order.

The verifier reports both rounds independently. Its combined coverage
counts each supported trial query and its rows once. The external
control never contributes to that denominator. A later timeout does
not contradict a completed earlier answer. A later explicit mismatch
or reader disagreement on a repeated target withholds that identity
from combined coverage and appears in `conflicts`. A claimed repeat
match with incompatible structure fails validation. A c2rpqs/222
match must preserve the recorded 6,553 distinct bindings and maximum
multiplicity 28 across 10,782 rows.

The four adapter counters give forward lookups, reverse lookups, fallback
lookups and indexed pairs emitted. A successful comparison requires some
indexed activity. The checker validates nonnegative counters, multiplicity
and literal-count bounds, and the exact typed fingerprint. These public
commitments do not reveal bindings. Reconstructing the exact shape,
confirming graph access, or independently checking the counters requires
the private source and execution records. A payload that passes these
checks alone cannot prove that a JVM was run. Independent capture requires
retaining separate launch records, graph and input hashes, adapter build
receipts and wire closures for both rounds.

## Owner-side reproduction

Use the [WDBench instructions](../../../vldb/wdbench/README.md) to obtain
the pinned query files and the [source HDT](https://doi.org/10.5281/zenodo.13741626).
Use the independent Jena build instructions there, including the explicit
FOQ reverse index. Use the published mapping for `derived-55-v1`, with
1,253,567,798 triples. Keep queries, graph files, derived tables, temporary
files, wire responses and logs in private storage.

For an independent direct evaluation, the optional [owner script](owner.py)
uses the repository's public `HdtSpool` worker, the original SELECTs and
the complete HDTGraph. Set the four variables below to the query checkout,
uncompressed HDT, FOQ directory with receipt, and compiled Java tool directory.
Use a POSIX host with a suitable JDK on PATH. From the same directory run

```sh
python3.12 -IBS -Werror owner.py "$src" "$hdt" "$foq" "$tool"
```

This is a separate method for checking the typed answers. It verifies the
query manifest, mapped input, runtime JARs and FOQ, and starts a fresh worker
per attempted query. It emits statuses only. Use the default limit for the 1,800-second
comparison. After an eligible follow-up, add `--timeout-s 10800` for a
separate long direct check. Its graph lookup uses the
ordinary HDTGraph adapter, so it can time out where a cached lookup succeeds.
It cannot recreate the augmented counters or issue a follow-up receipt.

To reproduce the **augmented** access method independently, implement these
steps around the same Jena 4.3.2, hdt-jena 3.0.10 worker using JDK 21.

1. Use the [sequential extraction recipe](../../../vldb/crj/reference/tail/README.md)
   and [predicate stream commitments](../../wdbench-hdt-tail/projection.json).
   Index all pairs for P31, P105, P106, P171, P279, P361 and P1423, then
   add P131 and P625. The extra predicates contain 10,596,985 and 8,657,168
   pairs respectively. Use the registered role mapping, with shared object
   IDs preserved and nonshared object IDs offset by the subject count.
   Pack subject in the high 32 bits and mapped object in the low 32 bits.
   Sort the unique words in ascending order and write little-endian words.
   Check every forward byte length and SHA-256 against the complete stream.
   Swap the halves and sort for the reverse index. Check exact transpose.
   Both directions for the nine predicates occupy 2,188,192,768 bytes.
2. Expose a read-only Jena Graph over the **entire** mapped HDT. Look up
   each indexed fixed predicate by binary search on the bound endpoint,
   or scan its full table if neither endpoint is bound. For two bound ends,
   test the full pair. Use HDTGraph for every unsupported pattern, including
   wildcard predicates, unknown terms and non-IRI constraints. Return every
   matching triple exactly once. Decode through the mapped dictionary.
   Preserve the original graph size and node universe. Leave paths,
   joins, alternatives, projection and multiplicity to ARQ.
3. Use the four-case order above. Allocate a 4 GiB Java heap and two
   advertised processors per fresh JVM. Enforce a 300-second startup limit,
   1,800-second query budget for the original follow-up, 10-second
   exchange grace and 15-second exit grace. For the eligible extension
   change the query budget to 10,800 seconds and keep the same grace. Require successful exit and exhaustion under 100,000 rows and
   32 MiB of result JSON. Check input and index commitments before and
   after the run. Save incomplete attempts and stop after a failed control.
4. Recheck the complete wire length and digest. Compare the
   [streaming verifier](../../../vldb/verify_select.py) with an independent
   reader sorting compact JSON row vectors by bytes. Start SHA-256 with
   the default Python JSON encoding of the sorted projection names.
   Append LF and each compact row with sorted term keys, once per occurrence.
   Require every projected variable bound. Preserve term kind, lexical form,
   datatype and language tag. Require exact agreement on both row count and
   digest. The worker uses standard ARQ settings. Strictness here concerns
   typed comparison. These checks establish no comparative speed result.
