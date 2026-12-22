# Pricing carried donor seams from summed lengths

The [bounded model](pos-run-price-protocol.md) allows a reader
to keep the last verified OSP donor for the next group. The
journal reports only the total of the two donor lengths for
each candidate pair. Charging the minimum possible new payload
of each continuation separately can be very loose. An endpoint
identity lets us charge an entire connected path using **one
unmatched boundary** in a prefix calculation.

```mermaid
flowchart LR
    subgraph Independent
        A[Local bytes and visit counts] --> B[One score per rank]
    end
    subgraph Bounded
        C[Summed donor lengths] --> D[Possible endpoint widths]
        D --> F[Complete fresh group]
        D --> H[Open carried group]
        H --> H
        H --> G[Close carried group]
        F --> G
        B --> G
    end
    G --> L[Upper bound on priced savings]
    P[All descriptors at a common reset] --> L
```

## One necessary inequality

Let `S` be the stored bytes saved by a placement. For call
price `c`, compare read bytes plus `c` times total calls with
the matched inline layout. The requested guarantee is that the
difference be nonpositive at every terminal POS reset pattern.
It must therefore hold at the [fixed common reset](pos-whole-call-proof.md#a-pattern-common-to-all-selections).
Writing `sᵢ` for displaced bytes, `dᵢ` for the donor payload
and `mᵢ` for keys touching a rank, set `vᵢ=dᵢ+c−sᵢ`. This
pattern resets at each internal boundary of a mixed rank with
an available reference and `vᵢ>0`. Otherwise it keeps the
terminal frame. All selected mixed ranks are served separately,
so each contributes `wᵢ=max(vᵢ,mᵢvᵢ)` before primary call
savings. A grouped full rank belongs to one key and occurs
exactly once regardless of preceding terminal retention.

Let `P` be the number of primary calls saved at this fixed
reset if **all** available ranks become descriptors. Shorter
frames cannot increase the minimum number of primary reads.
Even a reader that adjusts boundaries to permit better donor
groups can save at most `P` relative to the inline minimum.
This upper bound holds simultaneously for every placement.
Consequently each feasible placement has some donor schedule
with pre-primary excess `W ≤ cP`.

For any integers `a,b>0`, suppose that `U` is an upper bound on
`2(bS−aW)` for every physical schedule at the fixed reset.
Then the following bound holds on robustly feasible savings.

```text
S ≤ floor((U+2acP)/(2b))
```

Minimize this over the registered slopes and intersect with
unpriced displacement. Granting `P` even when a chosen layout
cannot shorten any primary request is optimistic. Using `P=0`
instead answers the stricter question without primary credit.
It need not bound every physically feasible placement at
positive `c`.

## Price both ends together

For `n` uninterrupted selected full pairs with consecutive
donors of lengths `b₀,…,bₙ`, write `D=Σdᵢ`. Each interior
donor is counted twice. Therefore

```text
2 Σⱼ bⱼ = D+b₀+bₙ.
```

This identity holds over one fresh group and over any number
of contiguous groups sharing every boundary donor. At a
reread the current chain ends and a fresh one begins. The
method allows carry between legal groups even if the primary
request boundary would require a different partition.
The true reader must still verify all the underlying offsets,
skips, joint widths, lane values and checksums.

For one group the [backwards width calculation](pos-run-calls-proof.md#reconstructing-split-costs-on-the-width-lattice)
gives feasible initial donor lengths from `l` through `h` on
the V5 lattice, minimum fresh payload `F` and minimum payload
with the first donor held. Discard groups longer than 16 or
with minimum new payload exceeding 12,342 B. A longer suffix
cannot repair an infeasible equation or an excessive carried
payload. Restricting a feasible longer assignment to the
shorter suffix would give a feasible assignment there with
strictly less carried payload.

The least possible left endpoint is `L=l`. For odd `n` the
sum of the two endpoints is constant at `2F−D`. The least
right endpoint is then `R=2F−D−h`. For even `n` the right
endpoint increases with the left one, giving `R=2F−D−l`.
This follows also by substituting
`bⱼ₊₁=dⱼ−bⱼ` repeatedly. A fresh group with no boundary
shared must pay at least `2F` in doubled bytes, which
may exceed `D+L+R`.

For a carried chain of two or more groups, charge the sum
of all the pair lengths, the first group's `L` and the final
group's `R`. This underestimates or equals twice the true
transfer. Each endpoint is allowed its own favorable split,
and no consistency check couples the hidden lengths across
group boundaries. A group's byte eligibility is tested using
its least possible fresh or carried payload. A favorable
endpoint need not meet the byte limit in that same split.
All these relaxations can only lower the read charge.

## Rolling prefix scores

For every possible last group let `s` be its total storage
saving. Its common doubled score before endpoint debits is

```text
T = 2(a+b)s − aD − 2ac.
```

At each prefix boundary store three maxima. `F₀` is a closed
schedule with no carry, `G` a closed schedule allowing carry,
and `H` an open schedule that must share its rightmost donor
with the next group. Both closed scores start at zero and the
open score starts unreachable. The transitions below start
at the boundary immediately before the group.

| Prior | Result | Increment | New payload limit |
|---|---|---:|---|
| `F₀` | `F₀` | `T−a(2F−D)` | Fresh |
| `G` | `G` | `T−a(2F−D)` | Fresh |
| `G` | `H` | `T−aL` | Fresh |
| `H` | `H` | `T` | Carried |
| `H` | `G` | `T−aR` | Carried |

Both closed states can alternatively leave one rank inline or
serve one reference independently, adding
`2 max(0,b sᵢ−a wᵢ)` when available. A gap, mixed frame,
different key, incompatible single-rank width or partial final
rank invalidates an open boundary. No answer can end open.

Every schedule of the relaxation ends with one listed
transition. Conversely, every listed transition has exactly
the charge of its group under the optimistic endpoint rules.
Induction gives the relaxed maxima. A legal physical schedule
maps to some such path of at least its actual score. No
selected subset or long predecessor tape is required. For
`N` ranks, `J` prices and maximum group length `K`, this
requires `O(NJK)` time and `O(JK)` live prefix scores.
The [worker](../bench/vldb/packed_study/run_price_worker.py)
also uses the input rank array, an all-descriptor byte mask
for primary credits, the over-cap key list and a bounded
cache of 2,048 singleton score vectors.

**Strict gap in the bound.** Take three groups of one pair
each with pair sums 598 B and POS payloads 411 B. Let every
boundary carry. The least donor width is 283 B. Each pair
must contain a 283 B and a 315 B donor, so the two outer
endpoints together cost 598 B. The optimistic endpoints cost
566 B together. Actual donor transfer is at least 1,196 B,
whereas the relaxation grants 1,180 B. This arithmetic control
demonstrates why an upper bound alone cannot certify an
executable placement.
