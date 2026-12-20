# Which memory refusals can still fit the answer cap?

In the [full meeting sweeps](crj-corpus-meeting.md), **752 of 2,658**
queries drew a memory refusal in both the embedded and HTTP workers.
For 751, the two frozen main controls and the embedded observer also
reported memory limits. The remaining slot, `multiple_bgps/273`, timed
out in the main and observer embedded runs.

A lower bound above 100,000 rows excludes a complete answer under the
current protocol even if the engine eventually needs zero intermediate
memory. The [ledger](../bench/results/crj-corpus/memory/summary.json)
establishes this for **411 of 752** slots. The other 341 include six
with small or empty bags, one small answer containing blank nodes and
334 unresolved slots. No attempt status changes. The 32 MiB body cap,
60 s deadline and complete typed-answer check remain separate obstacles.

| Family | Common meeting refusals | Disconnected mandatory part | Proved over row cap |
| --- | ---: | ---: | ---: |
| Single BGP | 3 | 0 | 3 |
| Multiple BGP | 369 | 346 | 242 |
| OPTIONAL | 232 | 115 | 100 |
| Paths | 54 | 0 | 32 |
| Conjunctive paths | 94 | 69 | 34 |

## Incremental evidence

Each row shows the slots first resolved by that stage. A later stage
may also resolve a previously classified slot. Times are **sums of
recorded request wall clocks** from the original trials. They exclude
worker launch gaps and contain failures. They do not measure the probes
or indicate recoverable runtime.

| First sufficient evidence | Slots | Embedded s | HTTP s |
| --- | ---: | ---: | ---: |
| Exact single factors and products | 193 | 3.169 | 3.286 |
| Mandatory factors and single-edge path witnesses | 138 | 376.999 | 335.831 |
| Bounded common-center witnesses | 72 | 9.700 | 9.669 |
| Correlated product witness | 1 | 50.930 | 55.239 |
| Identity paths over the graph domain | 5 | 74.896 | 66.611 |
| Independent HDT counts | 2 | 23.092 | 21.364 |
| **All over-cap cases** | **411** | **538.786** | **491.999** |
| All joint refusals | 752 | 833.676 | 767.906 |

Over-cap slots account for 64.63% and 64.07% of these measured intervals
respectively. Exact independent products represent many failures but very
little of the observed time. The more promising targets for completion
are selective factors with expensive intermediate expansions.

```mermaid
flowchart LR
  subgraph Before
    A[Two memory refusals] --> B[Unknown answer size]
  end
  subgraph Offline_audit
    B --> D[Verify exact query and snapshot identities]
    D --> E[Stored-order prefix counts]
    E --> F[Bounded support intersections]
    F --> G[Independent counts and typed controls]
    G --> H[Proved over limit]
    G --> I[Small or empty]
    G --> J[Unresolved]
  end
```

## Sound partial answers to a cardinality question

The five input files have pinned hashes. The wrapper is `SELECT *`,
without aggregates, limits or duplicate elimination. The checks below
apply to this restricted fragment. The audit never turns a lower bound
into an answer.

* Partition a mandatory BGP by shared variables. A disconnected product
  multiplies bag cardinalities. An empty component makes the entire
  product empty, even if other components remain uncertain. An isolated
  triple with no repeated variable has exactly the stored prefix count.
* When a component has one shared variable, seek in its sorted supports.
  Advance the common lower bound to the greatest successor. Exhaustion
  proves emptiness. On a common key, bind every occurrence and multiply
  the remaining private counts. This one term is a lower bound on the
  sum over keys. A singleton driving relation also makes it exact.
  After five rounds or if more than one shared variable remains, keep
  the unresolved portion at zero. Never treat a repeated free column as
  independent.
* A trailing OPTIONAL sequence preserves at least one extension per
  left row. Keeping only its inner matches throughout also gives a
  subbag. Use the larger of these bounds. Arbitrary omissions of optional
  groups could instead create spurious extensions via unbound variables.
* For a path, select one oriented label sufficient for a positive
  one-edge match. In a sequence all other factors must accept length
  zero. The concrete edge supplies both required graph nodes. This gives
  at most one selected witness per endpoint pair and avoids multiplying
  hidden walks. Take the maximum over competing choices. A standalone
  nullable path with variable endpoints also contains the identity
  relation on all 364,795,285 graph nodes, including equal endpoints.
  The [HDT role counts](../bench/results/crj-closed/oversize-hdt.json)
  independently establish the domain size.

The implementation uses Python integers for cardinality products and
only SPO, OSP, PSO and POS count or successor requests. The offline replay
requires 1,046 dictionary resolutions, 1,705 counts and 15,688 seeks
under a fresh 8,192-entry request cache. These are deterministic cache
misses against the previously captured local prefix replies. They count
logical index requests, not physical disk reads. The Python driver limits
the probe to 60,000 commands and 90 s, with a 16 MiB Rust index cache and
a sampled 2 GiB RSS guard. This guard can miss brief peaks. No graph scan,
query execution or response materialization is part of this read-only
probe.

