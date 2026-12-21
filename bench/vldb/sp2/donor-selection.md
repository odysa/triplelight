# Choosing projected POS blocks with shared OSP reads

[SP²Bench observations](../../results/system-sp2-v1/donors.md) test how
a smaller POS index can require more payload on a cold scan. The
[physical reader](https://github.com/odysa/triplelight/blob/55fd50c1e349afde8d337f4d089cff0f5493d42e/crates/triplelight-storage/src/disk_index/shared.rs)
authenticates one or two complete OSP frames when a 22-byte reference
replaces an inline POS block. We study alternative choices on this
exact format. The optimization is an offline calculation. It changes
neither the index writer nor the executable query path.

```mermaid
flowchart LR
  subgraph Before
    B[One POS block] --> R[Price a whole OSP request]
    R --> P[Choose projection or inline independently]
  end
  subgraph After
    A[Adaptive inline store] --> Q[Find all exact OSP intervals]
    D[Existing projected store] --> M[Validate observed choices]
    Q --> M
    U[Unpriced native writer] --> M
    M --> C[Two-state scan of OSP frames]
    C --> O[Optimal cold and warm choices]
    C --> F[Exact cache sensitivity curve]
  end
```

## Frozen scope

One sequential visit requests each logical POS block exactly once.
The output, identity of the underlying triples, OSP file, directory
sizes and mandatory POS call count stay fixed. Charge complete frame
payloads. A projected block replaces an inline payload of size
$L_i\geq27$ with a 22-byte reference, saving $s_i=L_i-22>0$ bytes.
Allow one choice per POS block. This excludes filters, partial or
sliced projections, alternative cuts of the physical blocks, and
changes to the dictionary. A cold donor scan starts without any OSP
payload in memory. A warm donor scan starts with all OSP payloads
resident. Both still read POS. A cold fraction $p$ between 0 and 1
describes a mixture of those two conditions across scans. It is not
an independent hit probability per frame.

For each POS block the first triple identifies a unique initial OSP
rank. To see this, rotate $(p,o,s)$ to $(o,s,p)$ and use strict OSP
order and the absence of duplicate triples. A descriptor can encode
the block exactly if and only if consecutive OSP rows beginning at
that rank rotate back to the complete POS sequence. The [independent
enumerator](donor_probe.py) compares every such interval, including
the short final POS block. It authenticates each touched donor,
checks the projected logical order and compares the untouched POS
payloads byte for byte. A separate unpriced run of the original
writer must select precisely these intervals. The [receipt audit](donor_data.py)
also checks the observed descriptor ranks, donor lengths, snapshot
digests, exact file sizes and a logical digest over all POS triples.

## A reuse lower bound

Suppose every projected block contains $B$ rows, each OSP frame holds
at most $B$ rows and the full interval above is required. The projected
intervals are disjoint in OSP row space. Otherwise the same triple
would appear in two distinct logical POS blocks. One donor can meet
at most two of these intervals. Meeting three would require at least
one row from each outer interval and all $B$ rows of the middle one.

Let $D$ be the sum of complete donor payloads requested without reuse.
Each physical frame contributes at most twice to $D$. Even an ideal
initially cold scan that reads each required donor once must therefore
transfer at least $\lceil D/2\rceil$ donor bytes. This bound applies
to a **fixed choice** of whole-frame references. Partial rows, mixed
representations, initial cache contents or a different subset require
their own accounting. The replay checks the full-frame assumption.

## Exact choice under ideal batching

Assume the scheduler may inspect all descriptors first, fetch donors
in physical order, retain them as needed and optionally read across
gaps. Each contiguous physical read costs its payload plus $c$ byte
equivalents per call. Two adjacent intervals can always be joined
without extra payload. Each interval of unneeded frames between two
demands can be read through for its length or skipped for a separate
call. The cheaper choice is independent for every gap. This gives a
second way to price a **fixed** set of requests.

For the optimization, let $y_j$ indicate fetching OSP frame $j$ of
length $d_j$ on the cold scan. For any fixed donor set, select every
reference whose donors are all fetched. Each increases savings and
none changes the chosen reads. An exact reference touches either one
frame or a pair of consecutive frames. Aggregate the corresponding
savings into $u_j$ for frame $j$ alone and $v_j$ for the pair ending
at $j$. Number frames from 1, set $y_0=0$ and $v_1=0$. The expected
improvement over an all-inline adaptive POS scan is

$$
\sum_{j=1}^n
\big[u_j y_j + v_j y_{j-1} y_j -
 p\big(d_j y_j+c(1-y_{j-1})y_j\big)\big].
$$

Include even donors without an offer, since they can bridge reads.
Let $F_j(b)$ be the maximum score through donor $j$ with $y_j=b$.
Initialize $F_0(0)=0$ and $F_0(1)=-\infty$. The recurrence is

$$
\begin{aligned}
F_j(0)&=\max\{F_{j-1}(0),F_{j-1}(1)\},\\
F_j(1)&=u_j-pd_j+
\max\{F_{j-1}(0)-pc,F_{j-1}(1)+v_j\}.
\end{aligned}
$$

**Proof.** Every reward completed at $j$ involves only the last two
bits. A 0 ends any read for free. A 1 after 0 starts a charged read,
and a 1 after 1 continues the read while earning the pair reward.
For each transition, replacing the preceding prefix with a better
prefix ending in the same bit leaves all future costs and rewards
unchanged. Induction on $j$ gives the optimum. Conversely, every bit
string gives a feasible sequence of contiguous reads and admissible
choices. When $p=0$ all descriptors are preferable.

With $m$ offers the [implementation](donor_choice.py) takes $O(n+m)$
time per price once intervals are known. It uses two scores and
$O(n)$ storage for rewards and traceback. For rational $p$, multiply
through by its denominator for exact integer arithmetic. On a tie
favor the larger POS saving. The separate-request baseline instead
takes an offer when $s_i$ covers $p$ times its own full read and call.

### Parametric envelope

Each fixed policy's gain is an affine function of $p$. Solve at the
endpoints of an interval. If the two winning lines differ, solve at
their intersection. If either line remains optimal there, each line
dominates every competitor on its half by linear interpolation.
Otherwise a new winning line separates them. Recurse on each side.
There are finitely many policies. Each split discovers an exposed
line and the method terminates. This enumerates all supported score
segments, omitting equivalent choices and lines optimal only at a tie.

Shared fixed costs are classical. With $c=0$, one may require each
chosen reference to imply its donors, the [maximum-closure problem
of Picard](https://pubsonline.informs.org/doi/10.1287/mnsc.22.11.1268).
We use the [Eisner–Severance method](https://doi.org/10.1145/321978.321982)
for the envelope, also described in [this survey, `3.1](https://link.springer.com/article/10.1007/s10898-025-01512-6).
The specific result here is a two-state solution with priced read
starts for the restricted RDF frame format, together with a measured
case where independent descriptor choices miss an opportunity. This
does not establish priority for the general optimization techniques.

## Validation and limits

The [tiny oracle](test_donors.py) checks 17,496 optimization instances
on three physical frames against all eight read masks. It varies
payloads, absent or present single and paired rewards, read prices
and cache mixtures. Further tests cover gap overreads, the observed
complementary pair, overlapping rows, run breaks and every envelope
segment of a six-frame example. The oracle includes abstract reward
patterns that need not arise in a real store.

The [strict-order model](donor_runs.py) separately groups consecutive
logical POS descriptors whose initial OSP ranks advance by 256.
The constant-key subset requires two complete donors with a common
predicate/object, constant physical columns for both, and a distinct
subject lane. One variant starts a new request at 16 descriptors or
12,342 payload bytes. It either reads both first donors again or
carries one previously authenticated frame across the boundary.
These figures omit failed projection attempts, fallback requests,
other keys, CPU, concurrency and memory limits. Ideal batching permits
reordering and unlimited retention. Neither model estimates wall time.

Run [the complete replay](README.md#run-the-engines) to regenerate
the stores. To recheck the published physical and optimization evidence
offline, run the following commands from the repository root.

```sh
python3 -B bench/vldb/sp2/donor_report.py bench/results/system-sp2-v1
python3 -B -m unittest discover -s bench/vldb/sp2 -p test_donors.py
```
