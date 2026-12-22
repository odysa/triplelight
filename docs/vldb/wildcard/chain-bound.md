# A tight factor of two for scheduling the two chain traversals

The [race](chain.md) spends at most twice the lower of the two
complete scalar probe counts, including a shared baseline once.
The factor of two is tight for deterministic schedules that must
complete one of these two traversals in one pass. The restriction
to these traversals is essential. All graphs below have zero
correction. An executor that proves disjointness by some other
method could skip that work entirely.

## Model

A mandatory unary restriction supplies `n` sorted positive root IDs.
The same baseline as in the operator reads one mandatory count, one
second predicate total, `n+1` root seeks and `n` first degrees. All
IDs stay strictly below the terminal ID. Charge `h=2n+3` for this.
The scheduler also knows the full dictionary, root IDs and predicate
totals initially. It learns first degrees in root order without
rewinding. The two resumable correction computations expose the
individual ordered seek and count responses described in the
[protocol](chain.md). A scheduler may interleave these probes, and
may keep up to `b` unfinished earlier root jobs. Completing a forward
job means paying for every child and its incident degree.

An answer requires the baseline and either all positive forward jobs
or the complete reverse traversal. Discarding a still incomplete root
job beyond the buffer forces a reverse completion. A policy cannot
restart a discarded job, invent probes outside the two streams or use
extra metadata to skip unfinished work. The comparator pays the same
baseline and the cheaper of the two complete traversals. The claim
does not cover other algorithms, randomization or physical I/O costs.

## Before and after the cut

```mermaid
flowchart LR
  subgraph Before
    A[Fixed graph totals and ordered roots] --> B[First j forward jobs]
    A --> C[First r reverse probes]
    B --> D[Before reading degree j+1]
    C --> D
  end
  subgraph After
    D -->|forward discarded| E[Keep long reverse traversal]
    D -->|r at least A| F[Move remaining first edges to dummy roots]
    D -->|r below A| G[Concentrate all unseen second degrees]
  end
```

Take `n=3j` with `0≤b<j`, an integer `M≥2` and `A=2Mj`.
The reference graph has `M` first edges at each eligible root.
Their objects are all distinct. The second predicate has `3A`
owners, each with two distinct outgoing edges. These owners are
disjoint from all first-edge objects. Each reverse owner costs three
probes, one seek, one degree and one failed predecessor seek. The
reference forward and reverse corrections cost `3A` and `9A`.
An unrelated predicate gives every potential term an occurrence, so
all graph variants can use exactly the same dictionary and IDs.

Fix the deterministic policy and follow it on the reference. If it
abandons forward completion or finishes reverse before reading
degree `j+1`, keep the reference. The incurred price is at least
`h+9A` against `h+3A`. Otherwise cut immediately before that degree
read, including any reverse spend after the previous root. At most
`b` of the first `j` jobs remain incomplete. Thus the policy has paid
at least `A−2Mb` forward probes. Let `r` be its reverse progress.

* If `r≥A`, move each remaining first edge to an ineligible root
  while retaining its object. The ordered roots, prefix responses,
  reverse traversal and predicate totals are identical. The cheaper
  correction now costs `A`. The policy has already spent at least
  `2A−2Mb` on correction work.
* If `r<A`, keep all first edges. Preserve every second owner whose
  degree was observed. Give the first owner with an unread degree
  all remaining second edges, keeping its ID even if its seek already
  returned. Its objects are still distinct. Every forward response
  and the first `r` reverse responses stay unchanged. Reverse now
  completes in `R` probes. For remainders `r mod 3` equal to
  zero, one and two, `R−r` is three, two and four, respectively.
  Hence `R≤A+3`. The comparator uses reverse. Completing that side
  costs the policy at least `A−2Mb+R` in total correction work.
  Completing forward costs at least `3A`, which dominates the same
  bound since `A≥4`.

Each completion describes a fixed graph that would have produced the
same observed prefix. In all cases the ratio is at least

```text
1 + (A − 2Mb) / (h + A + 3).
```

Letting `j` and `M` grow with `b=o(j)` sends the ratio to two.
This is an asymptotic family over growing ordered ID universes. The
finite [certificate](../../../bench/results/wd-chain/bound.json)
also gives concrete parameter values. With one buffered job, 3,072
roots and 8,192 first edges per positive root, the lower bound exceeds
1.9986 in the stated model.

## Executable check

[The generator](chain_bound.py) instantiates 20 families with
`1≤j≤4` and `2≤M≤6`, enumerating every reverse prefix and every
eligible buffer size. It checks the predecessor failures, total
counts, dictionary, identical prefixes and exact integer inequalities
on 10,850 combinations. Of these, 1,200 concentrate the remaining
second edges and 9,650 move the remaining first edges. The larger
parameter rows are exact evaluations of the formula only. No large
graph or runtime benchmark is needed.

```sh
python3 -B -m unittest docs.vldb.wildcard.test_chain_bound
python3 -B -m docs.vldb.wildcard.chain_bound "$OUT/bound.json"
cmp "$OUT/bound.json" bench/results/wd-chain/bound.json
```
