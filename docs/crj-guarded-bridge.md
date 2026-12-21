# Near-common meeting labels on retained role prefixes

A positive label on a forward tape can certify a row even if it
arrived long before that row's next requested target. The reverse
tapes must still **hold** it. When all except one or two target
classes hold it, keep the missing classes as obligations, pay their
remaining selected ordinals in order and replace the row in one sum.

This is a reference policy and a proof for the
[guarded selected product](crj-witness-aliases.md). It leaves the
paid event sequence unchanged, including both halves of every round.
Its costs are logical operations, including retained membership
tests and replays. There is no new executor switch or latency estimate.

```mermaid
flowchart LR
  subgraph Before
    P[Combined selected row] --> C[Direct and meeting tests]
    C --> W[Advance both frontiers when unresolved]
    C --> F[Fold on forward exhaustion]
  end
  subgraph After
    A[Selected row] --> G[Observed reuse gate]
    G -->|wait| O[Ordinary combined row]
    G -->|active| R[Retained reverse prefixes]
    R --> M[Frequency candidates]
    M --> E[Exact support and missing classes]
    E --> I[Intersect at most two missing sets at a time]
    I --> D[Recheck remaining debt ordinals]
    D --> S[Replace the weighted row]
    D -->|ordinary paid rounds| R
  end
```

## Scope and price

Use the combined controller's order and independent, persistent
forward and reverse tapes. We need positive **literal** membership
on the retained stream. Opening a tape does not imply a visit to
its seed. A shared literal proves a walk of positive length in both
the `+` and `*` controls. Charge each neighbor and each list end.
Let $m,n$ count selected source and target slots, $q$ distinct target
classes including any empty role, $E$ the total charged events and
$R$ the number of distinct reverse class/literal arrivals. Repeated
arrivals have no further support weight. One role class may own two
slots for a promoted `*` collision. A zero-payment slot can still
force paid rounds.

For $b\in\{1,2\}$ and $q>b$ define $d=q-b$. A label qualifies at
a prefix if at least $d$ different reverse classes have returned it.
Represent the missing set by at most $b$ initial slot ordinals.
The service receives an occurrence immediately after insertion into
the reverse tape. It may test and enumerate **already retained**
literal sets. A query for a new forward label must be answered from
the service itself. Scalar rank lookups and exact dictionary operations
are charged individually. Time statements that use constant-time
hashing are expected. The answer and order arguments do not need a
hashing hypothesis.

**Prefix service theorem.** For every prefix, after $R$ distinct
insertions the exact service needs $O(1+R/q)$ additional words.
The total construction and update work is $O(R)$, plus constant
work per forward label query. This excludes the resident tapes and
factor dictionaries. The one-hole implementation uses a global XOR
of initial ranks prepared once in $O(q)$ work.

## Recognition and exact repair

[Support](../bench/vldb/crj/rectangle_proof/guarded_support.py)
keeps a small counter dictionary and a permanent exact dictionary.
Each exact entry holds a label, support count and gap summary.

1. Until $R=d$ nobody qualifies. Rebuild then with horizon $T=2d$.
   Rebuild whenever $R>T$, doubling $T$. The rebuilding occurrence
   is included once. At an optional late start with $R\ge d$ first
   use $T=2R$.
2. At rebuild, keep all exact entries and empty the other counters.
   Feed the retained occurrences to the latter, skipping exact labels.
   Continue with new occurrences until the next rebuild. Each feed
   increments its label or installs count one. If an absent label
   meets a full $K=\lfloor 2T/d\rfloor$ counters, discard the
   occurrence and decrement all $K$ counters, discarding zeroes.
3. At count $a=\lceil d/2\rceil$, remove that counter. Scan all $q$
   reverse membership dictionaries for this one label and promote
   its **true current** support to the exact dictionary. A rebuild
   can encounter this label again. Skip it, since promotion already
   included all occurrences visible at the cut.
4. On subsequent live insertions, update an existing exact entry
   once, including on the occurrence that triggers a rebuild.
   For $b=1$, XOR the initial ranks of all present classes. At
   support $q-1$ the global XOR removes the known ranks. For $b=2$,
   record missing ranks during promotion if the label already
   qualifies. Otherwise determine them once by a fresh $q$-membership
   scan on crossing $d$, then erase subsequent arrivals. This second
   rule needs neither squared rank arithmetic nor a fixed ordinal width.

