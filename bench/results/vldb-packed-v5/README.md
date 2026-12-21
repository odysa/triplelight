# Verified scope for the V5 compressed join experiment

This is a local correctness and dispatch diagnostic. It supplies no latency
estimate. The test uses the immutable 1,253,567,798-triple WDBench graph and
the release binaries built from primary revision
`198e542090339656f5ed3cd02a8e35851b1cff90` on Apple silicon. It uses two
Rayon threads, a 1,024 MiB cache and a separate 1,024 MiB query budget,
statistics disabled and no cgroup. Large responses stop at 100,000 rows
or 32 MiB. The engine deadline is 60 seconds with two seconds of transport
grace. The ledger preserves the worker segment for each query. Operating
system page residency is uncontrolled.

The structural screen checks all 2,658 query identities. Of the 681
`multiple_bgps` cases, 184 have a variable occurring in at least two
unary restrictions. There are 61 single-variable and 123 multi-variable
cases. Of the former, 52 have two lists, seven have three and two have
four. All 184 were submitted once per mode. No other WDBench case belongs
to this diagnostic.

| Primary mode | Completed | Memory limit | Row cap | Byte cap | Typed matches |
| --- | ---: | ---: | ---: | ---: | ---: |
| HTTP | 72 | 85 | 10 | 17 | 72 |
| Embedded Rust IDs | 72 | 85 | 27 | 0 | 72 |

The independent Python evaluator checks the fixed cohort on the built
POS and PSO indexes. Its 73 complete typed bags contain 288,229 rows in
total. For each of the remaining 111 cases it proves a lower bound above
100,000 rows, including 84 of 85 primary memory failures and all 27
primary response cap failures. The evaluator processes 94 disconnected
products by independent factors. The recorded 737,418 frame decodes
include verifier cache misses, with no implication for engine I/O.

**At most 73 cases can complete under this row cap.** This is an upper
bound based solely on result cardinality. The byte and memory limits
can still exclude cases below the row cap. On both interfaces the only
primary failure within the row cap is `multiple_bgps/139`. Its independent
typed answer is empty. A completed empty answer is a genuine recovery.
Converting an earlier memory limit to a cap failure remains a failure.

[The primary ledger](wd-main/public.json) records all 368 outcomes and
binary hashes. [The independent reference](reference.json) records the
checked directory identities, per-case factors, lower bounds and typed
digests without exposing query text or answer terms. The verifier reads
the stored graph, so it cannot establish fidelity to the original RDF
conversion. See the [procedure and proof](../../vldb/packed_multi.md)
for exact controls and reproduction.

## Same-binary controls

The candidate release uses the Rust tree at
`03a0b15883b13ecf371dd3c2067ce1b5159ffbe3`. All candidate ledgers use
the same two executable hashes. Each worker starts with an empty process
cache and serves the fixed roster in order. Worker restarts stay visible
in the portable ledgers. Separate HTTP and embedded runs may have
different eviction histories, and a later query may see retained postings.

The candidate crosses multi-list execution off or adaptive with scratch
admission local or borrowed. The disabled control turns off all experimental
execution. Enabled controls share pair ordering and the hybrid two-list
filter. Plain uses ordinary probes for a seed and disables both compressed
paths. Stream builds a projection for the current call. Full permits posting
reuse and resident probes. Adaptive retries a declined packed seed with
ordinary probes. The two local settings also include plain, for a total of
38 mode and policy combinations counting the fresh primary.

To replay all portable ledgers with the independent reference from the
repository root, write into a fresh location.

```sh
r=bench/results/vldb-packed-v5
python3 bench/vldb/wdbench/packed_matrix.py "$r" "$OUT/replayed.json" \
  --reference "$r/reference.json"
cmp "$OUT/replayed.json" "$r/matrix.json"
```

This replay rechecks the frozen roster, worker hashes, budgets, typed
results and disconnected-product thresholds. Recomputing the physical
proof from scratch requires the pinned graph and private query corpus.
The [matrix](matrix.json) records status transitions per case, separate
joins between interfaces and controls, and the provenance of every input.

## Results and limits on attribution

Of 6,992 attempts, all 2,764 completed answers matched the independent
reference. The remaining 4,228 attempts include 3,148 memory limits,
729 row caps and 351 byte caps. There were no timeouts or omitted cases.
These repeated controls have 184 distinct case identities. Treating their
attempts as independent query samples would overstate the evidence.

The ten primary and disabled mode combinations each completed 72 cases.
Every one of the 28 enabled combinations reached 73 and preserved all 72
primary answers. In every enabled arm the additional answer on
`multiple_bgps/139` came from proving an empty repeated-variable pattern
before building a large product. The plain arm does this too. It provides
no evidence that compressed reads caused a completion gain.

For `multiple_bgps/138`, enabled arms changed a memory failure into a byte
cap on HTTP and a row cap on embedded Rust. The same holds for
`multiple_bgps/137` except that full embedded execution with local scratch
still failed on memory in both multi-list controls. A scratch loan changed
those two outcomes to row caps. Both cases have independent over-cap proofs.
Neither loaning nor multi-list filtering increased typed completions across
the twelve paired comparisons for each mechanism.

For the full posting policy the following cells give **completed cases
among cases with that event**. A single query can have several events.
A dash means no activations.

| Interface | Multi-list | Scratch policy | Packed seed | Multi-list filter | Scratch borrowed | Scratch declined |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| HTTP | Off | Local | 12/63 | — | — | — |
| HTTP | Off | Loan | 12/63 | — | — | — |
| HTTP | Adaptive | Local | 12/63 | 6/7 | — | — |
| HTTP | Adaptive | Loan | 12/63 | 6/7 | — | — |
| IDs | Off | Local | 8/67 | — | — | 8/9 |
| IDs | Off | Loan | 12/72 | — | 8/9 | — |
| IDs | Adaptive | Local | 8/67 | 4/4 | — | 10/12 |
| IDs | Adaptive | Loan | 12/72 | 6/7 | 10/12 | — |

A scratch loan recovers several packed *routes* for queries that already
completed by fallback. It does not change the completion ceiling. For the
adaptive full embedded arm, the two borrowed cases without a complete
answer were `multiple_bgps/137` and `multiple_bgps/465`. Each embedded arm
used one worker segment. HTTP used 18 segments when disabled and 20 when
enabled. Segment boundaries matter for retained cache state. This prevents
attributing dispatch differences solely to interface overhead.

## External overlap

A separate comparison uses the Wave 75 Jena pack on the original HDT,
SHA-256 `b5ead0fdf9846d425542df1499404e9be9583204dee5423e32ffeabb4b12ecb9`.
The [mapping scope](../vldb-wave68/scope.json) separates query fragments
insensitive to substitutions from those where substitution effects are
unknown. All modes and arms share the same 70 mutually completed cases
with Jena. All 272,160 rows match by typed bag digest. Of the 70 cases,
69 are mapping-insensitive. The remaining case, `multiple_bgps/328`,
has an affected predicate and 580 rows. A matching digest there provides
only a cross-variant observation.

Jena timed out on `multiple_bgps/209` and `multiple_bgps/139`. It returned
an unsupported blank-node status on `multiple_bgps/450`. For these three
cases the independent built-index answers contain 0, 0 and 16,069 rows
respectively. No pair of failures was counted as agreement. This external
overlap cannot establish equivalence of the two graphs. Reproduce it for
any public ledger by specifying the Jena pack explicitly.

```sh
python3 bench/vldb/wdbench/packed_compare.py \
  "$r/wd-adaptive-loan/public.json" "$JENA" "$OUT/overlap.json"
```
