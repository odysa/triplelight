# Two predicate-first orders at 3.841 bytes per triple

A single `TLCRS001` numeric image of WDBench `derived-55-v1` occupies **4,814,939,928 bytes for 1,253,567,798 triples**. Reopening it recovered both PSO and POS, with matching stream lengths and SHA-256 digests. The measured file saves **53.78%** against the two compressed V5 orders together. It is 15.46% smaller than PSO alone and **1.94% larger than POS alone**.

This was a conversion from an existing SEG image using a precomputed plan. It tested ordered reconstruction. No ingestion, join, point-query, HTTP or latency result follows. Other builds ran concurrently. The experiment changes no database defaults.

[Original receipt](evidence/verified.json) · [Component ledger](evidence/storage.json) · [Reproduction kit](../incidence-coarse-source-01/README.md) · [Format, inversion and planning](../incidence-coarse-source-01/METHODS.md)

## Which bytes disappeared?

The subject sequence in PSO order, sorted object IDs and posting ends remain. Each predicate replaces SEG's forward labels and inverse positions with one residual sequence and cumulative counts at block boundaries. A count tells the decoder how many occurrences of an object belong to earlier blocks. Within a block it needs either the object labels or the local positions in object order.

```mermaid
flowchart LR
  subgraph Before
    A[SEG frame] --> B[Forward object ordinals]
    A --> C[Inverse slot positions]
  end
  subgraph After
    D[Coarse frame] --> E[Boundary counts]
    D --> F[One residual per frame]
    E --> G[Recover local correspondences]
    F --> G
    G --> H[PSO]
    G --> I[POS]
  end
```

| [Numeric file scope](layouts.tsv) | Bytes | Bytes/triple | Evidence |
|---|---:|---:|---|
| POS | 4,723,253,938 | 3.768 | One order |
| PSO | 5,695,211,725 | 4.543 | One order |
| PSO + POS | 10,418,465,663 | 8.311 | Matched ordered outputs |
| V5 four files | 23,365,420,672 | 18.639 | Adds SPO and OSP |
| V5 sum of six files | 36,084,579,527 | 28.786 | Also adds SOP and OPS |
| [SEG](../incidence-billion-01/README.md) | 8,004,449,712 | 6.385 | Source for this conversion |
| [HELD](../incidence-reversible-01/README.md) | 5,710,156,120 | 4.555 | Prior reversible image |
| Coarse | 4,814,939,928 | 3.841 | Two ordered scans here |

All rows use the same numeric identifiers and count regular-file lengths, including each file's own navigation data. The [six extents](../incidence-extents-01/README.md) were measured one at a time. The [six logical streams](../incidence-six-01/README.md) were separately checked on SEG. The 86.66% numeric gap between the six-file sum and Coarse compares different demonstrated access coverage. This run did **not** recover six orders. POS and PSO do not by themselves measure random access.

Adding the common 3,086,177,252-byte dictionary once gives 7,901,117,180 bytes, or 6.303 bytes per triple, for Coarse plus dictionary. This is a component sum. It excludes any additional role routing, authentication pages, serving state, external metadata, caches and temporary files.

## Frame accounting

The [8,604 recorded frames](evidence/pack.tsv) sum to 4,814,664,568 bytes. The directory and footer add 275,360. Frame contents include 1,611,725,496 bytes of retained axes, 1,651,968 of frame headers and descriptors, 699,635,800 of histograms, 1,504,336 of walk offsets, 151,944,232 of samples and 2,348,202,736 of residuals. The frozen four-byte budget exceeded the actual length by 199,331,264 bytes. The entire difference is slack in conservative histogram bounds.

| [Chosen residual](modes.tsv) | Frames | Triples | Frame bytes | Saved vs HELD on those frames |
|---|---:|---:|---:|---:|
| F, direct object ordinal | 3,800 | 96,343,005 | 277,786,024 | 61,043,008 |
| H, two-bit tags and cold ordinals | 465 | 219,966,973 | 438,393,144 | 54,743,568 |
| I, local slot in object order | 4,339 | 937,257,820 | 4,098,485,400 | 779,429,616 |

These are different subsets. Coarse was smaller than HELD on 5,532 frames, tied on 235 and **larger on 2,837** covering 14,878,753 triples. Gross savings of 899,803,272 bytes and expansions of 4,587,080 give a net reduction of 895,216,192 (15.68%). Compared with SEG, 1,301 frames grew. Columns ending in `_larger` count larger Coarse frames or their rows. Mode totals exclude the shared directory.

## Length ablations at frozen block sizes

Only `recorded` in [ablation.tsv](ablation.tsv) is a built image. The other rows are deterministic length projections using measured histogram lengths. They hold each frame's block width `b` and its axes fixed. F and H require stride 64. I initially uses the recorded stride `R`, including 64 on frames originally using F or H. For a list of allowed modes, take the shortest legal representation independently per predicate. `H_else_F` uses H whenever legal and F for the 464 frames with at most three objects.

| Allowed modes | Projected bytes | Difference from measured |
|---|---:|---:|
| F | 5,555,243,024 | +740,303,096 |
| I | 5,026,759,384 | +211,819,456 |
| F and H | 5,409,092,256 | +594,152,328 |
| F and I | 4,960,392,296 | +145,452,368 |
| H and I | 4,821,128,440 | +6,188,512 |
| F, H and I | 4,814,939,928 | 0 |

