# Weighted layout and read replay

[Proofs and structure diagram](../../../docs/pos-demand-cut.md) accompany
the [complete evidence](../../results/system-yago-v8/README.md). This
experiment reuses the original measured physical inputs and changes
only the offline charge model. No engine or network is required for
the archive checks. Python 3.14 with standard zstd support can perform
the original input checks too.

## Replay from the repository root

```sh
suite=bench/vldb/yago_demand
out=bench/results/system-yago-v8
python3 -B -m unittest discover -s "$suite"
python3 -B -m unittest discover -s bench/vldb/crj/oracle -t bench/vldb/crj
python3 -B -m unittest discover -s bench/vldb/packed_study -p test_interval_bound.py
python3 -B "$suite/demand_exhaust.py"
python3 -B "$suite/demand_report.py" "$out/profile.json.gz" "$out/summary.json"
```

The last command accepts the compressed geometry, validates both
underlying source archives, computes the placements and checks the
complete JSON summary and CSV table byte for byte. The small independent enumerator
tries every selected subset, every donor superset and every admissible
split. The [primary tests](test_primary.py) additionally enumerate
coupled primary and donor splits. The [path checks](test_barrier.py)
compare linear ratio certificates with all subsets on small random
inputs and replay the physical graphs.

## Reconstruct the anonymous inputs

