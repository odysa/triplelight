# What can random tie order buy?

This is an independent stopping rule for the ordered [proof model](MODEL.md).
The Rust controller and its one-sided waiver are unchanged. The new rule may
terminate **the entire batch** after either single lead of an exact tie.
Else it commits both, even when just the current pivot is solved. It follows
the strict control on all other steps. For a fresh selected cell it tosses
one fair orientation coin, reusable over all fresh ties. For a repeat it can
consult the recorded result of that same posting and predecessor, including
END. That history may be used for prediction only. A selected proof still
requires the paid delivery.

For each fixed input with OPT>0 and positive integer prices, this gives

    E[W] ≤ 2 OPT − gcd(p,q).

The additive improvement is sharp for this restricted rule. The multiplicative
supremum remains two. There is no claim of reduced runtime, nor a change to
the evidence required by the offline comparator.

## Control ledger

Follow the strict control with selected-first ties. A token identifies a pivot
and selected key. For a token set A let G(A)=p|A|+q|keys(A)|. This function
is monotone and subadditive, and adding a missing token costs at least p.
Let A be all delivered selected tokens and R all opposite deliveries.

Before any proposal G < K(R+1). Immediately after opposite event j the
selected prefix P satisfies G(P)≤Kj. This follows by comparing the proposed
increment with the next threshold. At a tie both are paid exactly at that
threshold. A strict crossing attempts the opposite before the proposed token.

Against a proper cut j≤R, every later paid selected token lies in the optimal
j-plan's selected set O(j). All earlier eligible negatives publish the same
closed union. Any positive witness against that prefix would already have
stopped the live pivot as soon as both parts of the proof were present.
If the opposite event of a strict crossing solves the pivot, no following
selected delivery is made for it. For j=0 take the empty prefix. At full
opposite exhaustion there is no remaining selected work. Thus

    G(A) ≤ G(P) + G(A minus P) ≤ Kj + G(O(j)).

When G(A)<KR, the last opposite purchase strictly crossed and waived its
proposal e. The earlier selected price plus its marginal reached KR. For
j<R, e belongs to O(j) too, since the current pivot was unresolved before the
last opposite purchase. Apply the same inequality to A union {e}. For j=R
the opposite cost is already Kj. For j>R both final terms are below Kj.
Hence G(A) and KR individually are at most OPT, giving the factor two.

## Equality forces a single sufficient last lead

Suppose the strict bill equals 2 OPT>0. Then G(A)=KR=OPT and any minimizing
cut j satisfies j≤R.

1. If j=R then O(R) is empty. At a proper cutoff, absent a paid selected
   event, no eligible negative could start the retained union. Every nontrivial
   demand must already be answered by the opposite prefix. At full opposite
   exhaustion the same conclusion holds. No selected work can follow the
   final opposite delivery. A strict crossing there either has a paid proposal
   taking G(A) above KR or a waiver leaving it below KR. Hence the last
   purchase was a tie, and taking opposite first completes the batch.
2. If j<R, equality in the prefix inequality and p>0 force
   O(j)=A minus P. In particular there is no extra mandatory but unbought
   token. The last opposite event cannot be a waived strict crossing, since
   its unbought proposal had to be in O(j). A paid strict crossing exceeds
   KR. Therefore the last opposite event is a tie, immediately preceded by
   its selected partner. Further paid selected work would exceed KR.
   The j-plan, with j≤R−1, needs no work beyond the delivered selected
   tokens. Its positive witnesses are still valid with R−1 opposite events.
   Its completed eligible negatives have the same closures. Any trailing
   certified skips need no delivery. Taking selected first therefore
   completes the batch.

This argument concerns exact equality. A strict crossing with a waiver can
be followed by selected-only work that pays off the gap. Equality rules that
case out via the missed token in O(j).

## Causal implementation and gain

At a tie choose the lead before learning either unseen payload. With the lead
paid, test whether all remaining demands can be settled from current evidence
and free steps. One implementation simulates the rest until the next paid
request, draining certified skips, verdicts and valid publications without
peeking at any future cell. Roll back that test if more work is required.
If still unresolved, buy the partner and resume exactly the strict state.
Committing a tie makes the two lead orders equivalent at the next boundary.

On a repeat we already know the selected payload, so predict the same test
after the selected event and lead with selected if that would succeed. Else
lead with opposite. On a fresh tie choose the fair orientation. The entire
strict path is fixed on a fixed graph until a terminal waiver. At equality its
last pair has at least one sufficient lead. A repeat therefore saves at least
p and a fresh pair saves at least K in at least one of the two scripts. Any
earlier terminal stop only removes more work. Since p and K/2 are at least
gcd(p,q), expected savings suffice. Away from equality the strict bill already
has at least this much slack by integrality, and a terminal stop cannot raise it.

If past payloads are unavailable, use a single orientation coin with opposite
probability K/(K+p) for all ties. An opposite-only terminal saves at least p
and a selected-only terminal saves K. The resulting guaranteed additive gap is
min(gcd(p,q), pK/(K+p)). The stronger rule can require O(U) extra retained
payloads plus the speculative zero-work check. A watermark alone need not
supply the payload. This is a work model with free lookups and no time bound.

## Sharpness and scope

For any p,q choose the shared positive construction with h=2 and let
d=gcd(p,q). Replace b by the positive inverse of p/d modulo K/d and put
z=floor(S/K). Here F−U=b so S=Kz+d. As before OPT=S. The opposite decoys
are never useful through z. Earlier ties cannot finish both roots. The last
selected step is not a tie because the residual is d. Every policy confined
to terminal waivers at ties therefore pays S+Kz=2 OPT−d on this input.
This obstruction does not require hidden labels. It excludes waiving work
at a pivot boundary while another pivot remains open.

A separate equal-price obstruction holds for **all** causal FIFO schedules
with hidden neighbors, labelled degrees, mandatory certificates and one demand
3→6. The two immutable relations are

    A = {(3,6), (3,7), (1,6), (4,2)}
    B = {(3,6), (3,2), (4,6), (1,7)}.

They have equal labelled degrees. On A the first selected event succeeds while
the first opposite event fails. On B the order reverses. The incorrect first
choice costs at least two events. Under the uniform prior some fixed input
has expected bill at least 3K/2 against OPT=K. When p=q, K/2=gcd(p,q), so
the additive bound is sharp even under arbitrary interleaving. A first-neighbor
peek or permission to infer the promised positive answer defeats this example.

## Checker boundary

In the offline checker, the deadline of a selected event is the first opposite
prefix that removes it. It is the minimum of opposite exhaustion, the root's
arrival and, for meetings, opposite arrivals of previously selected children.
At cutoff j a later token is required exactly when j is below its deadline.
The maximum remaining deadline therefore checks whether a lead finishes
**all** work. The checker knows the complete graph. A live policy instead
uses only the zero-work test described above. A separate simulation in `visible.py` uses
one-successor reads, copies only paid state for trial checks, and predicts a
repeat from a recorded payload. It drains a copy of any trailing covered
postings. Each later root is free exactly when it is already reached or covered,
or when the opposite side has ended. Both coin realizations are checked against
the offline script. Neither implementation modifies an engine.
