# Ordered prefix sharing for two arms of a path join

An equal-predicate fan forms the bag of bindings of `(c,p,x) (c,p,y)`,
filtered by one Boolean path between `x` and `y`. On WDBench `c2rpqs/143`
the nested loops visit **15,207,731** positions. Interning ordered
prefixes leaves **2,815,825** visits to the reachability interface,
including repeated requests. All **413,014** distinct requests still
occur in their original order. This is a result about the producer.
The path search, storage reads and complete answer emission have
separate costs.

## Contract

Consider one immutable snapshot, active graph and predicate. Use one
fixed path expression and one orientation throughout the batch. The
runtime specialization requires two triples with the same known
predicate and center, three distinct variable slots, an initially
unbound row, and an eligible fixed-endpoint reachability selection.
The path contributes a Boolean for each bound pair. A path that
enumerates witnesses or binds further variables needs a different proof.

One PSO scan gives an ordered sequence of centers. Each center `c` has a
nonempty ordered word `a₁…aₙ` of object IDs. Include every position
`(i,j)` in outer-`i`, inner-`j` order, including diagonals. The request
is `(aᵢ,aⱼ)` or `(aⱼ,aᵢ)` according to the variables in the path.
The projected values for `(c,x,y)` always remain `(c,aᵢ,aⱼ)`. Neither
sorting the demands nor reversing the loops is valid for a scheduler
whose behavior depends on first encounters. This order is the baseline
producer's order, independent of any SPARQL `ORDER BY` guarantee.

```mermaid
flowchart LR
  subgraph Baseline
    words["PSO groups"] --> square["All n² positions"] --> table["Distinct requests"]
  end
  subgraph Prefix
    scan["Same groups"] --> trie["Intern ordered words"]
    trie --> exposed["Exposed positions in loop order"] --> demands["Same distinct requests"]
    demands --> immediate["Immediate answer bits"]
    demands --> staged["Schedule then paint"]
    trie --> tape["Ordered center tape"] --> staged
    immediate --> output["Ordered accepted bindings"]
    staged --> output
  end
```

## Why the count is exact

Intern each edge by its complete key `(parent ordinal, term ID)`. A
hash collision cannot identify distinct edges. Before processing a
word let `p` be its longest previously interned prefix length. All
`p²` positions whose two indices are at most `p` already occurred
together in one earlier word, possibly in separate rows. The earlier
word may be longer than `p`, and the trie node at depth `p` need never
have been a terminal. Inductively all these requests are already in
the table, whether first encountered directly or skipped by the same
argument on an earlier word.

Skip exactly the positions where both indices are at most `p`. At
each row keep the old loop order for all remaining entries. Every
removed request has an earlier retained occurrence, so projecting
either stream onto first occurrences gives the identical sequence.
By contrast, visiting newly interned square borders by increasing
depth would send `(2,1)` before `(1,3)` in the first word `[1,2,3]`.
A first-distinct deterministic scheduler therefore sees identical
pivots under the skip rule, provided its own resource checks succeed
and it does not change state on repeated requests.

Let `N_d` count distinct non-root trie nodes at one-based depth `d`.
After the first new edge, every subsequent edge in the word is new.
With `R = ∑ n²` expanded positions, the exact exposed count is

```text
C = ∑words (n² − p²) = ∑words ∑d=p+1..n (2d − 1)
  = ∑d (2d − 1) N_d.
distinct requests ≤ C ≤ R
```

For `k` identical words of length `n`, `C=n²` even if the output has
`k n²` rows. With all first letters distinct `C=R`. The sorted words
`[1,3,4]` and `[2,3,4]` expose 18 positions for 14 distinct pairs.
Repeated values within a word also count by position.

## How output order and multiplicity survive

The staged producer saves one record per center in scan order. The
record stores the unsigned wrapping difference from the previous
center ID (initially zero) and the terminal ordinal, each in unsigned
base-128 varints. Modular addition in the same order recovers even
descending IDs. Following the parent chain into a backwards-filled
buffer recovers the original word. This tape is private to the live
batch and never part of a persistent store.

