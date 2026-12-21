# Which component moved the YAGO total?

The [component receipt](../../bench/results/unified-hybrid/component-check.json)
checks byte counts from the files behind three separate experiments.
It links an index through construction, use with a different
dictionary encoding and reconstruction under a smaller working set.
It supplies neither a production database image nor a timing
comparison. All observations below are development evidence from
a shared Darwin arm64 host.

```mermaid
flowchart LR
  subgraph before["Native snapshot"]
    U[Coded SPO] --> A[Four ordered files]
    O[Ordinary dictionary and manifest] --> N[Native total]
    A --> N
  end
  subgraph after["Experimental components"]
    U --> G2[G2 six-order relation]
    G2 --> I[Index digest]
    D[Packed dictionary and manifest] --> G4[G4 query worker]
    I --> G4
    U --> G7[G7 exact grouping variants]
    G7 --> J[Compare rebuilt digest]
    I --> J
  end
```

## Hold the graph and IDs fixed

Use the compact and expanded [YAGO](https://doi.org/10.1145/3626772.3657876)
IRI projections. Each comparison holds the graph and dictionary
codes fixed **within** a projection. The [checker](role_components.py)
requires equal N-Triples digests and the same recorded SPO dump hash
for both encodings, verified against the original integer file.
The packed directory contains just two files. Check the dictionary's
digest and byte count against its receipt, then check the dictionary
and manifest digests against both query campaigns. For the native
directory count each file once and reject unclassified files. For
an experimental total add one relation image, one dictionary and
one manifest, even when several read-only launches use those files.

### G2 · Ordered images

At `ac81ab53`, mirror the build order. Compare the two serialized
images of each listed design and projection by length and SHA-256.
Require the build, correctness pass and timed pass to agree on
the breakdown into payload, navigation, framing and replicas.
The [compressed reader](https://github.com/odysa/triplelight/blob/25713c313c421dc709da0d4cd40041a4547f4b97/bench/vldb/unified/hybrid/README.md)
uses a common succinct relation D, optional alphabet gap cuts
and one joint map or two role maps. A role image includes its
maps. All counts below are logical file lengths in bytes, including
the 170-byte manifest.

| Component choice | Compact, 299,694 triples | Expanded, 1,001,790 triples |
|---|---:|---:|
| Native store | 9,270,738 | 26,520,489 |
| D, original terms | 5,947,507 | 18,264,799 |
| D with cuts, original terms | 5,171,867 | 13,786,943 |
| Joint classes, original terms | 6,273,203 | 18,090,975 |
| Joint classes and cuts, original terms | 5,072,667 | 13,171,231 |
| Separate roles, original terms | 5,887,467 | 17,619,951 |
| Separate roles and cuts, original terms | 5,035,155 | 13,030,287 |
| Separate roles and cuts, packed terms | 3,686,851 | 11,682,048 |

The role step from D with cuts saves 136,712 compact and 756,656
expanded. The later dictionary replacement saves 1,348,304 and
1,348,239. Joint classes without cuts even **increase** the compact
total relative to D. These differences depend on the order of the
changes.

* Compact has a 954,032-byte index and a 2,732,649-byte packed
  dictionary. Its combined 12.3021 bytes per triple miss a
  twelve-byte budget by 90,523 bytes, despite a 60.23% saving.
* Expanded has a 2,599,320-byte index and a 9,082,558-byte packed
  dictionary. Its 11.6612 bytes per triple leave 339,432 bytes
  under that budget, a 55.95% saving over native.

For comparison with these physical components the native total
uses the actual four ordered files, dictionary and manifest.
A test harness wrapper around those files, logs, binaries,
original input, temporary construction state, heap capacity
and query-local masks are outside the file totals. An attached
worker uses the experimental image directly. Adding its length
to two term-file lengths does not establish a reopenable native
deployment, a speedup or a billion-triple result.

### G4 · Did those components run together?

The packed runs used the `1b206cca` reader binary with bounded
alias-gap repair. On 21 December 2026 UTC the packed-input
checks began at 16:07:47 compact and 16:09:55 expanded. Require
the binary, relation digests, term files and startup component
sizes to match the corresponding components above. Use the
registered query bytes and expected typed counts and hashes.
The verifier checks the request number, label and complete
answer against those registrations. It does not rederive the
expected answers or check the original response bodies.

Each panel uses the same three images, D with cuts,
separate roles with cuts and joint classes with cuts. Each
runs IDs, owned terms, HTTP and a separate diagnostic ID pass
at 128 MiB. The two panels have different operations and can
overlap. Treat them as separate populations.

| Graph and panel | Texts | Launches | Exact reference matches | Memory refusals |
|---|---:|---:|---:|---:|
| Compact primary | 38 | 12 | 444 | 12 |
| Expanded primary | 38 | 12 | 444 | 12 |
| Compact extended | 192 | 12 | 2,292 | 12 |
| Expanded extended | 118 | 12 | 1,416 | 0 |

All 36 refusals concerned `typed-targets`. The primary separate-role
subtotal on either projection is 148 complete and four refused.
This audit covers the packed G4 runs only. Earlier readers had
timeouts and unavailable requests. In particular, the G2 build
and physical order checks above give no evidence of full-query
completion under G2. The separate G2 and G3 query failures stay
outside these denominators.

### G7 · Does removing rows early change either class map?

**Lemma.** Partition subjects by their complete tagged original
neighbors. Keep the least ID per class. Equality of object
signatures restricted to these subjects is equivalent to equality
on the original relation.

*Proof.* Full equality implies restricted equality. For the other
direction fix objects $u,v$ with equal restricted signatures and
any original subject $s$ with representative $a$. For each $p$,

$$
(s,p,u)\in E\iff(a,p,u)\in E\iff(a,p,v)\in E\iff(s,p,v)\in E.
$$

The outside equivalences follow from subject grouping. The middle
one uses the retained subject. Thus all original tagged predecessors
agree. Swapping roles proves the other order. Since both partitions
are exact and minima deterministic, the remaining core triples and
membership maps agree. Byte identity additionally requires a
deterministic writer. This proof assumes equality on original term
IDs. It does not apply to bounded signatures or equality inferred
only from hashes. ∎

At `bab36863`, the G7 campaign ran 16:49:13–16:49:56 UTC on
21 December 2026. The reference groups explicit incidences.
The alternatives group 32-bit input positions, using one removal
bit per input row. Independent computes both maps on the full
relation. Subjects and Objects remove nonrepresentative rows
before computing the other map. The implementation falls back for
unsupported cases including inputs larger than the 32-bit rank space.

Two mirrored builds per method on each of five coded inputs gave
40 observed outputs. The verifier checks the actual input and
expected image digests and requires the recorded output digest
and component length to match them on every launch. Discarded
outputs cannot be rehashed afterward.

| Dataset | Triples | Image bytes | Reference peak RSS range in MB | Rank methods range in MB |
|---|---:|---:|---:|---:|
| Compact | 299,694 | 954,032 | 37.18–39.17 | 20.38–27.08 |
| Expanded | 1,001,790 | 2,599,320 | 118.73–120.16 | 73.22–82.31 |
| GO | 71,496 | 188,616 | 11.68–11.75 | 7.93–8.22 |
| Citations | 352,807 | 805,160 | 43.38–43.43 | 19.38–19.42 |
| Skew | 10,000,000 | 28,682,776 | 1,087.88–1,089.60 | 487.00–488.34 |

Each reference range covers two process peaks. The rank range
covers six. These are decimal MB. The input cache state is unknown.
The cost of RDF parsing and assigning dictionary codes is absent.
An independent rank build already lowered the memory peak on all
five fixtures. The observations do not isolate any further saving
from filtering the second partition.

## Replay

From the repository root check the published arithmetic without
raw launches. With the historical local launch tree, rerun the
complete component audit separately.

```sh
python3 -B -m unittest docs.vldb.test_role_components
python3 -B -m docs.vldb.role_components "$SOURCE" \
  | cmp - bench/results/unified-hybrid/component-check.json
```

The launch-tree root must contain the four `l4-pilot-*` directories
and `l4-10m-adaptive` coded sources, the original `l4-G2` images,
G4 binary and revision in `l4-G4` and `l4-sparql-G4`, packed inputs
and workers in `l4-packed-G4`, registered manifests and query files
in `corpuslab/real/panel` and `corpuslab/http/registration1`,
the G7 controls in `g7-receipts` and the three other reference
images from `l4-10m-G4b` and `g5-receipts`. The checked-in receipt
contains digests, aggregate counts, sizes and individual build
peaks. It omits RDF terms, answer payloads and private graph files.
