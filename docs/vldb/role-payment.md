# Which lookup paid for the miss?

The [byte filter](role-byte-guard.md) can prove a miss without
knowing whether the query lies outside all remaining IDs.
On live IDs 10 and 12 the query 11 has no equal byte at shift
zero. It is still an interior gap. Assigning such a lookup to
the exterior would confuse a search shortcut with an ordered
certificate.

The [original-ID replay](role_payment.rs) adds two observations.
The first records the location of a fallback. The second locates
each sole candidate in the [split metadata](role-residue.md).
Projecting away these observations must reproduce **every**
previous byte class and singleton subdivision. This additional
replay was needed because a two-key live suffix can incur two
comparisons for any of a hit, a gap or an exterior miss. The
earlier comparison histogram alone cannot disambiguate them.

```text
no live rank                         -> empty
long axis or multiple candidates     -> original ordered class
clear or boundary candidate miss      -> filtered_miss
boundary candidate equality           -> boundary
one interior candidate                -> interior
```

A long axis or a multiple uses the ordered hull as usual.
Compare the query directly with the lowest and highest active
IDs in the independent observer. A value strictly outside is
`exterior`, an endpoint equality is `boundary` and a strict
interior value with only two live keys is `gap`. With three or
more keys the last case is `interior`. A candidate equality
credited at a boundary must be one of the prior boundary
hits. Conversely each prior boundary equality is still found
either as the sole candidate or through the unchanged fallback.
An interior candidate has at least two other live ranks.
Their coarse codes differ from its own, so the query is strictly
between the extreme IDs. The singleton refinement can remove a
full-ID test inside a payment class without changing that class.

## Forecast

The [payment supplement](../../bench/results/role-prefix-panels/payment-forecast.json)
contains the six-way partition for all 46 inputs before any
native filter result is used. Counts include the Stream replay.
They are additions to the previous forecast, with identical total
traffic and identical ID-test charges.

| Class | Ordinary | Supplemental |
|---|---:|---:|
| Empty | 153,182,670 | 2,377,728 |
| Exterior | 110,258 | 6,042,216 |
| Filtered miss | 624,572,326 | 50,462 |
| Boundary | 37,204 | 26,212 |
| Gap | 10,060 | 0 |
| Interior | 1,298,314 | 9,276 |
| Total | 779,210,832 | 8,505,894 |

Rank 10 spans the metadata word boundary. Ranks 11 through 15
fit entirely in the upper word already read for the shift. Under
a separate conditional load rule, skip the four-byte low half for
these ranks only. This saves 7,225,024 ordinary low-half references.
The lower 11 ranks still cost 13,027,574 such references. Charging
the extra 52,110,296 bytes against 139,805,952 bytes of eliminated
scalar payload leaves **87,695,656** logical bytes saved across
the ordinary panel. On that price 752 requests improve and 496
regress. All supplemental singleton cases use the low word,
so their net saving remains 104,208 bytes. The earlier price
which fetches both halves on every singleton remains a separate
comparison. The conditional branch and instruction count have
no cost guarantee.

## Replay

The [compressed classes](../../bench/results/role-prefix-panels/payment-calls.json.gz)
include neither IDs nor physical worker counters. Expanding to
canonical JSON gives SHA-256
`277c0b348f7994c4facd91fc6ea4301fe2cf5b5c675dc9d9e0d5b4c44aeb6159`.

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_payment
python3 -B -m docs.vldb.role_payment_profile | cmp - "$r/payment-forecast.json"
python3 -B -m unittest docs.vldb.test_role_payment
```

The original-SPO pass additionally requires the same [input
directory](role-live-hull.md) as the previous observer.

```sh
python3 -B -m docs.vldb.role_payment "$D" > payments.gz
gzip -dc "$r/payment-calls.json.gz" > payments-reference.json
gzip -dc payments.gz | cmp - payments-reference.json
```