After the verdicts are final, paint a fixed-stride bit mask on each
prefix of depth at most `W=8`. Bit `(i−1)W+j−1` is the answer at that
position. The parent already holds the old square because insertion
order places parents first. Read the new diagonal, row and column
once, `2d−1` lookups. Set bits in increasing position order emit the
original row-major subsequence, even at bit 63. Skip narrow zero
masks without reconstructing their word. For larger words reconstruct
and check the full square. Every center still uses its own bindings
and mask bits name positions, never unique terms. Thus duplicate
bindings, repeated words and reversed path variables retain their
exact multiplicities.

For a scheduler that returns the answer immediately, start with the
old mask at depth `min(p,W)` and use exposed verdicts to complete the
leading square. Restrict the resulting bits to each newly inserted
narrow prefix, including those of a wide word. Its mask is now ready
even if a later word ends at a previously nonterminal prefix. Emit a
narrow word from its mask. For a wide word process *all* positions
in loop order, using old masked bits where available, old table
answers elsewhere inside the skipped square, and newly requested
answers outside it. This interleaving preserves row order and avoids
the tape. Keep the output speculative until the whole batch succeeds.
This immediate method requires real verdicts on return. A staged
placeholder is insufficient.

### Exact replay work

Let `H` count words wider than `W`, `B=∑wide n²` their positions,
and `P=∑d≤W (2d−1)N_d` the paint cost. Count extra Boolean table
lookups, excluding the `C` interface visits. The staged cost is
`P+B`. For immediate emission, the old square of a word needs
`f(p)=max(0,p²−W²)` extra lookups. Its remaining `f(n)−f(p)`
unmasked positions are new exposures. Summing this difference
over all words once again charges each new trie edge, this time
only those beyond `W`. Consequently

```text
immediate extra = ∑ f(p) = B − W²H − (C−P)
staged extra − immediate extra = C + W²H
```

The immediate implementation still iterates through all `B` positions.
The savings formula counts table lookups. Loop instructions and
physical storage operations require separate measurement. For an unshared staged control
(`fan-bag`), call the interface `R` times and retain the same tape,
paint and replay. For `fan-prefix`, call it `C` times. The immediate
variant is `fan-online`.

## Frozen reconstruction

The [aggregate profile](../bench/results/crj-fan-prefix/profile.json)
is independent of the fan worker. The [reader](../bench/vldb/crj/fan_prefix_real.py)
checks the private query cohort and store manifest, verifies the frozen
expanded meeting transcript digest, and replays every event and
decision against the path predicate. Each object of the producing
predicate must occur in a diagonal request. Open one reverse list
per such object and merge the ordered lists by center then object.
This recreates the PSO word order from the opposite index. A complete
word stream has the frozen expanded row count. A missing object would
strictly decrease that count because even a singleton adds a position.

At each exposed position the [checker](../bench/vldb/crj/fan_prefix.py)
looks up its rank in the distinct frozen demands. A rank below the next
expected rank is a repeat, an equal rank advances it and a higher or
missing rank fails the check. Require every rank to have advanced once.
Price the accepted positions of each terminal word with the independent
verdicts, then add that count on every occurrence of the word. The sum
agrees with the independent HDT reference. No private terms, identifiers,
bindings or streams are needed to recompute the arithmetic from the
published histograms. Fresh verification of stream identity requires the
private data.

| Quantity | `c2rpqs/143` |
|---|---:|
| Distinct objects | 16,096 |
| Input edges, groups, distinct terminal words | 8,531,447 / 6,468,378 / 282,767 |
| Trie edges, maximum depth | 445,515 / 33 |
| Exposed, skipped positions | 2,815,825 / 12,391,906 |
| Staged paint `P`, wide replay `B` | 2,650,731 / 386,972 |
| Staged, immediate extra verdict lookups | 3,037,703 / 822 |
| Groups with any output | 471,698 |
| Wide groups, wide groups with any output | 3,454 / 3,348 |
| Emitted positions, including wide | 709,993 |
| Emitted positions from wide groups alone | 22,656 |
| Terms reconstructed from the staged tape | 1,397,726 |

