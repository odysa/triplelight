# When does a sharper comparison bound help?

Across the 1,248 ordinary requests, **Clipped used 0.80% fewer ID
comparisons than Finger**, winning 836 and losing 252. The additional
pivot tables meet stronger local constraints but all lose to Clipped
in total. Even with a free, perfect choice per request, they save
at most 17,876 more comparisons on this panel.

```mermaid
flowchart LR
  subgraph Before
    C[Dynamic and Finger receipts] --> B[Ordered search costs]
    M[Independent observer] --> P[Predict pivot and plan reads]
  end
  subgraph After
    N[Four new native arms] --> T[Check on every arrival profile]
    P --> T
    B --> T
    T --> S[Matched gains and losses]
    T --> H[Ex post price breakpoints]
  end
```

## Frozen replays

The [Clipped](role-clipped-trial.md), [Safe](role-safe-trial.md) and
[selective](role-selective-trial.md) registrations describe the four
guards, build identities and prior observations. All 8,832 new
invocations completed. The [replay](role-probe-replay.md) checks
each arm against the [G17 controls](../../bench/results/role-recovery-v11/)
and independently priced ordered lookup paths. Each arm covers 46
inputs, both closures, four traversal schedules and six projections.
The independent oracle checks weighted results. The trial preserves
the certificate work and traversal decisions. The hash-dependent
Meeting probe total differs from Finger in 48 ordinary requests per
arm. Each [audit](../../bench/results/role-prefix-panels/) retains
the affected IDs and both counts.

The following figures use 779,210,832 ordinary leader lookups per
arm. The comparison column counts both live endpoint decisions and
interior probes. The setup charge is a further 93,376 comparisons
per arm. Plan reads are summed field widths at each access, excluding
instructions, cache effects and payload ID loads.

| Receipt | ID comparisons | Fewer / tied / more than Finger | Table size | Plan reads |
|---|---:|---:|---:|---:|
| Dynamic | 2,732,363,202 | — | 0 | 0 |
| Finger | 732,254,736 | — | 0 | 0 |
| [Clipped](../../bench/results/role-prefix-panels/clipped-audit.json) | 726,423,728 | 836 / 160 / 252 | 0 | 0 |
| [Safe](../../bench/results/role-prefix-panels/safe-audit.json) | 821,626,380 | 394 / 124 / 730 | 88,977 | 3,286,579,182 |
| [Aligned](../../bench/results/role-prefix-panels/selective-audit.json) | 776,867,810 | 368 / 196 / 684 | 63,700 | 648,310,716 |
| [Dense](../../bench/results/role-prefix-panels/selective-audit.json) | 776,867,810 | 368 / 196 / 684 | 49,751 | 760,459,708 |

All four arms beat Dynamic in 1,144 cases, tying the other 104.
Compared to Clipped, Safe loses 720 ordinary requests and each
selective encoding loses 806. Dense stores 13,949 fewer bytes than
Aligned but addresses 112,148,992 more bytes in this accounting.
Only 198 distinct bytes of Dense and 227 of Aligned were touched.

The other 960 controls per arm yield 6,156,084 comparisons each,
tying Finger. The two selective encodings touch no table bytes
there. Safe still charges 42,521,000. All the preceding counts
are for benchmark variants, with no default change.

## Direction and high skew

| Clipped relative to Finger | Fewer | Tied | More | Comparisons saved |
|---|---:|---:|---:|---:|
| Forward | 132 | 40 | 140 | 884,446 |
| Reverse | 240 | 72 | 0 | 2,066,252 |
| Paired | 244 | 24 | 44 | 2,010,886 |
| Meeting | 220 | 24 | 68 | 869,424 |
| Skew inputs only | 48 | 0 | 48 | 666,734 |
| All other ordinary inputs | 788 | 160 | 204 | 5,164,274 |

The last two rows partition the same ordinary requests as the
first four. Skew covers only 96 requests but accounts for
494,536,766 Clipped comparisons. Forward improves in total
despite more losses than wins. The largest Clipped loss to
Finger is 1,045 extra comparisons on a request.

## How much could selection recover?

This [post hoc calculation](role_probe_prices.py) lets an oracle
choose among the six guards once per request, for free. It charges
$n+xb$ for $n$ comparisons and $b$ nominal plan bytes, with
$x\ge0$ in comparisons per byte. It excludes common setup.
For a request let $m$ be the best of Dynamic, Finger and Clipped.
A table paying $b>0$ can strictly improve on $m$ only if
$x<(m-n)/b$. A zero-byte table is checked directly against $m$.

On the [ordinary requests](../../bench/results/role-prefix-panels/probe-prices.json)
the best fixed choice uses 726,423,728 comparisons. Switching
freely between the table-free arms could lower that to 726,393,098.
Including all tables at $x=0$ could reduce it to 726,375,222.
The incremental saving is 17,876 even with perfect information.
For 928 requests a table-free plan already attains the optimum
at zero price. The largest break-even value is exactly $9/439$,
attained on 20 requests. At or above it no table improves even
one ordinary request under this model. Changing query mix, allowing
a different rule per arrival or charging instructions could change
the decision. These costs give no latency guarantee.

## Replay

Run the [independent comparison checks](role-probe-replay.md) with
the pinned [G23](../../bench/results/role-recovery-v16/index.json),
[G24](../../bench/results/role-recovery-v17/index.json) and
[G25](../../bench/results/role-recovery-v18/index.json) archives.
The [CI commands](../../.github/workflows/unified.yml) bind all
four manifest digests. To check the separate paired prices run

```sh
python3 -B -m unittest docs.vldb.test_role_probe_prices
python3 -B -m docs.vldb.role_probe_prices | cmp - bench/results/role-prefix-panels/probe-prices.json
```
