# Unbound sequence support and compressed predecessor counting

This opt-in experiment targets the actual WDBench sequences
[`paths/143`, `paths/144` and `paths/155`](crj-open-reference.md).
They are unbound `?s :p*/:q ?y` paths. A conventional unbound star has
at least one identity pair per graph node before it meets `:q`.
The loaded graph has [364,795,285 such nodes](crj-path-volumes.md).
The experiment uses only the subset that can survive the suffix.

[Same-boot HTTP and Rust ablations](crj-open-gcp.md)

## Architecture

Previously the existing witness plan recognized a fixed endpoint.
The two-unbound-endpoint case reached ordinary all-pairs evaluation.
The closed sequence operator already used the path resource scope.
It lived inside the cycle detector and owned a private diagnostics helper.

```mermaid
flowchart LR
  A[Path join] --> B{Fixed suffix endpoint?}
  B -->|yes| C[Standalone witness propagation and producer replay]
  B -->|no| D[Unbound star over active domain]
  D --> E[Join suffix]
  F[Closed prefix in cycles] --> G[SCC search and local count]
  H[Path resource scope] --> F
```

The new sequence module separates physical operations from variable
resolution. Both operators consume a scope containing the active snapshot,
interrupt and memory budget. The compiler's hidden slots stay in the row
until normal projection. SCC construction still belongs to the cycles
module. The [sequence planner](../crates/triplelight-exec/src/path/sequence/mod.rs)
owns dispatch for both fixed and open suffix joins. Both consume the same
[ordered witness propagation](../crates/triplelight-exec/src/path/sequence/witness/mod.rs).
Its producer checks the witness budget before discovery and owns the
replay. The BGP selection planner can call a closed sequence without
being called back for its resource limits.

```mermaid
flowchart LR
  A[Eligibility in query context] --> B[Existing path resource scope]
  B --> C[Closed prefix in sequence]
  C --> D[Cyclic support and local count]
  B --> E[Open suffix]
  E --> F[Ordered row plan]
  E --> G[Global count plan]
  F --> H[PSO identity scan or ordered witness replay]
  G --> I[Reverse closures or compressed posting union]
  B --> J[Shared path staging]
  C --> K[Sequence diagnostics]
  E --> K
  A --> L[Fixed suffix join]
  L --> H
  H --> M[Source limit and producer replay in sequence]
```

The gate accepts a single unbound input, a simple zero-or-more link
with two variable or syntax-generated blank-node endpoints, and one
forward suffix triple with a fixed predicate. All three slots must be
different. The inner link may be inverted. No input binding is silently
dropped. Statistics mode, wide tables, an active strip experiment,
other joins and incompatible path shapes retain ordinary evaluation.
Only the existing global, ungrouped, non-distinct `COUNT(*)` gate may
request a scalar. A projection, OPTIONAL or grouping outside a recognized
sequence still receives its ordinary rows.

## Ablations

Use `TL_CRJ=meeting` and choose one `TL_CRJ_OPEN` value per fresh worker.
Omitting the variable leaves the optimization inactive.
`TL_CRJ_OPEN_LOG` optionally records the strategy, fallback status and
numerical counters. It never records graph keys or result terms.

| Value | Rows | Global count |
|---|---|---|
| `witness` | Propagate the suffix subjects and replay ordered matches | Ordinary aggregation |
| `overlap` | First test whether the suffix can have a nonidentity start | Ordinary aggregation |
| `count` | As for `overlap` | Exact reverse BFS only on shared keys |
| `pivot` | As for `overlap` | Compressed posting union, then reverse BFS on refusal |
| `lazy` | As for `overlap` | Discover active postings from indexed successors for each root |
| `compact` | As for `overlap` | Reuse the linked active-key vector for the residual heap |

[Counting weighted predecessor orbits](crj-orbits.md) describes five
additional opt-in controls for functional walks, shared coverage,
single-key recovery and reciprocal counts.

### Ordered enumeration

For the non-inverted case seek between POS keys of $p$ and PSO keys of
$q$. If there is no intersection, every surviving star is an identity by
the [count proof](crj-open-reference.md). Reading $q$ in PSO order emits
$(k,k,y)$ for each suffix triple. Every such start is a graph subject, so
this reproduces the relative order of the surviving rows. The inverted
step uses PSO for both key sets.