The histogram's `nodes` are indexed by trie depth. Other entries are
indexed by terminal word length. An active center contributes at least
one accepted position. For example, only 14,259 of 5,152,334 singletons
are active. Narrow zero masks skip reconstruction of 5,996,574 words.
Depth 25 has nodes even though no word ends there.

## Budget and boundary behavior

The model assumes a 64-bit process with exact requested vector capacities.
A prefix uses 24 bytes and a hash slot four bytes. The record array
starts at four entries, the index at eight slots, both double, and
rehashing happens before inserting past three quarters occupancy.
The staged tape reserves up to 15 additional bytes before each append
(ten for the center delta, five for the ordinal), growing to a power
of two as needed. During growth the reservation covers old and new
buffers together. On this input 524,288 record slots, 1,048,576 hash
slots and 16 MiB tape capacity retain **32 MiB**. Their joint modeled
peak, including transient overlap, is **38 MiB**. The live tape length
is 16,703,127 bytes. Another 74,089 bytes of **capacity** remain,
subject to the 15-byte preflight.

Two lossless packing controls were rejected. A low tag bit on the
ordinal suppresses the delta when it is one, yielding 17,206,840
bytes. A second tag bit for runs of consecutive centers sharing the
same terminal, with run length minus one stored only for runs of
length at least two, yields 17,301,794 bytes. Both cross the 16 MiB
capacity boundary. The `live_tape` estimate of 1,772,847 bytes would
require knowing all narrow zero masks *before* recording the tape.
It is an information-assisted projection, unavailable to a deferred
solver. The immediate producer needs no tape at all.

These capacities exclude the verdict table, path state, replay
scratch, materialized output, allocator overhead and unrelated
memory. The producer reserves eight bytes per group slot, limiting
the initial group to `min(65,536, available_bytes / 128)` IDs
(65,536 with no query budget). It retains groups across scan batches.
A group that does not fit, a checked row-count overflow, exhausted
32-bit ordinal space or a failed speculative reservation abandons
the optimization. No partial output is returned. The ordinary plan
and output may still exceed the query budget. A log without a
completed dispatch cannot establish where a limit was hit. Polls
during scans, trie growth, position loops and replay permit
interruption, without a fixed latency guarantee. Linear probing,
allocation, restoring words, scanning high-degree groups and
materializing every surviving row all consume CPU. No bound on
hash collision cost, wall time, peak RSS or physical seeks follows
from `C`.

## Local structural checks

These are single-run diagnostics from a shared host. The table gives
the successful cells out of the attempted cells for the
[immediate build](../bench/results/crj-fan-prefix/depot2.json)
`6201600b7b5a58b951d4b55dec7f3f69ed868a5d`. It includes streamed
meeting without prefix state (`1`), exact group mask reuse
(`fan-exact`), and ordinary row input (`off`). Each worker used a
1,024 MiB cache, two Rayon threads and the indicated query-memory
budget. No performance ranking is inferred from these diagnostics.

| Scheduler and producer | 1,024 MiB | 128 MiB | 96 MiB | 64 MiB |
|---|---:|---:|---:|---:|
| meeting with `1`, `fan-exact`, `fan-prefix`, `fan-online` | 4/4 | 4/4 | 4/4 | 0/4 |
| sink4 with `off` | 1/1 | 0/1 | 0/1 | 0/1 |
| sink4 with `fan-prefix` | 1/1 | 1/1 | 1/1 | 0/1 |
| solo4 with `fan-prefix` | 1/1 | 1/1 | 1/1 | 0/1 |
| bid4-4 with `fan-prefix` | 1/1 | 1/1 | 0/1 | 0/1 |

