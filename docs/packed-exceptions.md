# Checked subject intervals with up to eight exceptional gaps

`TL_PACKED_CERTIFICATE=patches` is an additional experimental reader.
The [frozen protocol](packed-exception-protocol.md) fixed the gap
rule, admission bound and held-out panels before the additional graphs
were built. The [earlier one-bit control](packed-verified-ranks.md)
remains available as `ends`. Both are disabled by default.

On SP², replaying common runs of successive IDs reduced aggregate
requested bytes on a paired diagnostic. **The gap rule transferred to
none of the three additional graphs.** The held-out result matters for
admission. An allocation can cost memory and extra instructions even
when all requests ultimately take the original read path.

## Architecture

One-bit replay only recognizes a full interval implied by both fences
and the checked order. Other complete ranks remain in the physical scan.

```mermaid
flowchart LR
    A[Verified shared reference] --> B{Tight adjacent fences}
    B -->|Yes| C[Publish bit]
    B -->|No| R[Read rank again next time]
    C --> E[Trim fully checked ends]
```

The new policy also tests the already verified subject sequence when
the first proof fails. The table is shared within one immutable index
and one packed-cache lifetime.

```mermaid
flowchart LR
    A[Validated shared rank and successful consumer] --> B{Tight fences}
    B -->|Yes| C[Publish bit]
    B -->|No| D{At most eight bounded jumps}
    D -->|No| R[Preserve ordinary reader]
    D -->|Yes| T{Free slot in bounded probe}
    T -->|No| R
    T -->|Yes| P[Publish immutable exceptions]
    P --> E[Trim verified ends]
    C --> E
    E --> G[Directory end plus gap positions]
    G --> M[Stream ordered masks or repack]
    R --> M
```

## Encoding and verification

For a strictly increasing subject sequence $s_0,\ldots,s_{255}$,
write $e_i=s_i-s_{i-1}-1$ for $i>0$. Each positive exception needs a
one-byte position and a two-byte value. The position zero terminates a
short list. More than eight exceptions or an excess above 65,535
declines the record. With the existing final fence $b=s_{255}$, the
reconstruction is exact.

$$s_j=b-255-\sum_{i=1}^{255}e_i+j+\sum_{i=1}^{j}e_i.$$

The bitmap path enumerates contiguous spans between jumps. At most
one partial 64-bit word is pending. Masks sharing a word are ORed
before the next word is delivered. Hence no bit is lost or repeated,
and consumer failure stops the fold. The sparse posting sink asks for
individual positions from the same formula. A partial or wrong-prefix
scan cannot use a whole-rank proof. Normal checksum, row-order,
prefix, last-key and callback checks still precede publication.

