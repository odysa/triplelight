# Two physical encodings for a three-way comparison bound

This pre-measurement ablation uses the [frozen search worker](https://github.com/odysa/triplelight/commit/b0e00e267b2cacceeaea3b1fb4bf85e531f9326b)
and [independent solver](https://github.com/odysa/triplelight/commit/1227ec6ce4af63c7cc8ce34fb7f2c29a382b9cde).
Reuse the [Safe registration](role-safe-trial.md) with one extra
obligation. Through width 128 each direct arrival must use at most
Dynamic's tests, Finger's tests plus two and Clipped's tests plus two.
The independent solver optimizes a single comparison tree for each
physical span pair. No measured frequencies enter the choice.

```mermaid
flowchart LR
    S[Live and unseen spans] --> A{At least three live ranks}
    A -->|No| F[Ordinary suffix comparisons]
    A -->|Yes| R{Need a constrained tree}
    R -->|No| C[Clipped search]
    R -->|Yes| T[Same pivots in both layouts]
    T --> W[Aligned words and right directories]
    T --> B[Biased offsets and local ordinals]
    F --> E[Exact rank and next cut]
    C --> E
    W --> E
    B --> E
```

Use `--guard aligned` then `--guard dense` for each image and
semantics pair. Each layout supplies the full 2,208 assignments,
4,416 attempts in total. This is a non-clocked differential test.
The executable includes both tables plus Safe. Charge each policy's
plan against its own accessed representation. Do not report these
as per-query allocations or as the binary's resident set.

The two streams must agree on answers, eligibility, cursor cuts,
event counts, comparisons, and storage
charges unrelated to the encodings. Preserve any separately observed
hash-table probe variation. In the primary model code, directory and
node reads count with repetition even when touching hot addresses.

| Forecast on 1,248 ordinary requests | Aligned | Dense |
| --- | ---: | ---: |
| Immutable bytes | 63,700 | 49,751 |
| Shape-code visits | 88,847,632 | 88,847,632 |
| Scheduled roots | 53,053,910 | 53,053,910 |
| Scheduled nodes | 111,935,346 | 111,935,346 |
| Directory visits | 55,860,850 | 111,935,346 |
| Logical bytes | 648,310,716 | 760,459,708 |
| Roster ID tests | 776,867,810 | 776,867,810 |

Retain the 960 additional controls per layout. The published forecast
predicts 6,156,084 ID tests on these and no table bytes. Validate the
two capacities separately. Keep the 806 predicted ordinary losses to
Clipped. The stronger comparison bound has an explicit aggregate cost.

```text
2518784e8167af60ac193756e6b4a7bc5a1d4c789d9192f529fd3e1fb58a830c  source
3e4e5dccb6b84b62250f353043e6dc1e61225cdc0ac12efb9ff0f021fa88cfb5  launch
7b0ce434bc9d0d0b4395aab502513850d0bc266b2c672d6b251509a268b0caed  roles.py
6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6  resources.py
a24ef974b63dda7db6524710813769b70840ae8f12a5449814d0bf02872ca0ee  supervisor
e9b2118f77219f3354715d7b143616b6dda5ab7512124a0e7fad11c311751a7e  aligned.bin
2dba54fa2d4c0ddd0e9574ee61a2c7f414a08c527cf5c4f7488266314c8ca670  dense.bin
```
