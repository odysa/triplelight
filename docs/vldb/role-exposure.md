# How much work is hidden by an ordered alias merge?

[Ordered masks](role-masks.md) let a single list serve a class
of RDF terms. The physical cursor can obtain exactly the same
logical tape from two different streams. A prepared **Marks**
cursor reads only representatives of live joint cells among the
aliases. **Stream** reads aliases in order and suppresses the
redundant ones as it goes. Both always deliver the minimum of
each reached class. Which one can need more query state? Which
costs can one tell from the reported search events alone?

**Result.** Given both preparations, Stream can only increase
the number of aliases fetched and the peak number of charged
dynamic records. A closed form for every cut counts suppressed
IDs, pending lookahead and a possible one-record rise on the next
resume. The prepared mask has a separate cost. The result gives
no ordering of bytes read, resident memory or elapsed time.

```mermaid
flowchart LR
  subgraph before["Before · logical step counters"]
    A[Previous term] --> B[Next returned term or list end]
  end
  subgraph after["After · observe the resumed list"]
    C[Previous term] --> D[Expose one further alias if available]
    D --> E[Compare next owner with pending aliases]
    E --> F[Suppress a redundant alias]
    F --> G[Expose successor of that alias if available]
    G --> E
    E --> H[Deliver the next mark or end]
    H --> I[Charge the visible search state]
  end
```

## Fixed physical convention

Use the G6 row implementation and query counters in
`bench/vldb/unified/hybrid/reach/{row,search}.rs`, at launch
revision `6866874df37349c6b62e7f23adf74136260cad62`.
Work on one immutable relation, fixed ascending ID order and a fixed
paired or one-way policy. Each cursor visits lists in FIFO order.
An owner is an opposite-role class and its leader is its minimum
ID. The alias block of that owner contains its other IDs in order.
Every list containing a member contains the entire class before
filtering. The joint-class control simply has fewer retained
aliases. Absent continuations are suppressed globally for these
two policies.

Like a [multiway merge](https://people.mpi-inf.mpg.de/~mehlhorn/ftp/Mehlhorn-Sanders-Toolbox.pdf#page=130),
the cursor compares one sorted stream of leaders with one pending
alias per opened owner. Its timing matters. Deliver a leader before
opening its alias block. After returning either a leader or an
alias, delay exposure of its next eligible alias until the list is
resumed. Then insert at most one such alias in a heap. If a
popped alias is redundant, suppress it and expose its next eligible
alias immediately. Headers, seek implementations and mask bits
are outside the heap count.

Match logical histories through the same interruption of each
cursor. One search can have many interrupted lists, at most one
per live cursor. The following identities assume successful
preparation, no cursor retirement in the history and enough
query records to reach the cut. They work for either one owner
directory or two. Elapsed time and the cost of preparing a mask
are outside these hypotheses.

## An identity at every interruption

Let $A$ be alias fetches, $U$ suppressed alias pops, $D$ delivered
aliases and $H$ the total number of aliases in the heaps. Then

$$
                     A=U+D+H.
$$

Every fetched alias is in exactly one of these states. A finished
list has no remaining heap. For an interrupted list ending at
the returned ID $x$, let $j(x)$ be its owner and $m_j$ each
owner minimum. Its heap occupancy is exactly

$$
 \#\{j:m_j<x,\ j\ne j(x),\
      \text{some eligible alias of }j\text{ exceeds }x\}.
$$

Indeed an owner whose leader is later has not opened. The
last owner awaits resumption. For each other earlier owner the
smallest remaining eligible alias, if any, is already pending.
A cut before the first returned ID contributes zero.

Stream admits all candidates of Marks. Extra aliases are either
dead or repeat a continuation already represented earlier in
the same owner. They cannot add to the list's continuation set,
which is essential for this result. Induction over returns shows
that the visible IDs, per-list continuation sets, queue, reached
sets and meetings agree at every cut. Thus $D$ is equal, and
both $H$ and $U$ are weakly larger under Stream. Writing
$\Delta$ for Stream minus Marks gives the exact relation

