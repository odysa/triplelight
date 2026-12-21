# Reusing several meeting witnesses

[One promoted witness](crj-contact-activation.md) leaves a quadratic
number of already-resolved visits on a simple two-hub product. In
that experiment all eight large Split requests timed out. Here one
binary compares a second explicit witness with a permanent witness
per column, two reverse-support rules and two compressed rank tests.
Each plan is opt-in. Use `TL_CRJ=meeting`, `TL_CRJ_SWEEP=row` or
`column` and one of the following `TL_CRJ_FACTOR` values.

| Factor | Extra proof after the first-label tests |
| --- | --- |
| `contact-pivot` | One promoted witness. |
| `contact-double` | One deletion layer for each subset of up to two promoted witnesses. |
| `contact-prefix` | Permanent owner ranks. Skip a prefix of reached ranks. |
| `contact-universal` | Prefix plus a witness reached by every nonempty reverse role. |
| `contact-dense` | Universal plus one high-support witness per row. |
| `contact-runs` | Replace the prefix with any consecutive interval of reached ranks. |
| `contact-bits` | Test the first 31 ranks together and check larger ranks one at a time. |

The last two controls retain both support rules. This path requires
a scalar count over two independent factors linked by a positive-length
property path. It preserves the existing refusal path for an ineligible
expression, including a nullable path. A successful count uses checked
bag arithmetic. Neither axis is expanded to its individual occurrences.

## Execution structure

```mermaid
flowchart TB
  subgraph Before
    B[Immutable reverse first-label order] --> D[Global and local deletion links]
    P[One promoted meeting] --> D
    D --> V[Explicit decisions and retained cursors]
    V --> T[Weighted settlement]
  end
  subgraph After
    O[Same ordered columns] --> L[Same sparse successor]
    W[Retained reverse discoveries] --> I[Waiting lists by label]
    I --> R[Owner rank per column]
    R --> M[Maximum, range or packed tree]
    W --> U[Universal and high-support proofs]
    F[Current forward discoveries] --> M
    F --> U
    L --> M
    M --> U
    U --> A[Group and direct proofs]
    A --> C[Retained decisions]
    C --> W
    C --> F
    C --> S[Same weighted settlement]
    G[Query memory budget] --> I
    G --> M
    G --> U
  end
```

The search layer discloses stable role handles, discovery checkpoints,
membership and an estimate of the next possible buffer growth.
The ordered product owns the credit ledger and visits. The rank index
owns the reverse incidence directory, monotone assignments and skip
queries. The memory account can drop the index before a paid visit.
Diagnostics distinguish a refused roster, lost shortcuts, a released
directory and a failed overall speculation.

## Proof rules and costs

Orient the larger shore as rows. In a tie the requested sweep decides.
Write $m$ for rows, $n$ for initially nonempty columns and $E$ for
the purchased events, counting every returned edge and list end.
Write $F_s$ and $R_t$ for distinct vertices reached by positive-length
walks from row $s$ and backward from column $t$. They grow monotonically.
The [prior opening and retirement rules](crj-contact-retire.md)
still apply, including to a real return to a root.

### Small subsets

The first deep positive with no direct proof, first-label proof
or previously promoted meeting nominates the earliest common vertex
in forward discovery order. Adding a witness doubles the number
of deletion layers. Each hides retired columns and columns reached by
a member of its subset. A row chooses the subset of promoted vertices
it has reached. Existing independent local links never become invalid.
The doubled control stops after two promotions. This gives at most
four layers including the original, with exponential growth if the
limit were increased.

### One owner per column

A deep explicit positive on an unassigned column nominates the least
common term ID. Assign that vertex the next rank, starting at one.
All unassigned reverse roles already reaching it take that rank.
A later reverse arrival at a promoted vertex assigns an unowned role
immediately. Each column has at most one owner for the rest of the run.
Never promote a witness just because the column has a different,
unhelpful owner.

