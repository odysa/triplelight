# Two-order read routing and physical design

This [model study](../../results/system-yago-v10/README.md) optimizes a
common placement at every individual read minimum. See the [proof and
diagram](../../../docs/pos-routing.md) for the exact class of legal
routes and for the treatment of wildcard ties. No TripleLight feature
flag, query planner or disk format changes.

## Replay from committed evidence

Run one Python 3.14 process at a time from the repository root. The
complete matrix takes several minutes on a laptop. The paths below
do not need the original graph files.

```sh
suite=bench/vldb/yago_routing
evidence=bench/results/system-yago-v10
python3 -B -m unittest discover -s "$suite"
python3 -B -m unittest discover -s bench/vldb/crj/oracle -t bench/vldb/crj
python3 -B "$suite/route_exhaust.py"
python3 -B "$suite/route_report.py" "$evidence"
python3 -B "$suite/route_portfolio.py" "$evidence"
```

The directed-cut interface is checked by enumerating every source
side of 280 small graphs. For the physical design check, enumerate
every native read subset, wildcard choice, three-state frame
placement and their compatibility on tiny inputs. Compare every
projection with the entire feasible family and verify the optimal
physical assignment under eight combinations of metadata charges,
locator availability and permission to omit payloads.

## Rebuild the anchors and typed sample

