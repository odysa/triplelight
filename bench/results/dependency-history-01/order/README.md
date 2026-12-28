# When ticket order changes reachability work

Which reorderings of a batch preserve the work of a paired reachability search? Under the retained, unit-cost rule below, the answer depends on the order at each source and at each target. Two orders preserving all those local sequences have the same cost on every graph. **One disagreement can make either specified order cost arbitrarily close to twice the other** on a graph chosen after the orders. The construction in [Separation and its limits](separation.md) also handles equal endpoint IDs and fixed original IDs.

This is an executable logical model. It measures neither latency nor storage access. See the [parent results](../), [certificate theory](../../../../docs/crj-theory.md), [paired execution guard](../../../../docs/crj-paired-guard.md) and [sparse lifetime accounting](../../../../docs/crj-lifetime-sparse.md) for related engineering context. The definitions here suffice for the proofs and checks.

## Model

A ticket (s,t) asks whether a fixed, immutable directed predicate graph contains a walk of **positive** length from s to t. The two already bound slots may hold the same ID. Use distinct edges and an increasing ID order within each row. A menu is a finite set of tickets. An input can repeat tickets with different row payloads. Compare the permutations obtained by keeping just the first occurrence of each ticket. Retain the original rows, order and multiplicities for answer replay.

Each distinct source owns a forward FIFO. Each distinct target owns a reverse FIFO. They are separate even when their IDs coincide. Seed a reader's root at no cost. Expand its row once. A returned edge is one paid event, including loops and duplicates of a previously reached vertex. A row's end is another paid event, even for an empty row. Record positive arrivals and enqueue previously unseen vertices. Only an actual edge back to the seed makes its return positive.

A pivot is the current ticket. Always check retained evidence before advancing.

* A direct proof accepts if the forward reader has reached t by a positive walk or the reverse reader has reached s by a positive walk.
* A mixed proof additionally accepts a vertex reached positively by both. A meeting with one zero-length leg is already a direct hit. Two initial seeds never certify a positive return.
* Without a hit, exhaustion of either reader proves absence.

If unresolved, buy **one event on each side** and check again. Count both even if the first event alone would decide the ticket. Retain both histories. A repeated ticket now requires zero new events. Use only the ticket's two oriented histories, with no evictions, speculative work, derived answers from other roles or free metadata lookups deciding tickets. The optional filtered clocks in [the construction](separation.md) are defined separately. None is needed for the plain result.

## Result for a fixed menu

Call the subsequence of tickets with source s its forward incident order. Define the reverse incident order for a fixed target similarly. Let work be twice the number of paired rounds. Fix one proof mode throughout each comparison.

