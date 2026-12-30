# A finite storage bound for local inverse access

## Problem and prior methods

A coarse predicate frame partitions the predicate, subject, object order (PSO) into blocks. The I representation stores each block as a list of local PSO slot numbers in object order, with increasing slots within each object. Call this list π. Every slot occurs once. Reading π(i) gives slot x at posting ordinal i. To recover the object for x, first recover i = π⁻¹(x), then use the [base count representation](../incidence-coarse-source-01/METHODS.md) to determine which object owns i. Here a lane means one I block. The F and H representations stay unchanged.

[Barbay and Navarro, §4.1](https://arxiv.org/pdf/0902.1038#page=8) already recover labels through inversion and posting boundaries. [Munro, Raman, Raman and Rao, §3.1](https://arxiv.org/pdf/1108.1983#page=7) describe shortcuts on permutation cycles. The question tested here is narrower. Can we fit the directory, per-cycle rounding and physical padding inside **199,331,264 bytes** of headroom on this particular image while bounding residual probes? The proposed combination uses one representative per long cycle, a rotation of these representatives and a per-lane choice between separate and joined cycles. This is no claim of priority or optimality.

~~~text
Original PSO slot x
         |
         v
  Optional rotation σ(x)     π remains in the original file
         |
         v
  Walk g = σ ∘ π  <--------- one jump to the preceding landmark
         |
         v
  Found ordinal i with π(i) = x
         |
         v
  Resolve label using base histogram and axes
~~~

## Why weaving works

Fix t = 14. For a cycle of length k > t, marking every t positions with a wraparound gap of at most t uses ceil(k/t) markers. Separate cycles can cost much more than a single ceiling on their total length. Every 15-cycle needs two markers. Short cycles require none.


Expose 15 labels from each long cycle. Group numerical labels in buckets of width 15. Any r cycles expose 15r distinct labels, which occupy at least r buckets. [Hall's theorem](https://doi.org/10.1112/jlms/s1-10.37.26) thus gives distinct buckets for the cycles. Pick one representative label, called a pivot, per matched bucket. A nibble per bucket can code zero for absence or one plus its local offset. [The matcher](core/buckets.rs) uses layered augmenting paths as in [Hopcroft and Karp](https://web.eecs.umich.edu/~pettie/matching/Hopcroft-Karp-bipartite-matching.pdf). Matching is needed only for the pivots. Greedy first choices can strand the last cycle.

For two or more long cycles, order their pivots numerically and let σ send each pivot to its cyclic successor, fixing all other values. With fewer cycles use identity. In g = σ ∘ π only the edges entering pivots change. Following g now traverses one original long cycle from its pivot up to its last source, then enters the next pivot. This splices all long cycles into one. Short cycles are untouched. If M labels belonged to long cycles, marking positions 0, t, 2t, … on the combined cycle costs ceil(M/t) markers. Each marker stores the ordinal of its preceding marker in cycle order. The original permutation stays intact.

The adaptive policy in [plan.rs](core/plan.rs) tries strides 1 through 14 in increasing order on the original cycles. It counts markers as the sum of ceil(k/t) over cycles strictly longer than that candidate stride. It accepts the first candidate with at most 65,535 markers whose **rounded byte cost** fits that lane's woven allowance. Otherwise it uses the proved stride-14 fallback. Lanes of length at most 14 always omit the payload. The policy optimizes the admitted stride within the separate-cycle family. Smaller stride need not minimize transferred pages.


## Point and batch proof

Partition g into source segments S = [p,m) between consecutive markers. Each unmarked cycle forms a separate segment. Let U = π(S) be its raw targets. Both the S family and the U family partition the lane. For marked segments, g(S) = (p,m]. Hence σ(x) lies in (p,m] for any x in U.

Start at σ(x), follow g and jump from the first encountered marker m to p **before** taking its outgoing edge. Continue without a second jump. At each tested source v read y = π(v). Return v if y = x, otherwise advance to σ(y). The walk examines the tail of S, then its head, ending at the unique predecessor of σ(x). This argument includes starting on m. An unmarked walk closes its cycle. Thus the checked walk reads exactly d = |S| ≤ t packed fields. With immutable, independently admitted input the final answer after t−1 misses can be inferred by applying any pending jump first. The trusted walk costs min(d,t−1). At stride one this may use no residual fields. Metadata access is still required.

For a set X of k distinct requested slots, discard solved requests and scatter each pair encountered to every matching destination. A touched segment is solved completely by its first request. For a lane of u slots the checked count is therefore

~~~text
C(X) = sum over segments with U intersecting X of |S| ≤ min(u, t k).
~~~

Duplicates still need their output destinations. A second batch without a shared map pays again. Summing separate point calls over all slots costs Σ d², whereas one complete grouped reconstruction costs u. The trusted point total is Σ d min(d,t−1). The [walk implementation](core/walk.rs) validates grouped reconstruction against direct scatter on every lane. It tests both point variants on a deterministic subset. Independent all-point counts in the receipts come from these formulas.


A tighter bound uses the order of requests. Let Y = σ(X), let b count edges of g entering Y from outside and let e count edges of π entering X from outside. A partially selected target segment g(S) contains an internal edge crossing Y. There are 2b crossing edges, counting entry and exit, and each partial segment contributes at most t−1 extra fields. Consequently C(X) ≤ k + 2(t−1)b. If X consists of h nonwrapping numerical intervals, then b ≤ e+h. Indeed g(i) belongs to Y exactly when π(i) belongs to X. Rotation replaces at most one pivot per interval, so at most h formerly inside sources can become outside. This refinement applies to the numerical rotation, without assuming independence between requests.

The [second oracle](proof/segments.py) checks these inequalities with actual walks and a different representation of the predecessor mapping. Its [rank-routing helper](proof/routes.py) serves only to test the logical partition. The physical worker stores direct previous ranks. A counterexample uses two subjects containing the same 8,192 distinct objects. The resulting 16,384-entry transpose permutation sends i to floor(i/2) + 8,192(i mod 2). Requesting slots 64 through 127 touches 64 separate 14-cycles. The checked walk reads 896 fields despite the contiguous requests. This is a bound for this algorithm, with no corresponding lower bound for specialized layouts.

## Storage proof

Let W(z) = 8 ceil(z/64) bytes. For a lane with u > 14 and m markers, the independent streams in [index.rs](core/index.rs) cost the following amounts.

| Stream | Bytes |
|---|---:|
| Header | 16 |
| Low nibbles | W(4m) |
| Unary high stream | W(m + ceil(u/16)) |
| Prefix counts | W(16 floor((u−1)/512)) |
| Previous marker ranks | W(m ceil(log₂ m)) |
| Pivot buckets | 8a, with a = ceil(u/240) |
| Successor summaries | 8 times each successive ceil(a/64) until reaching one word |


When m is zero omit all four marker streams. With no pivots omit both pivot streams. The first pivot word needs no summary if a = 1. Marker highs and lows use monotone coding as described by [Vigna, §2](https://arxiv.org/pdf/1206.4300#page=2). Header fields, terminal entries, bit order and empty lanes are specified in the [archived format description](core/README.md#receipts-and-binary-boundaries).

For weaving, charge every eligible lane for pivots and m = ceil(u/14). Monotonicity in m gives a ceiling on every lane. The adaptive admission check preserves that ceiling. The directory uses 128 + 8(8,604+1) + W(32(30,673+1)) = 191,664 bytes. Applying the per-lane charge to the [observed geometry](core/geometry.tsv) gives a total ceiling of **198,931,080 bytes**, including that directory. Adding it to the observed base leaves **400,184 bytes** under four numeric bytes per graph triple. This bound depends on the base's actual extent and shape. No universal four-byte guarantee follows.

For comparison, independently rounded cycles at stride 14 can require 316,156,080 auxiliary bytes under the same coding choices without pivot arrays. This is a worst-case ceiling for fixed lane sizes. It says nothing about the actual separate-cycle cost on a specific permutation. In fact, the adaptive run used pivot rotation in only 10 of 30,673 lanes. The [full ledger](core/budget.json) records the component ceilings and controls.

## What the counter measurements mean

[kit.py](core/kit.py) extracts object-ordered blocks from a verified image. The supervisor reopens the new index and feeds the lanes to a separate validation process. The validator uses direct inverse scatter for ground truth, checks the segment coverage, re-encodes each proposed lane with the supplied stride and pivots, and compares both point variants to the direct answer on 1,037,034 probes per mode. Re-encoding shares construction logic. Exact historical SHA-256 comparisons independently constrain the final byte sequence. The local inverse gives an ordinal only. The original PSO and POS proof remains a prerequisite.


A first-hit forward scan inspects u(u+1)/2 fields summed over all u targets. Page totals count distinct logical residual pages separately for every point, including fields that cross page boundaries. Neither field counts nor page counts are time measurements. Including the entire selected auxiliary lane and two directory pages per point, with header and lane geometry already known, gives this conservative model for the adaptive layout.

| Logical page | Mean first-hit pages | Mean adaptive residual pages | Mean adaptive pages with the conservative charge | Fraction of slots in lanes losing on aggregate residual pages |
|---|---:|---:|---:|---:|
| 4 KiB | 40.028 | 9.842 | 20.522 | 20.09% |
| 16 KiB | 10.871 | 7.508 | 12.428 | 37.78% |

These averages weight each I slot equally. The last column classifies entire lanes by their aggregate residual page totals. The 16 KiB conservative charge exceeds the first-hit average, so that model cannot certify a gain. Actual metadata access, cache reuse and batching require measurement in a sparse reader. Whole-lane scans are a weaker comparator than first-hit scans. The worker allocates linear scratch for one lane and the supervisor holds frame and lane directories. Its validation traffic, application memory and physical I/O are outside the four-byte budget.
