# A failed reset costs one byte despite gains at both endpoints

The [1.25B-row audit](pos-wd-holdout.md) now places the maximum
storage saving at **3,788,250 to 3,788,277 B** at 64 B per read
request. The [earlier gap](pos-reset-dual-results.md) was 107 B.
An extra 47 B of feasible saving and a 33 B reduction in the upper
bound leave 27 B unresolved. The upper candidate saves read cost
under both repeated cold starts and full retention. A mix of
resets makes it infeasible by one byte equivalent.

This compares every complete sorted sweep with inline POS under
the **same** resets. Each key may inherit its predecessor's last
decoded frame. The objective sums requested bytes plus the
specified call charge. It protects the aggregate worst case and
still permits losses on individual keys. No wall-time improvement
or SPARQL workload mix follows from this model.

| B per call | Feasible saving B | Upper B | Gap B | Outcome |
|---:|---:|---:|---:|---|
| 0 | 5,573,844 | 5,573,932 | 88 | Transition stop, prior bracket retained |
| 64 | 3,788,250 | 3,788,277 | 27 | Improved lower and upper |
| 256 | 1,093 | 1,093 | 0 | Earlier exclusion proof retained |

## A conditional solution and a relaxation

First fix the earlier price-minimizing choices in the over-cap key
components. An exact integer fill outside them saves 3,788,250 B.
Then revalue the difference between separable debit and true
worst cost with [seven enhanced prices](pos-integral-protocol.md).
The [proof](pos-integral-proof.md) converts the strongest result to
a necessary packing budget. This permits all choices, including
changes inside the over-cap components. Both independent integer
recurrences agree on each completed packing.

The table shows signed changes relative to inline POS. Separate
starts read every key afresh. Retaining one decoded boundary frame
for every eligible successor gives the other endpoint.

| Plan | References | Separate bytes | Calls | Retained bytes | Calls | Worst excess at 64 B |
|---|---:|---:|---:|---:|---:|---:|
| Conditional | 4,210 | −50,140,171 | +268,486 | −302,851 | +4,209 | −3 |
| Relaxed witness | 4,209 | −50,140,551 | +268,492 | −302,937 | +4,208 | +1 |

For example, the relaxed witness has excess −32,957,063 B at the
first endpoint and −33,625 B at the second. Checking only those
endpoints would admit it. The conditional result can still harm
1,979 keys out of 369,686,747, by up to 7,912 B on one key. The
relaxed witness can harm 1,987. Neither achieves a strict guarantee
of call neutrality. The [separate impossibility check](pos-sweep-results.md)
rules out a nonempty strictly call-neutral selection here.

## Work and stops

| g | Enhanced minimum | Allowance B | Peak forward / reverse labels |
|---:|---:|---:|---:|
| 143 | −325,803,825 | 99 | 41 / 14 |
| 286 | −325,812,977 | 81 | 46 / 16 |
| 571 | −325,831,217 | 72 | 56 / 20 |
| 1,142 | −325,867,761 | 68 | 71 / 26 |
| 2,283 | −325,940,785 | 66 | 104 / 42 |
| 4,565 | −326,132,081 | 75 | 217 / 76 |
| 9,130 | −327,021,799 | 134 | 269 / 121 |

The first five minima equaled the previous scalar minimum minus
`64g`. Increasing the bonus further changed the optimum and weakened
the certificate. Retain all seven probes. The best allowance
was 66 B, with 65 B used by the relaxed witness. The prior 557
potential primary savings alone allowed 35,648 B.

| Packing | Unresolved items | Types | Capacity B | Binary groups | Transition bound | Decision bytes |
|---|---:|---:|---:|---:|---:|---:|
| Zero call price | 2,047 | 41 | 189,476 | 195 | 36,948,015 | 4,618,502 |
| Fixed active at 64 | 1,183 | 22 | 61,185 | 108 | 6,608,088 | 826,011 |
| Relaxed at 64 | 1,044 | 17 | 49,405 | 84 | 4,150,104 | 518,763 |

The zero-price packing exceeded the registered 32 million transition
limit. Its decision bytes are a forecast only. The worker declined
that packing before allocation. On the six public controls, the
zero-price calculation closed the synthetic V5 bracket of 93,005
to 93,095 B at 93,015 B. For this control the fixed-active fill
at 64 B still saves 80,330 B and the earlier 22 B gap remains.
The other five controls retain zero at both prices.

## Reproduction

The [aggregate receipt](../bench/results/vldb-pos-wd-v1/integer.json)
and [bounds](../bench/results/vldb-pos-wd-v1/integer-bounds.json)
contain source commitments, mask hashes, stops and costs. The shared
Darwin arm64 run used one low-priority Python 3.14.5 process. It
peaked at 97,861,632 B RSS and used 233.76 s elapsed, 202.19 user
seconds and 0.99 system seconds for the offline audit. The public
check uses the original costs, controls and independent small
exhaustive comparisons.

```sh
p=bench/vldb/packed_study
python3 -B "$p/reset_integer_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_reset_integer test_reset_integer_receipts
```

For a fresh derivation from ranks, use the [original private
journal](pos-wd-holdout.md#reproduction-and-retention) with worker
`8516d250a385d3e194f50fb15ba716996de6b26a` or the identical
worker files in this release.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/reset_integer_worker.py" "$s/journal/frames.gz" "$r/integer.json"
python3 -B "$p/reset_integer_check.py" --compare "$r/integer.json"
```
