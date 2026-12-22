# A complete negative transfer result for dense source caching

The [source-retention experiment](packed-source-evaluation.md) recovered
reads on short, dense intersections. Applying its admission rules to
the [frozen WDBench mapping](../bench/results/wd-native-routing/README.md)
exposes two independent barriers. **Every one of the 248 skewed
mandatory POS subsets fails both the full-source density test and
the clipped word-span test.** Increasing the cache budget or relaxing
only one test cannot admit these cases. This result concerns the
two source retention modes, independently of whether ordinary
streaming, target retention or a cursor would answer the query.

```mermaid
flowchart LR
  subgraph Earlier
    A[Generated intersections] --> B[Read both endpoints]
    B --> C[Try to retain one dense source]
  end
  subgraph Transfer
    D[Mandatory subject groups] --> E[Rank intervals]
    F[POS last keys] --> G[Forced subject intervals]
    E --> G
    G --> H[Check all possible smallest sources]
    G --> I[Enumerate every subset independently]
    H --> J[Compare widths and payload bounds]
    I --> J
  end
```

## Scope and screen

The input is the immutable four-order V5 snapshot containing
1,253,567,798 triples in 4,896,750 frames per order. We screened
all 2,658 written queries. Each group contains at least two
**distinct** predicate/object restrictions on one variable subject.
An exact duplicate posting adds no new restriction to intersection.
OPTIONAL arms and path expressions remain opaque. Only direct
mandatory atoms enter. The model excludes bindings produced at
runtime, mixed permutations and arbitrary rewrites of the query.

Of the 731 distinct mandatory POS keys, 723 resolved and 44 resolved
prefixes were empty. At least 512 rows occurred in 427 lists. Only
six could meet the density threshold based on the sparse evidence.
At the 64 MiB setting only one of the six could also meet the
294,524 B mask cap. A candidate that survives this screen can still
fail on exact endpoints, cache credit, planner or execution guards.

There were 2,362 queries with no such group, 294 with one and two
with two groups. Every key used in the 298 groups resolved.
Ten groups contained an empty prefix. The last column allows the
planner to consider only part of a group, even when another atom
would already prove an empty answer.

| Mandatory group category | Groups | Every input ≥512 | Entire group skewed and ≥512 | Some skewed subset ≥512 |
|---|---:|---:|---:|---:|
| Multiple BGPs | 183 | 148 | 103 | 105 |
| OPTIONAL queries | 100 | 81 | 59 | 59 |
| C2RPQs | 15 | 12 | 8 | 8 |
| Total | 298 | 241 | 170 | 172 |

For source length `n ≥ 512` the experimental filter requires some
input with more than `16n` rows. Among eligible inputs let `M` be
the largest count. A key can be a smallest side of a skewed subset
exactly when `16n < M`. Necessity follows from the largest operand.
For sufficiency pair it with that largest operand. The argument
counts each possible key once per group and allows arbitrary order
among tied minima. It gives 184 source occurrences on 102 different
keys. Thirty-one appear more than once.

## Endpoint proof

Consider one sorted, duplicate-free subject posting occupying logical
ranks `[a,b)`. For a known last key `s` of a frame at rank `r` in this
posting, strict monotonicity of the integer IDs gives

```text
first ≤ s − (r − a)
last  ≥ s + (b − 1 − r).
```

Subject minus rank is nondecreasing. The first matching fence gives
the smallest upper bound `A` on the first ID. The final matching fence
gives the largest lower bound `Z` on the last. Every posting in this
screen spans at least one known last key. Its closed extent must
contain `[A,Z]`. For this single-order information model these bounds
are simultaneously tight. Complete the left boundary with consecutive
predecessors of the first fence and the right boundary with consecutive
successors of the final fence. Feasibility of the original observations
ensures enough integer positions. Interior observed ranks remain
unchanged. Additional dictionary or cross-order constraints can only
shrink the family of feasible completions.

Let `W(u,v) = floor(v/64) − floor(u/64) + 1` when `u ≤ v`. Then
`W(A,Z)` lower-bounds the dense mask width. With `F` physical frames
occupied by the prefix, the 64-bit implementation charges at least
`176 + 8 × (W(A,Z) + ceil(F/64))` B. The POS pool at the 64 MiB
setting provides 589,824 B gross, 776 B directory and half of the
remainder for any one mask. Only one of the 184 source occurrences
even passes this conservative byte test.

