# A supplemental HDT size reference for a disconnected SELECT

The [component roster](runtime-component-plan.md) stays frozen. One of its
twenty requests lacks a size or typed answer after the
[secondary HDT diagnostic](../bench/results/wd-cardinality-paths/capture.json).
The [supplement](../bench/results/runtime-accounting/component/reference-plan.json)
fixes exactly that query at zero-based ordinal 444 of the existing HDT
path schedule. A SHA-256 commitment to the UTF-8 case key and the
earlier registration identify the input without publishing its text.
The source and complete path payload hashes are checked before acquisition.

The original 768 MiB JVM exited prematurely. No result from that JVM
is admitted. The second 1,280 MiB run recorded a four-second secondary
timeout on this request after 4,343,808 searches, 5,199,449 visits
and 5,856 reachable nodes. Preserve that failure. This post hoc experiment
has a 90-second query limit, a 130-second process limit and the same
1,280 MiB heap as the second run. A successful count here cannot turn
either earlier attempt into a success.

```text
Earlier path counter
  Parsed forest → anchored path count × nested pair lookups with memoization

One registered diagnostic
  Full SELECT → validate four atoms, five distinct variables, two components
                      ├─ anchored star → reachable set → outgoing count X
                      └─ path-free chain → two degree scans → pair count Y
                                   ↓
                        exact integer product X·Y
```

## Invariant

Use the original default graph and the same independently mapped HDT
as the path references. For anonymous predicates A, B, C, D and anchor
t the shape is `x A y`, `m B z`, `i C m`, `x D* t`. The traversal starts
at t, includes the zero-length endpoint and visits each reverse-reachable
vertex once. Summing outgoing A edges at these vertices gives X, including
each distinct binding for y. For each possible middle m, multiply its
B out-degree by its C in-degree and sum to obtain Y. A middle must
occur in both roles, so the shared subject and object dictionary prefix
covers every contributor. Two scans suffice. Store a checked 32-bit
degree for each shared ID and one unused slot. With 33,580,954 shared
terms the array payload occupies 134,323,820 bytes. This excludes the
JVM, the reachability workspace, file mappings and object headers.

The variable sets are disjoint, all conditions are mandatory, and the
query projects every variable without duplicate elimination. The bag
size is X·Y even if the predicates coincide, distinct variables bind
equal terms or the chain uses a self-loop. Both factors use checked
arithmetic. Multiply their complete values with arbitrary-precision
integers. Never infer a zero, a bound or a partial size from an aborted
acquisition. This procedure checks cardinality only. It cannot certify
a typed answer or the runtime of any engine.

With d discoveries, one complete traversal requires at least d−1 matched
edge visits, plus X visits for the outgoing matches. For b and c hits
from the two chain scans, Y ≤ bc ≤ (b+c)²/4. The offline verifier checks
these inequalities against the retained visit count as well as integer
products, bounds, worker hashes and canonical framing. The test fixtures
check cycles, equal predicates, reflexive paths, absent terms and role
boundaries by direct enumeration. Alias, scope and syntax changes must
fail before reading the graph.

## Reproduction

Use a fresh private directory, the checksum-pinned WDBench source,
its raw HDT, the existing verified reverse index directory and the
Java tool directory containing the 32 registered libraries. Set
`STOP` to the last allowed Unix second on a reserved machine.
Only the acquisition command reads the large graph. The Java fixture
tests require the specified tool directory. The remaining tests and
plan check use repository files alone.

```sh
set -eo pipefail
umask 077
r=bench/results/runtime-accounting/component
p=docs.vldb.cardinality.component_reference
python3 -B -m "$p" plan | cmp - "$r/reference-plan.json"
COMPONENT_HDT_TOOL="$TOOL" python3 -B -m unittest docs.vldb.cardinality.test_component_reference
nice -n 15 python3 -B -m "$p" acquire "$WDBENCH" "$TOOL" "$HDT" "$INDEX" "$PRIVATE/run" --stop "$STOP"
python3 -B -m "$p" verify "$PRIVATE/run"
```

The [worker](../bench/vldb/component_flow/reference/ComponentReference.java)
runs once with a serial garbage collector and one active processor.
The [controller](vldb/cardinality/component_reference.py) preserves its
private attempt journal, source digest, compiler and JVM streams.
Keep standard error and input data private. Only complete anonymous
numeric output and its checked receipt are suitable for publication.
Shared-host runs support no latency, throughput or cache-state claim.

## Independent audit before the real component panel

This [frozen profile](../bench/results/runtime-accounting/component/profile-before.json)
precedes the new acquisition. The ordinary HDT supplement provides
one typed answer. The 1,280 MiB path diagnostic provides one primary
and 17 secondary counts. None of these 19 results is empty. The
remaining case is the timed-out SELECT above. Replaying the source
requires the private 20-key roster from the component plan.

| Original stratum | Above 100,000 rows | Positive, at most 100,000 | Unknown |
|---|---:|---:|---:|
| Unresolved joint memory refusals | 12 | 0 | 1 |
| Index witness over the cap | 4 | 0 | 0 |
| Other controls | 1 | 2 | 0 |

Consequently only one historical joint refusal can still be recovered
by an emptiness check in this panel. Even if all twenty queries trigger
the guard, activation alone cannot establish a recovery. In particular,
a witness for the path component does not establish the existence of
an independent row. An empty-component certificate conflicts with
any independently positive cardinality.

The [auditor](vldb/cardinality/component_audit.py) preserves the previous
strata and assigns numeric credit only for a successful frame or a
completed result that exceeded the row or byte cap. Error counters,
timeouts and incomplete frames supply no size. An ordinary typed
comparison requires a separately referenced bag with matching row
count and digest. A matching length alone earns no typed credit.
The audit preserves both gains and losses versus the same worker
with the check disabled.

```sh
a=docs.vldb.cardinality.component_audit
python3 -B -m unittest docs.vldb.cardinality.test_component_audit
python3 -B -m "$a" profile "$WDBENCH" "$keys" | cmp - "$r/profile-before.json"
python3 -B -m "$a" profile "$WDBENCH" "$keys" --supplement "$PRIVATE/run"
```