Each nomination scans one retained reverse list and assigns the
nominating column. Each unassigned reverse arrival contributes
at most one waiting-list entry, traversed at most once when its
vertex is promoted. These operations require expected $O(E+n)$
membership and posting work, plus $O(n\log(2+n))$ for point updates.
The append-only directory and posting arrays take $O(E)$ words.

For an explicit visit decided from retained state, the existing
skip tests have ruled out a direct or first-label proof. There are
only three possibilities for a remaining deep positive.

* The column had no owner. The visit promotes one and can be
  charged to that new rank.
* Its owner is absent from the forward discoveries. Record a conflict.
* Its owner is present but a missing earlier rank breaks the prefix.
  Record an order miss.

With $K\le n$ promotions, $C$ conflicts and $J$ order misses, explicit
visits are at most $E+K+C+J$. Each paid visit consumes at least one
new event. The last term vanishes for the runs and packed tests,
including exact singleton fallback on high ranks. This decomposition
requires funded indexes. A poor permanent choice can leave quadratic
$C$ even when $E$ is linear.

### Rank tests

Each leaf holds zero after retirement, a permanent positive rank
after ownership or a sentinel while unassigned. A dyadic suffix
search skips certified nodes and descends the first remaining one.

* The prefix test stores the maximum rank per segment and maintains
  the largest consecutive reached prefix for the row.
* Runs adds the minimum positive rank per segment. Consecutive
  reached ranks are linked by merging the smaller interval into the
  larger one. Reset just the positions touched during the last row.
  Find the first column outside the row interval containing the
  current rank. Interleaved intervals can force a jump per column.
* The packed test keeps exact leaves and combines four-byte rank
  masks by bitwise OR. Bits zero through thirty denote ranks one
  through thirty-one. The high bit covers both unassigned and larger
  ranks. A row never marks that bit as reached. A node may be skipped
  when its entire mask is contained in the row's reached mask. A
  high-rank leaf needs a separate exact membership check. A successful
  check can also skip any following low ranks already covered.
  Retiring the last leaf of a rank clears its contribution through
  the ancestors.

Each rank jump costs $O(\log(2+n))$. The packed arm uses the same
tree bytes as prefix and avoids the per-row interval data. A rank
jump can still land on a position skipped by the local first-label
successor and vice versa. Such alternations are counted separately.
A small explicit visit count does not bound these index probes.

### Reverse support

Count the distinct reverse roles that have reached vertex $v$.
Keep all initially nonempty roles in the denominator after retirement.
If support reaches $n$ and the row reaches $v$, every remaining live
cell is positive. End that row without changing its provisional mass.
When support first reaches $\lceil n/2\rceil$, the dense plans build
a deletion layer for that vertex. Update it on later hits. Lock a
row to its first such reached vertex. At row start use retained
forward order. After a visit process new reverse discoveries
against the updated forward set first, then new forward discoveries.
Universal coverage can supersede a lock.

Each of these proofs concatenates two nonempty retained walks.
Thus every extra skip is positive and would have required no
additional purchases. Previously subtracted negatives, reverse
prepayments and full-row replacements keep their original meanings.
The purchased event sequence and disjoint reservation charges are
unchanged. The retained private-event competitive bound carries over.
This argument gives no latency ratio.

At most $2E/n$ labels reach half support for $n>0$. Hence all dense
layers together need at most $2E$ column slots. Scanning the columns
once per qualifying label takes $O(E)$ membership probes. Merging
the smaller span gives $O(E\log(2+n))$ total maintenance. For
support $c$ at lock time, at most $n-c$ future distinct misses and
$1+n-c$ dense jumps remain on that row.

## Controlled products and exact prices

Let both axes have $n$ distinct keys. Every generated pair is positive.
Split has private endpoints and interior vertices
$s_i\to x_i\to H_g\to y_j\to t_j$. Every $x_i$ reaches all $k$ hubs
in sorted order. Each $y_j$ has a single hub predecessor. Choose
$g=\lfloor kj/n\rfloor$ for consecutive groups and $g=j\bmod k$
for Interleaved. Dilute replaces the edges of the first $q$ private
$x_i$ by edges to every $y_j$. Every reverse $y_j$ visits its hub
before these exceptional predecessors.