$$
 \Delta A=\Delta U+\Delta H\ge\Delta U\ge0 .
$$

For a completed batch the final lists can still be interrupted.
Discarding their heaps before consulting the counters can hide
the entire second term. With [cursor retirement](role-retirement.md),
include the number discarded from retired heaps in the identity.

There is a second lookahead for the leader stream. Count $L$
returned leaders, $T$ events and $E$ ends. Then $D=T-E-L$.
In a positional scan the number of successful leader fetches is
$L$ plus one for each interrupted list ending in an alias with
at least one later leader. The interval lookup count is the
number of opened lists. For seek mode charge $L$ successes, one
final unsuccessful lookup per completed list and one lookup
per interrupted list ending in an alias, successful or not. This
last formula assumes a real list prefix and no leader of value
$2^{64}-1$, where there is no higher seek key. The replay checks
these assumptions for its nonempty sampled seeds and live-only
continuations. In particular both modes of alias delivery have
the same end count and, for a given navigation strategy, identical
leader counts.

## Exact dynamic peak

At a visible boundary let $B$ count all charged nonheap records.
Include endpoint factors, each started cursor, the pending FIFO,
discovered and reached sets, meeting IDs when enabled and each
active list's own set of marked continuations. For positive paths
the two ordered endpoint factors cost two records per root. A new
cursor costs three, one each for the cursor, its pending seed and
its discovered seed. An opened list keeps its FIFO record until
its end. A new continuation can add two records, for discovery
and the FIFO. The remaining sets cost one per distinct entry.
The two delivery policies agree on $B$.

Count initialization and cursor acquisition as visible boundaries
too. At each resumption let $q$ be one exactly when the previously
returned ID on that list has another eligible alias of the same
owner. At a fresh list $q=0$. Use the *current* global record
counts just before resumption, even if other cursors have run in
the meantime. The peak under a fixed policy is

$$
 P=\max\left\{
    \max_{\text{visible cuts}}(B+H),\
    \max_{\text{resumptions}}(B+H+q)
   \right\}.
$$

*Proof.* The first refill may briefly add one. Every suppressed
alias first releases its heap entry. Its immediate refill adds at
most one, so no intermediate suppression raises that initial
peak. A delivered alias releases a slot before common state can
increase. All subsequent charges on that hit are additions and
appear at the next visible boundary. A list end only releases
records after any final suppressions. These possibilities exhaust
the budget updates. ∎

In particular the peak exceeds the largest visible count by
**at most one**, even if the heaps contain many entries. Since
$H$ and $q$ are monotone with the candidate sets,

$$
 0\le P_{\text{Stream}}-P_{\text{Marks}}
   \le 1+\max_{\text{visible cuts}}\Delta H .
$$

The record-based admission test is exact for a run whose other
operations can complete. Preparation can refuse separately. A
different implementation that eagerly prefetches a second item
or temporarily charges both old and new entries needs a new price.

### Two sharp examples

Let a root point to $m_1,\ldots,m_d,z_1,\ldots,z_d$ in that order.
Each $(m_i,z_i)$ also has its own auxiliary predecessor under a
different predicate, so exactly the two IDs in a pair share an
incoming class. All are leaves.

* Ask forward for $m_d$. Each search returns $d$ leaders. No
  suppression has occurred. Marks fetches no aliases while Stream
  has $d-1$ pending. The peaks are $7+d$ and $7+d+(d-1)$,
  and the result weight is one.
* Take $d=1$ and ask instead for an unrelated target with its
  own self-loop. Both searches return $m_1$ and a list end, with
  zero pending at every visible cut. Stream exposes $z_1$ after
  the first return and suppresses it before the end. Its peak
  is nine against eight. A final heap count of zero cannot rule
  out a record refusal.

The [boundary experiment](role_alias_fixture.py) constructs these
inputs and uses the actual G6 trial on both class schemes and
both navigation strategies, with $d=2,8,256$ for the first family.
All 64 calls matched the prediction. A call at the predicted limit
returns the right mass, event count and alias counters. One record
less always produces a budget refusal with no mass.

