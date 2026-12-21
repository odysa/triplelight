# One vector for two discovery widths

The [seed study](role-seed.md) predicts that splitting one wide
hash map into two narrower tables can reduce occupied space
while raising their combined usable capacity. Here we register
a different organization for small tables, including the price
of moving records. The [forecast](../../bench/results/role-prefix-panels/vector.json)
precedes worker trials of these methods. Two runs of the
[independent model](role_vector.rs) gave identical output.
No physical timing or hardware allocation claim follows.

```mermaid
flowchart LR
    subgraph before["Two independently growing tables"]
        W[Initial exceptions] --> M[Three-word map]
        C[Canonical keys] --> S[One-word set]
    end
    subgraph after["One allocation until a size limit"]
        A[Ascending keys from the left] --> V[Shared vector]
        B[Ascending triples from the right] --> V
        V -->|Beyond cutoff| H[One hash table]
    end
```

Use the order, eligibility and direct credits of G12 Meeting.
The separate explicit and epoch treatments inherit the logical
record price of `minlate` and `epochlate` respectively. They
share the same discovery state. Count no map slot for the
live seed until its first positive class return. Keep empty
classes charged as in the late policy. Expiration and release
follow the [same schedule](role-support.md). Positive arrivals
update the direct table before discovery. A charged discovery
slot persists until its cursor closes.

## Forecast

Let $n$ count positive live discovery keys in one cursor,
$e$ those first arriving with a different literal or opposite
owner. Once assigned, this distinction stays fixed even if the
stored minimum improves. Canonical keys use one word and
initial exceptions three, for $t=n+2e$. A word holds eight bytes.
Both regions are ascending in memory. A new key displaces the
larger canonical keys or the smaller exception triples, respectively.

Let $C(n)$ be the observed usable capacity of one append-only
hash table specified in the [seed model](role-seed.md). Start
with zero slots. When $t$ no longer fits, set capacity in words to

$$
             \min(2^{\lceil\log_2 t\rceil}, 3C(n)).
$$

Allocate the new vector, copy the occupied entries and shift
only the necessary elements for the insertion. Count the first
allocation as one growth with zero copied words. On entry 9 or
65, depending on treatment, convert the old entries directly to
one hash table at $C(n)$ before inserting that entry. Count
$n-1$ transfers. Use one word per slot for Raw and joint
classes, three for the other cases. The unbounded arm keeps
the vector throughout.

Since $t\le3n\le3C(n)$, the new vector always fits. Its
capacity and occupied bytes are each bounded by their
single-wide counterparts at every cut. This holds between
allocations by monotonicity and after conversion by the width
choice. Adding identical direct tables preserves the comparison.
It does not prove a bound against a one-word hash set. At growth
or conversion, the old vector and full new allocation coexist.
Charge both with the current direct table. The resulting peak
is at most twice the wide bound under the same model. Subsequent
internal rehashing, allocator overhead, map control bytes and
memory outside these tables are outside the estimate.

Each copied predecessor has capacity strictly below final
vector demand $T$ before conversion or termination. Capacities
belong to two geometric sequences, powers of two and the values
$3C(i)$. Each sequence at least doubles at every distinct
increase, so its terms below $T$ sum to less than $2T$.
All growth copies therefore use fewer than $4T\le12n$ words
for $n>0$. For $q$ entries ever inserted into the vector, shifts
cost at most $3q(q-1)/2$ words. With cutoff $b$ this is at most
$3(b-1)n/2$. The unbounded representation can require quadratic
movement on increasing exceptional keys. This is a bound for
the given arrivals, independent of lookup cost.

## Replay

```sh
python3 -B -m docs.vldb.role_vector
python3 -B -m unittest docs.vldb.test_role_vector
python3 -B -m docs.vldb.role_vector "$SNAPSHOTS" | cmp - bench/results/role-prefix-panels/vector.json
```