For each group intersect the forced extents of **all** inputs of at
least 512 rows. Define `L = max A` and `H = min Z`. Whenever `L ≤ H`
every possible skewed subset's closed endpoint intersection contains
`[L,H]`. All 172 groups here satisfy that condition. This concerns the
intersection of closed spans. Actual posting intersections may be
empty. Missing runtime endpoint evidence disables the source path.

* The native density predicate requires `2W ≤ n` on the full source.
  The **minimum** observed lower bound on `2W − n` is +430. Even
  the highest possible density is at most 424/255 IDs per word.
* Both source modes require at most 1,024 words in the closed overlap.
  The **minimum** forced overlap is 1,275 words. This second barrier
  applies even if a small row count could authorize one candidate batch.

An [independent enumerator](../bench/vldb/wdbench/source_subsets.py)
uses the range of subject-minus-rank values and visits each subset
directly. Of 431 subsets, 76 had a short or missing side and 107
failed strict skew. The other 248 gave the same 184 distinct
group/source pairs, zero possible density passes, zero possible
width passes and the same two minimum margins. This enumeration
covers each actual group, whose arity ranges from two to four.

## How much encoded input is implicated?

For an ordinary, uninterrupted direct source scan the image of a
subject ID under `Prefix::enclose` is the first frame whose final
key is at least that ID with the same predicate/object prefix.
The map is monotone. Thus the images of `L` and `H` bound an interval
of frames that must lie inside the selected source interval. Remove
both endpoint frames even when fully aligned, to allow every legal
boundary cache hit. The remaining frames are whole, ordinary V5
source reads. Missing endpoint information leaves the full scan
and preserves this lower bound.

Summing the resulting interior payloads over the 184 possible
source occurrences gives 21,825,861 B. Full enclosing frame
payloads total 22,465,208 B. The smallest individual compulsory
interior is 827 B. Only 12 source occurrences could even meet
the single-batch row-or-word criterion under the lower bounds.

These are conditional costs for one scan of each possible source.
Choosing different subsets can invoke different operands. The sum
is neither a count of observed executions nor a lower bound on
aggregate WDBench traffic. Actual queries can short-circuit, refuse
scratch, employ a different algorithm or use a cached posting.
The calculation suggests studying retention of raw encoded intervals
separately from dense masks. It supplies no latency estimate.
The [live-budget reader](packed-budget-evaluation.md) uses the
same certificate to bound smaller source read buffers.

## Reproduction and evidence

The [anonymous receipt](../bench/results/vldb-packed-source-fences/eligibility.json)
commits to the query manifest, store, dictionary, POS file, rank
records, full POS offset array, selected last-key streams and analysis
scripts. We reused the private immutable directory and rank traces
of the [earlier study](../bench/results/wd-native-routing/fences.json).
No additional live store reads were made for this transfer. The
earlier generator's optional read-call count is outside the identity
check. Missing keys, unexpected ranks and malformed fences fail
explicitly. No original term labels, IDs or query text are emitted.

The public tests enumerate 26,460 increasing lists grouped into
4,860 classes of indistinguishable directory observations. They
exercise mixed frames, exact alignment, the final short frame, word
boundaries, maximum unsigned IDs, skew ties and malformed inputs.

```sh
p=bench/vldb/wdbench
z=bench/results/vldb-packed-source-fences
python3 -B -m unittest discover -s "$p" -p 'test_source_fences.py'
shasum -a 256 "$z/eligibility.json"
```

With the exact [source and snapshot](../bench/vldb/wdbench/README.md),
the following command regenerates the proof from scratch. It requires
the private inputs. Public tests can check the mathematical argument
and receipt identity independently of store access.

```sh
python3 -B "$p/source_screen.py" "$source" "$store" > eligibility.json
cmp eligibility.json "$z/eligibility.json"
```

Use the reader and analyzer revisions in the receipt when reproducing
the byte-identical file. The SHA-256 is
`f09dd8752fefc1dc586475531620cb7b45f562733f61e0cd2df01f3fdedb0dbe`.
