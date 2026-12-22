# The limit of strict POS sharing on the 1.25B-row sweep

**No eligible POS descriptor can save storage without increasing
calls somewhere** on this snapshot under the [whole-donor
model](pos-sweep-proof.md). If only the total requested bytes of
a complete sorted sweep matter, the best achievable storage saving
for every reset pattern lies between **5,573,844 and 5,573,932 B**.
The interval is 88 B wide. Its upper end is less than 0.4% of
the earlier 1,462,377,987 B unpriced storage saving.

These are conditional limits on the current four-order V5 geometry.
They assume exact key intervals, logical POS order, a single
retained decoded frame and an independent complete donor request
per use. They leave open alternative layouts, partial donor reads,
coalesced requests and shared donor caches. The [protocol](pos-sweep-protocol.md)
is retrospective and uses the same [journal](pos-wd-holdout.md).
No ingestion or query timing is inferred.

## Why the call-neutral optimum is zero

Of 369,686,747 keys, 290 exceed the 256 KiB inline request cap.
Each of these 290 can also be served with its leading frame held.
The [individual contact screen](pos-sweep-proof.md#strict-call-neutrality-is-hereditary)
requires every candidate to replace a primary request with its
donor on every incidence, separately and with retention. Shortening
one rank can never save two primary calls under this cap. Adding
more references cannot undo the excess of a failed individual
test. The maximum per-key substitution allowance from slack is
one. **Zero of 1,935,431 candidates pass the individual tests.**
The matching has no unresolved edges. This sharpens the earlier
555-descriptor ceiling to zero for the joint call requirement.

The result also excludes a nonempty placement keeping **total**
calls from increasing on both full sweeps. Each key's increase
is nonnegative, so a zero sum requires equality on every key.
It does not imply that all query latencies increase or that all
possible scans of an individual key must regress.

## Charging calls explicitly

Let `c` value one request in bytes. Compare every proposal with
the inline layout using **the same** resets. A local proposal
admits only ranks whose transfer saving covers their individual
donor charge. It protects every key separately. A quota proposal
allocates credit from those ranks to additional descriptors. Its
guarantee is across one complete sweep for any boundary resets.
It may harm an individual query. The exact largest saving in
primary calls over all layouts and resets is 557. The endpoints
alone give 556 and 555. The true upper bounds below grant all
557 primary savings before performing a fractional relaxation.

| c | Policy | Shared ranks | Stored B saved | Independent extra B | Retained extra B | Extra calls independent / retained |
|---:|---|---:|---:|---:|---:|---:|
| 0 | Local | 3,038 | 3,166,550 | −50,337,890 | −354,518 | 271,501 / 3,038 |
| 0 | Quota | 7,332 | 5,573,844 | −49,983,412 | −4,462 | 275,993 / 7,328 |
| 64 | Local | 2,241 | 2,388,101 | −50,117,340 | −330,516 | 265,206 / 2,241 |
| 64 | Quota | 4,206 | 3,787,718 | −50,140,721 | −303,067 | 268,493 / 4,205 |
| 256 | Local | 1 | 1,093 | −93,952 | −367 | 256 / 1 |
| 256 | Quota | 1 | 1,093 | −93,952 | −367 | 256 / 1 |

The byte columns exclude call prices. The table below includes
them. Each value is an excess relative to inline in byte equivalents
for the indicated pricing model. The worst pattern can be strictly
more expensive than either endpoint. Independent-key safety is a
stronger requirement than sweep safety.

| c | Policy | Independent | Retained | Worst reset pattern | Keys with possible losses | Largest one-key loss |
|---:|---|---:|---:|---:|---:|---:|
| 0 | Local | −50,337,890 | −354,518 | −354,518 | 0 | 0 |
| 0 | Quota | −49,983,412 | −4,462 | −40 | 1,281 | 6,996 |
| 64 | Local | −33,144,156 | −187,092 | −187,092 | 0 | 0 |
| 64 | Quota | −32,957,169 | −33,947 | −105 | 1,992 | 7,912 |
| 256 | Either | −28,416 | −111 | −111 | 0 | 0 |

At 64 B the quota trades an additional 1,399,617 B of storage
savings over local selection for 1,992 exposed keys and sharply
lower protection in the worst reset pattern. A sweep-level bound
is inappropriate as a per-query guarantee.

## What the budgets prove

| c | Initial credit | Feasible prefix | After residue | Sufficient upper | True upper | Remaining uncertainty |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 354,518 | 5,573,391 | 5,573,844 | 5,573,932 | 5,573,932 | 88 |
| 64 | 187,092 | 3,787,718 | 3,787,718 | 3,787,949 | 3,980,702 | 192,984 |
| 256 | 111 | 1,093 | 1,093 | 1,439 | 402,583 | 401,490 |

The [sufficient upper](pos-sweep-proof.md#near-optimal-storage-with-a-bounded-radix-search)
bounds the maximum under the sufficient surrogate constraint only.
The true upper also allows primary savings. The positive-price
intervals are wider because very cheap primary savings are granted
even to layouts that may be unable to realize them. At 256 B the
gap dwarfs the demonstrated benefit. No optimization claim beyond
the displayed brackets is warranted.

## Checks and replay

Both strict controls and all six priced plans completed on a
single low-priority Python 3.14.5 worker on shared Darwin arm64.
The [aggregate receipt](../bench/results/vldb-pos-wd-v1/sweep.json)
records 81.89 seconds and 97,632,256 B peak RSS for the combined
audit. The largest contact buffer used 1,165,016 B. No second
attempt was required. The [six public controls](../bench/results/vldb-pos-wd-v1/sweep-controls.json)
all have zero strict savings. The five adaptive controls have zero
upper bounds under all three sweep prices. Synthetic V5 saves
93,005 B at zero price and 80,330 B at 64. Both harm one key.
At 256 it saves zero with a 512 B remaining upper bound.

The tests enumerate all subsets and boundary alternatives in
100 seeded cases and include a feasible two-key bridge, an
ineligible expensive donor and a case that passes both endpoint
byte checks but fails an intervening reset. An early test used
a denominator one above the proven radix domain. The observed
collision is preserved explicitly in the tests and proof.

```sh
p=bench/vldb/packed_study
python3 -B "$p/sweep_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_pos_sweep test_sweep_receipts
```

The public checker validates aggregate arithmetic, demand bounds
and provenance. To recheck the individual tests, active intervals,
rank-order choices and fractional prices, use authorized access to
the original [private envelope](pos-wd-holdout.md#reproduction-and-retention).
The worker was frozen at `812dff42412de51241f52ece18de65d8e947281f`.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/sweep_worker.py" "$s/journal/frames.gz" "$r/sweep.json"
python3 -B "$p/sweep_check.py" --compare "$r/sweep.json"
```

The receipt preserves aggregate values and commitments to one
selection byte per rank. It omits the rank coordinates and original
frame journal. Complete re-execution therefore needs that private
input.
