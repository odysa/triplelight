# Census-based file admission for the reverse grammar

This opt-in path writes exactly the ordinary reverse format. It uses
the [existing two census passes](census.md) for a tighter logical file
ceiling, independently enforces the ceiling at every write and retains
the original [conservative vector estimate](wire.md). It is a private
construction step. A graph-equality check still follows.

```text
Before    upper N,S,P → fixed vector and image envelopes → paired writer

Bounded   SPO census ─┬→ fixed vector envelope
          POS census ─┴→ tighter image envelope
                                 ↓
          SPO → owner checks → POS → count and support checks
                            ↘      ↙
                       private file with write limit
                                 ↓
                        independent ordered replay
```

## Invocation

Run from the radical directory. Compile the census, writer and
[independent verifier](replay.md) in separate processes.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on study/fixtures/census.rs -o "$OUT/census"
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on study/ingest.rs -o "$OUT/scan"
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on study/replay.rs -o "$OUT/replay"
"$OUT/census" spo "$SPO" 65536 > "$OUT/spo.txt"
"$OUT/census" pos "$POS" > "$OUT/pos.txt"
"$OUT/scan" census-plan 65536 "$OUT/spo.txt" "$OUT/pos.txt"
"$OUT/scan" native-bounded file "$SPO" 65536 "$POS" "$NEW" \
    "$OUT/spo.txt" "$OUT/pos.txt" "$VECTOR_BYTES" "$DISK_BYTES"