Prepare the two YAGO files under `$YAGO_WORK/panel` and the pinned
`$packets` following [the HTTP replay](../yago_http/README.md#replay).
Use the [YAGO physical study](../yago_layout/README.md#reproduction)
to verify the source snapshots and [the SP²Bench instructions](../sp2/README.md)
to create `$SP2_WORK/graphs/1000000/graph.nt` and the system release
at `55fd50c1e349afde8d337f4d089cff0f5493d42e`. The SP²Bench source
here is the adaptive inline store A only. Use a fresh `$WORK` on the
same host and a shell without inherited TripleLight controls.

```sh
RAYON_NUM_THREADS=1 TL_ADAPTIVE=all "$SP2_WORK/system/triplelight" \
  build-disk "$SP2_WORK/graphs/1000000/graph.nt" "$WORK/A" \
  --build-external --orders=4 --parallel-load=1 --build-memory-mb=128
python3 -B "$suite/demand_profile.py" "$YAGO_WORK/panel" "$packets" "$WORK/yago.json"
python3 -B "$suite/sp2_profile.py" "$WORK/A" "$WORK/sp2.json"
python3 -B "$suite/demand_report.py" "$out/profile.json.gz" "$out/summary.json" \
  --compare "$WORK/yago.json" "$WORK/sp2.json"
python3 -B "$suite/demand_report.py" "$WORK/profile.json.gz" "$WORK/summary.json" \
  --pack "$WORK/yago.json" "$WORK/sp2.json"
cmp "$WORK/summary.json" "$out/summary.json"
cmp "$WORK/summary.csv" "$out/summary.csv"
```

Both capture scripts fail on changed physical or logical identities.
YAGO uses the full sorted SPO digest, POS digest, complete eligibility
list and packet hashes. SP²Bench checks every physical file digest
against [the original donor receipt](../../results/system-sp2-v1/donor-prices.json.gz),
then checks OSP frame lengths, the independent eligibility list and
the decoded POS digest. The archived inputs contain frame positions,
interval counts and digests. Preserve original data licenses when
reconstructing the graphs.

## Demand and prices

The profile uses half-open zero-based POS frame intervals, aggregated
only when their two endpoints are equal. A mixed boundary frame can
appear in many distinct probes. Within a request, duplicate frame
ranks count once. No donor is retained across requests.

* `scan` visits the entire POS stream once.
* `predicate` visits each distinct predicate interval once.
* `prefix` visits each distinct $(p,o)$ interval once.
* `packet` maps only the 24 YAGO operations `id-024` through `id-047`
  to POS. Each operation has two OPS postings with fixed $(o,p)$.
  Its demand is the ascending union of the corresponding POS intervals.
  Enumeration and COUNT remain separate visits with equal geometry.
  The other 82 operations have no such pair. No SP²Bench packet is
  inferred from the YAGO operation list.

The last three choices describe hypothetical physical access under
a fixed plan. In particular, the packet does not imply that a SPARQL
engine chose this plan. The price grid is the full product of visit
weights 100 and 1000 per thousand and per-call debits 64 and 256
byte-equivalents. Representing a light workload by 100 per thousand
scales read costs only. These weights have no measured hit-rate meaning.

The stored inline lengths are the adaptive lengths from YAGO ATR and
SP²Bench A. The `recorded` placement uses ASTR or AS at its original
64-byte call debit irrespective of the new weight. The `all` placement
takes every representable interval. The other controls are `inline`,
`independent`, `cut` and `bounded`. `alternate` reuses the placement from
the other carry setting with the current service. The independent
choice is taken before a primary-fragmentation veto. Every selection
is repriced in both service models. Nonunique optima can have different
sets. The bounded solver prefers fewer descriptors on equal scores.
The sparse cut returns the residual source side. Each set is identified
by the SHA-256 of its sorted rank list in the canonical JSON encoding.

## Geometry and interpretation

Reconstruct physical scatter order by sorting each logical POS block
by its maximum source OSP rank. The [writer](https://github.com/odysa/triplelight/blob/b936ea84ab187a3485b9511a9ea9c31664bff52d/crates/triplelight-storage/src/disk_index/transpose.rs)
flushes on receipt of the final required row. Logical order is a
separate counterfactual. Each order preserves every rank's length,
choice set and request multiplicity.

A strict link needs full POS ranks with the same nonzero skip, exact
one-donor overlap, physical adjacency and the same key across all
whole donor rows. Subjects are strictly increasing. This excludes
a local subject dictionary on a full 256-distinct-value block. The
`adjacent` sensitivity permits any adjacent logical overlap. The
`unlimited` permission retains every repeated donor in a request.
The last two choices only relax the compulsory payload certificate.
The cut additionally permits overreading byte gaps.

The main experiment reserves 12,342 bytes for grouped donor reads
from 256 KiB and uses the remaining 249,802 for primary calls. The
small-pool clamp is inactive. `independent_256k` retains the original
standalone primary calculation without reserving that group buffer
or imposing its split positions on donor service.

## Reading the tables

The CSV keeps one row per graph, demand, price and carry setting.
Gains are thousandths of a byte-equivalent. The `stored_bytes` field
is the storage saving in whole bytes and `call` is a price in whole
byte-equivalents. The two final gains include primary overflow and
compare both placements to the same ordered inline cost.

The full JSON adds the following checks and counters.

* `gain` combines stored and read savings before primary overflow.
  `read_gain` excludes storage. `stored_saving` and `active_saved`
  are actual byte differences implied by the chosen reference lengths.
  `active` counts selected ranks requested at least once.
* `relaxed_gain` reprices the same choices under unrestricted donor reads.
  `direct_charge` charges each requested descriptor separately.
  `greedy_loss` gives the extra cost of choosing the longest legal
  donor batch in each uninterrupted run.
* `primary` contains one receipt per order. `lower` omits primary
  overflows. `upper` takes the cheaper feasible schedule over aligned
  primary reads and longest-prefix primary reads with forced donor
  splits. `extra` and `aligned_extra` are weighted overflow counts.
  `forced_penalty` is the extra donor charge caused by longest-prefix
  primary splits. `fraction` is an integer pair bounding the aligned
  total relative to `lower`.
* `cut_upper_gap` compares ideal cut gain with bounded optimum.
  `choosing_cut_loss` reprices that cut selection using bounded service.
  `independent_loss` reprices the independent choice likewise.
  Monetary quantities except explicitly stored widths or savings are
  in thousandths of a byte-equivalent.
* `barrier` is independent of the price grid. `strict_deficit` certifies
  more compulsory traffic at every active request in the bounded model.
  `price_certificate` tests a sufficient component condition for the
  unrestricted 0–256 call-price argument. A false value means the
  condition is insufficient. `free` is the extreme payload-only
  sensitivity with a zero-byte descriptor. Paths are POS rank lists.
