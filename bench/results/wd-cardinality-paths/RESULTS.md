# Independent path lengths on 1,253,567,798 triples

**The registered 768 MiB attempt failed.** A separate 1,280 MiB
diagnostic reproduced all 24 original typed control lengths and returned
299 of 306 earlier count-only lengths, plus 85 of 151 lengths for queries
where the embedded worker supplied no count. These are independent
calculations of answer cardinality on the derived WDBench graph.
They do not repair a missing response or verify typed bindings.

## Attempt ledger

| Diagnostic stage | Assigned | Exact sizes | Timeouts | Search limit | Syntax refusal |
|---|---:|---:|---:|---:|---:|
| Initial controls | 24 | 23 | 1 | 0 | 0 |
| Initial focus | 306 | 230 | 76 | 0 | 0 |
| Control retry | 1 | 1 | 0 | 0 | 0 |
| Focus retry | 76 | 69 | 6 | 1 | 0 |
| Secondary | 151 | 85 | 58 | 0 | 8 |

The [raw stream](paths.out) records all 558 scheduled attempts for 481
questions. The eight syntax refusals are three cyclic patterns, three
without an eligible seed and two with unsupported nesting. There were
no phase-window exclusions. The retry column was necessary for one
typed control. Every initial attempt stays in the denominator. A
four-second control gate on its own would have failed.

The [comparison](verified.json) found no disagreement in the 34
overlaps with older exact lengths or the 242 prior Jena row-limit
signals. The 299 focus counts match every corresponding incomplete
embedded length. Of 196 path focus assignments, 172 succeeded initially
and 24 on retry. Of 110 C2RPQ focus assignments, 58 succeeded initially
and 45 on retry. In the secondary group the 85 sizes include 76 above
100,000 rows, seven positive sizes at or below that cap, and two empty
results. Both empty results are C2RPQs.

## What changed in the original observation ledger?

The [cumulative replay](cumulative.json) checks the same archived
`full-crjmain` pair throughout. The HTTP denominator includes only
incomplete attempts with a complete recorded result array. The embedded
denominator includes incomplete attempts with an ID count. These
populations can overlap.

| Evidence included so far | Embedded counts of 690 | HTTP array lengths of 116 |
|---|---:|---:|
| Original independent references | 29 | 0 |
| Calibrated direct primary | 386 | 35 |
| Direct supplement | 388 | 35 |
| Larger-heap initial paths | 614 | 106 |
| Add registered retry policy | 682 | 116 |
| Add secondary | 682 | 116 |

The verified numerical observations represent 3,323,818,510 embedded
row occurrences and 26,245,186 HTTP array entries. The eight remaining
embedded lengths cover seven C2RPQs and one ordinary conjunction,
30,951,225 occurrences in total. No other interface or machine is
pooled into these denominators. This table is conditional on all
controls, including the successful retry, and includes no symbolic
projection estimates.

## Work and limits

| Stage | Searches | Visited triples | Discoveries | Peak live entries |
|---|---:|---:|---:|---:|
| Initial | 154,039,813 | 795,187,085 | 123,056,166 | 9,187,386 |
| Retry | 476,267,617 | 953,976,398 | 83,645,469 | 9,354,941 |
| Secondary | 165,353,903 | 1,154,263,195 | 315,733,342 | 35,004,415 |

Retrying 77 questions took over three times the initial stage's search
calls. The diagnostic [resource log](acquisition-resources.txt) records
1,403.10 seconds elapsed and 9,915,875,328 bytes maximum RSS over the
complete acquisition, including mapped pages. The [phase log](acquisition.jsonl)
includes preparation and file verification. All runs used a shared
local host with a single JVM processor and low scheduling priority.

## Method

This campaign is an independent numerical reference on the mapped
WDBench graph. It uses the frozen [path counter and contracts](../../../docs/vldb/cardinality/paths.md).
TripleLight was not rerun. The HDT, FOQ reverse index and 32 Java
dependencies were checked before worker startup. At open, the worker
checked the [55 object-only aliases](../../../docs/vldb/cardinality/hdt.md)
and verified the forward and reverse hits.

```mermaid
flowchart LR
  subgraph Earlier
    J[Jena typed and threshold references] --> S[Score complete answers and lengths separately]
    D[Calibrated direct counts] --> S
  end
  subgraph Addition
    P[Fixed path schedule] --> C[Check against 24 prior typed lengths]
    C --> V[Verify numerical outputs and every status]
    V --> R[Primary]
    V --> T[Independent retry column]
    V --> F[Secondary]
    R --> L[Cumulative length checks only]
    T --> L
    F --> L
    S --> L
  end
```