Use the [V9 inputs](../yago_duplex/README.md#regenerate-the-physical-input)
unchanged. The YAGO projections must be the canonical N-Triples
files from the [source recipe](../yago/README.md). Keep the
[SP²Bench A store](../../results/system-sp2-v1/donors.md) read-only.
Use a new output folder beneath a writable working directory.

```sh
python3 -B "$suite/route_anchors.py" \
  "$YAGO_WORK/panel" "$packets" "$WORK/A" "$WORK/anchors.json"
python3 -B "$suite/route_report.py" "$evidence" --compare "$WORK/anchors.json"
python3 -B "$suite/route_report.py" "$WORK/rebuilt" --pack "$WORK/anchors.json"
python3 -B "$suite/route_portfolio.py" "$WORK/rebuilt" --pack
cmp "$WORK/rebuilt/summary.csv" "$evidence/summary.csv"
cmp "$WORK/rebuilt/portfolios.json" "$evidence/portfolios.json"
RAYON_NUM_THREADS=1 uv run --isolated --with pyoxigraph==0.5.13 \
  python -B "$suite/route_typed.py" "$YAGO_WORK/panel" "$evidence/typed.json"
```

An optional `--pack` on the typed replay writes to a new result
file. All writes to evidence files require a fresh path. Comparisons
of compressed files use their reconstructed contents.

### Workload construction

Work in the exact native SPO order. For each triple $(s,p,o)$ take
a second triple $(s,q,t)$ and request the following pattern with
$s,p,o,t$ replaced by fixed terms.

```sparql
SELECT ?q ?v ?x WHERE {
  ?x <p> <o> .
  <s> ?q <t> .
  ?x ?q ?v
}
```

The two choices are deterministic.

* `mirror` uses the first triple twice.
* `next` uses the next **distinct** object of the same subject in
  cyclic native term-ID order, with the first predicate in ID order
  on ties. Skip a subject with a single distinct object.

Every anchor has the witness $x=s,\ v=t$ and the second triple's
predicate $q$. Keep all anchors including unrelated or low-coverage
keys. SP²Bench probes use bound term IDs throughout. In particular
a blank-node ID in an internal request must never be transcribed as a
SPARQL blank-node constant. These probes are generated on the
synthetic graph and do not replace the official SP²Bench queries.

The first posting is POS $(p,o)$, the second OSP $(t,s)$. An
alternative first plan scans the OSP range for $o$. Retain every
overlapping 256-row frame. Hash both full role streams against V9.
The anchor trace hash is SHA-256 over successive pairs of zero-based
SPO row positions, each pair encoded as two little-endian u32 values.

For each anchor let `[a,b)`, `[c,d)` and `[x,y)` be the corresponding
POS, OSP and object ranges in frame ranks. Store anonymous rows
`[a,b,c,d,x,y,count]`. An absent side is encoded by two zeros.
Projection preserves all counts per side. An input can be factored
into two one-sided requests if the potential native footprints
cannot touch or share a useful call in **either** order. Take the
bounding interval of every possible alternate donor set and test
against the other side's primary interval. Include the complete
object interval too. Retain joint requests whenever the intervals
overlap or the intervening native ranks could cost less than 256
bytes within one stripe. This conservative test applies through the
largest tested call price. The cost of a factored request is the
sum of the parts even after fixing any legal global layout. Neither
part can supply data or a cheaper merged call to the other. Ties
at an exact call price can always be split. Identical parts share
one optimization with their full original multiplicities.

### Independent answer check

For each YAGO graph choose 24 zero-based N-Triples line positions
$\lfloor(2i+1)N/48\rfloor$ for $0\le i<24$. Include `mirror` at
each position and `next` wherever defined. The tagged YAGO order
places IRIs before literals, then compares canonical token bytes.
Use it to select the same successor without loading the dictionary.

The verifier reads the entire pinned source. For each sampled BGP
let $X$ be every first-pattern subject and $Q$ every second-pattern
predicate. Retain all source triples matching either pattern and
every triple whose subject and predicate belong to $X\times Q$
for any sampled BGP. Retain each original line once, in source
order. Every possible solution of the full BGP uses three retained
rows. Conversely every match on the retained subgraph uses original
triples. Therefore the full multiset and `COUNT(*)` coincide, including
duplicate projected values. This sufficiency argument uses precisely
these three positive patterns.

Construct the expected bags by direct set lookup on the source
tokens and decode their lexical forms independently. Evaluate the
single-line SPARQL with PyOxigraph 0.5.13 on the retained subgraph.
Hash unordered typed terms, preserving exact lexical forms, datatype,
language and multiplicity. `typed.json` records both graph hashes,
captured sizes, assignments, query hashes, expected and actual
signatures, ineligible anchors and all errors. Only the sample
receives this SPARQL check.

## Matrix and output

The 116 comparisons include 84 generated paired cases and 32
one-sided or packet controls. $c$ is the native call price and $h$
the lookup price for one bypassed rank, in byte-equivalents.

| Mode | Support | Prices $(c,h)$ |
|---|---|---|
| `joint` | Two requests sharing native reads, alternate maps, wildcard | $(64,86),(64,0),(64,22),(0,22),(256,278)$ |
| `prefix` | Same sharing and maps, fixed bound keys without the object scan | Same five |
| `wildcard` | Direct plans including object scan, no mapped shortcuts | $(64,86),(0,22),(256,278)$ |
| `independent` | Full `joint` permissions with physically separate lookup requests | $(64,86)$ |
| `control` | Each frame, full scan, all first keys, all second keys, separate positive packet or its cross product | $(64,86),(64,0)$ |

The packet controls use the 24 OPS and 24 SOP slots from
[V9](../yago_duplex/README.md#request-schedule). The cross product
makes all 576 pairs including the enumeration and COUNT visits.
These are combinations of recorded posting ranges, with no claim
of a new SPARQL join. SP²Bench has no such packet.

* `anchors.json.gz` binds anonymous input ranges and support counts
  to the V9 profile. The support counts precede factorization.
* `summary.csv` contains all direct, direct-or-object and optimized
  read prices, savings versus both inline payload arrays, omitted
  and touched frame counts, global constraints and cut counts.
  The first savings columns charge only 22 bytes per locator.
  The `indexed_` columns also charge the per-role address pages.
  The listed global vertex count precedes the two activation bits
  in the indexed case.
* `receipts.json.gz` records all placement choices, branch histories,
  projected-constraint hashes and read plans. `inline` retains
  every payload while minimizing the number of maps needed for
  the same optimum. `full_table` pays for every possible locator.
  `indexed_inline` also prices page activation on its own minimum.
  The location hash uses compact sorted-key JSON of the sorted
  omitted and mapped role/rank pairs. Rank 0 is the first frame.
  Role 0 is POS and role 1 is OSP.
* `witness` and `indexed_witness` hash all reconstructed plans in
  replay order. Each contributes little-endian `<QQ?I` fields for
  multiplicity, price, wildcard choice and native rank count, then
  sorted `<BI` role/rank pairs. Repeated subproblems use one plan
  and its full weight. Explicit measurements are charged native
  bytes, native calls and map lookups.
* `robust` intersects the constraints for the two anchor families
  at $(64,86)$ in `cold`, for all ten family/price combinations
  in `paired`, for all `control` cases in `controls` and across
  `paired` and `controls` in `all`. Every component retains its
  own individual read minimum. No per-query gains are averaged to
  establish feasibility.
* `portfolios.json` reopens each indexed common placement and
  reconstructs the native reads and mapping lookups for every
  included cell. Its per-cell charges must match the individual
  floor even when the shared placement changes the optimal route.