## Independent check on thirteen panels

The [SPO profiler](role_exposure.rs) computes eligible bits for both
policies without a physical directory. Within each original list
it scans backward to mark whether an owner has another candidate
later. For each eligible ID $x$ set its bit if a later eligible
alias of the same owner exists. Charge a read at the first resume
past $x$ when the bit is set. Subtract one pending record whenever
an eligible alias is consumed. Repeat immediately for suppressed
aliases. This procedure uses neither a merge heap nor index seeks.

The [input driver](role_exposure.py) obtains the exact schedule
of interruptions from the [verified staircases](role-refinement.md).
It feeds only root IDs and those cuts to the profiler. The
[exposure ledger](../../bench/results/role-prefix-panels/exposure.json)
stores the resulting counts and schedule hashes independently of
the physical launches. The [G6 counter checker](role_native_v2.py)
compares them to the original receipts.

| Campaign | Attempts | Completed | Refused | Completed Marks / Stream pairs | Extra alias reads | Of which extra suppressions | Extra pending |
|---|---:|---:|---:|---:|---:|---:|---:|
| Five packets, both images, resume | 300 | 288 | 12 | 48 | 7,741 | 7,741 | 0 |
| Eight YAGO additions, role, seek and resume | 384 | 384 | 0 | 64 | 57,156 | 57,156 | 0 |
| Eight YAGO additions, joint, seek and resume | 384 | 384 | 0 | 64 | 55,756 | 55,740 | 16 |

The [physical receipt](../../bench/results/role-prefix-panels/native-v2.json)
records all 1,068 outcomes. The first five panels use six
projections and five policies on two image types. The two sets
of eight additions use four policies, excluding Early, and two
navigation methods per image. All 1,056 completions matched the
independent endpoint weights and logical search counters, with
the same logical prediction for Stream and Marks. Twelve 10M
reverse-only runs refused at 4,194,304 dynamic records. The
profiler prices both alias variants to completion offline at
15,275,567 records on the separate-role image and 17,145,455
on the joint image. These are counterfactual full peaks. No
partial trace is counted as a completion.

All 352 completed physical runs of Marks or Stream additionally
matched the predicted peaks, alias fetches and suppressions,
ends, seek counts and position counts. The 176 comparisons
include both navigation choices on the additional YAGO panels.
Stream had more alias reads in 90 comparisons, a larger peak in
44, and more aliases still pending at return in 16. In 20 of
the Stream runs the peak exceeded its largest visible count.

Two examples distinguish the two causes. For joint compact YAGO
subclass with meetings, Stream fetched 1,423 extra aliases and
suppressed 1,422 more than Marks. One extra remained pending at
return. Its peak was 1,838 against 1,837. For expanded YAGO label
in the forward direction, Stream fetched and suppressed 1,102
extra aliases. Its visible peak was 113 just as for Marks. The
actual peak was 114. Both examples hold in seek and resume.

## Replay

Run the independent tests and reconstruct profiles from the strict
SPO arrays registered in [the panel protocol](role-refinement.md).
The profiler accepts one graph in memory and computes full prefixes
even for the four refused alias-policy cases. Its temporary memory
is outside the measured trial.

```sh
python3 -B -m unittest docs.vldb.test_role_exposure
rustc --edition=2021 -D warnings -O docs/vldb/role_exposure.rs -o "$OUT/exposure"
python3 -B -m docs.vldb.role_exposure "$SOURCE" "$OUT/exposure" \
  | cmp - bench/results/role-prefix-panels/exposure.json
```

A physical replay requires the G6 launch tree with `steps`, `yago`
and `yago-joint` subdirectories, including the untampered plan,
request, stdout, verdict and resource files for every slot. The
two synthetic families additionally use the trial binary itself.
The published summary includes image, binary and packet digests.
It does not contain enough data to reconstruct the raw logs.

```sh
python3 -B -m docs.vldb.role_native_v2 "$G6" \
  | cmp - bench/results/role-prefix-panels/native-v2.json
python3 -B -m docs.vldb.role_alias_fixture "$G6/launch"
```
