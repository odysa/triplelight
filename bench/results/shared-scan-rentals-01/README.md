# When should a reachability service keep an answer?

A query can ask whether hundreds of applications reach one supplier.
A single reverse traversal may answer the whole batch. Charging every
answer for that traversal independently makes caching look too attractive.
Keeping everything wastes space and can incur validation work on every
new revision. This experiment prices that decision.

The [policy](policy.py) shares a scan's price between requests and
reserves space for partly funded answers. Only a fully funded reservation
becomes a usable result. At the next revision invalid answers disappear.
Others can be dropped instead of paying a validation fee. The service
chooses which answers to keep from the current batch without knowing
later requests.

[The model and proof](model.md) give a worst-case factor of $2d-1$
against a service that knows the entire trace. Here $d$ is the largest
size of a minimally infeasible resident set when a conflict exists.
With $K$ uniform slots and more keys than slots this is the known
$2K+1$ paid-rejection lower bound. The analysis also allows joint
forward and reverse service, arbitrary downward-closed feasibility,
unequal builds, invalidation and maintenance. A separate
[error calculation](prices.md) covers incorrectly priced scans.

This is a synthetic experiment in logical units. It does not run SPARQL,
change any engine path or measure RAM, IO or wall time. The policy charges
the same storage for a trial as for a resident. Its reference implementation
also uses per-key arrays and a scratch flow graph. It omits the cost of
solving the cut and creating the catalog of offers. Prices independent
of the subset served are a strong assumption for actual graph searches.

## Results

A competitive guarantee can coexist with a loss to recomputing every
batch. [Eight streams](streams.json) of 64 batches each have total optimal
cost 2,962. Fresh joint service costs 3,105. Pricing each key separately
costs 4,266. These controls and streams are fixed across all four scales.
Larger $L$ makes admission slower.

| L | Policy cost | Wins / ties / losses vs fresh joint | Excess over fresh joint |
|---:|---:|---:|---:|
| 1 | 3,598 | 0 / 0 / 8 | 493 |
| 2 | 3,259 | 0 / 0 / 8 | 154 |
| 4 | 3,114 | 0 / 6 / 2 | 9 |
| 8 | 3,105 | 0 / 8 / 0 | 0 |

A separate repeated-demand stress trace approaches the guarantee from
below. Each row uses 192 phases at build price 32. The oracle pays the
minimum over all feasible histories, including prefetching.

| Slots | Requests | Online | Offline | Ratio | Bound |
|---:|---:|---:|---:|---:|---:|
| 1 | 12,256 | 18,208 | 6,144 | 2.963542 | 3 |
| 2 | 9,184 | 15,136 | 3,104 | 4.876289 | 5 |
| 3 | 8,160 | 14,112 | 2,112 | 6.681818 | 7 |

## What the checks cover

- [audit.py](audit.py) enumerates all feasible balances and comparator
  transitions on the specified finite test grids. [Results](cases.json)
  cover 138,464 services, 54,309 update steps and 10,398,125 transition
  comparisons. The examples include parallel request arcs, arbitrary
  conflicts and 977 builds served before eviction in the same batch.
- [limits.py](limits.py) runs the stress traces, fixed streams and two
  failure cases. Greedy funding can produce only 1 where the cut funds
  2. Admitting a new key before handling a discounted trial can leave
  rentals of 4 against funding of 3.
- [prices.py](prices.py) recomputes the cost of chosen covers under
  different prices. [The price grid](prices.json) has 12,800 cases
  and 204,800 comparisons against comparator transitions. Without the
  correction 14,425 local inequalities fail. With it all pass, including
  8,333 tight comparisons with positive correction.
- [The second checker](verify/check.py) enumerates individual purchases,
  evictions and service actions as a shortest-path problem. A separate
  subset recurrence prices joint rentals. It takes online decisions
  from the same policy. On 120 additional traces, 36 of 1,920 prefixes
  violate the uncorrected cost inequality. All pass with the correction.
  Of 480 scheduled direct-only overrides, 417 have a nonempty set of
  remaining rentals. The check covers 21,120 prefix and end-state pairs. [Stream](verify/streams.py)
  and [grid](verify/grid.py) cross-checks reproduce the other counts.
  The [transcript](verification.txt) lists each denominator.

All tests use nonnegative integers and exact arithmetic for comparisons.
Ratios are rounded for display. The finite checks can falsify a proposed
bound. They cannot prove a statement for an unrestricted input.

## Reproduce

Run from this directory in Bash with Python 3.12 or 3.14 and the standard
library. On macOS use `shasum -a 256 -c SHA256SUMS` for the first command.

```sh
sha256sum -c SHA256SUMS
PYTHON=python3.12 bash replay.sh
```
