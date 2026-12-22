# Less than 1% of available sharing survives the sweep constraint

Even granting favorable hidden donor widths and permitting carried
donors, the [1.25B V5 snapshot](pos-wd-holdout.md) can save at
most **14,208,480 B** of POS payload at zero call price if it
must avoid extra requested bytes on every terminal reset pattern
of one complete sorted sweep. This is **0.972%** of the
1,462,377,987 B displaced by storing every available reference,
or 0.3125% of the 4,546,970,882 B inline POS body.

At 64 B per request, the comparable ceiling at 256 KiB primary
capacity falls to **7,989,173 B**, or 0.00637 B per triple.
These are upper bounds on possible storage savings. No positive
benefit from grouped donors is established by these bounds.

## Storage ceilings in bytes

| Primary cap B | Call price B | Independent | Fresh groups | Groups with carry |
|---:|---:|---:|---:|---:|
| 262,144 | 0 | 5,573,932 | 11,076,298 | 14,208,480 |
| 262,144 | 64 | 3,988,265 | 6,718,157 | 7,989,173 |
| 262,144 | 256 | 445,567 | 2,316,767 | 2,355,845 |
| 249,802 | 0 | 5,573,932 | 11,076,298 | 14,208,480 |
| 249,802 | 64 | 3,996,927 | 6,742,733 | 8,026,037 |
| 249,802 | 256 | 464,773 | 2,415,071 | 2,454,149 |

The table applies the [same relaxation](pos-run-price-proof.md)
to all three arms. At 262,144 B the stricter [independent
calculation](pos-coupled-call-results.md) already gives exact
optima of 5,573,908 B, 3,788,250 B and 1,093 B. Those feasible
values supply lower bounds for both grouped arms because either
reader can issue independent requests. The independent column
above exposes the effect of relaxing primary credits.

For the matched 262,144 B cap, all descriptors could eliminate
555 primary calls at the fixed reset. The sum of per-key
maximum credits across both start modes is 557. The two totals
at 249,802 B are 579 and 581. The bound grants all fixed-reset
credits to every placement, even if it could earn none.
A looser ceiling at the smaller capacity is therefore insufficient
evidence of better sharing there.

When **no primary savings** are credited, the same method bounds
the stricter problem as follows.

| Call price B | Independent | Fresh groups | Groups with carry |
|---:|---:|---:|---:|
| 0 | 5,573,932 | 11,076,298 | 14,208,480 |
| 64 | 3,787,949 | 6,149,837 | 7,136,693 |
| 256 | 1,439 | 15,555 | 15,555 |

At 256 B per call, the common primary allowance changes the
carry ceiling by more than two orders of magnitude. Localizing
credit to the keys where a placement actually reaches a primary
cut is a promising way to tighten that estimate.

## What was tested

A sweep covers all 369,686,747 nonempty predicate-object keys
in order. Each key can reuse its predecessor's decoded terminal
POS frame or reset. Compare to inline POS with identical choices.
A reader pays requested bytes plus the stated price per primary
or OSP request. Every reference uses a 22 B descriptor. A group
can fetch at most 12,342 new donor bytes for up to 16 contiguous
full constant-key references. Only a verified shared donor
can carry to the next group. Between keys there is no donor
carry. The smaller primary capacity leaves 12,342 B of the
same 256 KiB budget for donor staging on both sides.

The [registered calculation](pos-run-price-protocol.md) tests
necessary V5 width conditions. Of 1,935,431 references, 986,023
could occur on such a chain by individual width, rank completeness
and key count. These form 156,025 potentially connected stretches.
The program tests 9,905,220 candidate suffixes including single
pairs within the carried payload cap. Of these 9,904,514 pass the
fresh cap. All 706 other suffixes require at least one carried
donor even under the optimistic width model. These overlapping
intervals cannot be summed as independent opportunities.

The [proof](pos-run-price-proof.md) permits hidden splits that
disagree between groups. It also lets groups ignore primary
partition boundaries during donor pricing. Real adjacency,
CRC, skip, uniformity and lane checks can only shrink this
search. The model excludes gap overreads, alternate physical
order, retained projections, cross-key donor caching and
speculative failed reads. A partial-lane format would require
a different cost model. This study measures neither latency
nor throughput.

## Checks and reproduction

The [receipt](../bench/results/vldb-pos-wd-v1/run-prices.json)
retains 20 slopes for each of three call prices on the private
journal and on the public synthetic V5 control. The five adaptive
controls do not use the required V5 widths. The checker reconciles
the three independent prices with the archived scores and
recomputes every ceiling. It tests monotonicity in call cost,
convexity in the slope and bounds on the intercepts of secants.
For each slope the response is the maximum of affine lines
whose intercepts are possible storage savings. A secant's
intercept lies between the intercepts of maximizing lines at
its two endpoints.

```sh
p=bench/vldb/packed_study
python3 -B "$p/run_price_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_run_price test_run_price_receipts
```

Generated controls enumerate all small placements, batch
boundaries and carries on 300 inputs. Another 500 check the
fixed primary credits against explicit partitioning. A
three-group counterexample records a 16 B gap between the
optimistic transfer and the least consistent transfer.

Full derivation uses worker `99f1b15720d303adcfacc85c2b719c87275225ba`
or its identical files and the [original private journal](pos-wd-holdout.md#reproduction-and-retention).

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/run_price_worker.py" "$s/journal/frames.gz" "$r/prices.json"
python3 -B "$p/run_price_check.py" --compare "$r/prices.json"
```

The single low-priority Python 3.14.5 worker on shared Darwin
arm64 recorded 203.80 s elapsed, 203.02 user seconds and
111,443,968 B peak RSS during the audit. The outer process
monitor reported 204.17 s elapsed through shutdown.
