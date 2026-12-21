# What factorized demand and fan masks save on WDBench query 143

The same typed answer appeared in all 11 runs of `c2rpqs/143`.
Factorizing its candidate stream removed 731,872,056 bytes from
each measured CRJ peak. Exact neighborhood masks then skipped just
over half the calls to the pair tester. They saved **zero traversal
events**. Restricting a cached matrix to a subset skipped fewer calls
than exact matching in both measured search modes.

This is one embedded query on the 1,253,567,798-triple derived store.
The [ledger](../bench/results/crj-posting-fan/ledger.json.gz) contains
the work counters, input digests and typed signatures. Every run matched
the prior [independent HDT answer](../bench/results/crj-reference/independent-v1.json)
of 709,993 rows, with duplicates retained. The
[verifier](../bench/vldb/crj/posting_fan.py) compares all non-memory
traversal counters with the staged [relay census](crj-posting-relay.md).
A full-sweep attempt with a different time or output limit remains a
separate observation.

## Demand and charge accounting

A center with \(k\) neighbors requests \(k^2\) ordered Boolean tests,
including diagonal pairs. Repeated pairs represent distinct witnesses.
There were 15,207,731 demand rows and 413,014 distinct ordered pairs.
The latter cover only 0.1594% of the 259,081,216 combinations of the
16,096 source and 16,096 target values. A producer can enumerate one
center at a time, retain pair verdicts, and emit each center's own
matching rows. It need never stage all input bindings simultaneously.

```mermaid
flowchart LR
  subgraph Before
    I[Input row vectors] --> C[CRJ decisions]
    C --> B[One replay bit per row]
    B --> O[Retained bindings]
  end
  subgraph After
    G[One center group] --> M{Optional mask hit}
    M -->|No| D[CRJ decisions]
    D --> V[Matching positions]
    M -->|Yes| V
    V --> R[Emit this center's bindings]
  end
```

The first three comparisons used the same `ids-relay1` executable for
both arms. The staged reference was the sixth request of a ten-query
process. Each factorized capture was a fresh one-query process with
`TL_CRJ_FACTOR=1`.

| Policy | Staged CRJ peak B | Staged scratch B | Factorized CRJ peak B | Events | Edges |
| --- | ---: | ---: | ---: | ---: | ---: |
| meeting | 764,115,768 | 34,144,680 | 32,243,712 | 647,158 | 402,522 |
| closure-meeting | 762,936,120 | 32,965,032 | 31,064,064 | 591,468 | 365,120 |
| relay-meeting | 760,970,040 | 30,998,952 | 29,097,984 | 468,670 | 283,397 |

For each staged trace the reported input charge was 729,971,088 bytes,
exactly \(48N\) for \(N=15{,}207{,}731\). This is the measured sum for
row vector capacity and term storage on this query and build.
The replay bit vector accounts for \(8\lceil N/64\rceil=1{,}900{,}968\)
bytes. In every comparison,

\[
  \text{staged peak}
  =\text{staged input} + \text{staged scratch}
  =48N + 8\lceil N/64\rceil + \text{factorized CRJ peak}.
\]

This reconciles the internal meter exactly. It leaves group buffers,
separate directory reservations, output rows, allocation overhead,
the rest of the process and the operating system outside the inferred
savings. The comparison cannot establish a reduction in process RSS.

## A negative result for submatrix reuse

The second build, `ids-fan1`, ran two policies with four factor modes
each. Its plain factorized controls agree with the earlier worker in
every reported CRJ counter. A mask entry stores eight ordered term
slots and 64 verdict bits. Full identity checks precede reuse.
Singleton and exact lookup hash the group, while restriction hashes its
first term and can project a proper anchored subset. Every miss fills
the selected direct-mapped entry. The captured directory reservation
was 4,096 × 72 = 294,912 bytes in each masked run, reported separately
from the unchanged CRJ peak.

| Search | Mask | Fills | Hits | Projections | Pair calls skipped | Pair calls left |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| meeting | off | 0 | 0 | 0 | 0 | 15,207,731 |
| meeting | singleton | 90,849 | 5,061,485 | 0 | 5,061,485 | 10,146,246 |
| meeting | exact | 903,873 | 5,561,051 | 0 | 8,102,425 | 7,105,306 |
| meeting | restrict | 1,054,135 | 5,410,789 | 4,970,157 | 6,600,968 | 8,606,763 |
| relay-meeting | off | 0 | 0 | 0 | 0 | 15,207,731 |
| relay-meeting | singleton | 65,410 | 5,086,924 | 0 | 5,086,924 | 10,120,807 |
| relay-meeting | exact | 855,012 | 5,609,912 | 0 | 8,149,197 | 7,058,534 |
| relay-meeting | restrict | 1,068,608 | 5,396,316 | 4,823,802 | 6,573,915 | 8,633,816 |

