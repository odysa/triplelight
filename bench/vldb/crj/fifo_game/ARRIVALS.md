# Terminal decisions after earlier demands retire

## Definitions and observation rules

Use the logical prices and ordered proofs in [MODEL.md](MODEL.md). At a tie
the strict schedule commits one selected event F and one opposite event R.
The [terminal rule](TERMINAL.md) can instead finish the **whole batch** after
one lead, when all remaining evidence is free. Otherwise the two orders give
the same next state. Failed trial tests have no effect. A policy that drops a
partner solely because the current pivot completed is outside this argument.

Let B be the set of distinct demanded roots absent from **all** positive-length
R arrivals. Initially this is the whole demand set. Delete a root on its first
R arrival, including an arrival after the selected search for that root ended.
Never delete it merely because it retired. Let H include the current root and
all distinct later roots still requiring a proof. A later root already reached
by R or covered by a published negative is excluded. At a proposal H is a
subset of B and both contain the current root x.

Policies observe the FIFO queues, predecessor keys and already paid transcript.
Every policy here uses the recorded payload to predict a repeat as described
in [TERMINAL.md](TERMINAL.md). For a fresh tie the reference policy `coin`
uses a single fair global orientation coin. Some controls additionally obtain
one exact bit stating whether the pending delivery is an END. An exact posting
degree and the number of delivered neighbors would suffice. The hint cannot
supply a certificate. The selected or opposite event still has to be paid.
Calls are counted separately, with no increment in the logical price. No policy
gets a later neighbor, hidden component label or offline optimum.

## The critical pair

Call the last tie critical when the strict schedule costs 2 OPT > 0. Such a
batch must end in a tie. If any j < R minimizes the opposite prefix ledger, F
alone suffices at that tie. If j=R minimizes, R alone answers the entire batch
without any selected tokens. See the [equality proof](TERMINAL.md). Here R in
the inequalities counts the opposite events **including** the pending one.

On any input at most one tie can have a sufficient lead. Paying the partner
after a sufficient lead cannot create a need for more paid events. In
particular, if F publishes a negative and R is also paid, that publication
remains sound or the opposite FIFO is exhausted. Thus all scripts agree on
the completed strict boundaries until the possible final saving. H and B used
to classify the critical tie are evaluated **before** either lead.

## Opposite information

A proper R-only proof needs a paid R arrival for every distinct root. Without
selected tokens there is no prior selected closure in the offline plan.
Therefore R alone cannot be an optimal cutoff at a critical pair if its next
event cannot exhaust the cursor and either of these facts holds.

* At least two demanded roots are missing from R. One edge adds at most one.
* The preceding ID in the current opposite posting is at least x. The strictly
  ascending list cannot deliver x next, and an END adds no arrival.

Call the disjunction the obstruction. The second clause can apply even when
only x is missing. The following policies use it on fresh ties.

* `queue` chooses F if the obstruction holds and another head is waiting after
  the current opposite posting. Such a queue cannot exhaust in one delivery.
  In other cases it uses the coin.
* `degree` also obtains the pending R end bit when only one head remains.
  If R will exhaust, choose R. Otherwise use F under the obstruction and
  the coin elsewhere.

At a critical fresh tie the prescribed deterministic choice always suffices.
Both orientations save K when they suffice. In particular `degree` gives a
pathwise saving of K whenever |B|≥2 at that tie. A repeat already has a
deterministic sufficient lead at equality and saves at least p. For a positive
strict bill below 2 OPT the integer gap is at least d=gcd(p,q) on every seed.
At an unresolved fresh choice the coin retains its expected saving of at least
K/2 at equality. Consequently both policies preserve the unconditional
expectation bound 2 OPT−d. Neither policy uniformly dominates the coin.

## A stable selected-side alternative

When |H|≥2, F alone can retire the whole batch only by **completing a negative
and publishing its closure**. Delivering a neighbor, even a direct hit, cannot
publish a new negative. A selected positive verdict is local and leaves at
least one other demand open. An empty continuation still needs its own END.

