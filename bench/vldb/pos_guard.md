# Can a richer POS layout guarantee no more storage or scan traffic?

The [capped allocator](pos_budget.md) minimizes an additive score. Giving
it more physical layouts can reduce that score while **increasing** space,
request bytes or calls. Here we test an extra packed representation and a
componentwise safeguard. The first experiment prices independent sampled
menus offline. The [writer experiment](#writer-and-reader) adds actual
storage, query and resource measurements.

## Packed endpoints

The partial-donor format keeps a local residual and reads a complete OSP
frame to supply a prefix or suffix. The [packed candidate](pos_endpoint.py)
retains the complete POS object lane and borrows just the interval of
packed OSP subject bits. It stores a residual subject lane locally. Within
a constant predicate, projected OSP rows occur in POS order. If two
consecutive selections straddle an OSP block boundary, each earlier
selection precedes every later one in POS. This also holds for interrupted
and widely separated selections. The full object sequence plus the two
concatenated subject subsequences therefore reconstructs each tuple.

```mermaid
flowchart LR
  subgraph old[Whole endpoint]
    local[Local residual O and S] --> joined[Ordered POS rows]
    donor[Full OSP frame] --> filter[Select predicate]
    filter --> joined
  end
  subgraph new[Packed endpoint]
    strip[OSP subject bit interval] --> rebase[Realign and rebase]
    rebase --> select[Apply predicate mask]
    select --> concat[Concatenate in order]
    residual[Local residual S] --> concat
    concat --> zip[Pair with O and P]
    objects[Complete local O and directory key] --> zip
  end
```

The little-endian cost model charges all bytes of the following
representation. The ordinary POS directory is equal in size for all
alternatives and excluded from their scores.

| Address | Meaning |
| --- | --- |
| 0–23 | One sliced OSP descriptor with byte offset, anchor, CRC32C, count minus one, codec, bitstream row offset and restart count |
| 24 | 250 for a prefix and 251 for a suffix |
| 25–27 | Object codec, residual subject codec, selected subject count |
| 28–35 | Residual subject base |
| 36 onward | Nine bytes per interior gap restart, relative to the borrowed interval |
| If interrupted | One selection bit per borrowed row, rounded up to bytes |
| If objects vary or need a codec | Eight-byte object base and complete object lane |
| Remainder | Local residual subject lane |

The subject span includes the whole first-block tail or last-block head.
Its selection mask may therefore have holes at the interior boundary, even
at the first or last bit. The outermost endpoint must be selected. At a
non-byte-aligned offset the descriptor covers both partial boundary bytes.
For a gap lane we replace the initial gap with zero and store its absolute
subject as the anchor. No read is needed for an empty bit interval.
Dictionary-coded donor subjects are excluded. Their codes would require
an additional dictionary range. The independent reconstruction decodes
the two bitstreams separately and compares every tuple with the original
V5 POS rows. This costs the candidates physically, including their CRCs,
before any pricing decision.

## Three resource bounds

Let S be stored POS payload bytes, B be requested bytes including those
local POS payloads, and C be OSP calls over one uncached miss per frame.
The base plan minimizes J(r) = 1000 S + r B subject to C ≤ K over the
original choices. Denote its resource totals by S₀, B₀, C₀. Store the
actual C₀, since K may be slack. We permit a new plan only if it respects
all three realized totals.

Keep the original choices available. At every integer price λ in
[0, 2³² − 1], run the exact single-cap allocator over the expanded menu
at cap C₀. Name its selected totals S(λ), B(λ), C(λ), and its score A(λ).
Use a deterministic tie rule. Our offline code keeps the first action in
menu order after minimizing score and then donor bytes. Global ties follow
the stable ordering in [the independent allocator](pos_budget.py). An
equally optimal assignment in another implementation may have different
resource totals.

### Proof of the search guarantee

For prices x < y define ΔS = S(y) − S(x) and ΔB = B(x) − B(y).
Applying optimality at x and at y gives

```text
x ΔB ≤ 1000 ΔS ≤ y ΔB.
```

Thus ΔB ≥ 0 and ΔS ≥ 0. Feasible prices form an integer interval,
possibly empty. Furthermore J(r) at y minus J(r) at x equals
1000 ΔS − r ΔB. This quantity is nonpositive when y ≤ r, and
nonnegative when x ≥ r. An optimum among the chosen price witnesses
therefore occurs at the feasible price closest to r.

Start with λ = r. If S exceeds S₀, binary search below r for the largest
price with S ≤ S₀. Price zero passes this test since the base plan is
available. If B exceeds B₀, double the upward search distance until
B ≤ B₀ or the price limit is reached, then binary search for the smallest
price passing the B test. A failure of the remaining bound proves no
price witness is feasible. In that case retain the base witness. A
successful witness minimizes J(r) among the deterministic integer-price
outputs. The chosen score cannot exceed the base score. For λ ≤ r the
B term is bounded by B₀ and A(λ) ≤ 1000 S₀ + λ B₀. For λ ≥ r > 0 use
S ≤ S₀ and the same inequality scaled by r/λ. At r = 0 only S matters.

The implementation also tests a row-independent fallback. For each base
frame it may substitute an endpoint action only if **that frame** respects
all three bounds. Adding the inequalities proves feasibility globally.
Choose the lower J(r) of these two feasible plans when both are available.

### Certificate against the unrestricted integer optimum

Any feasible totals S, B, C obey A(λ) ≤ 1000 S + λ B. Subtracting a
multiple of B₀ for λ ≥ r or S₀ for λ < r gives the following integer lower
bounds on the true minimum across all feasible combinations.

```text
λ ≥ r           A(λ) − (λ − r) B₀
0 < λ < r       ceil((r A(λ) − 1000 (r − λ) S₀) / λ)
λ = 0 < r       A(0)
```

Use the maximum lower bound over every probe. Equality with the achieved
cost proves global optimality. Otherwise the relative residual is at
most (achieved − bound) / bound when the bound is positive. This argument
uses exact integer arithmetic. It applies to any exact single-cap oracle
over a fixed set of choices.

Scalar prices need not expose every feasible solution. For example,
consider a base limit (S₀,B₀,C₀) = (6,12,1) and additional choices
(4,13,1), (5,12,1) and (7,7,0). The price minimizer moves from the first
to the last at λ = 500. Neither satisfies both byte limits. The middle
choice is an improvement missed by price search and recovered by local
replacement. This abstract menu demonstrates a limitation, irrespective
of the attainable byte lengths in a physical store. See
[the exhaustive tests](test_pos_guard.py) for direct enumeration of every
feasible combination on small random menus. They examine both neighbors
of every pairwise price crossing, including both price bounds.

This uses scalarization, monotone search and a Lagrangian bound. We make
no novelty claim for these optimization tools. The proposed application
couples the packed POS representation, the realized donor-call limit and
an auditable certificate for all three resources. See the
[related allocation work](pos_budget.md#exact-offline-reference).
Nonuniform access, repeated reads, cache reuse, latency and build overhead
are outside the guarantee.

## Reproduction

Follow the [menu export instructions](pos_budget.md#verified-menu). For
each source, add the endpoint option to the original menu checker.
For example, WDBench uses

```sh
python3 bench/vldb/pos_options.py "$WD" "$WORK/wd" --label wd \
  --receipt "$WORK/wd.json" --endpoints "$WORK/wd-endpoints.csv" > "$WORK/wd.csv"
```

Concatenate the three endpoint CSVs in LUBM, BSBM, WDBench order with a
single header. The endpoint checksums depend on the compact OSP offsets,
so regenerate the same sample and codec. To replay from the archived
independently checked costs and certify every scalar allocation by a
separate quadratic dynamic program, run

```sh
data=docs/adaptive-frames-v1
python3 bench/vldb/pos_guard.py "$data/pos-options.csv.gz" "$data/endpoint-actions.csv.gz" \
  --audit "$WORK/oracles.csv" > "$WORK/guard.csv"
gzip -dc "$data/endpoint-oracles.csv.gz" | cmp - "$WORK/oracles.csv"
cmp "$data/endpoint-guard.csv" "$WORK/guard.csv"
```

Omit `--audit` for quick replay of the same scores. The audit solves the
call-count dynamic program over the raw actions. It does not reuse the
two-gain reduction, its sort order or the Monge recurrence. The offline
oracle column counts logically distinct probes within one search.
The script can cache results across searches.

## Writer and reader

The experimental external builder accepts `TL_SHARED_POS=guard`. It
reads `TL_POS_READS_PER_K` as the target price and `TL_POS_CALLS_PER_K`
as the extra-call allowance per 1,000 logical POS frames. Values from
0 through 2,000 are valid for the allowance. The actual hard cap is
`floor(frame_count × allowance / 1000)`. Compare against
`TL_SHARED_POS=cap TL_POS_PROFILE=measure` with the same parameters.
The regular writer remains unchanged unless these modes are selected.

| TL_POS_GUARD | Selection |
| --- | --- |
| raw | Add packed head and tail options and solve at the original target and cap. No componentwise protection. |
| local | Replace each base action only with a packed alternative that fits all three original per-frame resources. |
| price | Use the feasible price search above, falling back to the base assignment. |
| best | Choose between the two protected results by target score and then calls. This is the default only within guard mode. |

The guard uses the full menu of both physical endpoints. Each base
assignment uses the original six options, including separate and merged
subject reads. Call caps in price probes use the realized base call count.
The raw mode can violate a base resource bound. The implementation checks
the target cost and budget at the end, plus all three inequalities for
every protected mode.

A local replacement preserves each resource bound after summation.
A price result is accepted only after checking all three totals. A
choice between the two therefore preserves those totals and attains
the smaller of their target scores. It need not improve every individual
resource as much as the other plan does. For example, it can exchange
a large drop in calls for a smaller decrease in stored bytes. A price
ties the two components of the score, while a call cap only constrains
the solution set. The results do not prove an exact multidimensional
solver. A dual lower bound from a different base tie must be recomputed
if the base resource limits differ.

```mermaid
flowchart LR
  subgraph previous[Single-cap planning]
    A[First OSP pass] --> B[Three scalar options per POS frame]
    B --> C[Exact call allocator]
    C --> D[Second pass and directory]
  end
  subgraph guard[Protected planning]
    E[First OSP pass] --> F[Store packed menu in directory space]
    F --> G[Base assignment and realized limits]
    G --> H[Local replacements]
    G --> I[Repeated exact call allocations at integer prices]
    H --> J[Check limits and choose]
    I --> J
    J --> K[Second pass and directory]
  end
```

### Space and work

Each 36-byte workspace record replaces the directory entry that would
otherwise be needed. Four bytes hold the frame ID. The next 16 bytes hold
three pairs of 13-bit local and source lengths and two pairs using 13
and 12 bits, respectively. This is `3 × 26 + 2 × 25 = 128` bits.
The next eight bytes hold the inline size, slice request count, action
selectors, current allowance and the whole and merged read sizes.
The last eight bytes cache two 27-bit gains and three 3-bit winning
choices. If a gain is too large a sentinel forces exact u64 recomputation
at the current price. The encoder checks the entire unpacked menu for
equality before using a record. The same buffer holds the final index
directory after the second pass.

The call allocator reuses a fixed histogram and does not copy the option
table per price. Each trial requires a full menu scan plus allocation.
Doubling, bisection and a final verification use at most 66 expanded
solves over a u32 price domain in addition to the base solve. This can
be expensive at tight caps. The scatter budgets 22 KiB per predicate
in guard mode, up from 16 KiB. A retained endpoint needs at most
`36 + 9 × 255 + 32 = 2363` bytes for its descriptor, restarts and mask.
At most two incomplete logical frames per predicate retain such a head.
The builder can decline projection if the predicate map will not fit.
This bound covers the retained endpoint data. Process RSS also includes
other indexes, caches, sorting, staging allocations and the runtime.

`RDFPOS11` denotes a guarded V5 projection and `RDFPOS12` an adaptive
projection. Only these versions accept markers 250 and 251. The previous
representations remain available. Readers use the persisted merged
decision even if the runtime coalescing option changes. The physical
payload and descriptor checks cover lengths, mask padding, counts,
checksum, sorted uniqueness and the fence. Checksums cover accidental
corruption. The format assumes immutable siblings.

### Replaying the native decisions

The following commands compare actual native selections against the
archived independent menu table. Use a new working directory.

```sh
D=docs/adaptive-frames-v1
python3 bench/vldb/pos_guard_replay.py "$D" --export "$WORK/panel"
TL_GUARD_MENUS="$WORK/panel" TL_GUARD_RESULTS="$WORK/choices.csv" \
  cargo test --release --locked -p triplelight-storage --lib \
  disk_index::balance::guard::tests::replay_guard_menus -- --exact --ignored
python3 bench/vldb/pos_guard_replay.py "$D" --audit "$WORK/choices.csv" > "$WORK/replay.csv"
gzip -dc "$D/guard-summary.csv.gz" | cmp - "$WORK/replay.csv"
```

The replay test also has a directory stress mode. Add
`TL_GUARD_FRAMES=4896750 TL_GUARD_CALLS=500 TL_GUARD_STRESS=best`
and use a distinct results file per invocation. Repeat with
`TL_GUARD_CALLS=1000` and stress values `directory`, `base` and `best`.
Measure the test executable itself with `/usr/bin/time -l` on macOS,
excluding compiler and Cargo memory. These controls repeat the
1,024-frame adaptive WDBench sample to the desired directory size.
They do not build the full underlying graph.

To regenerate the physical Rust endpoint checks, add
`TL_POS_ENDPOINT_REPLAY="$WORK/wd-physical.csv"` to the ignored
`projected_pos_prices` test. Run for each store separately. The output
omits the suite field. The [archive checker](pos_guard_builds.py)
recomputes the native table digests from the independent reference
table after removing that field.

For the seven complete small inputs, run the following per layout. Use
fresh, separate build targets for each source checkout. On switching
worktrees, confirm Cargo actually compiled the storage library. The
[archive](../../docs/adaptive-frames-v1/README.md#guarded-writer-results)
records a case where the executable linked stale object code.

```sh
cargo build --release --locked -p triplelight --bin triplelight --example pos_projection_probe --features server
cargo build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
R="${CARGO_TARGET_DIR:-target}/release"
TL_SHARED_POS=guard TL_ADAPTIVE=all TL_POS_READS_PER_K=1000 \
  TL_POS_CALLS_PER_K=500 TL_POS_GUARD=best \
  "$R/triplelight" build-disk "$INPUT" "$DB" --build-external --parallel-load=1 --build-memory-mb=64
"$R/triplelight" verify "$DB"
python3 bench/vldb/verify_frames.py "$BASE" "$DB"
python3 bench/vldb/pos_cap_check.py "$DB" --rate 1000 --calls-per-k 500 --label "$LABEL" \
  --options "$D/cap-options.csv.gz" --endpoints "$D/guard-options.csv.gz" \
  --probe "$R/examples/pos_projection_probe"
```

Use an ordinary V5 base as `$BASE`. Each label identifies one exact
65,537-row fixture. To replay the archived aggregates directly, run

```sh
python3 bench/vldb/pos_guard_builds.py "$D" --query-table "$WORK/queries.csv" > "$WORK/guard.json"
cmp "$D/guard-query-summary.csv" "$WORK/queries.csv"
cmp "$D/guard-summary.json" "$WORK/guard.json"
```