For a nonempty intersection, collect the ordered $q$ rows and propagate
all distinct suffix keys backwards. Include isolated keys. The existing
witness replay returns each ordered pair $(s,k)$ exactly once. Its reused
spans count pairs, so defer fanout until after replay. For each pair, find
the first $q$ row for $k$ by lower bound and emit every object in order.
A pair reached by several paths remains a single pair. Two different keys
that project to the same $(s,y)$ remain separate witnesses.

A suffix larger than the witness cap can sometimes prove that the output
must exceed the budget. Compute the following lower bound with exact
row counts and a loop-membership check.

$$
N \ge |q|+\sum_{k\in O_p\cap S_q}d_q(k)
  \big(d_p^-(k)-\mathbf{1}_{(k,p,k)}\big).
$$

Every nonloop incoming edge supplies a distinct nonidentity start for
each suffix edge. This bound applies to the full join before projection.
If the bound exceeds the available output-row budget, `open-lower`
reports a memory refusal. A failed query remains a failed query. An
inconclusive bound permits ordinary fallback.

### Compressed posting union

For a suffix key $k$ that is a step target, let $D$ be all step targets
and $A$ the reverse closure of $k$ **inside** the induced graph on $D$,
including $k$. Write $P(u)$ for the incoming posting of $u$. Then

$$
R_p^-(k)=\{k\}\cup\bigcup_{u\in A}P(u).
$$

For any nonempty walk to $k$, remove its first edge. Every remaining
vertex was reached by a step, so the remaining walk lies inside $D$.
Its initial vertex belongs to $A$. Conversely an incoming edge to a
vertex of $A$ can be followed by its walk to $k$. This argument includes
predecessors outside $D$, which can start a walk but cannot continue a
reverse search.

Co-seek each incoming posting against the sorted $D$ array to construct
$A$. Choose a maximum-degree posting $B$ among its members. The number
of nonidentity starts is

$$
|B|-\mathbf{1}_{k\in B}
+\left|\left(\bigcup_{P(u)\text{ except the chosen row}}P(u)\right)
          \setminus (B\cup\{k\})\right|.
$$

Use the index cardinality of $B$ and a seek for $k$. Merge the remaining
postings with a heap, discarding duplicate keys and $k$. Test each
new key against the current pivot successor. Advance it only when the
next residual key is larger. This skips every unneeded interior pivot
value during the union. The induced-graph search can still seek within
that posting. Multiply the result by the suffix outdegree and add to
the total initialized from the suffix cardinality.

