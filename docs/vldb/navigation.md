# How much can a small directory answer?

The [systems paper](paper.md) asks whether one copy of an edge can
support both traversal directions. A directory that answers some
reverse lists without touching any other data effectively replicates
information about those edges. Even a small payload read changes
the space tradeoff. The following bounds separate those cases.
They apply to families of graphs. They give no bytes-per-triple
prediction for one named graph.

## Model

Fix a public dictionary, one predicate and $m$ objects. Give object
$j$ exactly $a_j$ distinct subjects from $u$ possible subjects. The
reverse query returns the complete sorted list. There are
$C_j=\binom{u}{a_j}$ possible answers. Different columns can choose
independently, so the family has $V=\prod_j C_j$ graphs. Unused
subject IDs are allowed. We even reveal all the degrees for free.
Any fixed-width lossless graph representation needs at least
$\lceil\log_2 V\rceil$ bits. Both the degrees and the dictionary
would ordinarily cost storage.

A deterministic decoder starts each query with a state from a set
of size $D$. Its state includes **everything learned about this graph
without paying for a payload read**. If those states have fixed-width
descriptions of $r$ bits then $D\le 2^r$. Include offsets, remappings,
chosen layouts, caches, variable lengths and data-dependent side
information when available to the decoder. The decoder can adapt
its probe addresses to previous results. Count every returned bit,
including bits read speculatively. Reading a word returns all its
bits. The decoder may spend unlimited computation. It must always
be correct, even on slower queries.

Cold random queries with a fresh state are one interpretation.
A snapshot of a warm directory is another if every query starts
from that snapshot. A stream with evolving free answers needs its
own state accounting. A test of one candidate edge, a count with
known degrees and a partially consumed list are different problems.

## No payload reads

Let $w_j$ be public nonnegative query weights summing to one. Require
at least mass $q$ of complete reverse queries to finish without a
payload read on **every** graph. Let $w(S)=\sum_{j\in S}w_j$.

**Proposition 1.** The minimum number of directory states is

$$
D_0=\min_{S:\,w(S)\ge q} \prod_{j\in S} C_j .
$$

**Proof.** For a fixed state, the decision to take the first probe
can depend only on the query and that state. The set $S$ of queries
taking no probe is therefore common to all graphs in the state.
Every such answer is fixed. At most $V/\prod_{j\in S}C_j$ graphs
can share the state. Covering the family requires $D\ge D_0$. For
equality, take one minimizing subset, number each list among its
possible answers and combine those ranks as digits in mixed radix.
Keep a graph encoding for the remaining queries. It may be a complete
independent forward store. The equality concerns the directory size
alone. $\square$

In particular, if every list must be free, this directory can
reconstruct the entire graph. A separately self-sufficient payload
and a directory that answers every reverse query each require at
least $\lceil\log_2 V\rceil$ fixed-width bits. This reasoning would
double-charge a shared representation in which reverse queries can
probe the payload.

A permutation gives a related example outside the independent-column
family. Suppose $u=m$, every subject occurs once and each object has
one subject. Determining $k$ reverse entries leaves at most $(m-k)!$
of $m!$ permutations for a state. Thus $D\ge m!/(m-k)!$, attained by
numbering the assignments on a fixed set of $k$ objects. The same
argument allows the free set to depend on the state.

## A positive probe budget

Suppose a directory explicitly promises a set $S$ of mass at least
$q$ and each promised query $j$ must finish within $b_j$ payload
bits on every graph in the state. A binary decision tree has at most
$2^{b_j}$ distinct terminal answers by that depth. Multiplying the
per-column limits bounds the number of compatible graphs, giving

$$
r\ge \min_{S:\,w(S)\ge q}
\sum_{j\in S}\max(0,\log_2 C_j-b_j).
$$

With $C_j$ powers of two, ranks in fixed-width fields and copies of
their high bits attain the bound. Read the remaining bits of each
promised field. For general $C_j$, rounding each field up costs less
than one additional bit per selected column. This construction
optimizes directory bits, with no locality guarantee.

**Why a promise matters.** Use twelve objects, three possible subjects
and one edge per object. Require any four fast lists on every graph,
one payload bit apiece. A promised subset needs at least
$4(\log_2 3-1)>2$ directory bits. Instead identify the most frequent
subject with two bits. Each object has a three-bit column with one
set bit at the position of its actual neighbor. Probe the position
of the global mode in the requested column. A one answers immediately.
A zero permits a
slower search. At least four columns hit even when the directory
cannot identify them in advance. A layout chosen jointly with the
directory could also store one equality bit and one residual bit
per column. The fixed one-hot version keeps the payload independent
of the directory.