This technique uses established ideas in patched differential coding.
[Lemire and Boytsov, section 2.8](https://r-libre.teluq.ca/193/1/1209.2137v6.pdf#page=8)
survey PFOR and PForDelta. Their [FastPFOR description](https://onlinelibrary.wiley.com/doi/full/10.1002/spe.2203)
also uses byte positions for exceptions. Here the unit step, existing
end fence, post-validation scope and direct mask delivery define a
particular use in the shared POS reader. The [placement result](packed-placement-oracle.md)
gives a separate exact offline byte bound for choosing among these
proofs under a slot budget.

The table has 256 immutable `OnceLock` entries. The starting slot uses
the high byte of a multiplicative rank hash. The first available entry
among eight consecutive slots wins. An unsuccessful lookup always
permits the ordinary checked path. Publication races can duplicate work.
The reader pins the current generation across trimming and delivery,
allowing no replacement while a proof is in use. An epoch change drops
the table after the final pin is released.

In the measured Darwin build each entry including synchronization and
alignment uses 40 bytes. The table costs 10,328 charged bytes including
its container and accounting allowance, plus the one-bit bitmap.
The total remains within one eighth of the packed pool and 1 MiB.
Insufficient capacity can leave bitmap-only or ordinary operation.
These figures measure charges against an existing allocation budget.
They exclude allocator effects and cannot be interpreted as changes
in resident set size.

## Evidence

The [archive](../bench/results/packed-exception-ranks-darwin/manifest.json)
has complete compressed diagnostic and worker records, store identities,
input hashes, source pins, test receipts and the initial failed
free-space preflight. The rerun used a lower local space threshold.
No graph rows, native IDs, private paths or SP² query text are included.
These are shared Darwin runs with uncontrolled OS page residency.
Clocks are retained for inspection. They cannot support timing,
cold-storage or throughput claims.

The native panel checked 78,920 ordered streaming, count and cursor
requests against independent SPO. Every A and AS logical POS row
also matched. All 77,280 HTTP and 77,280 embedded Rust ID requests
matched exact typed intersections. A separate serial pass verified
19,320 HTTP traces across all index and dictionary slots. No paired
comparison had an unexplained demand or unrelated read change.

### Coverage

A uses four independent adaptive V6 indexes. AS permits shared POS
with a 64-byte call charge. AS0 removes the charge. Graphs in the
last six rows were held out only from this operator decision.
TripleLight has other experiments on these inputs.

| Graph and layout | Triples | Store bytes | References | Complete single-key ranks | Dense | Additional gap records | Fewest gaps outside dense |
|---|---:|---:|---:|---:|---:|---:|---:|
| SP² AS | 1,000,206 | 17,716,215 | 1,232 | 861 | 733 | 128 | 1 |
| cit-HepTh AS | 352,807 | 2,641,014 | 1,246 | 81 | 0 | 0 | 181 |
| cit-HepTh AS0 | 352,807 | 2,572,001 | 1,379 | 81 | 0 | 0 | 181 |
| Gene Ontology AS | 71,496 | 994,279 | 0 | 0 | 0 | 0 | — |
| Gene Ontology AS0 | 71,496 | 978,309 | 28 | 1 | 0 | 0 | 182 |
| YAGO compact AS | 299,694 | 8,052,742 | 0 | 0 | 0 | 0 | — |
| YAGO compact AS0 | 299,694 | 7,991,701 | 114 | 31 | 0 | 0 | 16 |

A occupies 17,788,846 bytes on SP², 3,266,634 on citations, 994,279
on Gene Ontology and 8,052,742 on compact. The read policy does not
alter stored bytes. Citation sharing saves substantial space, yet no
complete citation reference fits the fixed exception cap. Every
reference there uses only one OSP donor.

### Exact prefixes

SP² includes all 3,808 prefixes touching a reference. Its extra
table admitted 128 records and reused 80 on the second pass. Forty-eight
stayed behind full inline ranks. Across 3,808 prefix probes only 12
saved calls or bytes, with the others unchanged relative to one-bit
replay. Costs below cover the whole pass. First and repeat mean fresh
and repeated application state in one process.

| SP² reader | First calls | First bytes | Repeat calls | Repeat bytes |
|---|---:|---:|---:|---:|
| AS decoded cursor | 2,509 | 237,669 | 0 | 0 |
| AS grouped and clipped | 865 | 183,500 | 100 | 84,382 |
| Plus one-bit ranks | 865 | 183,500 | 39 | 22,878 |
| Plus gap records | 865 | 183,500 | 21 | 10,164 |

The development fixture motivated the gap rule. Each additional cell
instead used 23 preselected keys. Its 23 repeated requests had identical
read counts and bytes across the three shared policies. In particular,
cit-HepTh AS still used 87 requests and 17,484 bytes for a warm pass.
The forced native count path measures the tested operator. Other plans
may answer a simple prefix count directly from endpoint positions.

### Paired counts

In every cell, 23 keys give 276 unordered pairs including repetitions.
SP² retains 202 empty answers, citations zero, Gene Ontology 243 and
compact 233. Each table entry gives calls and bytes over one serial
diagnostic pass. The two retained controls include grouped reads and
clipped endpoints. The table preserves the decoded and independent
controls even where they win.

| Cell | A cursor | AS or AS0 cursor | Shared retained | With bits | With bits and exceptions |
|---|---:|---:|---:|---:|---:|
| SP² AS | 913 / 75,745 | 1,783 / 154,135 | 1,420 / 205,466 | 1,063 / 176,242 | 1,018 / 151,483 |
| cit-HepTh AS | 128 / 64,680 | 229 / 66,895 | 316 / 84,826 | 316 / 84,826 | 316 / 84,826 |
| cit-HepTh AS0 | 128 / 64,680 | 237 / 67,075 | 324 / 85,006 | 324 / 85,006 | 324 / 85,006 |
| Gene Ontology AS | 48 / 40,454 | 48 / 40,454 | 48 / 40,454 | 48 / 40,454 | 48 / 40,454 |
| Gene Ontology AS0 | 48 / 40,454 | 61 / 49,098 | 61 / 49,098 | 61 / 49,098 | 61 / 49,098 |
| YAGO compact AS | 116 / 159,854 | 116 / 159,854 | 129 / 179,222 | 129 / 179,222 | 129 / 179,222 |
| YAGO compact AS0 | 116 / 159,854 | 151 / 177,076 | 181 / 213,142 | 181 / 213,142 | 181 / 213,142 |

With retained SP² postings, the additional table improved calls and
bytes on 30 pairs and tied on 246 relative to bits alone. Compared
with AS cursor, the aggregate saved 765 calls and 2,652 bytes, while
45 queries used more bytes and 24 made more calls. A retained used
706 calls and 125,096 bytes. A cursor used still fewer bytes.

Streaming SP² without complete posting retention benefited on 210
pairs relative to bits alone, dropping from 1,830 calls and 656,870
bytes to 1,416 calls and 364,448 bytes. Against the AS cursor it still
used 210,313 more bytes. All six additional panels tied between
patches and bits for every individual stream and retained comparison.
The citation runs actually charged the extra table. The ontology
pair planner did not activate it. Neither observation establishes a
speedup. The experiment exposes a narrow benefit and a generalization
failure.

## Reproduction

Python 3.10 or later can verify the archive without a graph or network.
Provide a fresh details directory for all signed per-request changes,
raw totals and the exact placement curve.

```sh
study=bench/vldb/packed_study
python3 -B "$study/patch_archive.py" check bench/results/packed-exception-ranks-darwin \
  --details "$details"
python3 -B -m unittest discover -s "$study"
cargo test --locked -p triplelight-storage --lib -- certified:: certificates::tests --nocapture
```

For new measurements use the manifest's ingestion and reader revisions
and the [worker build instructions](packed-donor-runs.md#reproduction).
The public inputs use the pinned
[citation and ontology projections](https://github.com/odysa/triplelight/blob/5a11acbd898072132d5ee0f8239a651b5ff9ea0f/bench/vldb/unified/graphs.py)
and the [compact YAGO 4.5.0.2 subset](https://github.com/odysa/triplelight/blob/9cff142c461ad96ac59304e7de62fbb740387dda/bench/vldb/yago/README.md).
The SP² directory must hold the existing A and AS stores.

```sh
python3 -B "$study/patch_graphs.py" "$ingestion" "$citations" "$ontology" "$compact" "$holdouts"
for mode in prefixes pairs
do
  python3 -B "$study/patch_panels.py" "$mode" "$candidate" "$sp2" "$holdouts" "$captures/$mode"
  python3 -B "$study/check_patch.py" "$mode" "$captures/$mode" "$details/$mode"
done
```

`patch_archive.py package` combines the reviewed build, earlier chain
capsule, new holdout builds, worker captures and check receipts. It
requires a common boot, substitutes a pseudonym and verifies the
entire archive. The protocol pin identifies capture code. The audit
pin includes the later placement oracle.