Every currently unpromoted label has had all its occurrences
considered in this epoch. Each full cancellation consumes $K+1$
different occurrence units and costs any label at most one.
There have been at most $T/(K+1)<d/2$ cancellations. If support
is at least $d$ the surviving count reaches $a$. Thus promotion
has already occurred. Promotions can be early, but the decision
uses exact support, including for a missing class with two slots.

At any instant at most $R/a$ labels can have been promoted, since
each had $a$ real distinct occurrences. Consequently their scans
cost at most $qR/a$ membership probes. The extra two-hole scans
cost at most $qR/d$. Both are linear since $q/(q-b)\le3$.
Rebuilds visit $q$ class headers each and at most $4R$ entries
in total by geometric growth. Even copying survivors on every
full cancellation is linear by the $K+1$ charge. At most $4R/d$
counters fit at peak. Two live counter arrays during a replacement
and the exact records therefore still fit $O(1+R/q)$ words.
These are field bounds, excluding alignment and hash load factors.
A single expensive discovery or rebuild can cost linear work.

### What state is necessary?

Consider the isolated service above, with immutable target metadata
and no uncharged history or addresses. It may inspect retained
memberships during updates. A later lookup must identify the missing
classes using just its register. Among $L$ possible labels choose
$k$ qualifiers and independently choose $b$ excluded classes per
qualifier. At $R=k(q-b)$, exact lookups distinguish at least

$$
  \binom{L}{k} \binom{q}{b}^{k}
$$

states. Give each label a private outgoing marker and each demanded
target a private high-ID predecessor. Insert exactly the chosen
label-to-target incidences. All label source roles and all target
object roles remain distinct. The reverse prefix up to but excluding
the private predecessor consists of precisely the chosen literal
labels even in Marks. The markers and role leaders stay fixed. This
is a family of possible prefix configurations. A particular ordered
driver need not visit all of them. For $q$ proportional to $L$ and
words of order $\log L$ bits, the gap choices alone require
$\Omega(k)=\Omega(R/q)$ words.

Conversely, if even update-time retrospective probes are forbidden,
one reverse class holding an arbitrary $k$-subset needs at least
$\log_2\binom{L}{k}$ bits. Continue on $q-b-1$ other classes with a
single label on which two subsets disagree. It qualifies for
exactly one continuation. The replays and membership checks above
are real work and are indispensable to the stated model separation.
These are deterministic information bounds, confined to the service.

## Restoring the selected row

[Bridge](../bench/vldb/crj/rectangle_proof/guarded_bridge.py)
uses one transient set of missing classes on the current forward
row. On the primary slot the forward tape is initially empty. On
its optional promoted slot scan the retained forward prefix once.
Each new forward literal tests the support dictionary. Each new
reverse literal first updates that dictionary. If it qualifies,
test membership in the current forward tape. Intersect the current
gaps with every applicable label's missing classes. An empty
intersection finishes the row. Absence of any qualifier leaves
the ordinary loop available.

This updates both ways a proof can first appear. In a rebuild only
the newly inserted literal can become newly qualified. Every
previous qualifier was already recognized. Old gaps only shrink.
The set therefore describes exactly the union of the rows proved
by all qualifying held labels. No synthetic seed, identity, sibling
first arrival or active role counted twice can enter the support.
A proof through an actual common literal covers the whole class
pair, because its source and target roles share respectively their
complete outgoing and incoming lists. The required meeting root
sets and reader rules are the same as in the guarded controller.

After each ordinary paid visit and at each promoted row entry,
first honor an existing combined fold. Whenever a certificate
remains and omits at least one slot of the suffix from explicit
service, expand the initial gaps to at most $2b$ debt ordinals
and order them by the original target order. Slots of two classes
may interleave. Process every still-unresolved debt in this order.
Here *unresolved* uses the chosen bridge proof alone. A cached
ordinary test, identity check or zero-due position can remain.
Skip a debt newly covered by a previous obligation when refresh
is enabled. Stop if the forward tape exhausts.

### Why payment can wait

Take the same checked [row ceiling](crj-witness-aliases.md)
$P_x$ that assigns the nonidentity class mass to the designated
payer slot, including the promoted-row correction. Guard the
ceiling computation in advance, declining the optimization if
the sufficient unsigned bound fails. At the end, only the
**initial** missing classes can have a negative payer, even
among positions that preceded the certificate. For each such
class $t$ inspect the following facts.

