# Can a richer POS layout guarantee no more storage or scan traffic?

The [capped allocator](pos_budget.md) minimizes an additive score. Giving
it more physical layouts can reduce that score while **increasing** space,
request bytes or calls. Here we test an extra packed representation and a
componentwise safeguard. Everything below refers to a sampled, offline
experiment. The numbers are independent of runtime cache residency. They
do not measure ingestion or query latency.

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

The proposed little-endian cost model charges all bytes of the following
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
