# Counting weighted predecessor orbits

An optional operator for `SELECT (COUNT(*) AS ?n) WHERE { ?s :p*/:q ?y }`
counts the same ordered witnesses as [open sequence support](crj-open.md).
It tests whether one predecessor walk explains the entire requested
set of middle keys. It can also reconstruct one missing key exactly.
The graph can have arbitrary branching outside the certified walk.
This test stores a fixed number of machine words even when the answer
contains a quadratic number of witnesses.

[Same-boot synthetic trial results, including regressions](crj-orbits-gcp.md)

## Scope and attribution

[SPARQL 1.1 path semantics](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns)
distinguish the set semantics of a star from the multiplicity of joining
its endpoints. The [existing gate](../crates/triplelight-exec/src/path/sequence/open/mod.rs)
checks distinct slots, an unbound input and a fixed step in either
orientation. The final edge must have a fixed forward predicate. The
aggregate gate checks an ungrouped, non-distinct global `COUNT(*)`.
The same predicate may serve both roles. An explicit middle variable
and a fresh existential both retain their multiplicity. Row queries
keep the ordered witness plan. Aliased slots, correlated inputs,
unsupported paths and other aggregate shapes retain their ordinary semantics.

Directional evaluation is familiar from [Waveguide](https://arxiv.org/abs/1504.08262).
The [depth plus period formula](https://atcoder.jp/contests/abc357/editorial/10192?lang=en),
[Brent's cycle detection](https://people.math.sc.edu/Burkardt/cpp_src/cycle_brent/cycle_brent.html)
and singleton recovery in [invertible lookup tables](https://arxiv.org/abs/1101.2245)
are prior ideas. The research question is whether a proved subset of
distinct demanded keys, an exact overlap count and a weighted walk can
jointly certify a SPARQL bag without building the demand relation,
an SCC partition or a visited set. The constant below concerns one
operator and a particular probe model. The CRJ competitive ratio and
its offline min-cut comparison do not transfer to this operator.

[Closed sequence counting](../crates/triplelight-exec/src/path/sequence/closed/compressed.rs)
uses properties of the component containing the return vertex to count
internal walks. The problem here is to count **distinct starts** for
each **open** middle key with its own suffix weight. Even a path with
no positive-length return may contribute many starts.

## Architecture and controls

The existing compact count plan performs a separate traversal for every
overlapping root. A single large predecessor posting can stay compressed.

```mermaid
flowchart LR
  A[Global count gate] --> B[Identity count and overlapping keys]
  B --> C[Discover active posting rows for each root]
  C --> D[Largest posting plus residual merge]
  D --> E[Weighted sum]
  C -->|budget refusal| F[Independent reverse BFS or ordinary rows]
```

The [orbit operator](../crates/triplelight-exec/src/path/sequence/open/orbit.rs)
can certify a whole group during one scan. It discards an incomplete
sum before any general retry. Reused counts require a proof of equal
reachability. The shared scope still owns interruption and the memory budget.

```mermaid
flowchart TD
  A[Global count gate] --> B[Seek common keys and follow the first predecessor orbit]
  B -->|functional| C[Replay distinct active keys with suffix degrees]
  C -->|all| D[Weighted sum plus identities]
  C -->|one unresolved| E[Recover the key and solve its predecessor set]
  E --> D
  C -->|incomplete| F[Discard partial sum and rescan overlap]
  B -->|branch| F
  F --> G{Reciprocal with preceding key?}
  G -->|yes| H[Reuse cardinality and posting volume]
  G -->|no| I[Try an individual functional walk]
  I -->|branch or probe limit| J[Compact posting union]
  I -->|success| D
  H --> D
  J --> D
  J -->|refusal| K[Independent reverse BFS or ordinary rows]
```

Use `TL_CRJ=meeting` and one `TL_CRJ_OPEN` value per fresh process.
Omitting the open switch preserves baseline behavior. In the trial
driver, prefix each switch value with `open-`. The two other controls
are `main` and the candidate with experiments `disabled`.

| Value | Counts used |
|---|---|
| `count` | Independent reverse BFS |
| `compact` | Compressed posting union with a linked frontier |
| `chain` | Functional walk per key, then compact |
| `cover` | One complete weighted group, otherwise chain |
| `recover` | Cover plus deterministic recovery of one missing key |
| `reciprocal` | Compact plus one preceding mutually adjacent key |
| `orbit` | Recovery and reciprocal reuse together |

## Exactness

Fix the active graph. Orient the step as requested and call its edge
set $P$, with $m=|P|$. Let $Q$ be the suffix relation,
$w(k)=|\{y:(k,y)\in Q\}|$ and $R(k)=\{s:sP^*k\}$.
Let $A$ contain the keys with a nonempty incoming $P$ row and
$w(k)>0$. Sorted PSO and POS seeks enumerate $A$ exactly once.
A suffix subject has an identity witness in the active graph. Every
nonidentity witness uses an incoming edge in its last step. Hence

$$
N=|Q|+\sum_{k\in A}w(k)(|R(k)|-1).
$$

This identity applies with repeated predicates, self-loops, private
middle slots, disconnected components and isolated suffixes. Projection
can coalesce visible pairs without removing their multiplicity.

**Functional certificate.** From the first overlap key, require exactly
one predecessor at every active vertex. A row of degree zero ends the
path. A degree greater than one rejects this certificate. A successful
walk ends after $\mu$ transitions or reaches a cycle of period $\lambda$
after $\mu$ transitions. Set $\lambda=0$ at a terminal. There are
$L=\mu+\lambda$ distinct active keys on this walk. The terminal, when
present, has no incoming step and is outside $A$. Each reached active
vertex has exactly one predecessor, so following predecessors enumerates
every possible start. At offset $i<L$ the number of nonidentity starts is

$$
\max(\mu-i,0)+\max(\lambda-1,0).
$$

Every active posting has one value. For this root replaying all postings
would have used $\max(\mu-i,0)+\lambda$ active rows, one pivot value and
the rest as residuals. If $\lambda=m$, all step edges lie on this cycle
and every demanded key has the same count. We can fold its weight into
the original overlap scan.

For a terminal path the first demanded key can lie in its interior.
Extend forward from that key while there is exactly one outgoing edge
and its destination has exactly one incoming edge. No extension can
re-enter the prefix. A first re-entry would provide a second incoming
edge at the destination, or an incoming edge at the terminal source.
At forward distance $j$ there are $\mu+j$ nonidentity starts. Requiring
one outgoing edge is sufficient and deliberately conservative.

**Completion and singleton recovery.** The certified active keys with
positive suffix degree form a distinct subset $C\subseteq A$. The
overlap scan tracks $|A|$ and the bitwise XOR of its raw IDs. During
weighted replay subtract one from the cardinality for each member of
$C$ and XOR its ID again. If the cardinality is zero, the set has been
fully evaluated. If the cardinality is one, cancellation leaves exactly
the remaining ID. Fetch its suffix degree once and solve it individually,
including via compact union if it branches. No probabilistic equality
test is involved. A remainder of two or more always forces a restart,
even when its XOR is itself a real key.

**Reciprocal reuse.** If $aPb$ and $bPa$, then $R(a)=R(b)$ by transitivity.
The nonidentity counts agree even though the excluded identities differ.
The induced active posting rows, largest posting size and residual volume
agree as well. Two directed seeks prove these edges before reusing the
preceding result. A one-way edge does not suffice.

## Probe bound and tight example

Count one operation per speculative indexed `seek` or `count`. The
`orbit_probes` counter includes step discovery, traversal replay,
forward extension, certificate-specific suffix degrees and reciprocal
checks. Outside this counter the operator looks up $m$ once. Each
ordinary overlap scan costs at most $2m+1$ seeks, since every successful
step seek advances to a strictly larger key. There is at most one rescan,
and the individual fallback needs at most $m$ suffix degree counts.
The suffix identity count is common to every scalar plan. Compact union,
reverse BFS and general row retries have their own costs. An indexed
operation can decode multiple values, so these are API operations.

**Theorem.** Suppose the first walk is functional, its distinct active
keys and any successful forward extensions cover the overlap except
possibly one key, and that remaining key also has a functional walk.
For representable arithmetic, sufficient fixed scratch space and no
external cancellation, `recover` and `orbit` finish within $16m$
speculative operations without compact union.

*Proof.* A terminal path uses $2\mu+1$ operations for discovery. A
cycle through the root uses $2\lambda$. For a positive tail entering
a cycle, let $B$ be the least power of two at least
$\max(\mu+1,\lambda)$. Checkpoints occur at positions $2^j-1$.
By position $B-1$ a checkpoint is on the cycle and its next window is
long enough to see a repeat. Detection costs at most
$2(B-1+\lambda)$ probes. Offset a second walker by $\lambda$ and
advance both to their first meeting to recover $\mu$, costing
$\lambda+2\mu$ further probes. Since $B\le 2L$, discovery costs at
most $7L$ for any nonempty functional walk.

For a cycle, replay costs at most $2L-1$ operations. A missing singleton
adds one suffix degree and at most $7m$ discovery operations. The sum
is at most $9L+7m\le16m$. A cycle covering the predicate needs only
$2m$ discovery probes and at most $m$ weight counts.

For a terminal path, discovery and replay together use at most $4\mu$.
Each of $f$ successful extensions costs four more operations. A failed
extension costs at most three. When a singleton remains, its own
incoming edge is outside the certified segment, so $\mu+f\le m-1$.
The extra degree lookup and failed extension still fit in $4m$ before
the second discovery. With no residual there is no failed extension.
An empty overlap needs no speculative probes. This proves the claim.

**Counterexample and repair.** Take a directed cycle of length
$n=2^r+1$ with two extra outgoing edges from one vertex to two distinct
leaves. Demand every key once, with a leaf first in overlap order.
There are $m=n+2$ edges. Each leaf has tail one, with period $n$.
The first leaf covers itself and every cycle vertex. The second leaf
is the only missing key. Let $B$ be the least power of two at least $n$.
Each discovery costs $2B+3n$. Replay visits $n+1$ keys at a cost
of $2n+1$ probes.

The first implementation also counted the suffix degree of every overlap
key during the scan. It needed $4B+9n+3=17n-5$ probes. At $n=65$ that
is 1,100 against a guard of 1,072. With 512 bytes of available scratch
the speculative operator declined at periods 65 and 129, despite passing
at 64 and 128. Deferred degree lookup now costs only one extra probe
for the missing ID. The total becomes $4B+8n+2=16m-38$ for every
$r\ge 1$. This family makes the coefficient 16 asymptotically tight
for this implementation. It gives no lower bound for other algorithms.

The [Rust tests](../crates/triplelight-exec/src/path/sequence/open/tests.rs)
check the repaired counts and exact observed probes on both sides of
each boundary. The [independent arithmetic](../bench/vldb/crj/workloads/test_orbit_bound.py)
retains the rejected schedule, checks the two-discovery inequality
through 256 edges and reproduces the near-tight family for powers
from 6 through 31. Two unresolved keys whose XOR equals an observed
key are tested separately.

## Resource limits and negative cases

The operator charges a fixed reservation for the search, accumulators,
residual key summaries, previous answer and initial orbit. `orbit_bytes`
reports that reservation. If compact union is needed, `pivot_bytes`
additionally tracks the largest reservation for its resizable frontier,
including simultaneous old and new buffers during growth. Their sum is
the peak **charged operator scratch**, exclusive of the output row,
probe implementations, program stack, allocator metadata and process
RSS. On Linux the trial worker samples process `VmHWM` separately.
A high-water mark is cumulative for that worker.

`logical_active_rows`, `logical_max_active`, `logical_pivot_values`
and `logical_residual_values` report the posting volume an independent
traversal would have observed. Only the corresponding unprefixed values
describe actual compact work. `partial_roots` records a discarded group,
`cover_roots` the accepted group and `recovered_roots` its single
separately resolved key. A recovered key also counts as either
`chain_roots` or `compact_roots`. A discarded group never contributes
to the answer. The [auditor](../bench/vldb/crj/open_metrics.py) checks
reservations and probe limits even when compact union declines and the
worker retries with independent BFS.

Physical ID order determines the first candidate. A useful walk may be
missed, a late branch can consume nearly the full path before rejection,
and two unrelated keys can invalidate an otherwise complete certificate.
The guard limits the extra probes when these checks fail. It does not
bound retries, wall time or peak process memory. Keeping this switch
off by default allows separate evaluation of successful cases and
unsuccessful speculation.

## Local feasibility evidence

The [local records](../bench/results/crj-open/orbit/) use the Apple
Silicon host, two threads and private diagnostics. The repaired build
is `01764bd6`. We disabled release LTO and used 16 codegen units.
They are functional, memory and work measurements. Host load, policy
order and cache history were uncontrolled, so timings are retained
for inspection without estimating a speedup.

### Synthetic checks

The [first HTTP pilot](../bench/results/crj-open/orbit/eager.jsonl.gz)
used the eager version, an 8 MiB budget and the 32 orbit fixtures.
All 256 requests returned the independently derived typed count. The
[repaired run](../bench/results/crj-open/orbit/deferred.jsonl.gz) used
both interfaces, a 128 MiB cache and 1 and 8 MiB query budgets. These
local diagnostics used the same binary for all arms. The disabled arm
supplies the control.

| Arm | Verified results | Memory limit |
|---|---:|---:|
| Disabled | 204 | 56 |
| Count | 248 | 12 |
| Compact | 258 | 2 |
| Chain | 260 | 0 |
| Cover | 260 | 0 |
| Recover | 260 | 0 |
| Reciprocal | 258 | 2 |
| Orbit | 260 | 0 |

All 2,080 attempts are accounted for, including 72 refusals. Each of
the 2,008 successful typed counts matched the independent formulas.
The 32,768-node chain produced 98,305 witnesses. At 1 MiB compact and
reciprocal both failed on this query in both interfaces. Orbit completed
with 65,536 charged probes and a 336-byte reservation for the search,
without any compact frontier.

The following are observations from the embedded 1 MiB forward pass.
Each generated graph has size parameter 192. The [generator](../bench/vldb/crj/workloads/open_counts.py)
also supplies the opposite direction and a smaller size.

| Case | Covered | Recovered | Compact roots | Charged probes | Outcome |
|---|---:|---:|---:|---:|---|
| Weighted chain | 191 | 0 | 0 | 764 | All active weights folded |
| Cycle and stray edge | 192 | 0 | 0 | 767 | Stray edge has no demand |
| Cycle and one missed key | 192 | 1 | 0 | 771 | Separate functional walk |
| Cycle and one branching key | 192 | 1 | 1 | 769 | One compact fallback |
| Cycle and two missed keys | 0 | 0 | 0 | 3,104 | 192-key sum discarded, final reverse BFS |
| Lasso | 192 | 0 | 0 | 1,117 | Distinct tail and cycle weights |
| Late branch | 0 | 0 | 1 | 762 | First walk rejected, also retried individually |
| One-way neighbor | 0 | 0 | 2 | 4 | No reciprocal reuse |

The two missed keys force complete rejection despite covering 192 of
194 keys. The probe cap is reached before compact union also declines.
On both overlap and disjoint-leaf two-way cases the reciprocal check
resolved one of the two roots from the other. The effort can be wasted
when a long walk branches near its end.

### Billion-triple graph

For each of the [embedded](../bench/results/crj-open/orbit/ids/) and
[HTTP](../bench/results/crj-open/orbit/http/) workers, six arms ran
derived counts at 1, 8 and 1,024 MiB for the three WDBench requests.
All 108 typed aggregates matched the [HDT reference](crj-open-reference.md).
The four additional original projections at 1,024 MiB matched their
independent bags. Both 39,251-row `paths/143` answers carry the primary
`unsupported_bnode` status and pass the secondary blank-node-aware
comparison. The two `paths/155` projections match all 654,777 rows.
`paths/144` remains count-only. Original projections and derived
aggregates must be reported separately.

| Query | Answer | Functional roots | Compact roots | Induced seeks, compact | Induced seeks, orbit | Extra probes | Charged scratch, orbit |
|---|---:|---:|---:|---:|---:|---:|---:|
| `paths/143` | 39,251 | 0 | 0 | 0 | 0 | 0 | 336 B |
| `paths/144` | 28,205,549 | 750 | 1,008 | 525,908 | 523,640 | 4,998 | 3,408 B |
| `paths/155` | 654,777 | 443 | 811 | 283,562 | 282,182 | 3,497 | 98,640 B |

Neither nonempty real overlap was fully covered. The algorithm did
not reuse any preceding reciprocal pair. It saved under 0.5% of
induced seeks in each case and added more certificate probes than
the number of induced seeks saved. These units have different costs.
The measured work argues against choosing this policy by default.
`paths/144` motivates a different experiment. Its large incoming leaf
ranges coexist with just 1,758 keys which have both incoming and outgoing
step edges. Building their sparse transpose may eliminate repeated
induced discovery.

### Reproduction

Use the [existing HDT and worker setup](crj-open.md) and two separate
binary directories for same-boot comparisons. For the local diagnostic
schedule set `main` and `release` to the same candidate directory,
omit `main` from the policy list, request only `--passes diagnostics`,
and use `--threads 2 --cache-mb 128`.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/workloads
python3 -B -m unittest discover -s bench/vldb/crj -p test_open_ablation.py
python3 -B -m unittest discover -s bench/vldb/crj/reference/open
python3 -B bench/vldb/crj/open_ablation.py "$output" \
  --main "$main" --release "$release" --threads 4 --cache-mb 512 \
  --profiles default pressure orbit --memory-mb 1 8 \
  --policies main disabled open-count open-compact open-chain open-cover \
    open-recover open-reciprocal open-orbit
```

The full schedule includes 2,340 diagnostics and 20,160 timed-worker
requests, of which 5,040 are warmups. Both interfaces run with one
active query at a time. The first request in a process is a worker
cold start. No OS cache eviction is implied. Only the pressure fixtures
are timed at 1 MiB. The [pilot replay](../bench/vldb/crj/test_open_ablation.py)
regenerates the corpus and reconstructs each receipt and diagnostic
sidecar from the sample stream before validating it. The
[HDT replay](../bench/vldb/crj/reference/open/test_receipts.py) checks
the reference identity, original and derived requests, result signatures
and independent posting volumes.