- If the forward tape exhausted, the class is negative exactly
  when $t$ is absent from its demanded terminal dictionary.
- Otherwise, a negative requires the reverse tape for $t$ to be
  exhausted. It is negative exactly when that is so and the
  row owner is absent from that reverse terminal dictionary.

Every nonidentity payment in the row now has a decision. A
missing reverse proof on a live tape alone could never make a
negative. An exhausted tape has no remaining horizon ambiguity,
and these terminal checks apply to the full classes. For each
negative, subtract the due weight **only** if its payer belongs
to this slot. Replace the row subtotal once by $P_x$ less those
debits. This costs at most $b$ final dictionary tests and avoids
a new debit operation on every ordinary negative. The paid
prelude, original diagonal total and all other rows are untouched.

### Chronology and monotonicity

Induct in the ordinary order. A skipped qualifying label already
proves the cell by a retained common positive. An exhaustive stop
already fixes every later cell in that row. Identity-only cells
never move a tape. The surviving calls therefore have the same
initial prefixes and buy the identical events in order, including
the reverse half after a decisive forward half. The call sequence
is a subsequence. Neither cold-path certification from unloaded
data nor early stopping inside a paid round is allowed.

For $q\ge3$, exact support and **refreshed** debt tests also give
a subsequence when changing $b=1$ to $b=2$, with the direct
completion disabled. At every cut of the common paid sequence
the larger budget includes every smaller-budget qualified label,
and therefore every covered position. A position that has become
covered either lies outside the initial debt roster or is removed
at its refreshed turn. Until restoration starts, failure to reduce
a suffix means all remaining positions are still debts. This
cannot change before a paid event or a new row. If the smaller
budget stops after forward exhaustion in a restored row, the
larger budget has already entered restoration or can do so no
later than that cut, unless both take the same earlier fold.
Both then skip the rest. This argument does not apply to **frozen**
debt ordinals or to a different sampled set of labels.

There are only $P$ distinct positive literal insertions on both
sides. Let $m,n$ still count selected slots. A paid cell containing
a fresh literal can charge one such insertion. A paid negative
charges an exhaustion, at most $m+n$ in total. Any remaining paid
cell needs a new direct threshold, since a first meeting requires
a fresh literal. On a tape, at most two selected thresholds can
mature per first demanded owner, with at most $P$ such owners
over all tapes. An already mature threshold would have answered
at the initial test. Thus **paid cells are at most $3P+m+n$**.
This counts cells and gives no upper bound on repeated events
inside a cell.

The added work for exact support and restoration is consequently
$O(m+n+G+P)$ beyond ordinary operations, where $G$ counts
nonempty source/target class intersections of the original
diagonal in star mode. The mandatory factor scan already reports
that number. Each primary row sums its diagonal at most once and
each promoted row has at most one collision. Grouping can make
$G$ much larger than $m+n$. Literal queries, alias-rescans,
support replay, class scans, gap checks, debit probes and ordinary
calls are separated in the receipts. The bound assumes a hook on
**fresh** literals for support updates. A generic dispatcher can
also branch on every event, including ends, as the Python
interpreter does.

## Admission from observed work

[Adaptive](../bench/vldb/crj/rectangle_proof/guarded_adaptive.py)
uses exact refreshed support, without the optional direct shortcut.
Define $U$ as the actual cumulative number of calls that bought
no event. The ordinary controller already records this. Choose
either $Z=E$ or $Z=P$ and put

$$
 A=m+n+G+Z.
$$

Both alternatives use current prefix counts. At a row boundary
while inactive, admit if $U>\rho A$ and the remaining rectangular
area exceeds $A$, for fixed price $\rho\ge1$. If the area test
fails once the price is met, stay inactive through the end.
Restore the exact service by replaying retained reverse literals.
For the promoted source of that row, scan its retained forward
prefix as usual. Save the starting value $A_i$. Suspend the
index immediately when $A$ reaches $2A_i$. Keep any already
issued small debt roster and its established proofs. The current
cell still finishes its paid round even if suspension happened
between the forward and reverse events. A later row can admit
again. Suspension does not release underlying search tapes.