For $k\ge2$, at least two columns per hub and at least three ordinary
rows, the exact private meeting cost is

$$
 \mathrm{OPT}=(k+5)n + q(n-k-1).
$$

Buy $k+2$ events on every ordinary forward role, one on each
exceptional forward role and $q+3$ on every reverse role. Ordinary
pairs meet at a hub. Exceptional pairs meet at their $x_i$.

Every exceptional pair must pay for a distinct reverse arrival at
$x_i$ beyond depth three or a distinct forward arrival at $y_j$
beyond depth one. A missing first event for an exceptional source
requires its own direct reverse arrival as well. These charges cover
$q(n+1)$ events. If every ordinary forward role pays $k+2$, each
reverse role short of three requires all ordinary forwards to reach
its $y_j$ after their hub prefixes. These distinct hits cover the
missing reverse events. Otherwise some ordinary forward lacks any
$y_j$ and all reverse roles need their first three events. An
ordinary row short by $d$ events misses $\min(k,d)$ hubs. Every
column of those hubs needs its own reverse discovery of that row's
$x_i$. At least $2\min(k,d)\ge d$ such discoveries repay the
deficit, disjointly across rows and exceptional charges.

Trap uses $k=4$. Only $y_0$ has hub $H_0$. Every $x_i$ except $x_0$
replaces its edge to $H_0$ by a direct edge to $y_0$. Distribute
the remaining targets across the other three hubs in consecutive
groups. The first promotion is missing from every later forward
role. Alternating replaces $H_1$ by $y_1$ instead, keeps $H_0$ and
$H_1$ for the first two targets, then cycles the remaining targets
through $H_2,H_3,H_0$. The reached owner intervals become disjoint.

Both have exact cost $(k+5)n$ on these sizes. Buy $k+2$ on each
forward role and three on each reverse role. For necessity, price
ordinary columns at depth three, $s_0$ at $k+2$ and every other row
at $k+1$. If a forward role is short it misses the last hub. Its
at least $k+2$ columns must each reach the corresponding private
$x_i$ beyond their first three events. Otherwise missing reverse
events force separate forward visits beyond the priced prefixes.
Every row other than $s_0$ also owes one discovery of the omitted
$y_j$ or a reverse discovery of its own $x_i$ beyond the omitted
column's first three. If that reverse role is short, $s_0$ must
reach the omitted $y_j$ after its hub prefix and at least one list
end. At depth zero the direct hit on $t_j$ costs still more.
These charges cover the remaining deficit. Transposing the sweep
preserves the same minimum cost.

## Memory pressure

The [preflight](../bench/results/crj-contact/rank/preflight.json)
preserves a rejected 64 by 64 weighted count. Sixty-three rows had
universal coverage. One source reached a dead end. A 53,063-byte
limit was one byte below the dense plan's full peak. The first
prototype admitted the index but crowded out a mandatory arrival
page at event 131. It returned no partial answer.

The revised implementation estimates space for the next distinct
arrival on each side before an explicit visit. When the available
budget falls short, it drops the optional rank state and resumes
the sparse successor over the same retained searches. The mask and
dense arms then finished at 51,272 bytes with all 132 purchases and
the correct count of 24,192. The runs arm also succeeded one byte
below its own peak. This guard is local. A long visit can still
require more than one growth, and other operators can consume
the remaining budget. The final allocation check remains mandatory.

## Diagnostic results

The [report](../bench/results/crj-contact/rank/report.md)
retains all 1,512 requests on 27 synthetic disk bases with adaptive
V6 and shared POS enabled. Each arm had 216 attempts across both
sweeps, embedded Rust and HTTP. Two calls shared a fresh worker.
The timeout was two seconds and the query memory limit 128 MiB.
All 1,304 completions returned the expected typed integer. The
other 208 attempts timed out. Matched completions agreed on
events, edges, seeks and paid visits.

