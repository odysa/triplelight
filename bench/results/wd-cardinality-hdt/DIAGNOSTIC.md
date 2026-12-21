# Residual control after extending limits

**Neither the primary nor the extended-limit control gate passed.**
The original six supported subject controls all match. The chronological
interpreter returned the correct size on twelve of thirteen supported
controls. The same remaining typed control, `multiple_bgps/17`, timed
out at both the primary and diagnostic limits. The unsupported nested
control remains a separate syntax refusal.

The first diagnostic was pinned at
`28e3e326866b8fd3a3528c8952790342643224fc` before launch. The
[plan and first measurements](PRIMARY.md) are unchanged. The diagnostic
used a fresh JVM on the same local machine. Raw elapsed figures are
shared-host diagnostics with potentially warm file pages. The full
four-row record and its work counters remain in `diagnostic.out`.
Successful additional counts do not upgrade any original status.

Run time was 23:22:11 to 23:28:11 UTC on 2026-12-21. The diagnostic
receipt has SHA-256
`f41e355a6fd5e3560b15aa40590ae8beff3db869763fc4c99b028e90128db54d`.

| Case | Sixfold status | HDT searches | Hits visited |
|---|---|---:|---:|
| multiple_bgps/17 | Timeout | 51,159,040 | 93,082,755 |
| opts/361 | Count | 18,710,912 | 16,798,147 |
| multiple_bgps/604 | Timeout | 59,783,168 | 60,103,886 |
| opts/349 | Count | 24,100,154 | 27,927,848 |

Two of the four refused sizes became available. Neither is the typed
control, so the extended gate remains closed. The independently
calibrated subject scan is available as `checked.subject_counts`.

## Second diagnostic, selected after the first

There is a structural issue in the six-atom control. The first local
priority favors a constant object on the initial atom, even if that class
restriction has many members. A linking atom with two variable endpoints
has lower initial priority. The regular class-first plan reached its
deadline. Compare two alternatives, leaving the query unmodified. The
following is an anonymous representation in parsed triple order. Letters
for constants do not identify RDF terms.

```text
0   s P a
1   t P b
2   s Q t
3   s R K
4   t R K
5   b T a
```

Each capital letter denotes an IRI and each lowercase letter a variable.
The first alternative starts with atom 2 linking the two class members.
The second starts with atom 5 linking their two values. The
[driver](../../../docs/vldb/cardinality/first_edge.py) checks the complete
anonymized shape, original syntax registration, prior measurement digests
and second timeout. It passes two copies of exactly the same original
query in one input stream. Each evaluator starts with fresh planning
and memo tables. These two forced choices operate only on the mandatory
BGP. Neither moves an optional or omits an equality. The remaining atoms,
iterator compatibility tests, fallback and arithmetic use the registered
logic. Triggering the mandatory order override in any other query is
outside this experiment.

Each invocation has a 180 second cooperative ceiling, 180 million
searches and 1.35 billion visited hits. The JVM has a 420 second outer
wall guard, one active processor and 768 MiB heap. The first-order and
limit changes preclude an attribution of performance to either factor.
The fixed alternative order and shared mappings further preclude a
timing comparison. The first two gates remain failed whatever the
outcome. If either alternative supplies a size, it must equal the
preexisting independently typed control length. Any contradiction
prevents accepting the broader residual record. A timeout cannot certify
a size. Control-only rereadings do not add observations to the original
worker ledger.

```mermaid
flowchart LR
    A[Class restriction first] --> T[20 s timeout]
    T --> C[120 s timeout]
    C --> U[Link the two class members first]
    C --> V[Link their values first]
    U --> W[Separate control comparison]
    V --> W
    I[Earlier independently typed control length] --> W
```

The two query lines have SHA-256
`16fbb2d4acc9a8cd06bc9e927bf5656a8e7a3cc1f9e5d0c93efb58ab9dfcee3c`.
The class and value links use distinct measurement positions regardless
of earlier success. No retry replaces a failure.

## Replay

Use the [prerequisite setup](README.md). The deliberately missing control
continues to yield exit code 1 in the second gate. Its output and the
exact computation must both match.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-hdt
shasum -a 256 -c "$r/diagnostic.SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_first_edge
rc=0
python3 -B -m docs.vldb.cardinality.checked > "$SCRATCH/checked.json" || rc=$?
test "$rc" = 1
cmp "$SCRATCH/checked.json" "$r/checked.json"
umask 077
nice -n 10 python3 -B -m docs.vldb.cardinality.first_edge \
  "$WDBENCH" "$TOOL" "$HDT" "$INDEX" "$SCRATCH/order"
```