## Adaptive hits

Consider equal $C_j=C>2^b$, a common $b\ge 1$ and an integer
$t\in[1,m]$. Require any $t$ columns to finish in at most $b$ bits
on every graph. The fast columns may depend on probe outcomes.
Put $B=2^b$ and $d=\lceil C/(B-1)\rceil$.

**Proposition 2.** The number of states satisfies
$D\ge\min(t+1,d)$. The minimum equals $d$ whenever
$d-1\le t\le\lceil m/d\rceil$.

**Proof.** Within a nonempty state call a column forced if it
finishes fast on every compatible graph. There are at most $B$
possible answers there. Otherwise some probe path continues past
depth $b$. At least one of the $B$ length-$b$ strings is then
unavailable to fast leaves. This flexible column has at most $B-1$
distinct fast answers in the state. Early leaves occupy all their
length-$b$ extensions.

Suppose $D\le t$ and $D<d$. Start with every state and no assigned
columns. While some remaining state has a forced unassigned column,
give that column a symbol outside its possible answers and discard
the state. This is possible because $C>B$. Earlier assignments still
exclude discarded states. If no states remain, any completion is
already impossible. Otherwise fewer than $D$ columns are assigned.
Each unassigned column is flexible in all remaining states. At most
$D(B-1)<C$ symbols could make it fast in any of them. Choose an
outside symbol for each column independently. The resulting graph
can be fast on fewer than $D\le t$ columns in every surviving state,
a contradiction.

For the upper bound split $C$ answer ranks into $d$ bins of at most
$B-1$ ranks. Each payload column has $d$ fields of $b$ bits. Exactly
one field is nonzero and encodes the one-based rank inside its bin.
Store the index of a most frequent bin as the state. Probe that field
first on every query. Nonzero fields answer immediately. Otherwise
scan the other fields to recover the unique rank. At least
$\lceil m/d\rceil$ columns are fast and the fixed payload is
self-sufficient. In the stated range the lower bound is $d$.
$\square$

The twelve-column example therefore needs exactly three states.
Directory size can remain constant as $m$ grows at fixed alphabet
and fixed target fraction $1/d$. The payload in this proof costs
$mdb$ bits versus $m\log_2 C$ information bits. Its unused fields
can be expensive. This is a separation between access guarantees,
with **no optimality claim for total space**. The bound can be weak
outside its equality range, in particular for large $t$. At $t=m$
all columns are forced and the promised-set bound applies.

The [directory rate](directory-rate.md) extends this result to all
target fractions. Its construction can choose an encoding jointly
with the directory. The fixed, self-sufficient field array above
remains a useful stricter control.

## Relation to prior work and measurement

[Golynski](https://epubs.siam.org/doi/10.1137/1.9781611973068.69)
studies succinct representations with cell probes, including
permutation inversion. The recent
[query-with-sketch model](https://doi.org/10.4230/LIPIcs.CCC.2026.41)
treats systematic structures with a redundant sketch and queries
on the input. The modal-bin construction is a repetition code over
bins under the usual
[Hamming covering formulation](https://users.renyi.hu/~furedi/PUBS3/furedi_179_axenovich_cover_codes.pdf).
The elementary lower bound here allows both forced and flexible
coordinates of the decoder within one state. It does not resolve
general succinct time-space tradeoffs. No priority claim is needed.

For a prototype, record the actual information available before a
read, list degrees, query weights, selected bin or materialization,
first and subsequent probes and total storage including zeros.
Byte counters on a Rust reader need an explicit conversion before
they can model these hypothetical bit probes. A cache miss, an
inspected byte and a CRJ event have different units. The family
allows every choice of neighbors. Correlated RDF data may compress
far better.

Run `python3 -B -m docs.vldb.navigation` from the repository root.
The [audit](navigation.py) checks all 96 graphs for a weighted
three-column instance of Proposition 1. With $C=3,m=4,b=1,t=2$
it enumerates all 1,296 maximal per-state support profiles, including
every choice of forced coordinates, and all pairs of the resulting
648 distinct regions. No pair covers all 81 graphs. Three modal
states do. It also verifies the fixed-field decoder on every symbol
and checks column histograms weighted by their multinomial counts
for the 531,441 twelve-column graphs and all 16,777,216 graphs with
$C=8,m=8,b=2$. The respective minimum hit counts are four and three.