Of 32 attempts, 21 completed and 11 returned `memory_limit`.
Six of the 64 MiB refusals include partial dispatch counters. The
other five refusals across budgets have no dispatch. No refusal is
used in the completed work comparisons. For example, a failed
64 MiB priced attempt recorded 61,954 items and 61,953 seeks.
On completed meeting runs the path operator reported a peak charge
of 65,798,144 bytes with `fan-prefix` and 49,020,928 with
`fan-online`, a difference of 16 MiB. These are component
reservations. Additional memory for result rows can still cause
a query to fail.

The [earlier staged build](../bench/results/crj-fan-prefix/depot1.json)
`d3d14025b9e3a48dfc3750fb5d9c92a0895784dc` completed 14 of 15
attempts. This set includes `fan-bag` and `cycle-priced4` at
1,024 MiB. The only refusal was ordinary sink4 at 128 MiB.
Across both builds all completed prefix variants agree with the
forecast for centers, nodes, skipped positions and tape bytes.
Each scheduler's events, edges, rounds and seeks agree with the
[earlier independent models](crj-posting-oracle.md). For example,
meeting still uses 647,158 logical events and 647,158 reported
seeks. With bid4-4, 477,948 events correspond to 102,262 seeks
on this input. These search counters exclude the producer's PSO
scan and any offline oracle reads.

**Answer checks.** The [independent HDT evidence](../bench/results/crj-reference/independent-v1.json)
provides the typed bag reference only. Separately, SHA-256 of the
worker's exact output bytes agrees with the streamed meeting
reference on all 35 successes. No HDT iteration order is assumed.
The independent rank replay additionally covers first occurrences
of rejected pairs, which do not appear in emitted bytes.

## Reproduction

For the public checks, run from the repository root with Python 3.11
or newer. The small differential enumerates 6,272 combinations of
two words of length one through three, Boolean decisions on the
two-letter alphabet and both orientations. Additional cases cover
wide-to-narrow transitions, repeated values, a nonterminal old
prefix, varint boundaries, decreasing IDs, refusal and corrupted
counts.

```sh
python3 -B -m unittest discover -s bench/vldb/crj -p 'test_fan_prefix*.py'
python3 -B -m bench.vldb.crj.fan_prefix_ledger depot1
python3 -B -m bench.vldb.crj.fan_prefix_ledger depot2
```

For private regeneration, follow the [expanded trace instructions](crj-prefix-inspection.md#reproduction)
using `SOURCE`, `STORE`, `PRIVATE`, `reader` and `$PRIVATE/expanded`
from that protocol. The worker that recorded the expanded trace was
`bd217ad62b85dc92fa610fbdcbf88bc68384e6a2`. Build a fresh worker in
a separate checkout of each of the two measured revisions above with
`cargo build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids`.
Set `DEPOT1` and `DEPOT2` to the resulting absolute executable paths.
Run the Python commands from the checkout containing these checkers.
Use new private output directories for every capture.

```sh
set -eu
umask 077
python3 -B -m bench.vldb.crj.fan_prefix_real \
  "$SOURCE" "$STORE" "$reader" "$PRIVATE/expanded" > "$PRIVATE/profile.json"
cmp "$PRIVATE/profile.json" bench/results/crj-fan-prefix/profile.json
for build in depot1 depot2
do
  bin="$DEPOT1"
  if test "$build" = depot2
  then
    bin="$DEPOT2"
  fi
  python3 -B -m bench.vldb.crj.fan_prefix_ledger "$build" \
    --project "$bin" "$PRIVATE/$build" --capture "$SOURCE" "$STORE" \
    > "$PRIVATE/$build.json"
done
```

Omitting `--capture` projects existing private logs. Each ledger
stores binary and input digests. Rebuilds and private log timings
can change those digests. The public validation checks arithmetic
and consistency with the frozen evidence. Establishing provenance
of the private inputs requires the original files.
