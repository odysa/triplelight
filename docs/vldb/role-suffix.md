# Project terminal evidence to demand and aggregate closed forward suffixes

This is a preregistered **logical work** experiment in the opt-in role
worker. It follows the guarded ordered search at
`d32164f2a438c62cf9e4a745bd5277ed190d9dbe`. The operator returns a scalar
weighted count over two independent bags of bound IDs and a single
predicate, with identity interpreted on active graph vertices. It
does not enumerate bindings or implement a general property path.

## Mechanisms

```mermaid
flowchart LR
  subgraph Before
    A[Positive arrivals] --> B[Every reached owner]
    B --> C[Explicit tests until row ends]
  end
  subgraph After
    D[Same ordered events] --> E[Discovery and meeting witnesses]
    D --> F[Advance raw cut for every arrival]
    F --> G[Optional demanded owner test]
    G --> H[Guarded direct evidence]
    H --> I[Explicit pivot]
    I --> J[Closed forward cursor]
    J --> K[Optional payment of the sparse suffix]
  end
```

**Narrow.** Direct membership will only be asked of a class in the
opposite factor. Discard an arrival's terminal record if that factor
has no such class. Keep earlier occurrences and all promoted aliases
of a demanded class eligible. Update the last emitted ID *before*
filtering. Discovery, queue insertion, representative changes and
list termination are unchanged. A cut can pass a demanded ID when
the currently emitted owner is irrelevant. With arcs 1→4,7,9 and
2→9 the role of 4 and 7 is shared. If the stream omits 7 and asks
for it, the unrequested 9 still moves the cut past 7.

For fixed graph and factors, compare the unrestricted and projected
cursors by induction at event boundaries. Their FIFO, discovery
evidence, active generation and last emitted ID are identical. Every
demanded key is present in both or absent in both and has the same
first generation. Thus a direct decision, including one for a later
representative, is identical. Meetings use discovery evidence.
Removing a terminal record cannot increase the logical record peak.
At a tighter cap an earlier refusal can become a completion. No
partial answer is ever returned on a refusal.

**Fold.** Restrict this arm to forward-first searches. A closed
cursor has exhausted its queue and its last list. For every remaining
pivot at this source, the forward decision returns before opening
or updating a reverse cursor. Every reached owner now precedes the
active generation. Consequently a positive decision is exactly
membership in the closed horizon. No later pivot in this row can
change either tape, even at a non-paying alias. This argument would
fail with reverse-first or deferred cursor opening. Reverse runs are
a control, and the guarded worker rejects deferred opening.

Let `x` be the current selected source occurrence and `j` the first
unvisited selected target, including identity slots. For each reached
target class compute its unique payment location from the two factors.
When the first terms differ, or for positive length, only first–first
pays. For a star collision with a promoted target the location is
first–second. Otherwise a promoted source pays at second–first.
With no promotion a collision has zero due. This covers the case
where a promoted source resumes an already closed cursor. Include
the class only when its paying source is `x` and the target offset is
at least `j`. Add the checked product of the two class weights minus
the original diagonal weight in that cell. The active diagonal was
paid separately. Locations are unique, disjoint from the tested
prefix, and contribute exactly the remaining nonnegative mass.
No table of endpoint pairs or new record per cursor is required.

The reference implementation checks multiplication even on a miss.
Before allowing any fold, scan both factors for their maximum weights.
If their product overflows, retain the explicit walk for this call.
This avoids masking an unreachable overflowing pair. If addition
overflows, regrouping nonnegative contributions does not change
whether the result is representable. After closure no suffix pivot
would allocate. Folding alone leaves the logical cap unchanged.

## Price and limits

Only a resumed second source or a newly advanced forward tape can
expose a new closure. Use at most one extra cursor lookup in either
case, omitted when at most one slot remains. Let `s` be remaining
selected slots and `c` the horizon's usable hash capacity. Fold only
if `s > c + 1`. Since at most one identity is present in this suffix,
each folded row avoids at least `c + 1` explicit nonidentity tests.
Across the call the number of removed tests lies between
`slots − rows` and `slots` and is at least `capacity + rows`.
Hash capacity is a proxy. It is not the number of scanned machine
words or a timing bound. Each scanned owner may also require a
factor lookup, payment test and diagonal probe. Iteration cost
depends on the hash implementation. The narrow arm buys a factor
probe per delivered arrival and can be worse on traversals with
few demanded roots. These are independent ablations.

## Frozen comparisons

Use the same 46 images and packets as the previous ordered study,
two path semantics, six projections, four schedules and four arms
`selected`, `narrow`, `fold` and `combined`. This gives 8,832
attempts. Use a fresh process for each request and a 420 second
deadline. Retain every stop, including interrupted prefixes.
Primary checks are mass, starts, event counts by direction, ends,
rounds, charged records, avoided explicit tests, billed lookups
and entries visited. Preserve public request hashes, output and
resource status. Compare against a fresh selected control. No
elapsed-time ordering is inferred on this shared host.

The original fixture for a deep reverse pivot gave every predecessor
the same outgoing row. Role compression made this a single owner
and the reverse proof sometimes arrived before closure. The corrected
test distinguishes predecessors by another predicate and exercises
both placements of the delayed star payment. A first test for the
cut incorrectly expected four events from two delivered owners and
a list end. The new example isolates a genuine cut shift from 4 to 9.
Both issues concerned test expectations. The previous worker is
retained as the reference.

```sh
cd bench/vldb/unified
rustc --edition=2021 --cfg 'feature="fiber"' -Dwarnings -Copt-level=1 --test hybrid/check.rs -o "${TMPDIR:-/tmp}/roles"
"${TMPDIR:-/tmp}/roles" --test-threads=1
python3 -B -m unittest discover -s trial -p test_roles_guard.py
cargo clippy --locked --manifest-path trial/Cargo.toml --features fiber --all-targets -- -D warnings
cargo build --release --locked --manifest-path trial/Cargo.toml --features fiber
```

With `worker`, `image` and `packet` bound to the checked paths,
run the following command for every treatment. Set `joint` to
`--joint` for joint images and `star` to `--star --active-identities`
for the star panels. The latter switch requires an independent
active-identity check on the input. Use empty expansions otherwise.

```sh
python3 -B trial/roles.py "$worker" "$image" "$packet" "$newdir" \
  --timeout 420 --positions --retire --guard "$arm" $joint $star \
  --policies Forward Reverse Paired Meeting --modes Marks Stream Cells Coalesced Group Raw
```