**Cost.** Starts at least double, so their sum is at most
$2\min(A_{\rm final},U_{\rm final}/\rho)$. A phase costs
$O(A_i)$ incremental index work. This includes priming old
tapes, processing new increments, any promoted row rescans,
class scans and processing temporary debt lists.
It also covers suffix tests on paid claims. The paid-cell
bound applies to the whole prefix through suspension. A
partially processed claim at that point adds at most one
unfinished test. Thereafter the dormant controller needs no
index probes until a fresh admission. An in-flight restoration
can still finish at most four obligations. Include $O(m)$
row-boundary price tests separately. The event-priced hook
observes both ticks of a pair. The distinct-priced hook needs
only positive insertion notifications. In both cases, ordinary
claims, factor construction, cursor actions, the dispatch branch
and actual tape residency are outside the extra index price.

**Visits.** Write $V_0,V_*,V$ for ordinary combined, always-on
refreshed and adaptive calls. For either clock,

$$
 V_*\le V\le\min\{V_0,\ V_*+(\rho+2)A_{\rm final}\}.
$$

For the lower inequality, any live adaptive certificate is
available to the always-on service at the same event cut. Even
a frozen certificate retained across suspension remains valid.
The refreshed argument removes the same visits or more. Only
cached calls can account for the difference. Up to and including
the last row that starts below or at the price, their total is
at most $\rho A_{\rm final}+n$, since the row has at most $n$
calls. Thereafter each suspending row can lose at most $n$ calls.
The disjoint intervals that reach a doubling spend at least
$A_i\ge n$ each, at most $A_{\rm final}-(m+n+G)$ in all. Finally,
the tail after an area rejection has at most $A_{\rm final}$
cells. Adding those three bounds proves the claim. If the
common mass check declines, all three fall back to ordinary
service.

### A separation between the clocks

Let $n\ge9$ and $N=n-1$. The first source and first target are
in two disjoint loop-free bidirected cliques $K_n$. The other
$N$ sources and $N$ targets form a disjoint private bridge

$$
 s_i\to x_i\to h\to y_j\to t_j.
$$

Use increasing IDs inside each block, Marks, `+`, ordinary
literal meetings and the supplied order. The clique labels
have distinct roles. The private $x_i$ remain visible in the
reverse traversal because their incoming lists differ. The
private $y_j$ remain visible forward for the dual reason.
The first pair exhausts both clique tapes, spending $2n^2$
events but only $2n$ distinct positive insertions. Combined
folds the rest of that row. Every later row sees one cached
negative at target zero.

On the private square the initial forward arrivals are $x_i$,
end, $h$, end, then the $y_j$ in order. Reverse exchanges $x$
and $y$. Index private rows and columns from one. The following
lists give every nonzero paired-round count.

| Private row | Nonzero counts at private columns |
|---|---|
| 1 | Three at 1 and 2, one at each later column |
| 2 | Three at 1, two at 3 through 5, one from 6 onward |
| 3 | One at 1, two at 2, one from 6 onward |
| 4 and 5 | One at 1, two at 2 |
| 6 onward | One each at 1, 2 and 3 |

In row 1, $h$ settles column 1 and the advances at column 2
bring the forward cursor through $y_2$. Subsequent $y_j$
match immediately. Row 2 first reaches $h$ while reverse 1
reaches $x_2$. Column 2 has $h$ already. Advancing in pairs
at 3, 4 and 5 brings their reverses to $h$ and the row through
$y_5$. Every later target needs a reverse end and meets on
its $y_j$. In row 3 reverse 1 now returns $x_3$ on the first
advance. Reverse 2 buys an end and $x_1$ as the forward
reaches $h$. The remaining reverse tapes at depth two buy
their third event. All private reverses now hold $h$. In rows
4 and 5, reverse 2 returns two more $x$ labels per row. From
row 6 onward both of the first two reverses reach $x_i$ on
their first advances. The third column brings the row to
$h$, ending paid work there. No other private arrival is
needed.