At this geometry every selected mode attains the smallest length, ties allowed. That statement does not optimize over block sizes or navigation costs. The separate [planner](../incidence-coarse-source-01/plan.py) uses a modeled cost and upper envelopes before conversion. The analysis here charges neither planner time nor planner workspace to the numeric image.

### A two-frame sensitivity check

At fixed `b`, changing I's stride changes the number of offsets and samples. For a frame with `n` rows and `g` objects, set `q = ceil(n / 2^b)`, `r = floor((g−1)/R)` and `W(x) = 8 ceil(x/64)`. Those two arrays occupy exactly `8r + W((b+1)qr)` bytes. The expression is nonincreasing as `R` doubles up to 4,096. Stop early once there are no interior group boundaries.

The measured image exceeds one V5 POS file by 91,685,990 bytes. [Sorting the possible reductions](strides.tsv) for the 137 I frames with a strict saving gives these two largest cases. Frame ordinals start at zero.

| Frame | Rows | Block count | Recorded stride | Proposed stride | Projected saving |
|---:|---:|---:|---:|---:|---:|
| 1,749 | 252,406,041 | 963 | 512 | 4,096 | 75,355,832 |
| 998 | 134,668,904 | 514 | 1,024 | 4,096 | 20,886,288 |

No one eligible stride change recovers that gap. Those two alone project to **4,718,697,808 bytes**, 4,556,130 below POS, before any change in the other 8,602 frames. This minimum of two applies only to allowed stride changes in existing I frames. It is a post hoc size calculation. Larger strides can require longer walks between samples.

Changing all I candidate strides to their widest useful setting gives 3.921 B/triple with I alone and 3.756 with all three modes available. Uniform I with stride 64 would instead cost 6.293 B/triple and one frame exceeds the audit memory limit. In the ablation table, `over_audit_limit` counts violations of the frame charge using projected actual bytes. These checks make no claim about a successful build or the lookup cost of any projected variant.

## Correctness and resources

The encoder started from the pinned 8,004,449,712-byte SEG image. A separate native decoder received only the new image. It checked the recovered permutation and emitted POS then PSO for each predicate. The supervisor excluded framing from the digests and advanced a separate whole-stream hash for each order. Each ordered stream contains 30,085,627,152 bytes of numeric triples. The [17,208 per-frame digests](evidence/streams.tsv) match the [earlier ledger](../incidence-reversible-01/evidence/digests.tsv). The [two complete digests](evidence/orders.json) also match the [V5 commitments](../incidence-extents-01/anchors.json).

The decoder implements navigation separately but shares packed-axis validation with the encoder. It materializes a transient 32-bit position or label array per frame and can use a cursor per object. Hash agreement does not rule out shared defects in ID assignment or axis interpretation. This acquisition did not test arbitrary SPARQL semantics or the separate point reader on the full graph.

The largest pack and audit charges were 2,077,461,424 and 2,351,662,236 bytes against a 2,560 MiB frame limit. Charges include a 192 MiB reserve. The recorded largest child RSS was 2,114,093,056 bytes. Adding the supervisor peak gives an upper bound of 2,148,614,144 bytes. Peaks can occur at different times. The receipt records no child address-space limit. Output and metadata before the final receipt occupy 4,816,917,469 logical bytes. This inventory excludes the input image, builds and file cache and gives no peak temporary disk measurement.

## Reproduce the accounting

From this directory in a checkout containing the sibling results, use standard Python 3.12 or 3.14 and `sha256sum` or `shasum`.

~~~sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
python3.12 -IBS -Werror audit.py --print ablation
~~~

[Public replay](audit.py) reads only bounded metadata. It verifies the repository manifest via [verify.sh](verify.sh), the nested receipt commitments, source plan, corresponding historical controls, [per-frame arithmetic](ledger.py) and all four derived tables. [Mutation tests](tests.py) exercise altered sizes, order identities, histogram limits, registration, framing and evidence boundaries. The tables use exact integer bytes for comparisons. Rounded ratios are for display.

The public packet contains all nine metadata files, including both empty diagnostic channels. Predicate identifiers were already present in the public frame census. This packet has no graph, dictionary, subject/object lists, private paths or executable. Keep independent copies of the following SHA-256 commitments.

| Object | Digest |
|---|---|
| [Historical verified.json](evidence/verified.json) | `279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d` |
| Image, omitted | `61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50` |
| [Frozen plan](../incidence-coarse-source-01/core/plan.tsv) | `6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702` |

Replaying hashes cannot prove a process ran, recompute omitted image bytes or derive a concatenation hash from per-frame digests. To read the actual input and emit both orders again, use the [source acquisition instructions](../incidence-coarse-source-01/README.md). After a successful run, supply the result directory and the separately retained SHA-256 of its own `verified.json`.

~~~sh
PYTHON=python3.12 sh verify.sh --run "$RESULT" --seal "$SEAL"
~~~

This command compares both compact receipts. A fresh registration can have different build digests and the RSS observation can vary. The image digest, deterministic ledgers and four tables must agree exactly. For staging, `--history` accepts the path to `bench/results` and `--core` accepts the acquisition kit's `core` directory.