The failed first acquisition used the exact public
[00319ac2e8a121560bff71f428e5fb2cdcd97ae5](https://github.com/odysa/triplelight/commit/00319ac2e8a121560bff71f428e5fb2cdcd97ae5)
before the later native endpoint work. The [registration](registration.json)
sets the graph, query text commitments, control and assignment order,
limits and deterministic policy for retries. The later projection
predictions are a separate analysis and never inform this worker.

For each question, `primary` gets up to four seconds. Only a primary
expiration or the registered search, visit or discovery ceilings trigger
a `repeat` with up to twenty seconds. The distinct `secondary` panel has
four seconds per assignment and no repeat. The phase ceilings are
1,360, 1,450 and 1,550 seconds from the same JVM schedule origin, with
an outer 1,650-second process timeout. A `window` code means that the
global phase deadline had already expired. A refusal or failed stage
has no size, including when some internal subexpressions completed.

This counter reuses completed subtree results in one JVM. An attempt
can benefit from earlier work, even from a previous partial attempt.
Completed products, hitting an operator budget and overflowing signed
64-bit arithmetic are distinct outcomes. The `visits` field counts
enumerated iterator hits within the registered implementation. The
peak queue measure is the largest simultaneous number of endpoint
entries. Each status retains its own work. No elapsed time here is a
native query benchmark, cold-start comparison or cache-speed estimate.

## Failed preregistered run

The registered 768 MiB worker began at 01:43:03 UTC on 22 December.
It wrote 57 complete primary records before the JVM terminated with
`OutOfMemoryError: Java heap space` and exit code 3. No terminal count
record exists. We retain [the incomplete stream](failed.partial), the
[preparation and failure log](failed.jsonl), and [stderr](failed-stderr.txt)
with only the checkout root removed. The original private stderr digest
is retained in the failure summary. The stream has 47 counts and 10
timeouts, including 22 count and two timeout controls. **No answer from
this process enters any comparison.** The wall time was 109.60 seconds
and maximum RSS 7,678,132,224 bytes, including mapped pages.

The next assigned pattern was the first repeated two-step body. In the
reverse orientation its first state expands to an interior state. The
[queue](../../../bench/vldb/crj/reference/volume/VolumeReach.java)
allocates a second visited bitmap on first use of such a state. The
graph has 92,498,623 subject codes and 305,877,616 object codes. Including
the reserved absent codes gives a bitmap payload of

$$
8\left(\left\lfloor\frac{92{,}498{,}623+305{,}877{,}616+65{,}536}{64}\right\rfloor+1\right)
=49{,}805{,}224\ \text{bytes}.
$$

The largest completed attempt already used 9,187,338 queue entries.
Allocated queue pages persist in the JVM. The bitmap is a plausible
extra allocation at this point. The JVM did not report an allocation
stack, so the exact failing allocation is unknown.

## Separate larger-heap diagnostic

A [one-flag launcher](../../../docs/vldb/cardinality/volume_heap.py)
was committed locally as `2595aa8b4ff27582639d5dea339bc027594cb5fb`
before opening a second process at 01:46:11 UTC. The change from 768 to
1,280 MiB applies only to the mapped worker. The syntax rehearsal uses
the original heap. The second launch rehashes both input files and
restarts the complete schedule in a new JVM. The Java code, caps on
active entries, inputs, clocks, retry policy and all 24 typed controls
are identical. The [additional receipt](heap.json) distinguishes this
diagnostic from the failed preregistered acquisition.

Since the earlier attempt read these files minutes before, the second
process may encounter a warmer filesystem cache. The two attempts are
unsuitable for estimating the causal effect of heap size on runtime.
The registered manifest identifies the original worker and limits.
The separate heap receipt is required to interpret every result here.

To replay the follow-up against verified inputs and the original failure
digest, use the same paths as in [the protocol](README.md) and a new
output directory.

```bash
p=docs.vldb.cardinality
r=bench/results/wd-cardinality-paths
python3 -B -m "$p.volume_heap" "$source" "$tool" "$hdt" "$index" "$fresh" "$r/failed.partial"
python3 -B -m "$p.volume_comparison" "$fresh"
```

## Admission and reproducibility

The [published checks](../../../docs/vldb/cardinality/volume_checked.py)
are specific to these exact numerical receipts. The [original comparison](../../../docs/vldb/cardinality/volume_comparison.py)
is the command to run on a **new** acquisition. It admits sizes only
after verifying the typed controls, including a permitted retry if
necessary. A fresh schedule can have different statuses or retry order
because the clocks are real. Retain every attempt.

The cumulative ledger uses the original twelve-job observation packet.
Calibrated direct numerical evidence and its two separate supplementary
answers enter before the path stages. Both initial direct control gates
remain [failed](../wd-cardinality-hdt/RESULTS.md). The later admission is
conditional on its additional control. The legacy score format accepts
unsigned 64-bit observations. Three direct cardinalities wider than
that range are absent from the length ledger. None has a native count
or complete HTTP array in any of the original profiles.

Use the [input and acquisition protocol](README.md) for a fresh run.
The following offline checks use no large graph.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-paths
p=docs.vldb.cardinality
shasum -a 256 -c "$r/SHA256SUMS"
shasum -a 256 -c "$r/actual.SHA256SUMS"
python3 -B -m unittest "$p.test_volume" "$p.test_volume_checked"
python3 -B -m "$p.volume_comparison" | cmp - "$r/verified.json"
python3 -B -m "$p.volume_checked" | cmp - "$r/cumulative.json"
```

Use `volume_checked.counts()` for the primary sizes and
`volume_checked.counts(include_repeat=True, include_secondary=True)`
to include both additional groups. The method-preserving variant is
`volume_checked.sources`. These functions provide exact **lengths**
conditional on the independent counter and verification gate.
They do not certify individual terms, query ordering, a successful
HTTP transfer or the contents of incomplete result bags.