For a fixed $A$, the largest posting minimizes the number of posting
values entering the residual merge, since that number is
$\sum_{u\in A}|P(u)|-|B|$. This objective excludes index-seek cost and
the induced-graph search. It gives no time optimality or CRJ competitive
ratio. Traversal direction has precedent in
[Waveguide](https://arxiv.org/abs/1504.08262), and skipping through sorted
sets has precedent in [adaptive set operations](https://cs.uwaterloo.ca/~alopez-o/files/ASIUaD_2000.pdf).
The experiment evaluates this particular suffix and aggregate design
under SPARQL's [property-path semantics](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns).
It makes no priority claim for those individual techniques.

### Memory and fallback

The pivot stage reserves one key with its exact degree, a visited flag,
a queue rank and a heap entry per admitted target. It admits up to
$\min(65{,}536,\max(64,|q|))$ targets, reduced further by the available
budget. The stage declines after sixteen times the step-edge count in
induced searches and residual pops. This is an experimental work guard.
A failed pivot attempt releases
its buffers before reverse BFS. That alternative bounds the reachable
set by the smaller of 1,048,576 entries and
the available memory divided by 128. Each admitted key includes itself
in its closure. The row plan separately caps propagation using the
available budget divided by 384, with the same maximum. Staged buffers
reserve old and new capacity on growth. Physical memory use also
includes allocations such as storage buffers and allocator overhead.
Checked arithmetic, cancellation and fallback prevent partial rows or
wrapped cardinalities from becoming answers.

## Verification

The unit test compares the exact sequence of triples of term IDs against
an independent BFS on each of 512 directed three-vertex steps in both
orientations. It adds an isolated suffix, external starts, varying fanout
and unrelated edges. A second oracle computes weighted transitive closure
by bitwise Warshall for all 65,536 directed four-vertex steps. Further
tests cover maximum IDs, loops, repeated leaves, work and memory refusal,
reservation release and cancellation.

The SPARQL tests compare against the semantically equivalent path
`(:p|:missing)*` on a fixture with no `:missing` edges. They check the
complete order as well as cardinality, including visible blank nodes,
literals, nested projection, OPTIONAL, bound sources, aliases, duplicate
VALUES, grouped and distinct counts, LIMIT and OFFSET, overlay updates
and the union of named graphs. The sequence unit suite passed 13 tests,
and the three SPARQL cases passed in each of five fresh processes under
`witness`, `overlap`, `count`, `pivot` and disabled. Strict Clippy checks
on the executor and query tests passed. The structure check reported one
existing finding and no new findings.

### Integrated regression checks

CI runs five SPARQL cases in fresh processes for all six policies.
These include a single predicate used on both sides of the join as on
`paths/144`, visible and existential middle slots and disabled count
pushdown. The ordinary workspace suite checks the default path. The two commands
below recheck the deposited local trials without requiring the dataset.

```bash
python3 -B -m unittest discover -s bench/vldb/crj/reference/open
python3 -B -m unittest discover -s bench/vldb/crj -p test_open_ablation.py
```

The first suite compares all 240 local WDBench attempts with the original
and expanded answer receipts and the independent traversal counters.
The second reconstructs the manifest, every private diagnostic log and
the sample stream for 582 synthetic pilot attempts. It checks the
original digests before regenerating the typed answers. The same
[diagnostic checks](../bench/vldb/crj/open_metrics.py) apply to packed
campaigns. They reject an active operator in a disabled control, counters
leaking into timed workers, an unexpected strategy, and a result emitted
after scalar completion. Each rejected plan retains its recorded outcome.

## Evidence on the 1,253,567,798-triple derived graph

The [embedded](../bench/results/crj-open/ids) and
[HTTP](../bench/results/crj-open/http) directories each contain 48
observations including all limit outcomes. Each JSONL header identifies
the query source, graph variant, manifest digest, reference, executable,
limits and schedule. The [independent HDT run](crj-open-reference.md)
supplies the expected cardinalities and materializable bags.
Here `SELECT` always denotes the original WDBench projection. Replacing
it with `COUNT(*)` gives a separate workload.

The table summarizes the 1,024 MiB query budget at the primary response
caps. Both interfaces agreed on the classifications. “Oversized” means
`oversized_rows` for embedded IDs and `oversized_bytes` for HTTP.
“Blank” means the official `unsupported_bnode`. “Memory” means
`memory_limit`. Every number in a count column was returned as a
verified single typed binding.

| Plan | 143 SELECT | 143 count | 144 SELECT | 144 count | 155 SELECT | 155 count |
|---|---|---:|---|---:|---|---:|
| Predecessor, disabled | Memory | Memory | Memory | Memory | Memory | Memory |
| Candidate, disabled | Memory | Memory | Memory | Memory | Memory | Memory |
| `witness` | Blank | 39,251 | Memory | Memory | Oversized | 654,777 |
| `overlap` | Blank | 39,251 | Memory | Memory | Oversized | 654,777 |
| `count` | Blank | 39,251 | Memory | Memory | Oversized | 654,777 |
| `pivot` | Blank | 39,251 | Memory | 28,205,549 | Oversized | 654,777 |

- **143.** The step and suffix have no shared key in this direction.
  The disjoint plan scans only 39,251 suffix edges after the key test.
  Plain propagation handles 23,995 separate witnesses first. All eight
  returned bags agreed with the independent checker modulo blank-node
  renaming, including the 99 distinct blank nodes. They also had equal
  digests under the separate isolated-blank checker. At 1 MiB, ordinary
  aggregation over `overlap` failed. Both scalar plans still succeeded.
- **144.** The direct predecessor bound is 27,650,273 full rows, already
  beyond the budget. The scalar reverse traversal also declines. The
  pivot plan used 3,019 step targets, including 78 object-only targets
  omitted from the HDT shared-role interval. Of these 3,019 keys, 1,758
  are suffix subjects. Their induced searches visited 3,620 active
  postings in total. The pivot cardinalities summed to 14,132,044.
  The residual merge handled 53,648 values and performed 18,480 pivot
  membership seeks. These counters exclude the separate co-seeks in the
  induced search. The pivot count also succeeded under both the 1 and
  8 MiB limits, where scalar reverse traversal failed. No raw bag
  comparison was possible for this query.
- **155.** There were 5,023 suffix triples and 1,254 overlap keys. The
  row plan produced 489,664 distinct start and middle pairs before
  fanout. Dense pivot discovery exceeded its 5,023-key guard. Its count
  came from the fallback reverse closures, visiting 486,401 vertices
  with multiplicity over roots. Both scalar plans failed at 1 and 8 MiB.
  A separate expanded run raised the validator caps to 700,000 rows and
  160 MiB. Both interfaces produced 92,841,526-byte bodies with exactly
  the independently verified bag of 654,777 rows. This leaves the
  primary oversized outcomes unchanged.

Across the primary, budget and expanded sweeps each interface had 26
memory refusals, four unsupported blank-node bags, four oversized bodies
or row sets and 14 checked successes. No incorrect complete result was
observed. The counts include repeated controls and changed limits. They
are unsuitable as workload completion rates.

The local single observations are feasibility checks on a shared arm64
host. For example, the `pivot` count on 144 took 127.4 ms of embedded
execution and 136.0 ms for the HTTP request at 1,024 MiB. On 155 the
declined pivot preceded a 133.0 ms embedded count, versus 127.2 ms with
direct reverse traversal. The order is fixed, caches were uncontrolled
and other processes were running. These observations cannot establish
latency quantiles, a speedup, peak process memory or a default policy.

The [preceding exploratory records](../bench/results/crj-open/exploration)
used the predecessor embedded worker, 1,024 MiB, an 18-second timeout
and primary caps. The first five probes counted the relevant relations
before the three original memory failures. The following probes counted
one step and swapped the explicit join order to `?k :q ?y . ?s :p* ?k`
with projected endpoints on 143 and 155. Those counts succeeded. The
rows retained their blank-node and oversize classifications. A final
direct suffix check on 143 gave the same blank-node signature. These
diagnostics have no full manifest and stay outside the 96 audited trials.

## Replay

Build `wdbench-ids` in `bench/vldb/wdbench` with `--features spool`
and `triplelight` at the repository root with `--features server`, using
`cargo +1.100.0 build --locked --release --bin` followed by the
corresponding binary name and feature flag. The predecessor worker was
built from `f742c82a1e867fbe8ba1f2382cbb813f43657eee`. The candidate
worker was built from `4df479e4155b940d9541a56f538d41eca134683a`.
Retain both binaries separately. The replay driver and expanded
reference are at `ee21ff4e57316955b48c7d2d213e6bd7589815f8`.
Use the [pinned WDBench checkout and derived store](../bench/vldb/wdbench)
and an unused output directory. Point `old` and `new` to the two binary
directories. The driver strips inherited experiment settings, selects
`TL_CRJ=meeting`, installs each open-plan flag and diagnostic log in a
wrapper, then sends one request at a time in a fresh worker per arm.
A request timeout is 60 seconds, with a 512 MiB storage cache and
two Rayon threads.

```bash
runner=bench/vldb/crj/reference/open/probe.py
results=bench/results/crj-open
for mode in ids http; do
    worker=wdbench-ids
    if [ "$mode" = http ]; then worker=triplelight; fi
    mkdir "$out/$mode"
    replay_open() {
        local name="$1" binary="$2" reference="$3"
        shift 3
        python3 -B "$runner" "$store" "$wdbench" "$binary/$worker" "$results/$reference.json" \
            "$out/$mode/$name.jsonl" --mode "$mode" "$@"
    }
    replay_open prev "$old" independent --arms off
    replay_open active "$new" independent --arms pivot count
    replay_open modes "$new" independent --arms overlap witness
    replay_open off "$new" independent --arms off
    replay_open budget "$new" independent --arms overlap count pivot --memory-mb 1 \
        --ids paths/143 --forms count
    for cap in 1 8; do
        replay_open "bounds-${cap}m" "$new" independent --memory-mb "$cap" \
            --arms count pivot --ids paths/144 paths/155 --forms count
    done
    replay_open expanded "$new" independent-700k --wide --arms overlap \
        --ids paths/155 --forms select
done
```

The built-in audit checks the schedule, complete answer digests, embedded
row counts, suffix cardinalities and lower bounds. To repeat the audit
without running workers, use the corresponding receipt directories.

```bash
PYTHONPATH=bench/vldb/crj/reference/open python3 -B - <<'PY'
import hashlib
import json
from pathlib import Path
from probe import audit
base = Path('bench/results/crj-open')
for mode in ('ids', 'http'):
    samples = []
    for path in sorted((base / mode).glob('*.jsonl')):
        ref = 'independent-700k' if path.stem == 'expanded' else 'independent'
        raw = (base / (ref + '.json')).read_bytes()
        with path.open() as stream:
            info = json.loads(next(stream))
        assert info['mode'] == mode
        assert hashlib.sha256(raw).hexdigest() == info['reference_sha256']
        samples.extend(audit(path, json.loads(raw)))
    assert len(samples) == 48
PY
```

## On-demand posting discovery

The `lazy` arm replaces global step-target enumeration with one indexed
successor stream per induced search. For a pending key `u`, locate its
next predecessor `x` at or above the current bound. Seek the step-target
domain at `x`. If its successor is `x`, admit that vertex once and
continue strictly after it. If the successor is larger, advance the
posting bound to that value. No smaller skipped value can belong to the
domain. If either stream ends, no further intersection is possible.
Thus every active posting is discovered exactly once per root by the
same induced-closure argument as `pivot`. Non-target leaves still
contribute via the posting union.

A queue and hash table cover the current active set. The memory charge
is 256 bytes plus 64 per admitted slot, allowing for a queue ID, a
residual heap entry and hash-table slack. The slot limit is the minimum
of 65,536, the number of step edges and what the query budget allows.
The shared work guard spends one unit per posting search and per
residual pop. The operand remains opt-in via `TL_CRJ_OPEN=lazy`.
Refusal discards this attempt, then tries the same scalar and row plans.

The independent [fully decoded BFS](crj-open-reference.md) explains
why 155 fits under pressure. Its maximum reachable set has 124,952
vertices. Only 2,393 have an incoming posting. By contrast the step
has 130,881 HDT targets in the shared-role dictionary alone. A complete
target array and a complete visited set both include many unnecessary
keys. Under 1 MiB the lazy arm reserved 1,048,512 bytes for a maximum
of 16,379 active slots. It performed 283,562 induced seeks and 10,954
pivot membership seeks, with 282,208 values still processed by the
residual merge. On 144 the maximum active set has only 125 keys,
but indexed discovery took 525,908 induced seeks.

The [embedded](../bench/results/crj-open/lazy/ids) and
[HTTP](../bench/results/crj-open/lazy/http) sweeps used the binaries
from `d7f0ca2d71c21c3eab3caf34d003f347ff7d7f6f` and checker
`b83b3423a8d4a6c56352f455809670a81241a95e`. Each mode recorded
40 exact typed counts and 14 memory refusals. All 36 lazy attempts
across modes succeeded without scalar fallback. No original projection
is included in this sweep. Each table cell counts completed derived
queries out of 12, combining two modes, two repeats and three queries.

| Budget | Scalar | Dense pivot | On demand |
|---|---:|---:|---:|
| 1 MiB | 4 | 8 | 12 |
| 8 MiB | 4 | 8 | 12 |
| 1,024 MiB | 8 | 12 | 12 |

The higher completion count came at a CPU cost on some inputs.
For example, at 1 MiB the second request for 144 took 191.0 ms embedded
and 258.7 ms over HTTP on `lazy`, versus 144.0 ms and 148.4 ms on
`pivot`. The order was fixed, two observations per cell were taken on
a shared machine and diagnostics were enabled. This establishes a
memory feasibility result. Any latency comparison needs the controlled
mirrored trials.

To repeat against the same derived graph and expanded reference,
choose `mode` and its corresponding `worker`, and a fresh `out`.

```bash
for cap in 1 8 1024; do
    python3 -B bench/vldb/crj/reference/open/probe.py "$store" "$wdbench" "$worker" \
        bench/results/crj-open/work-700k.json "$out/${cap}m.jsonl" --mode "$mode" \
        --forms count --memory-mb "$cap" --arms count pivot lazy --repeat 2
done
```

## Linked frontier and residual heap

The `compact` arm keeps the same on-demand search and union but changes
the live representation. The old queue, hash set and heap were fully
reserved together. The new operator gives discovery and union exclusive
use of one growable array at different times.

```mermaid
flowchart LR
  A[Lazy queue plus hash set] --> B[Separate residual heap]
  C[Compact sorted linked registry] --> D[Replace links with posting heads]
  D --> E[Heapify the same allocation]
  E --> F[Drain and return storage to next root]
```

A discovery entry holds a vertex ID and the previous pending vertex ID.
Binary search admits an unseen ID once. Insertions into the sorted
array move entries but preserve links because links are IDs. Following
the top link removes one pending vertex without deleting its membership
record. The finite search therefore expands every active key once,
independent of queue or stack order. Ties between maximum postings in
both on-demand arms now choose the smaller physical ID. This can change
membership seek counts relative to earlier builds.

When the stack drains, remove the pivot and replace each remaining
entry by its first predecessor and posting key. The same 16-byte slots
now store the ordinary residual heap. Heapification requires no second
array. After the merge the empty allocation returns to discovery. The
reservation covers both arrays when the sorted registry grows, starting
at up to four slots and doubling to the existing limit. At a doubling
from `c` to `2c` slots, this charges `48c` bytes transiently, then `32c`
bytes. This excludes the store, allocator overhead and fixed evaluator
state. A sorted registry can incur quadratic shifts. Refuse speculative
work after 64 times the step-edge count in moved entries and restart
through the existing fallbacks. The cap is experimental.

The [local embedded replay](../bench/results/crj-open/compact/ids)
used `5d3984ace5b72f5cce1651a1c58e899abcedf54c`. Repeat the previous
command with `--arms lazy compact` and `--mode ids`. Both arms returned
all 18 exact scalar answers each. The independent BFS confirmed their
posting and visit counts wherever emitted. At 1 MiB the compact
operator's peak reservations were zero bytes on 143, 3,072 on 144 and
98,304 on 155. The latter two involved 3,279 and 2,595,784 moved entries
respectively. Process memory is much larger. These measurements do not
establish a minimum end-to-end query budget. HTTP for the compact
extension is left to the controlled run.

The 16 sequence tests included an exact 1,535-byte refusal versus
1,536-byte success for an artificial active frontier and a descending
200-key cycle that exceeded the movement limit. The latter returned the
correct count after restarting. The 21 SPARQL cases, strict Clippy and
the structure gate passed. An initial frontier design leaked heap and
counter internals. The final design gives the merge operator ownership
of heap allocation, recycling and metrics. No baseline waiver changed.

## Matched synthetic trials

Run the [orchestrator](../bench/vldb/crj/open_ablation.py) on a single
boot with immutable main and release directories. On Linux pass a
writable cgroup parent. All workers within a run receive the same
thread limit. The two suites and their formulas are generated by
[open_counts.py](../bench/vldb/crj/workloads/open_counts.py).

```bash
python3 -B bench/vldb/crj/open_ablation.py "$out" --main "$main" --release "$release" \
    --threads 4 --cgroup-parent "$cg"
```

The default run builds 28 queries over 6,772 triples. It covers sizes
16 and 192, fanout three, both edge directions and seven families. The
pressure set has five forward queries at size 32,768 over 262,171
triples. Every graph includes a separate isolated suffix. `leaf` and
`domain` differ only by dormant target keys. `overlap` and `split` have
equal posting sizes and different predecessor reuse. `chain` stresses
active memory and insertion order. The small suite adds `disjoint` and
a `cycle` with every start required at every middle key. For each family
the independent tests check the formulas using forward transitive
closure. An early fixture incorrectly counted the fanout of isolated
keys as separate start and middle witnesses. The tests caught this
before execution. The fixed formulas count distinct pairs before fanout.

The driver separates 1,056 diagnostic attempts from 9,728 mirrored
attempts including warmups. The latter comprise two blocks with one
warmup and three measurements per worker and query. Both interfaces
use 1 and 8 MiB pressure budgets, with the default suite timed at 8 MiB.
Controls include main, disabled, witness, overlap, count, pivot, lazy and
compact. Use fresh directories. Every trial keeps its own receipts and
every error in its sample stream.

The [local preflight and smoke records](../bench/results/crj-open/synthetic)
precede the compact build. Each JSONL group starts with its trial
manifest and completion receipt followed by every original sample.
They used two threads, the `f742c82a` predecessor as the main control
and `d7f0ca2d` as release. The diagnostic preflight used the seven
non-compact arms with 1 MiB and a 256 MiB cache. Of 462 attempts,
382 had verified typed bindings and 80 exceeded memory. In the pressure
set the lazy arm returned four of five answers per mode and failed on
the long chain. The separate pressure smoke test used only main and
lazy, a 128 MiB cache, one mirrored block, no warmup and one measurement.
It retained 54 checked successes and 66 memory refusals across the two
interfaces, two budgets and both passes. Neither is the GCP campaign.
