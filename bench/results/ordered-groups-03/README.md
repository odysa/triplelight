# Does direct ordered projection need a lexical mask?

A dependency review asks for every changed dependency whose supplier is
reachable from a local package. Many events share the same supplier.
The executor can reuse the reachability result, but each event still needs
a separate output row in lexical order.

Two implementations order the groups before producing rows. **M** stores
a mask in lexical order. **L** stores a sorted list of matching positions.
On 160 ordered requests, **their total times differed by less than 1.6%**
on each API and pass. The registered test required L to reduce time by
more than 10% in all four comparisons. It missed that target in every one.
The first HTTP pass also exceeded the p99 limit.

![The four list-to-mask total ratios range from 0.993 to 1.015. The first HTTP pass has a p99 ratio of 1.112.](ratios.svg)

## Which gains survived the switch to a list?

All four arms use the same grouped bitset reachability producer and the
same pair of binaries. W expands matches and sorts packed keys. F encodes
groups once, builds keys for the products and sorts them. M and L use the
same group encoding, sort the factors, then enumerate matching positions
in order. L changes the final adjacency representation and enumeration
algorithm. Both direct implementations still consume the producer's
physical incidence words.

Each table entry divides the first arm's time by the second arm's time.
Below one favors the first arm. Each total is the geometric mean of eight
within-block ratios. L/M is the only registered decision.

| Interface | Pass | L/M | M/F | M/W | F/W | L/F | L/W |
|---|---|---|---|---|---|---|---|
| Rust IDs | First | 0.9926 | 0.7843 | 0.4719 | 0.6017 | 0.7785 | 0.4684 |
| Rust IDs | Repeat | 0.9981 | 0.7767 | 0.4720 | 0.6077 | 0.7752 | 0.4711 |
| HTTP | First | 1.0151 | 0.9157 | 0.8213 | 0.8969 | 0.9295 | 0.8337 |
| HTTP | Repeat | 0.9992 | 0.9260 | 0.8194 | 0.8848 | 0.9253 | 0.8187 |

Both direct implementations used about 53% less embedded request time
than W and 17–18% less HTTP time. Their additional reductions relative
to F were 22% on IDs and 7–8% on HTTP. The common strategy of preserving
the group order through emission is a plausible explanation for these
gains. Both arms still use upstream bitsets. This experiment cannot
isolate the cost of each step in ordering and emitting the results.

## What the totals hide

| Interface | Pass | L/M p99 | L/M peak RSS | L wins / ties / losses on blocks | L loses on matched requests |
|---|---|---|---|---|---|
| Rust IDs | First | 1.0233 | 1.0003 | 6 / 0 / 2 | 66 of 160 |
| Rust IDs | Repeat | 1.0082 | 1.0003 | 5 / 0 / 3 | 67 of 160 |
| HTTP | First | 1.1117 | 0.9959 | 3 / 0 / 5 | 76 of 160 |
| HTTP | Repeat | 0.9943 | 0.9959 | 4 / 0 / 4 | 78 of 160 |

- **Tail sensitivity.** For first-pass HTTP, block 6 had p99 values
  of 13.598 ms for L and 7.315 ms for M. Omitting that block together
  with its matched reversal brings the [p99 ratio](rosters.tsv) from
  1.112 to 1.047. Omitting any other pair leaves the ratio above 1.05.
  All eight blocks remain in the decision. L missed the total criterion
  under every pair omission.
- **Order sensitivity.** The first HTTP total ratio was 0.987 when L
  ran earlier than M and 1.044 when it ran later. The [order splits](sensitivity.tsv)
  show an association with launch order. They cannot identify its cause.
- **Individual losses.** Counting the 5,120 same-block L/M comparisons,
  L won 2,584, tied 6 and lost 2,530. It took over 1.5 times as long on
  [98 calls](spikes.tsv). The largest ratio was 4.718 on the repeated
  HTTP request named t-review-rg-02-add, with 2.734 ms for L and 0.580 ms
  for M. No L/M request's matched median exceeded 1.5.
- **Secondary misses.** M/F and L/F both missed the 10% reduction on
  HTTP. The first-pass M/F ratio for the rg project was 1.059, beyond
  the project limit. The [24 screens](screens.tsv) retain every result.
  The materials include [absolute latencies and throughput](latency.tsv),
  [per-request losses](losses.tsv), [action losses](action-losses.tsv)
  and [counts of wins, ties and losses](adverse.tsv).

## Reproduce offline

From this directory, use Python 3.12 or 3.14 with the standard library.

~~~sh
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror replay.py --self-test
python3 -IBS -Werror replay.py --output reconstructed
~~~

The portable replay checks all 2,560 diagnostic and 20,480 timed
assignments in the [compressed receipts](responses.tsv.gz) and [worker records](workers.tsv).
Every response matched its ordered reference. None were
missing, refused, wrong or timed out. The replay recomputes the comparison
tables and chart byte for byte. The self-test rejects 538 damaged inputs
and checks the exact decision boundaries. It also tests 22,260 small
incidence and order combinations against explicit expansion. The new output
directory contains the schedule, every measured clock with expanded
answer digests, and all 3,840 request and 960 action comparisons.

The [protocol](PROTOCOL.md) describes the controls, clocks, formulas,
[normalized experimental patch](list.patch), original source revision
and limitations of the private enrollment. The [prior public experiment](../ordered-groups-02/README.md)
provides the reference commitments. No previous timings enter this comparison.
Links to earlier study directories resolve under `bench/results` in the repository.

For a separate graph check, rebuild the workload from the
[24 public lockfiles](../ordered-groups-01/source/README.md). Set
`review` to the generated directory containing `inputs`. Set `tree` to a
fresh checkout at `76f65594c748b46f2fdf55487949f77fc8361a87` or to that
checkout with the supplied patch applied.

~~~sh
python3 -IBS -Werror replay.py --source "$review" --code "$tree" --self-test
~~~

The two optional checks are independent. The source check reconstructs
positive-length reachability, ordered terms and serialized answers from
258,028 triples. The code check applies or reverses the patch in memory
and verifies the measured source fingerprint without modifying files.

**Scope.** This is one machine, one serial caller and 40 selected actions
with four equivalent spellings. First requests can benefit from the OS
cache. The workload uses unique all-IRI tuples and at most 128 active
inner positions. Nearby estimates here do not establish equivalence,
a general break-even point or performance on wider groups, cold OS
caches, competing engines or concurrent workloads.