Fill plus hit counts give 5,152,334 singleton groups and 6,464,924
groups of widths one through eight. Larger groups follow the ordinary
factorized path. Each hit skips \(k^2\) calls for its current group,
while the first verdict for every distinct pair still requires CRJ.
The directory only avoids revisiting known decisions.

### How much work can the projections represent?

Let \(H\) be hits, \(K\) skipped calls and \(R\) projections. Since
\(K-H=\sum_{\text{hits}}(k^2-1)\), every nonsingleton hit contributes
at least three. Among all hits at most \(\lfloor(K-H)/3\rfloor\) can
have width above one. Projections are a subset of hits, so at least

\[
   \max\{0,R-\lfloor(K-H)/3\rfloor\}
\]

projections concern a singleton. This lower bound needs no estimate of
the width histogram. It implies at least 4,573,431 singleton projections
for meeting (92.02%) and 4,431,269 for relay-meeting (91.86%).
A high projection count can mostly represent a single reused bit.

### Price sensitivity

Let a pair call cost one, a directory lookup cost \(p\), a fill cost
\(q\) extra and a projection cost \(r\) extra. For \(L\) lookups and
\(F\) fills the modeled work is \(N-K+pL+qF+rR\). Prices are
nonnegative. Traversal and result emission are held fixed.

Restriction incurred 1,501,457 more pair calls and 150,262 more fills
under meeting. The corresponding differences under relay-meeting
were 1,575,282 and 213,596. Lookup counts were identical to exact
matching. Thus under common per-operation prices exact matching
strictly dominates restriction on these traces. An anchor hash might
be cheaper. With free fills and projections it would need to save
at least 0.2322 or 0.2437 pair-call equivalents per lookup respectively
to close the gap.

The [report](../bench/results/crj-posting-fan/report.json) retains the
exact closed intervals and ties for two price choices.

* At \(p=q=r\), exact matching minimizes counted work up to
  \(8102425/7368797\) for meeting and \(8149197/7319936\) for relay.
  Above those thresholds, plain factorized execution wins.
* At \(p=r=0\), singleton becomes optimal for fill prices between
  \(760235/203256\) and \(460135/8259\) for meeting. For relay the
  interval is \(3062273/789602\) through \(2543462/32705\).

Each hash map uses a random process seed. Collisions, fills and hits
can change across executions. These single captures support neither
a causal claim about the search policy's effect on hit rates nor a
runtime recommendation. The cost model treats each class of operation
uniformly. It omits width-dependent hash, copy and bit extraction costs.
Repeating across seeds and separating singleton from wider groups would
test whether competition for entries explains the result.

## Integration boundary

The measured worker used the earlier producer-owned cache. The release
keeps proof lookup, accounting and mask lifetimes together inside CRJ.
The producer supplies a scan callback and creates the final bindings.
A rejected cache allocation invokes ordinary pair tests. With diagnostics
enabled the release also times the whole masked scan. Its timer differs
from the one in the archived worker, whose timings are excluded. The
[whole-query regression](../tests/query/paths/reachability.rs) runs
with each reuse policy in CI.

## Replay

```sh
c=bench/vldb/crj
r=bench/results/crj-posting-fan
python3 -B "$c/posting_fan.py" report "$r/ledger.json.gz" --verify "$r/report.json"
python3 -B -m unittest discover -s "$c" -p 'test_posting_*.py'
```

The verifier replays the preceding staged ledger, all eleven typed
comparisons and the price analysis. Tests also enumerate all hit
sequences through length four over widths 1, 2, 3, 7 and 8 with every
allowed projection flag to check the bound.

For a fresh run, build `wdbench-ids` in release mode using
`bench/vldb/wdbench/Cargo.toml`. Place binaries from revisions
`b09ac5f90380ad13d1e87045fc55317ba410835f` and
`0aa977a4c623321f0528ec22d7ed580ec7415b09` under the names
`ids-relay1` and `ids-fan1` in the worker directory. Use the same
source checkout, query and store hashes, resource settings and caps
as the [relay census](crj-posting-relay.md). Choose an unused private
directory and ledger path.

```sh
python3 -B "$c/posting_fan.py" capture --source "$source" --store "$store" \
    --workers "$workers" --private "$private" "$ledger"
python3 -B "$c/posting_fan.py" report "$ledger"
```

A fresh run records its own build digests and any unexplained difference
from the frozen staging decomposition. It still checks the typed bags
and repeated traversal work. The `pack` command uses the original
logs and pinned binaries. The original logs identify the search arm
and mask counters. Factor mode attribution also uses the driver slots,
since the dispatch did not record each environment setting separately.
The public evidence omits timings, local paths, text, bindings and raw
term identifiers.