1. **Direction symmetry.** Transpose the entire graph and exchange both endpoints of each ticket, preserving the input order and label order. The forward tape becomes the old reverse tape and conversely. Hits, intersections and exhaustion agree after this exchange. The next paired step also exchanges sides. Induction gives the same rounds per pivot and the same endpoint histories with the roles swapped.
2. **Sufficiency by ordinary commutation.** Distinct tickets with disjoint oriented roots act on disjoint state. They commute even if one ticket's source ID equals the other's target ID. If all incident sequences agree, move the first desired ticket across its predecessors. None can share either oriented root. Repeat on the remaining suffix. This preserves per-ticket event histories and final prefixes while allowing different chronological interleavings. In particular, row-major and column-major sweeps of the full product agree for unchanged source and target axis orders. Reversing an axis is a different operation.
3. **Ceiling.** A feasible prefix vector is a choice of depths for all readers certifying every ticket. Minimize their sum to obtain OPT. Before any unresolved round, a feasible vector must cover the next event of at least one of its readers. Otherwise the current prefixes would already certify that ticket. Both events are bought, so distinct rounds can be charged to distinct units in the optimum. A completed schedule is itself feasible. Every order therefore pays between OPT and 2 OPT against the same certificate family.
4. **Converse.** If even one incident order differs, choose which of the two orders should be expensive. The [guarded construction](separation.md#fixed-ids-and-protected-padding) gives a cost ratio of at least 2h/(h+e) for each admissible odd h, where e depends only on the menu. Together with the ceiling this proves a supremum of two over graphs admitting enough fresh labels. It does not require general agreement between the two orders outside the selected conflict.

Empty menus agree at zero. A fixed graph can have additional accidental equalities. The converse quantifies over graphs chosen after fixing the orders. It gives no guarantee on an individual graph or on a fixed universe lacking spare vertices.

## Examples

Entries are paid events, including both events of the decisive round. The last column reverses the first-occurrence sequence while preserving the graph.

| Predicate | Ordered tickets | Proof | Given | Reversed |
| --- | --- | --- | ---: | ---: |
| u→t, s→t with u < s | (s,t), (u,t) | either | 2 | 4 |
| a→b→c | (a,c), (a,b), (b,c) | mixed | 2 | 4 |
| a→b→c | (a,c), (a,b), (b,c) | direct | 6 | 8 |
| One unrelated edge, all endpoint roles isolated | (a,c), (a,d), (b,c) | either | 2 | 4 |

In the first example F(s) reaches t and R(t) reaches u in the same compulsory round. Both tickets are then settled. In reverse order only the first is settled initially. In the path example the first mixed round certifies the path by meeting at b. In the last example the first two row ends also prove the two remaining misses. The predicate is present, and the isolated terms may occur elsewhere in the data.

A join can produce the first menu in either order. Suppose the relation under `:link` contains u→k2 and s→k1, while `:dst` contains k1→t and k2→t with k1 < k2. A subject-ordered scan of `?x :link ?k` visits u before s. A subject-ordered scan of `?k :dst ?y` visits k1 first and can therefore yield s first. Both supply the same bag to `?x :p+ ?y`. This illustrates possible physical lead orders. A planner may choose the same lead for both query spellings.

## A canonical proof order

For a known nonempty menu rank the distinct sources and targets separately in increasing ID order from zero. Set M to the larger catalog size. Assign each ticket a color

    color(s,t) = (source_rank(s) + target_rank(t)) mod M.

Process colors in increasing order. Opposite ranks at any one role are distinct and differ by less than M. Hence no distinct tickets of the same color share an oriented root. Within each color the work commutes. Transposition preserves the formula. This fixes the proof order up to harmless interleavings, independently of producer order. It need not minimize work. The positive star above pays four events in this color order.

* For a complete product, loop over the shorter axis at every color c. For shorter-axis rank i use larger-axis rank (c−i) mod M. This stores just the two axes and still enumerates every pair. M matchings are necessary because a maximum-degree role has M tickets.
* For arbitrary replayable input, rescan its N rows once per color after building the endpoint catalogs. Each pass acts only on the current color. Final retained prefixes certify every original row on a stable replay, with no pair-verdict table. This costs O(MN) inspections beyond catalog construction. A bucketed ordinal array over materialized rows instead uses O(N+M) slots after rank lookup.

Retaining input rows, restoring multiplicities, lookup CPU and the memory for active searches must be charged separately. The argument does not cover changed graph scope, unbound path expansion, an early LIMIT changing the menu, physical page sharing, deadlines or termination halfway through a paid pair.

## Online obstruction

Use n disjoint copies of the first example. In each copy, u precedes s in R(t). Feed one ticket per copy before any partners. The bad-first stream supplies (u,t) first in every copy. The good-first stream supplies (s,t) first. The second half contains each remaining partner.

Assume a one-pass scheduler serves only seen tickets under the same compulsory paired rule. It can leave at most B first tickets unresolved at the midpoint. At least n−B copies have already settled their first ticket. On the bad-first stream each such copy costs four events overall. Every other copy costs at least two. On the good-first stream each settled copy costs just two overall, and every remaining copy costs at most four. Thus

    bad-first work  ≥ 4n − 2B
    good-first work ≤ 2n + 2B.

The bounds hold on every allowed schedule, including every realization of randomized decisions. For B=o(n) the ratio approaches two. B counts outstanding logical tickets. This is not a memory lower bound in bytes. A fixed lookahead only implies the obstruction when it also bounds unresolved first tickets. Replay, symbolic deferral and unbounded buffering require separate accounting.

A one-pass filter that discards labels of unseen exterior endpoints may forget u on the good-first stream. Add t→u and t→s in each gadget to give every vertex both nonself roles. No first event changes. All needed arrivals now survive the projected filters defined in [the companion proof](separation.md). The proof still assumes retention and no early metadata answers.

## Replay

Run this single command from this directory on Python 3.10 or newer. It requires only the standard library.

```sh
python3 -IBS -Werror verify.py
```

The driver checks the relative SHA256SUMS manifest, runs both Python verifiers in-process and checks their deterministic outputs against the included expectations. To run the additional JavaScript implementation on a host with Node.js, use

```sh
node check.js | python3 -IBS -Werror verify.py --javascript
```

* [Event verifier](check.py) and [expected output](expected.json) compare direct chronological simulations to positive closure. They test reversal, commutation under canonical sweeps, replay, three examples, 64 product dimensions, a sixteen-copy buffer construction and the initial leaf witness. There are 7,168 mode/order comparisons, including 886 sharp ones, and 3,120 raw witness checks.
* [Guard verifier](guarded.py) and the independent [JavaScript implementation](check.js) use the [same expected output](guarded.expected.json). They construct actual FIFOs, form certificate rectangles and minimize the next paired increment over those rectangles. The [test inventory](separation.md#verification-inventory) explains the counts and negative controls.

The finite checks test the models and their premises. They supply no production timings or claims about enabled engine paths.