The [driver](role_vector.py) reads the original registered
rows. It charges steady and simultaneous table bytes after
each event, including all active columns. It computes sorted
insertion shifts after the fact via rank queries. The
[checks](role_vector_checks.rs) compare those counts to explicit
pairs, and compare capacity transitions to a second calculation
on all binary histories of length thirteen. The old direct
capacity envelope is retained. An ideal capacity uses the
append-only curve at the largest cardinality seen in each map.
A deletion can change usable capacity. Only the range from
`low` to `high` is required for those fields.

Decode each graph entry with `role_vector.decode`. For each
projection it returns the traversal counters, movement by cutoff
and capacities by cutoff and direct-credit policy. Marks and
Stream differ in other records but deliver the same entries.
The `panels` grid has 156 cases per arm. `stress` adds 48 at
width 128 and `aliases` adds 48 [small controls](role-seed-alias.md).
All use the same two policy choices and three cutoffs.

| Cutoff | Allocations | Words copied | Words shifted | Conversions | Keys moved | Lower steady | Higher transient |
|---|---:|---:|---:|---:|---:|---:|---:|
| 8 | 8,673 | 17,588 | 10,154 | 1,211 | 9,688 | 132 | 16 |
| 64 | 11,700 | 87,377 | 483,172 | 781 | 49,984 | 151 | 14 |
| None | 15,034 | 1,935,560 | 794,898,715 | 0 | 0 | 156 | 8 |

These are predictions on 156 ordinary cases per direct policy.
The last two columns compare ideal total capacity to that of
G12 Late in steady state. The predictions agree across the two
choices of direct table on these summaries. This does not imply
that the choices have equal absolute prices. Keep all caps,
incomplete calls and exceptional outcomes when testing them.

## Physical checks

The [independent reader](role_vector_native.py) uses the forecast
at `c40815b7`, before the worker at `0873e34e`, and the same
[common controls](role-worker.md) as G12. Use `G10` for the
verified support archive. Point `G12` and `G13` at live campaign
directories or add `--late-manifest SHA256` and `--manifest SHA256`
for their respective compressed index files. The `--late` and
`--stress` arguments are optional. A complete paired comparison
checks both release workers against G10 before comparing each
vector with Late. Compare the transient price with the **steady**
capacity of Late. Neither figure estimates total process memory.

```sh
python3 -B -m docs.vldb.role_vector_native "$G13" "$G10" --late "$G12" \
    --stress "$VECTOR_THRESHOLDS" "$VECTOR_INPUTS"
python3 -B -m docs.vldb.role_vector_alias
python3 -B -m unittest docs.vldb.test_role_vector_native
python3 -B -m docs.vldb.role_vector_alias --collect "$G13/launch" /tmp/new-vector.json.gz
```

```mermaid
flowchart LR
  subgraph before["G12"]
    A[Late admission] --> D[Record peaks]
    B[Two earlier profilers] --> E[Traversal and support]
  end
  subgraph after["G13"]
    D --> F[Compare capped requests]
    E --> F
    C[Sealed movement and capacity forecasts] --> F
    G[Physical releases] --> F
  end
```

The four width-128 pressure panels contain 288 successes at the
predicted record cap and 288 refusals one record below. All
successful movement and capacity forecasts matched. At a refusal
the reader checks the cap, directional work bounds, error and
absence of an answer. Full-run charges are inapplicable there.

The [small trials](../../bench/results/role-prefix-panels/vector-alias-results.json.gz)
preserve eight builds and all 576 attempts using the four original
[alias fixtures](role-seed-alias.md). The [checker](role_vector_alias.py)
compares against each corresponding Late attempt. All 288 successes
and 288 refusals match its search counts, including the 72 dead
starts refused before opening the reverse cursor. There were 60
predicted positive returns through a distinct term in the same
role among the successes. These repeated controls should not be
interpreted as independent samples of such returns.

Each cursor on the small graphs acquires at most one positive key.
Consequently every initialized Late hash table has three usable
slots. Subtract 24 occupied and 72 capacity bytes per discovered
key to recover the direct maps. Add eight bytes for each canonical
key or 24 occupied and 32 allocated for each exception. Each new
key makes one allocation and moves no old words. This additional
check holds even for the partial states at refusal. Aggregate
event counts by direction do not identify the ordered events.
