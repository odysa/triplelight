# Exact output addresses from incomplete position information

[Proof](PROOF.md) · [Algorithms and charges](ALGORITHMS.md) · [Counterexamples](EXAMPLES.md)

A slot's prefix mass can be invariant even when other prefix masses vary.
This packet gives exact decisions for each specified output ordinal under
the fixed-gap, unit-capacity observation model. It uses one feasible
assignment, which can itself be obtained from the observed margins.

**Convex eligible gaps.** A canonical partition of label weights at every
prefix is represented by at most max(0,N−1) interval-activated pair
equalities in total for N slots. This bound is attained. The same two
extreme fillings per gap provide the minimum weight possible at each
slot. Neither the entire sorted word nor the other prefix masses need
be determined.

**Arbitrary eligible subsets.** A canonical equality partition can fail
even for one interior cut. One clamped linear potential test plus an
overlap test is nevertheless necessary and sufficient. A compressed
offline schedule handles all cuts without solving a flow per pivot.
The overlap test is necessary even if both extreme true prefix values
and their two linearized objectives agree.

## API

Every label ID is a dense nonnegative integer in object-key order.
Allowed lists contain disjoint sorted half-open ranges. Every row chooses
distinct labels. Its degree and every label supply are fixed. Exact
anchors can occupy singleton rows. Additional ordinal constraints and
unconditioned subjects spanning coarse blocks are outside this model.

```python
from model import solve_with_margins
from single import locate
from interval import Certificate, answer
from general import General

s = solve_with_margins(2, [((0, 2),), ((0, 2),)], [1, 1], [1, 1])
weights = (1, 2)
assert locate(s, weights, 0) == (0, 0)
assert locate(s, weights, 1) is None
priced = Certificate(s).price(weights)
assert priced == General(s).price(weights)
assert answer(*priced, 3) == ()
```

`locate` checks a single ordinal and computes extrema only for the
candidate gap. For repeated queries compile the convex `Certificate`
or arbitrary-domain `General` once and call `price` for each new profile.
A successful answer is a zero-based physical slot and inner offset.
`None` means ambiguous and `()` means certainly exhausted. These are
address decisions. An address may be fixed while the RDF term varies.

## Reproduce

Python standard library only. Use Python 3.14.3 with assertions enabled.

```sh
shasum -a 256 -c SHA256SUMS
python3 -B check.py >observed.json
cmp result.json observed.json
python3 -B adversary.py >controls.observed.json
cmp adversary.json controls.observed.json
python3 -B split.py >split.observed.json
cmp split.json split.observed.json
```

`check.py` enumerates legal assignments directly from row combinations
and groups them by column supply. It compares every supported rank, every
prefix value or ambiguity, every slot minimum and the expanded physical
addresses. It exercises binary weights up to complementation, integer
profiles, zero supply, zero-degree gaps, infeasibility and examples with
holes in eligibility. Census parameters give (label count,gap count).
All gap orders, allowed nonempty sets of the specified class and every
positive admissible degree are included in the exhaustive suites.
Wider randomized instances sample observed supply vectors, then enumerate
all matching assignments. Counts are finite checks, without performance
claims.

## Finite results

The direct assignment oracle agreed with the following comparisons.
The arbitrary-domain suites include some interval inputs also covered
by the convex suites. Counts are test executions, not unique problems.

| Suites | Supply classes | Assignments | Prefix judgments | Address judgments |
|---|---:|---:|---:|---:|
| Convex exhaustive | 55,102 | 78,309 | 3,620,110 | 3,248,927 |
| Arbitrary exhaustive | 9,424 | 11,084 | 389,936 | 375,232 |
| Wider sampled, both | 720 | 829 | 18,025 | 43,149 |
| Total | 65,246 | 90,222 | 4,028,071 | 3,667,308 |

Of the 4,028,071 prefix judgments, 1,364,404 were strictly inside gaps.
The correct result was ambiguity at 281,137 tested cuts. All 3,350,941
slot minima also agreed. There were 312,805 ambiguous address requests.
Another 144,036 requests had an exact nonexhausted address while at least
one other prefix was uncertain. Address judgments include two deliberately
exhausted ordinals per profile. The direct single-target implementation
was checked separately at 34,282 cuts and 57,795 requests. Six additional
small separating or empty-input cases are stored separately in result.json.

`adversary.py` reached the N−1 bound on 64 singleton slots and on two
dense rows totaling 128 slots. It checked 16,512 closed-form dense
prefixes and compared all 195 direct and scheduled decisions on a
64-slot control with holes. `split.py` compared component-local extrema
against the full residual on 512 generated cases, plus a 512-slot
forced-label example. Both controls were replayed byte-identically.

## Relationship to earlier work

The [complete-subject census](../join-addresses-01/README.md) uses
a specialized sweep for rows with known margins. The [whole-order
criterion](../join-prefix-proof-01/README.md) treats fixed entries
and ranked postings separately. Here we compile all prefixes for
convex eligibility and assess each requested rank, with a separate
test for arbitrary eligibility. The use of network flow, alternating
cycles, rank extrema and range minima is standard. The bounds count
logical work and make no assertion of historical priority.

## Limits worth testing on real data

The upper bound for constructing both row extrema is quadratic up to a
logarithmic factor on dense active domains. A general exact solver should
budget construction before committing to it. Where complete-row degree
bands suffice, their specialized rank construction is preferable. For
an isolated ordinal the single-gap path avoids compiling every row.
For many profiles over one reused outer block, compare the certificate
storage, alignment work, validation and compile cost against scanning F.
The finite scripts do not measure these deployment costs.

Section 6 of the proof explains the narrower parts that also hold with
auxiliary flow vertices, including cumulative per-label bounds at known
gap boundaries. The implementation exercises the plain unit network.