## A repeated role can certify a large correlated product

The ten-pattern `multiple_bgps/273` has three binary roles \(A,B,C\).
Let \(a_w(z)=|\{u:C(w,u)\land A(u,z)\}|\),
\(d_w=|B(w,*)|\), \(s_w=\sum_{z\in B(w,*)}a_w(z)\), and
\(f_v=\sum_y a_v(y)|B^{-1}(y)|\). The exact number of rows is

\[
 \sum_w d_w s_w \sum_z a_w(z)\sum_{v\in B^{-1}(z)} f_v .
\]

Fixing the central term \(w\) leaves three independent choices. The
free leaf contributes \(d_w\). A closed two-edge walk contributes
\(s_w\). A second walk chooses \(z\) through one of \(a_w(z)\)
middle terms, then \(v\) and its fringe with \(f_v\) extensions.
Shared middle values reached by different assignments keep their
multiplicities. This is a counting identity for this shape only.

For a lower bound, discover a subset \(T_w\) of triples \((w,u,z)\)
satisfying all three roles. A diagonal restriction \(v=w\) proves
\(\sum_w d_w |T_w|^2 \sum_{(w,u,z)\in T_w}|B^{-1}(z)|\).
Allowing other predecessors uses the same prefix with a larger witness
space. Each selected \(u,z\) contributes its own predecessor sum.
Store the computed \(f_v\) once, including a zero result, and reuse it
for each occurrence of \(v\). A partial fringe uses at most 18 successors
at each of two levels. Updating the score per neighbor allows stopping
as soon as it crosses the cap.

The [redacted trace](../bench/results/crj-corpus/memory/proofs.json.gz)
crosses after 1,487 driver pairs, 14 sampled centers and 450 neighbor
visits to 432 distinct memo keys. The diagonal proves only **637** rows.
The table truncates each neighbor list on this same trace. A list prefix
can be insufficient even when the full output is too large.

| Maximum neighbors per occurrence | Certified lower bound |
| ---: | ---: |
| 1 | 3,428 |
| 8 | 30,303 |
| 32 | 59,722 |
| 64 | 86,417 |
| 128 | 100,135 |
| 256 | 100,135 |

These are retrospective sensitivity checks. The procedure stopped before
using the entire 256-neighbor allowance. The arithmetic proves existence
of enough assignments. It neither establishes the exact total nor
implements an answer-cap bypass for workers. This factorization uses
ordinary nonnegative join sums and products. It makes no optimality or
competitive claim.

## Correctness and limits

The [control ledger](../bench/results/crj-corpus/memory/proofs.json.gz)
contains all 588 other plain BGP requests with recorded embedded meeting
row counts. All 321 exact metadata results agree, including 224 typed
answers, 96 row overflows and one unsupported blank-node answer. Every
remaining lower bound is below or equal to its measured cardinality.

For `multiple_bgps/171` the endpoint supports of two large relations
are disjoint. The exact bag is empty. The existing independent controls
also establish 0, 0, 183 and 1,445 typed rows for `c2rpqs/6`,
`c2rpqs/152`, `c2rpqs/217` and `c2rpqs/273` and 92 for `paths/201`.
The [open-path control](../bench/results/crj-open/independent-700k.json)
reports 39,251 rows including blank nodes for `paths/143`. This is
distinct from `c2rpqs/143`. Counts alone provide no typed credit.

The private commands and term IDs remain local. The public projection
retains only query keys, sizes, flags, count arithmetic, ordinal
discovery events and hashes. The public verifier checks arithmetic,
budgets, control consistency, source identities and every selected slot
against both frozen interfaces. Establishing that the redacted factors
came from the graph requires reproducing the private probe. The
correlated shape, budgets and expansions were selected after inspecting
the failures. Holdout performance and generality are open questions.

## Reproduce

```sh
b=bench/results/crj-corpus
c=bench/vldb/crj
v=bench/vldb/wdbench
python3 -B "$c/corpus_memory.py" "$b" --verify "$b/memory/summary.json"
python3 -B -m unittest discover -s "$c" -p test_corpus_memory.py
cargo test --locked --manifest-path "$v/Cargo.toml" --example crj_memory_probe

# Optional graph-level reproduction on the frozen private inputs.
cargo build --release --locked --manifest-path "$v/Cargo.toml" --example crj_memory_probe
python3 -B "$c/corpus_memory_pack.py" "$b" "$SOURCE" "$STORE" \
  "$v/target/release/examples/crj_memory_probe"
```

Use the exact private WDBench checkout for `SOURCE` and the corresponding
four-order derived snapshot for `STORE`. The packer refuses to replace
existing evidence if a regenerated uncompressed byte differs.