For `closure`, first simulate a hypothetical selected END, draining only
already certified postings. If that cannot finish, choose R without a hint.
Otherwise ask the single F end bit and choose F exactly when it is true.
With |H|=1 use the ordinary coin on a fresh tie. At |H|≥2 this reveals exactly
whether F is sufficient. If yes, skipping R saves K, the largest possible
saving. If no, prefer R. Over a whole input, this weakly improves the coin
**on every seed**, since a sufficient lead can occur only at the end. It
saves K on a critical fresh tie with |H|≥2. No need to guess whether the
opposite search itself will end.

For `hybrid` use the same selected-side test when |H|≥2 and the `degree`
rule otherwise. This requires at most one bit per fresh tie, keeps the
pathwise guarantee of `degree`, and weakly improves that policy on every
seed. It may still lose to `coin` when H has size one. All five policies
can differ on a fixed graph only at a terminal waiver. On a fresh tie any
deterministic choice changes the **expected** bill relative to the coin by
zero or ±K/2. On a repeat the policies coincide.

The live test in this verifier scans later roots. A trial can copy the active
cursor and simulate free work. An actual executor would have to price that
memory and CPU cost. If U and R are the final **physical** counts, the number
of requested bits is at most min(U,R)+1. Each requested bit is at a distinct
fresh tie and only the terminal pair can leave either event unpaid.

## Indistinguishable alternatives and failures

All examples below have strictly ascending ordinary words, a known predicate,
positive-length roots, no prior publication and distinct positive labels.
The two alternatives are fixed before the coin. Every proposal through the
critical comparison is fresh. Costs in the table are divided by K. Both
direct and meeting rules give the stated results.

| Roots to goal | Common arcs | Extra arcs A | Extra arcs B | Strict | OPT A, B |
| --- | --- | --- | --- | ---: | ---: |
| (1,2) to 6 | 1→2, 2→3, 3→3, 4→4, 4→5, 5→6, 7→7 | 7→4 | 3→7 | 12 | 6, 6 |
| (2,5) to 8 | 1→8, 2→8, 5→3, 5→8 | 5→9, 4→8, 6→7 | 5→7, 6→8, 4→9 | 6 | 3, 3 |
| (6,3) to 7 | 1→7, 6→7, 3→7 | 3→8, 2→7, 4→5 | 3→5, 4→7, 2→8 | 4 | 2, 3 |

In each row, F alone finishes A and R alone finishes B at the last tie. No
earlier tie has a sufficient lead. The paired tests check the paid words
through the preceding event, both pending keys, labels and the permitted
degree observations. The negative cases have mandatory FIFO certificates
even though their family description reveals the sign.

1. **Unknown end.** The first five selected results are 2, END, 3, END, 3.
   Opposite gives 5, END, 4, END, 4. Both demands are live. The final heads
   are 3 and 4. A selected END in A closes both demands. An opposite END
   in B resolves both. The subject and object domains and every queried
   endpoint degree agree. Internal degrees differ. Without an end hint
   or equivalent information a deterministic lead loses on one input.
   Some fixed input has probability at least one half of no saving for any
   randomized lead. A single bit suffices here.
2. **Retired arrival.** All labelled degrees agree. Root 2 retires in pair
   one. Its R arrival occurs in pair two. At pair three B contains only
   root 5. Ignoring late arrivals would spuriously force F and lose the
   gap on graph B. Correct bookkeeping still cannot guarantee a pathwise
   saving on both inputs. Neither pending delivery is an END.
3. **Stability limit.** All labelled degrees again agree. Root 6 retired
   but is still missing from R, leaving |B|=2 and |H|=1. Only F ensures
   a pathwise saving at equality on A. This choice loses K/2 in expectation
   against the coin on B. Hence no policy restricted to terminal tie
   waivers with this information can both guarantee a positive pathwise
   equality gap for |B|≥2 and dominate the coin on every graph.

A separate meeting control uses 1→2→3→4 with roots (1,2) to 4. At the last
tie both are live. F meeting at 3 solves just the first demand. R arriving
at 2 solves both. The strict cost is 6K against 4K for the equal-price
oracle. The opposite-degree policy misses the waiver, while the closure
test and hybrid save K. The checker retains improvements and regressions.
