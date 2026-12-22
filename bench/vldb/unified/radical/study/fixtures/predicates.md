# A run catalog for PO labels

The original grammar stores each distinct (predicate,object) once,
then shares incidence and owner structures across the six orders.
Its PO labels are sorted and unique. The predicate column contains
runs. This opt-in variant stores the run boundaries as searchable
offsets into the same object column. It is ordinary run encoding with
a sparse predecessor accelerator. The question is how far it can
change the grammar's cost and where the extra predecessor work hurts.

```text
Former    terminal ID ─→ packed P[ID], packed O[ID]
          OP rank     ─→ packed PO permutation ─→ same ID

Catalog   P range     ─→ distinct keys ─→ start and end in O
          terminal ID ─→ page hint ──┬→ one key, O[ID]
                                    └→ local cut search → one key, O[ID]
          OP rank     ─→ unchanged permutation and terminal ID
```

## Physical representation

The [selector and estimator](../../predicates/mod.rs) accept four
modes. Flat is the original image. Cuts forces the run directory.
Sampled additionally stores one hint per block. Guarded selects
Sampled when it strictly reduces the serialized size, except that
when all predicates are distinct it considers Cuts instead. Other
cases retain Flat, including zero labels and one distinct predicate.
There is no latency model or workload-specific calibration.

Number the D sorted PO labels starting at zero. Let K be the P
strictly increasing predicate keys. Let T contain the P increasing
run starts and a final sentinel D. Every run is nonempty. T starts
at zero, even for the empty input. Key Kᵣ and start Tᵣ are encoded
as Kᵣ−r and Tᵣ−r. These columns are nondecreasing, and their packed
extents decrease by P−1 and P respectively. Predicate lookup takes
a lower bound in K followed by two direct cut reads or one insertion
cut if absent. An exact label lookup then searches only within this
run of O. No increment past the largest RDF ID is needed.

Each sampled block of 512 labels stores 2q+z, where q is the ordinal
of the first label's predicate. The flag z is one exactly if the next
cut is strictly inside the block, clipping the last block at D.
At most min(P−1,ceil(D/512)) blocks are mixed for nonempty input.
A homogeneous block needs one code and one key access. Otherwise
the next block's ordinal is an inclusive upper bound, or use P−1
at the end. The predecessor search inspects at most 512 candidate
cuts because each new run consumes at least one slot. Without hints
the search can inspect O(log P) cuts anywhere in the catalog.
When D=P the ordinal is the label ID. In particular the sample
directory can be useless.

**Correctness.** The column reconstructed at label j equals
K[max{r | Tᵣ≤j}]. Existence and uniqueness follow from the two
sentinels and strict starts. Each block's search includes this
ordinal by monotonicity of T. Conversely equal reconstructed
predicate and unchanged O yield exactly the former pair in every
position. All postings, rectangle memberships and OP ranks are
unchanged. Thus the previous order, positive-path and multiplicity
proofs apply to the same graph. Startup costs and logical bytes can
change. In particular, reconstructing P on each OP query now pays
the predecessor cost.

**Wire.** Byte three, numbered from zero, is A for the old column,
B for two payload columns K,T or C for K,T plus one navigation
column of samples. All use the existing 17-byte header and packed
little-endian words. [Opening](../../predicates/catalog.rs)
rejects noncanonical offsets, nonmonotone offsets, restoration
overflow, an invalid first cut, a missing sentinel, inconsistent
lengths, malformed page codes and any incorrect bit of the accelerator.
The usual separate PO and OP order checks and incidence validation
still follow. An otherwise valid image encoding a different graph
requires comparison with the external source.

## Exact price

Write b(x,r)=8 ceil(x bit_length(r)/64) for a packed body and
h=17. Y denotes max K−min K, or zero for empty input.

| Alternative | Bytes including all headers |
|---|---|
| Flat | h + b(D,Y) |
| Cuts | 2h + b(P,Y−max(P−1,0)) + b(P+1,D−P) |
| Sampled | Cuts + h + b(ceil(D/512),max(2P−1,0)) |

The guarded mode never grows this component. The samples deliberately
use an upper bound even when some codes never occur. Building from
existing run starts costs O(P+ceil(D/512)) arithmetic and output
storage. The in-memory constructor still creates the original D raw
P values to sort its OP permutation, scanning them linearly to extract
starts. This arm makes no in-memory builder peak reduction claim.

For at most N=1,253,567,798 triples and Q=8,604 predicates, substitute
Q for P in the key and page widths, 64 bits per key and bit_length(N)
bits per cut, with D≤N. This gives 68,832 key bytes, 33,352 cut bytes,
4,590,704 sample bytes and 51 framing bytes, at most 4,692,939 bytes.
The original worst-case P component alone was 8N+17. A tighter
admission envelope does not establish the actual P width.

## Reproduce

The diagnostic builds and reopens the actual representation. See
[complete observations](../../results/catalog/README.md) for the
synthetic workloads and limitations. Run in the radical directory.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
  --cfg 'feature="footprint"' study/catalog.rs -o "$OUT/catalog"
"$OUT/catalog" periodic | cmp - results/catalog/periodic.tsv
"$OUT/catalog" spread | cmp - results/catalog/spread.tsv
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
  --cfg 'feature="footprint"' --cfg 'feature="clock-profile"' \
  --test study/paired.rs -o "$OUT/test"
"$OUT/test" --test-threads=1
```

[Bounded migration, external costs and verification](catalog_wire.md)
