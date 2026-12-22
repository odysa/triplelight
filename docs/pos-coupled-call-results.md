# Exact robust limits for shared POS on the 1.25B-row snapshot

At 64 B per request, a placement can save **at most 3,788,250 B**
while guaranteeing no extra aggregate read charge for every
permitted reset pattern of one complete sorted POS sweep.
Two different placements attain this limit. The calculation
closes the [last 27 B gap](pos-integral-results.md). The optima
at all three registered prices are now exact under the model.

| B per request | Maximum stored saving B | B per triple | References in a witness | Worst extra B equivalent |
|---:|---:|---:|---:|---:|
| 0 | 5,573,908 | 0.00444644 | 7,332 | −8 |
| 64 | 3,788,250 | 0.00302197 | 4,210 | −3 |
| 256 | 1,093 | 0.00000087 | 1 | −111 |

The [source](pos-wd-holdout.md) has 1,253,567,798 rows and
369,686,747 nonempty predicate-object keys. Fix the four-order V5
geometry, 22 B references, logical order, exact key intervals,
256 KiB primary requests and a separate complete OSP donor read
per reference use. Each key can retain its predecessor's terminal
decoded frame or reset. Charge read bytes plus the stated fixed
price per request against inline POS with the **same** resets.

At 64 B the maximum is only 0.08331% of the 4,546,970,882 B
inline POS body. It falls far short of the [unpriced storage
saving](pos-sweep-results.md) of 1,462,377,987 B. Achieving
large storage savings with tight read limits calls for changing
at least one of the assumptions. Subject-lane projections,
coalesced donors, shared donor caches or different frame layouts
would require separate evaluation. This is an offline limit on
one snapshot. It gives no SLA for an individual key, prediction
for an arbitrary workload, ingestion rate or latency result.

## Closing the 64 B case

Try to improve on 3,788,250 B by one byte. Use the [registered
coupled price](pos-coupled-call-protocol.md) with `g=80` and
the slope `a/b=485/86`. Both variants of the [signed contact
offset](pos-coupled-call-proof.md) yield an exact minimum of
−325,799,793. The first uses the earlier common pattern for an
integer call credit. The second allows ties to minimize that
credit. There is no additional gain from resolving ties on this
instance. Both retain the actual worst debit over **all** resets.
The common pattern alone had [only certified seven calls](pos-whole-call-results.md)
at the same bonus.

For either variant the integer upper bound on the number of
primary calls saved in the auxiliary pattern by a strictly
improving layout is

```text
floor((325799793 − 86 × 3788251)/(80 × 64))
    = floor(10207 / 5120)
    = 1.
```

A second saved call misses this threshold by 33 numerator units.
Thus the separable worst debit cannot exceed 64 B for a feasible
improvement. This is only 2 B below the [previous necessary
allowance](pos-integral-results.md). The distinction matters.
The earlier relaxed candidate used 65 B, passed both endpoint
checks and failed the full worst-reset check by 1 B equivalent.

At the tighter capacity, 653 potentially movable ranks of 12
types remain before applying the [multiplicity bound](pos-whole-call-proof.md#a-multiplicity-bound-for-the-integral-fill).
It fixes 224 selected and 209 omitted, leaving 220 movable
copies with 12,075 B of capacity. The 28 binary groups require
338,128 potential transitions and 42,266 B of decision tape.
Both independent [integer recurrences](pos-integral-proof.md)
give 3,788,250 B after restricting the search to include every
possible strict improvement. This excludes an improvement, and
a feasible witness attains the incumbent.

## Unequal individual effects at equal aggregate cost

Two different commitments in the [earlier](../bench/results/vldb-pos-wd-v1/integer.json)
and [new](../bench/results/vldb-pos-wd-v1/coupled.json) receipts
save the same 3,788,250 B. Both save 50,140,171 requested bytes
and add 268,486 calls with separate starts. Retaining every
eligible terminal frame saves 302,851 B and adds 4,209 calls.
The new witness has a separable debit of 61 B, eliminates one
primary call under the common pattern and saves 3 B in its true
worst case. Both witnesses have that worst aggregate saving.

The earlier witness can harm 1,979 individual keys. The new
one can harm 1,981. Each has a maximum per-key loss of 7,912 B
equivalent. Matching the aggregate cost therefore leaves room
for a different distribution of losses. Strict call neutrality
on both endpoint sweeps [precludes all references](pos-sweep-results.md#why-the-call-neutral-optimum-is-zero).

## Validation

The [bound file](../bench/results/vldb-pos-wd-v1/coupled-bounds.json)
retains both endpoints of each interval. The zero-price optimum
uses the [contracted packing](pos-whole-call-results.md). The
256 B price uses the [positive-item exclusion](pos-reset-dual-results.md).
For the two 64 B calculations both search directions agree on
all 272 components. Each price evaluation peaks at 40 forward
and 13 reverse labels with 601,554 B of witness tape.
The first bonus meets the stopping criterion.

One low-priority Python 3.14.5 process on shared Darwin arm64
took 38.29 s elapsed, 38.20 user seconds and 0.04 system seconds
for the final audit. It recorded 97,550,336 B peak RSS during
the audit and the process monitor recorded 97,566,720 B through
shutdown. The public checks cover earlier commitments, six
physical controls, direct partition counts and enumeration of
layouts and reset choices on 300 generated instances.

```sh
p=bench/vldb/packed_study
python3 -B "$p/reset_coupled_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_reset_coupled test_reset_coupled_receipts
```

Complete rank-level derivation requires the [original private
journal](pos-wd-holdout.md#reproduction-and-retention). These
commands use worker `bb14d9d59d5e2afcb7140d7d0148c46130eedebc`
or the identical worker files in this release.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/reset_coupled_worker.py" "$s/journal/frames.gz" "$r/coupled.json"
python3 -B "$p/reset_coupled_check.py" --compare "$r/coupled.json"
```