Summing gives $E=2n^2+12N-6$. After private row $i\ge6$, the
private tapes have jointly inserted $5N+5i-12$ distinct
positive occurrences. For example the forward counts through
rows 1, 2 and 3 contribute $N+2,N+2,N-4$ respectively, then
two each. Reverse contributes $N+2,5,N-3$, then three each
except for the end on reverse 3 during row 6. With the cliques,
$P_i=7n+5i-17$ and $P_{\rm final}=12n-22$. In the ordinary
order $U_i=(i-3)n-3i+18$, by counting the positive entries of
the round table as *paid cells*. The cliques alone prevent
the event-priced controller from entering. Both it and
combined make $1+n(n-1)$ calls.

For the fresh price $\rho=1$, the first test $U_i>A_i$ is
equivalent to $(i-12)n>8i-35$ for $i\ge6$. Earlier rows have
too few cached calls to qualify. At $n\ge70$ the first such
$i$ is 13. The area suffices and the clock never doubles
after activation. Every later row issues four calls, namely
the cached negative at zero and three private calls. Thus
fresh admission costs **$17n-55$ calls**. Always-on two-hole
service makes $7n-17$. It visits the first three private rows,
including all holes as they appear in column order, then the
first two private positions of rows 4 and 5 and the first
three of every remaining row, plus all target-zero calls.
The distinction is linear versus quadratic **scheduler calls**
at the very same quadratic traversal cost.

## Evidence

The [321 schedules](../bench/results/crj-rectangle-proof/bridge-series.jsonl)
cross the twelve eight-lane shapes with six readers, two path
forms and paired or meeting policies. They also include 33
larger and adversarial meeting schedules. Each schedule has
one combined control and 22 ablations. The table gives explicit
nonidentity calls. All columns on a line purchased the same
events, checked individually on the reference tapes.

| Shape | Events | Combined | First two labels, $b=2$ | Refreshed $b=1$ | Refreshed $b=2$ | Event gate $b=2$ | Fresh gate $b=2$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Private bridge, 384 | 4,602 | 147,456 | 2,293 | 2,293 | 2,293 | 5,724 | 5,343 |
| One missing target, 384 | 4,600 | 147,456 | 147,456 | 2,674 | 2,674 | 6,096 | 5,716 |
| Two missing targets, 384 | 4,594 | 147,456 | 147,456 | 147,456 | 3,053 | 6,468 | 6,089 |
| Three missing targets, 384 | 4,592 | 147,456 | 147,456 | 147,456 | 147,456 | 147,456 | 147,456 |
| Five rotating labels, 384 | 7,666 | 147,456 | 118,593 | 3,613 | 3,613 | 10,118 | 9,735 |
| Two interleaved components, 384 | 446,202 | 99,728 | 99,728 | 99,728 | 99,728 | 99,728 | 99,728 |
| Star target aliases, 384 | 4,598 | 294,528 | 3,058 | 3,056 | 3,056 | 6,500 | 6,500 |
| Abrupt changes, 224 by 223 | 49,262 | 49,334 | 3,921 | 3,921 | 3,921 | 28,123 | 21,961 |
| Full joint diagonal, 32 | 374 | 1,054 | 179 | 179 | 179 | 1,054 | 1,054 |
| Clique prefix, 192 | 76,014 | 36,673 | 1,327 | 1,327 | 1,327 | 36,673 | 3,209 |

The two-missing-target case saves 577,612 ordinary horizon and
meeting probes with the refreshed two-hole policy. The service
performs 384 nomination membership tests and 384 more gap tests,
replays 2,676 retained entries, writes one distinct exact label
and reaches 16 simultaneous counters. The full table tracks
769 labels. In the interleaved two-component case, however, the
unconditional service performs **295,296** nomination membership
tests and replays 195,210 entries without saving any calls. Neither
gated variant activated there. Both activated on three missing
targets without saving a single call. The joint diagonal has
1,024 nonempty intersections. Including this cost in the gate
declines an otherwise profitable reduction in calls.

In the star target-alias case, freezing the debt roster with
all exact witnesses took 3,057 calls for one gap and **3,058**
for two. An earlier restoration left a cached debt visit that
a later one avoided. Refresh removed one and two visits
respectively. The abrupt-change case with 223 targets suspended
the event-priced policy three times just after forward events.
The positive-insertion price suspended twice on forward and once
on reverse. Both resumed from retained prefixes with unchanged
events and weighted answers. The more conservative price
$\rho=4$ did not enter on that input.