| Plan | Correct | Timeouts | First embedded p99, ms | First HTTP p99, ms |
| --- | ---: | ---: | ---: | ---: |
| Pivot | 144 | 72 | 394.522 | 453.019 |
| Double | 152 | 64 | 380.666 | 352.876 |
| Prefix | 172 | 44 | 543.908 | 595.543 |
| Universal | 200 | 16 | 529.403 | 511.171 |
| Dense | 208 | 8 | 466.902 | 582.290 |
| Runs | 212 | 4 | 67.029 | 96.777 |
| Bits | 216 | 0 | 27.974 | 42.605 |

Nearest-rank p99 here is the maximum of 36 common first calls per
surface. All are at the two smaller scales. The larger products have
$32{,}768^2$ implicit demanded pairs. The completion counts include
all scales. This is a local arm64 diagnostic with other host activity
and an uncontrolled operating system cache. The first call follows a
cardinality check. Neither call establishes a cold-cache result.

The ablations isolate different failures.

* **Two hubs.** All eight large Split attempts timed out with one
  pivot. Double and Bits each completed all eight with 163,830
  explicit visits and 393,208 events against OPT 229,376. Double
  reserved 35,393,024 bytes and Bits reserved 39,194,304. The
  two-witness specialization is smaller here.
* **Missing support.** On the transposed 1,200 by 1,200 Dilute
  case with seven exceptions, Universal still needed 965,186
  explicit calls. Dense needed 13,172 at exactly the same 28,758
  events. On its large counterpart Universal lost all four
  transposed attempts. Dense completed them.
* **Missing first rank.** On the 1,200 by 1,200 Trap row sweep,
  Dense still visited every cell. Runs reduced explicit calls to
  7,187. The number of purchased events remained 16,788.
* **Interleaved intervals.** On Alternating at the same size,
  Runs and Bits both made 6,385 explicit row-sweep calls. The
  number of inspected positions fell from 963,062 to 9,564.
  All four large row-sweep attempts timed out for Runs. Bits
  completed them at 262,106 inspected positions and 458,744 events.
  The large column sweep completed under either rule.

The packed plan was slower than Pivot on eight of their 144 common
requests, and slower than Runs on 86 of 212. The largest packed
regression versus Pivot was 2.47 times on the second HTTP call
for Dilute with one exception at size 127. In the corresponding
first embedded call, Pivot took 11.912 ms versus 27.974 ms for Bits,
even though the recorded scheduler component decreased from
3.450 ms to 0.625 ms. Relative to Universal the latter packed call
was 14.69 times slower. The receipts do not isolate the cause
outside the scheduler. These losses, the memory premium and the
possibility of alternating local hits keep all plans experimental.

## Reproduction

Use the [worker build recipe](crj-contact.md#reproduction) with
revision `2191524584c6622c162de1ccf47075c71956e3a9`. From the evidence
checkout, with `$B` and `$W` from that build, run the following.

```sh
d=bench/vldb/crj
p=bench/results/crj-contact/rank
python3 -B "$d/contact_rank.py" capture "$B" "$W/rank"
python3 -B "$d/contact_rank.py" pack "$W/rank" "$W/rank.json.gz"
python3 -B "$d/contact_rank.py" verify "$W/rank.json.gz"
python3 -B "$d/contact_rank_report.py" "$p/ledger.json.gz" | cmp - "$p/report.md"
python3 -B -m unittest discover -s "$d" -p 'test_contact*.py'
```

To reproduce the pressure failure in a separate clean worker tree,
apply the archived difference and run its intentionally failing test.
The prior tree hash is saved in the preflight receipt.

```sh
git worktree add --detach "$W/rejected" 2191524584c6622c162de1ccf47075c71956e3a9
gzip -dc "$p/preflight.diff.gz" | git -C "$W/rejected" apply --index
git -C "$W/rejected" write-tree
(cd "$W/rejected" && cargo +1.100.0 test --locked -p triplelight-exec --lib \
  exchanging_a_histogram_keeps_room_for_the_next_arrival_page -- --nocapture)
```
