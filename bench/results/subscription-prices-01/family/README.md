# When every gap looks feasible but two gaps conflict

A 64-slot example has integer minimum **213**. Ordinary interval pricing stops at **212**, even when strengthened by all first-round half-integral capacity combinations and by every exact one-gap hull in the space of per-column history marginals. One inequality looking at two gaps closes the gap when priced alongside a capacity and an ordinary parity inequality. All three prices are one. The charged products cancel existing discounts, preserving a minimum-cut calculation.

This is a synthetic scheduling counterexample with actual contiguous event expansion. It contains no historical traffic, engine measurements or publication claim. [Proof and definitions](PROOF.md) give the construction for all even K ≥ 2 and any positive number of copies n.

## Reproduce

The parent manifest covers all files here. From this directory use unoptimized Python 3.12 with the standard library.

~~~sh
(cd .. && shasum -a 256 -c SHA256SUMS)
nice -n 18 python3.12 -IBS -Werror check.py
~~~

Verification is read-only. The optional mode --create writes results.json and witness64.json with exclusive creation in the script directory. It is only for a fresh folder containing the script. No repository files, solvers, graphs or network services are needed.

| Slots | Copies | Independent local histories checked | Ordinary bound | Exact | Gap after one global ceiling |
|---:|---:|---:|---:|---:|---:|
| 2 | 1 | 33 | 28.5 | 29 | 0 |
| 2 | 2 | 68 | 57 | 58 | 1 |
| 2 | 4 | 192 | 114 | 116 | 2 |
| 4 | 2 | 1,092 | 62 | 63 | 1 |
| 8 | 2 | 3,140 | 72 | 73 | 1 |
| 64 | 1 | 2,017 | 183.5 | 184 | 0 |
| 64 | 2 | 31,812 | 212 | 213 | 1 |

The checker enumerates 38,354 local column histories across seven cases. Enumeration is exponential in the longest column history, so these checks use small copy counts. The symbolic proof is independent of enumeration. It computes every local minimum before and after the repair, verifies the bounds by summation, checks all four global witnesses in the full tariff, verifies projected marginal identities and connectivity, and compares the generated evidence byte for byte. A separate slot-state search covers the four cases with K ≤ 4. [results.json](results.json) reports one-edition values, with the ordinary value stored in quarters. Its final field per case gives the gap for two identical editions with every crossing forbidden.

## Witness format

[witness64.json](witness64.json) covers the 64-slot two-copy case. It has 40 columns, 208 events, 13,520 Boolean occurrences, 196 batches and 334 possible stays. The two-copy construction fits **inside one edition**. An update is unnecessary.

- The roster specifies a synthetic project label, rows, width, events and consecutive batch sizes. The columns dictionary maps the proof names to zero-based event column IDs. It is one valid roster, outside the particular four-project history inventory.
- Number distinct requests from zero in batch and first-occurrence order. A stay ID is its start request. A gap numbered t follows batch t. Each load vector includes the final zero.
- The starts dictionary lists the four schedules. A is the feasible upper witness. B exceeds K on the late gaps. The alternative coupling U,V agrees on every column marginal. Its purpose is local feasibility, and U exceeds K on early gaps.
- The root object packs service and start prices in eighths using one byte 9p + q per request and sorted nonzero gap prices. It is a lower-bound witness only. Its ceiling does not prove the exact cost.
- Each entry of cuts gives an origin and a priced capacity gap. The parity row sums the products of the listed pairs plus the single indicated stay. The mixed row sums its three products and all listed filler stays. All three right sides and the price signs are specified in the proof.