[Graph checks](../bench/results/crj-rectangle-proof/bridge-checks.json)
cover all 24,576 three-term settings and 5,000 additional seeded
products, with independent literal bag closure, every paid
ordinal and the ordered call subsequence tested. The latter set
took 117,773 ordinary calls and 109,773 under refreshed two-hole
service. Its 21,192 ordinary probe savings are smaller even than
the 60,880 nomination probes, before 12,195 gap probes and
52,372 replayed entries. Neither gate admitted any of these
small cases. They retain the ordinary calls. The arithmetic
panel preserved 132 valid results under a conservative bound
and 132 overflow declines.

[Detector checks](../bench/results/crj-rectangle-proof/bridge-detector.json)
separately enumerate 82,800 complete insertion orders and
658,080 nonempty prefixes with 1,320,480 exact lookup tests.
Larger streams with up to 384 classes exercise cancellations,
adversarial frequency order and repeated rebuilds. The graph
test realizes 640 and 2,160 distinct state signatures for one
and two omissions. Another 380 continuation pairs exercise the
one-pass separation. The [clock checker](../bench/results/crj-rectangle-proof/bridge-formula.jsonl)
checks every row's paired-round distribution and the gate
formulas on 75 instances through size 192.

The [native receipt](../bench/results/crj-rectangle-proof/bridge-native.json)
checks 642 selected or combined baseline runs on 45 independently
generated images against the frozen G15 worker at
`19ea09492d0bc2d21b74e728a04e0c09177d0d57`. The SHA-256 of the
worker, the normalized input/result digest and the empty
mismatch list are in the receipt. This comparison covers
aggregate worker telemetry and exact count. Per-event
and adaptive-policy comparisons are between reference
implementations. No native bridge run or WDBench coverage
is implied.

### Prior work and boundaries

The decrement-and-cancel operation is the frequent-item
algorithm of [Misra and Gries](https://www.cs.utexas.edu/~misra/scannedPdf.dir/FindRepeatedElements.pdf).
The combination of candidate generation and exact verification
also appears in [Karp, Shenker and Papadimitriou](https://www.cs.umd.edu/~samir/498/karp.pdf).
[Fagin, Lotem and Naor](https://www.cse.iitb.ac.in/~soumen/readings/papers/Fagin2003jcss.pdf)
distinguish sequential and random-access costs in ranked
aggregation. Here the threshold is an absolute number of held
reverse classes at each event cut. The retained-tape interface,
gap recovery, alias-aware weighted replacement and admission
accounting are the specific statements to assess. These
experiments establish no new general heavy-hitter algorithm,
hardware advantage or global optimality of a pivot schedule.
See also the [all-witness service](crj-all-witnesses.md)
for a different objective that can resolve a much larger class
of meetings at the price of explicit postings.

## Reproduction

Run from the repository root. The first line of the series
defines the count columns for each arm. Pass `--profiles --raw`
instead for named fields. The raw stream is larger. A missing
field in a raw arm is zero. `first` and `pair` freeze the first
one or two distinct successful ordinary meeting labels, `table`
keeps all labels, `sketch` uses exact promotion, `renew` also
refreshes debts, `direct` uses direct completion alone, `both`
and `full` add direct support to the sketch and the full table,
`fund` prices events and `fresh` prices positive entries.
The first numeral is the gap budget and `x4` changes the event
price. The suffix safety and admission results concern the
refreshed meeting-only arms.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.guarded_support_checks > detector.json
python3 -B -m bench.vldb.crj.rectangle_proof.guarded_bridge_checks > checks.json
python3 -B -m bench.vldb.crj.rectangle_proof.guarded_bridge_checks --profiles > series.jsonl
python3 -B -m bench.vldb.crj.rectangle_proof.guarded_bridge_formula > formula.jsonl
python3 -B -m bench.vldb.crj.rectangle_proof.guarded_native --bridge "$G15_WORKER" "$NEW_SCRATCH" > native.json
for file in detector.json checks.json series.jsonl formula.jsonl native.json
do
  cmp "$file" "bench/results/crj-rectangle-proof/bridge-$file"
done
```

Set `G15_WORKER` to the frozen binary and `NEW_SCRATCH` to a
nonexistent path with a writable parent. The native command
preserves each request, graph, response and stderr separately.
For a rebuilt binary compare normalized payloads and record the
new binary hash. The previous guarded checks and series also
remain byte-identical after extracting the ordinary cell and
row hooks.