"$OUT/replay" gate "$NEW" 65536 24696061952 6442450944
"$OUT/replay" spo "$NEW" 65536 24696061952 6442450944 "$SPO"
"$OUT/replay" native-pos "$NEW" 65536 24696061952 6442450944 "$POS"
```

Check every process status. Supply physical little-endian triples
[S,P,O] ordered by SPO and [P,O,S] ordered by POS. For canonical
[S,P,O] records in POS order use `census pos-spo`, `scan pair-bounded`
and `replay pos`. The two receipt paths must be separate ordinary
files with exactly the field names printed by the corresponding census.
The cap must agree on every invocation. Each reader rejects descending
keys and truncated records. Adjacent duplicates collapse. The raw counts
of the two orders may differ. Each scan must repeat its own census count.
Each pass over a pipe requires a new producer on the same immutable
snapshot and IDs. For two named FIFOs open both writers before either
completes. The consumer opens SPO then POS and drains SPO first. At most
one input can use stdin via `-`. Close all inherited writer descriptors.

Choose `VECTOR_BYTES` and `DISK_BYTES` after reserving headroom. The plan
prints `vector_ceiling` and `image_ceiling` in bytes. Construction refuses
either shortfall before opening graph feeds or creating the output.
The CLI creates a fresh, private, exclusive read/write file and calls
`sync_data` before reporting success. Require status zero and
`receipt_match=1`. On failure a private partial output can remain.
The actual per-write ceiling is the computed image bound, even if the
caller offered a larger allowance. A successful construction is not a
guarantee of reopen capacity. Apply `allow_spo`, `allow_pos` and
`allow_ops` as appropriate and require `verified=1` on comparisons.
The example replay arguments give 23 GiB for planned vectors and 6 GiB
for an SPO sweep. Every validation is separately charged. A deferred
trusted SPO comparison precludes accepting the migration.

## Count-dependent image bound

Let $b(m,e)=8\lceil m\,\mathrm{bitlength}(e)/64\rceil$, including
$b(m,0)=0$. The inputs are distinct row count N, subject count S,
predicate count P, pair count D, token count C, head count H and
largest head span L. The full ID ranges X,Y,Z are the maximum minus
minimum for subjects, predicates and objects. Let $W=\lceil C/64\rceil$
and $M=\lfloor 2C/17\rfloor$. For a nonempty graph use the following
componentwise ceilings.

| Component | Bytes |
|---|---:|
| Signature, total, thirteen column headers | 237 |
| Strictly increasing subject IDs | b(S,X−S+1) |
| Geometry if L > 1, otherwise zero | b(H,S−1) + b(H,L−1) + b(H,max(H,S)−1) |
| Two strictly increasing token offsets | b(H+1,C−H) + b(D+1,C−D) |
| Packed predicate and object values | b(D,Y) + b(D,Z) |
| Opposite label order | b(D,D−1) |
| Incidence permutation | b(C,C−1) |
| Cycle sample bitmap, ranks and predecessors | 8W + b(W,M) + b(M,C−1) |

The empty grammar costs only 237 bytes. Increasing columns remove one
unit per obligatory strict increment. Nonempty spans range from one
through L. A parent delta fits H−1 and a subtree end delta fits S−1.
A cycle of length k above 16 contributes at most ceil(k/16) marks,
at most 2k/17. Shorter cycles contribute none. These ceilings can be
loose, including the link width and actual number of sampled cycles.
The [Rust computation](../../stream/migrate/wire/budget/census.rs)
is independent of [the Python calculation](native_budget.py).
For nonempty graphs compare `inventory.wire_ceiling` with
`image_ceiling` directly. The Python preallocated verdict bundles a
different builder and replay under one admission test. Its Boolean
result is not the decision for the bounded writer.

The writer checks receipt shapes, counts and extents against the
reconstructed SPO geometry before accepting any POS labels. The catalog
refuses an excess label before emitting it, or a missing label at EOF.
It checks predicate and raw input counts before moving the object
stream. Auxiliary seam counters, giant-row counts and maximum posting
are not inputs to the disk proof. Receipt syntax includes them, and
they are not independently certified. A successful writer has the same
packed columns and sample positions as the ordinary paired writer.

The provisional O payload occupies the start of the private output.
Moving the suffix backwards into its final position never exceeds the
extent reserved for the same O column in the final image. Subsequent
appends are final payload. For defense against stale receipts and
implementation errors, the [bounded output](../../stream/migrate/wire/output.rs)
also checks the actual file position plus the proposed write length
with checked arithmetic before every write. A short write can only
reduce that advance. Every next write repeats the check, including
buffer flushes and writes after a seek. A failed attempt can leave a
short file or holes, always within that logical length. This requires
exclusive ownership and no append mode or external offset changes.
It is a byte limit on file length, not on cumulative write traffic,
allocated filesystem blocks, snapshots or retained partial outputs.
Charge all producer passes, extra position checks and the relocation
traffic reported by the original writer.

Vector admission uses the original upper envelope from declared N,S,P.
For an empty graph the three planning limits are one. The same distinct
row, subject and predicate guards remain in force. No trusted smaller
C,H,D or width is used to shrink a memory allocation bound. The two
receipt reads are separate before construction and capped at 4,096
bytes of text each. As before the vector model excludes buffering,
executable, stack, allocator slack and retention, producer processes,
page cache and OS. Apply external limits independently.

## Same counts can hide different edges

The graphs {(1,7,10), (2,7,11)} and {(1,7,11), (2,7,10)} have identical
census receipts on both orders. The first SPO and second POS together
pass dimensions and run checks. The private image contains the second
graph, since POS supplies the labels for both singleton ranges. POS
replay and a fresh SPO from the second graph both accept. Comparison
against the trusted first SPO rejects it. This is why the second SPO
pass remains essential, including when all receipt checks passed.

## A tighter outer bound without a census

For the fixed stress case $N\le1{,}253{,}567{,}798$ and
$S\le92{,}498{,}623$, use upper limits n and s. The earlier independent
maxima give $H\le435{,}710{,}805$. For any particular graph, at most
one head of length one begins per start. Every further head needs at
least one additional owner occurrence, so $H\le s+n-C$.
The four head-proportional components use at most 27, 27, 31 and 29
bits per head. Holding their width limits fixed, replace H by s, adding
32 bytes for separate word roundings. Any remaining excess is bounded
by $(114/8)(n-C)$ bytes. Set $m=C-D$. Increasing D to $n-m$ in the
worst-case 16D label payload alone releases a budget of $16(n-C)$
for that excess. All other monotone C-dependent terms may use n.

For each bit length of m the remaining expression
$16(n-m)+b(n-m+1,m)+b(n-m,n-m-1)$ is greatest at the minimum m in
its interval. Checking zero and the 31 powers of two below n gives
m = 8,388,608 and a total bound of **36,195,873,765 bytes**. This is a
paper calculation, independent of the exact census guard. The older
`wire-plan` still reports and enforces 42,375,408,557 bytes.

## Reproduction

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on --test study/ingest.rs -o "$OUT/tests"
"$OUT/tests" --test-threads=1
python3 -B study/fixtures/bounded.py "$OUT/scan" "$OUT/census" "$OUT/replay" --prior "$OLD_SCAN"
```

The [independent fixture](bounded.py) reconstructs every support set
and maximal owner range, checks the two estimators, compares every
image byte in both input formats and exercises the same-count mismatch.
The prior worker can be omitted to compare the ordinary route in the
current binary. The archived local check used the previous frozen
writer. Tests cover empty and extreme IDs, giants, long shared spans,
mixed layouts and relocation beyond one MiB. Across the ten CLI cases
both writer modes matched the reference. For a 131,103-row wide giant
the fixed ceiling was 3,039,261 bytes, the measured ceiling 1,742,893,
and the actual image 1,688,205. The 16,388-row long-span control gave
459,181, 309 and 277 bytes respectively. These are synthetic controls.
Neither predicts the eventual production image size.
