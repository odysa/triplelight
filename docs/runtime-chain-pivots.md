# V39. Exact closure through reactivated sources

## Prior work and claim

The matrix updates are ordinary [Warshall closure](https://doi.org/10.1145/321105.321107)
on selected pivots. The abstract identity used below is also an instance
of Hindley's strong postponement result, stated as Lemma 2.5 by
[Faggian et al.](https://doi.org/10.1017/S0960129522000433).
Take their postponed relation to be P and the other relation to be R.
Our proposed contribution is the specific relationship between a
live source queue and those relations, two equivalent ways to exploit
it without another graph probe, and the exact, separately testable
mask-work and selection bounds.

## What the first scans have already paid for

Use the [V38 reversible prefix](runtime-chain-paid.md). This note
keeps that decision fixed, including its adverse cases. It changes
only the implementation when closure was selected.

Number the q sources in their first-pop order. P_i is the set of
source bits sent by i on its first FIFO pop. R_i is the set of
pending bits that returned to i during the q initial scans. Regard
P and R as Boolean relations whose columns are these masks. Thus
`u P v` means u belongs to P_v. Products are in path order, so
`u P v R w` witnesses `u (P R) w`. Let

```text
T = { i | R_i is nonempty }        r = |T|
H = union of all R_i                 h = |H|
J = T ∩ H                           c = |J|
```

T counts reactivated seeds. H counts different bits. One late
source can reactivate many earlier ones, and many source bits can
return to a single vertex. The V38 trigger uses h. The sparse
closure uses r and c.

P is the reflexive transitive closure on increasing seed arcs.
The initial FIFO order admits each such extension before its target
pops. No decreasing arc can update an already sent mask. T is
exactly the set of endpoints of strictly decreasing seed arcs,
since the sending source includes its own bit and that bit could
not have been sent beforehand by the earlier seed. In particular
`r ≤ q−1`.

A further identity permits a smaller computation.

```text
P R ⊆ P ∪ R
K = (P ∪ R)* = R* P
```

Indeed if u reaches v on increasing arcs and v returns to w, v
was carried along increasing arcs to some sender s that scanned w
after w had popped. Then u also reached s on increasing arcs and
was sent to w during that same scan. At w it was either sent earlier
or is now pending. The first equation follows. For the second,
replace consecutive PP by P and each PR by P or R. Each replacement
shortens a witnessing walk. In an irreducible walk only R steps and
possibly one final P remain. Conversely P and R are sound seed
reachability witnesses. Reflexivity of P supplies any absent final
step. The starting relation includes every direct arc, so its closure
is precisely the desired induced seed closure K.

## Two exact factorizations

Before

```text
P plus pending R → q by q closure → all arriving cross-source bits
```

After

```text
same paid P and R
    ↓
same closure gate ── small return set → continue ordinary FIFO
    ↓
   T,H → choose a matrix from their sizes and optional E inspection
    ├─ Heads   → T columns times T pivots
    └─ Returns → T columns times J pivots
    ↓
complete only the outstanding masks → identical closed FIFO
```

Both ways update the same q seed masks and expand the same first
nonseed frontier. Write P_v for the initial direct mask at such a
nonseed, the union of P_i over seed predecessors i.

**Heads.** Keep `P_i ∪ R_i` for columns in T and run bitset
Warshall only on these columns and the pivots in T. All endpoints
of R steps are in T. Any walk written as `R* P` and ending in T
therefore has every required internal point in T. The algorithm
obtains the full K_i for i in T. At each remaining source or
nonseed v, use

```text
P_v ∪ union { K_i | i ∈ T ∩ P_v }.
```

A last R step, if any, supplies just such an i. Transitivity proves
the reverse inclusion.

**Returns.** Keep R_i for columns in T. Close them with the
smaller pivot set J. Every internal vertex of two consecutive R
steps must be both an endpoint of one and an origin of another.
The resulting columns give positive R reachability. For every
source and first nonseed v, use the same union formula with those
columns in place of K_i. The `R* P` identity accounts for all
arrivals, including the original P_v. The closure can also be
applied in place. At a required position i a stored return column may
already have been replaced by K_i. This cannot lose any required bit
because K_i contains the old column. It adds no spurious one because
i belongs to P_v and K is transitive. This permits installing the q
sent masks one at a time and expanding the frontier from the same array.
All calculations are Boolean.
A cycle carries each bit once and cannot contribute extra copies to
the outer bag.

## Price of choosing the representation

Measure one operation per pivot and column pair, and one per mask
selected for union. Write

```text
E = sum over i in T of |P_i ∩ T|
S = sum over other sources i of |P_i ∩ T|
N = sum over first nonsources v of |P_v ∩ T|.
```

After the common query, prefix, installation and frontier charges,
the additional mask operations are exactly

```text
Heads   = r² + S + N
Returns = rc + E + S + N.
```

Heads costs at most `qr + N`. The q² V38 implementation expanded
every direct nonseed mask over all recipients of cross-seed arcs,
a superset of T. Hence replacing it by Heads cannot increase this
work measure.

The difference only needs E. We know `r ≤ E ≤ r(r+1)/2` from the
diagonal and the forward order. Choose Heads when c≥r−1. Otherwise
choose Returns when 2c≤r−1. Only in the open interval between these
certificates do we examine the r masks for E and pick Heads when
`r(r−c) ≤ E`. These decisions always realize the smaller of the two
unpriced costs. We charge one additional policy decision and one
extra popcount per inspected mask, up to r. Even with all these
charges,

```text
min(Heads, Returns) + r + 1 ≤ qr + r + 1 + N ≤ q² + N
```

because r≤q−1. This guarantee concerns the declared logical work.
It assumes the same source setup, pending-state and installation
passes, and counts bitset intersections with a fixed-width word.
It excludes elapsed time, instruction latency, per-pass constants,
cache effects and branch costs. It compares to V38 when closure is
actually chosen. It offers no dominance over ordinary FIFO.

## Sharp controls and losses

Fix q≥3 and `1≤r≤q−1`. Use the first r seeds as heads T, the other
q−r as senders. Each sender points to every head and the common
target v. The following examples all activate closure under the
V38 trigger.

* **Saturated.** All earlier heads point to every later seed.
  Thus all later senders have every head in their P mask and
  `S=r(q−r)`. This attains the Heads bound. The earliest head
  never needs a returned bit of its own, so c=r−1.
* **Heads.** Use no increasing arcs among the sources. Have the
  last `c=max(0,r−ceil(q/2))` heads also point back to the first.
  Now `h=q−r+c` is large enough to select closure, `S=0` and `E=r`.
  Heads spends `r(r−c−1)` more than Returns. This is maximal for
  the fixed q,r under the trigger, since `c≥h−(q−r)`,
  `h≥floor(q/2)` and `E≥r`. When q≥2r, the source costs are r²
  versus r before pricing the common work.
* **Fork.** For r≥2 omit just the first-to-second arc of the
  saturated example. The earliest two heads become incomparable,
  all heads occur in a pending return and `E=r(r+1)/2−1`.
  Returns spends that much more than Heads. This also maximizes
  the loss for fixed q,r. For c<r the smaller middle set saves
  at least r operations, and for c=r at least one forward
  comparability must be missing. Otherwise the earliest head
  would already occur in every P_i for i in T and could not be
  pending anywhere. At q=r+1 the ratio of these source costs
  approaches 3/2. The r=1 fork coincides with Saturated.

All prices above keep the final N term when comparing whole runs.
The stated ratio examples concern only the source matrix operations.
Neither family predicts the frequency of these cases in stored RDF.

## Validation plan

Run the 15,872 tiny source orders, compare both factorization formulas
to independent reachability and check the paid inequality. Reuse all
895 registered V38 graphs, then add all three sharp families at every
q from 3 through 32 and every r from 1 through q−1. This gives 2,380
graphs including duplicated controls. Replay the V38 rule, Heads,
Returns and the priced chooser, retaining 9,520 attempts. Check every
mask, pass, probe, allocation, choice and bill. Report closure bypasses,
full and conditional denominators, losses against each fixed arm and
the cost of the E census separately. All workloads are synthetic.
